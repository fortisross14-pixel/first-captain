// Browser check of save storage (IndexedDB, migration from old localStorage saves).
// Run after `npm run build`:  npm run test:storage
// Needs Playwright with Chromium (`require('playwright')`).
const http = require('http');
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const DIST = path.join(__dirname, '..', 'dist');
const BASE = '/first-captain/';
const OLD = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'tests', 'fixtures', 'old-localstorage.json'), 'utf8'));
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.webmanifest': 'application/manifest+json', '.png': 'image/png', '.svg': 'image/svg+xml' };

const server = http.createServer((q, r) => {
  const u = decodeURIComponent(q.url.split('?')[0]);
  let f = u.startsWith(BASE) ? path.join(DIST, u.slice(BASE.length) || 'index.html') : '';
  if (f && fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
  if (!f || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'content-type': TYPES[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(r);
});

let failed = 0;
const check = (ok, msg) => { console.log(`${ok ? 'PASS' : 'FAIL'} ${msg}`); if (!ok) failed++; };

const lsDump = (p) => p.evaluate(() => Object.fromEntries(Object.keys(localStorage).map((k) => [k, localStorage.getItem(k)])));
const idbDump = (p) => p.evaluate(() => new Promise((res, rej) => {
  const r = indexedDB.open('first-captain-pale-lamps');
  r.onsuccess = () => {
    const st = r.result.transaction('kv').objectStore('kv');
    const k = st.getAllKeys(), v = st.getAll();
    v.onsuccess = () => { const o = {}; k.result.forEach((key, i) => (o[key] = v.result[i])); r.result.close(); res(o); };
  };
  r.onerror = () => rej(r.error);
}));
const title = async (p) => { await p.waitForSelector('.title-buttons .new'); return p.textContent('.title-buttons'); };
const play = async (p) => {
  await p.click('.title-buttons .continue');
  await p.waitForFunction(() => window.game && window.game.mode === 'play', null, { timeout: 20000 });
};
// A marker field, so the prologue and tutorial (which set money and the clock) don't interfere.
const money = (p) => p.evaluate(() => window.game.state.storageProbe ?? 0);

(async () => {
  await new Promise((r) => server.listen(0, r));
  const url = `http://localhost:${server.address().port}${BASE}?debug`;
  const browser = await chromium.launch();
  const ctx = await browser.newContext();
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  p.on('dialog', (d) => d.accept());

  // 1. A player with saves from the old (localStorage) version, and another game's save.
  await p.goto(url);
  await p.evaluate((old) => {
    localStorage.clear();
    for (const [k, v] of Object.entries(old)) localStorage.setItem(k, v);
    localStorage.setItem('other-game-save', '{"keep":"me"}');
    localStorage.setItem('pale-lamps-installable', 'not ours either');
  }, OLD);
  await p.reload();

  // 2. The new build moves them into IndexedDB and frees localStorage.
  const t = await title(p);
  check(/Continue Ada Oldsave/.test(t), `old save shows on the title screen ("${t.trim().replace(/\s+/g, ' ').slice(0, 40)}")`);
  let ls = await lsDump(p);
  check(!Object.keys(ls).some((k) => /^pale-lamps-(save|slot|quality|sound)/.test(k)), `game keys removed from localStorage (left: ${Object.keys(ls).join(', ')})`);
  check(ls['other-game-save'] === '{"keep":"me"}' && ls['pale-lamps-installable'] === 'not ours either', 'other keys untouched');
  let idb = await idbDump(p);
  check(idb['pale-lamps-save-v1-slot1'] === OLD['pale-lamps-save-v1-slot1'] && idb['pale-lamps-sound'] === 'off' && idb['pale-lamps-quality'] === 'low', 'save and settings are in IndexedDB');
  check(await p.evaluate(() => window.game.sound.enabled === false && window.game.quality === 'low'), 'sound off and low graphics carried over');

  // IndexedDB wins over a stale localStorage copy.
  await p.evaluate(() => localStorage.setItem('pale-lamps-quality', 'high'));
  await p.reload();
  await title(p);
  check(await p.evaluate(() => window.game.quality === 'low' && localStorage.getItem('pale-lamps-quality') === null), 'IndexedDB wins when a key is in both');

  // 3. Progress persists across a reload (saved on pagehide).
  await play(p);
  const m0 = await money(p);
  await p.evaluate(() => { window.game.state.storageProbe = (window.game.state.storageProbe ?? 0) + 7; });
  await p.reload();
  await title(p);
  await play(p);
  check(Math.abs((await money(p)) - (m0 + 7)) < 1e-9, `progress (a marker field) saved on close and restored (${m0} -> ${await money(p)})`);

  // 4. With localStorage full of other games' junk, saving still works and no error shows.
  const filled = await p.evaluate(() => {
    const chunk = 'x'.repeat(256 * 1024);
    let i = 0;
    try { for (;;) localStorage.setItem(`junk-${i++}`, chunk); } catch { /* full */ }
    let small = 0;
    try { for (;;) localStorage.setItem(`junk-s${small++}`, 'x'.repeat(1024)); } catch { /* full */ }
    return i + small;
  });
  check(filled > 10, `localStorage filled to quota (${filled} junk keys)`);
  await p.evaluate(() => { window.game.state.storageProbe += 11; window.game.save(true); });
  await p.waitForTimeout(300);
  const warn = await p.evaluate(() => document.querySelector('.storage-toast')?.classList.contains('show'));
  check(!warn, 'no storage error banner with full localStorage');
  await p.reload();
  await title(p);
  await play(p);
  check(Math.abs((await money(p)) - (m0 + 18)) < 1e-9, 'save written and restored while localStorage is full');

  // Export to a file, then load it back from the title screen into slot 2.
  const [dl] = await Promise.all([p.waitForEvent('download'), p.evaluate(() => window.game.hud.onExport())]);
  const file = await dl.path();
  const exported = JSON.parse(fs.readFileSync(file, 'utf8'));
  check(exported.character.last === 'Oldsave', 'export downloads the save as JSON');
  await p.evaluate(() => window.game.quitToTitle());
  await title(p);
  const edited = path.join(path.dirname(file), 'edited-save.json');
  fs.writeFileSync(edited, JSON.stringify({ ...exported, money: 999 }));
  await Promise.all([p.waitForEvent('load'), p.setInputFiles('.loadfile-in', edited)]);
  await title(p);
  idb = await idbDump(p);
  check(JSON.parse(idb['pale-lamps-save-v1-slot1']).money === 999, 'loading a file writes it to IndexedDB before the page reloads');

  // Old single-save key (before slots) still moves into slot 1.
  const p2 = await (await browser.newContext()).newPage();
  await p2.goto(url);
  await p2.evaluate((v) => { localStorage.clear(); localStorage.setItem('pale-lamps-save-v1', v); }, OLD['pale-lamps-save-v1-slot1']);
  await p2.reload();
  const t2 = await title(p2);
  const idb2 = await idbDump(p2);
  check(/Continue Ada Oldsave/.test(t2) && !!idb2['pale-lamps-save-v1-slot1'] && !idb2['pale-lamps-save-v1'] && !(await lsDump(p2))['pale-lamps-save-v1'], 'pre-slot single save moves into slot 1');

  // Without IndexedDB (fallback to localStorage), a failed save is shown to the player.
  const c3 = await browser.newContext();
  await c3.addInitScript(() => { try { delete window.indexedDB; Object.defineProperty(window, 'indexedDB', { value: undefined }); } catch { /* */ } });
  const p3 = await c3.newPage();
  await p3.goto(url);
  await p3.evaluate((v) => { localStorage.clear(); localStorage.setItem('pale-lamps-save-v1-slot1', v); }, OLD['pale-lamps-save-v1-slot1']);
  await p3.reload();
  await title(p3);
  check(await p3.evaluate(() => typeof indexedDB === 'undefined' && !!localStorage.getItem('pale-lamps-save-v1-slot1')), 'without IndexedDB the save stays in localStorage and loads');
  await play(p3);
  await p3.evaluate(() => { const chunk = 'x'.repeat(64 * 1024); let i = 0; try { for (;;) localStorage.setItem(`junk-${i++}`, chunk); } catch { /* full */ } });
  await p3.evaluate(() => { window.game.state.storageProbeBlob = 'y'.repeat(200 * 1024); window.game.save(true); });
  const banner = await p3.evaluate(() => { const el = document.querySelector('.storage-toast'); return el?.classList.contains('show') ? el.textContent : ''; });
  check(/storage is full/.test(banner), `failed save shows a banner ("${banner.slice(0, 50)}")`);

  check(errors.length === 0, `no page errors${errors.length ? ': ' + errors.join(' | ') : ''}`);
  await browser.close();
  server.close();
  console.log(failed ? `${failed} check(s) failed` : 'All storage checks passed');
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
