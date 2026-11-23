/*
 * Key-value storage for saves, the slot in play and small settings.
 *
 * All of the owner's GitHub Pages games share one origin (fortisross14-pixel.github.io) and
 * with it one ~5 MB localStorage quota, which is usually full. So the game keeps its data in
 * IndexedDB (a far larger quota), with an in-memory copy so the rest of the code stays
 * synchronous. On first start this game's own localStorage keys are moved into IndexedDB and,
 * once that has committed, removed from localStorage. Where IndexedDB is unavailable (old
 * browsers, private modes that block it) it falls back to localStorage.
 */

const DB_NAME = 'first-captain-pale-lamps';
const STORE = 'kv';

/** This game's localStorage keys, and only these, are moved. */
const LEGACY_EXACT = ['pale-lamps-save-v1', 'pale-lamps-slot', 'pale-lamps-quality', 'pale-lamps-sound'];
const LEGACY_SLOT = /^pale-lamps-save-v1-slot\d+$/;
export const isOwnKey = (k: string) => LEGACY_EXACT.includes(k) || LEGACY_SLOT.test(k);

let db: IDBDatabase | null = null;
const mem = new Map<string, string>();
const inflight = new Set<Promise<void>>();
let onError: (msg: string) => void = (msg) => console.error(msg);

export function onStorageError(fn: (msg: string) => void): void {
  onError = fn;
}
export function storageKind(): 'indexeddb' | 'localstorage' {
  return db ? 'indexeddb' : 'localstorage';
}

function req<T>(r: IDBRequest<T>): Promise<T> {
  return new Promise((res, rej) => {
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    // Some browsers can leave open() hanging; don't keep the game waiting on a blank screen.
    const timer = setTimeout(() => rej(new Error('IndexedDB open timed out')), 4000);
    const r = indexedDB.open(DB_NAME, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => {
      clearTimeout(timer);
      res(r.result);
    };
    r.onerror = () => rej(r.error);
    r.onblocked = () => rej(new Error('IndexedDB blocked'));
  });
}

function lsKeys(): string[] {
  try {
    return Object.keys(localStorage).filter(isOwnKey);
  } catch {
    return [];
  }
}

/** Call once, and wait for it, before anything reads a save. */
export async function initStorage(): Promise<void> {
  try {
    if (typeof indexedDB === 'undefined') throw new Error('no IndexedDB');
    const d = await openDb();
    const st = d.transaction(STORE, 'readonly').objectStore(STORE);
    const [keys, vals] = await Promise.all([req(st.getAllKeys()), req(st.getAll())]);
    keys.forEach((k, i) => mem.set(String(k), String(vals[i])));
    // Move this game's keys out of localStorage. IndexedDB wins if a key is in both.
    const moved: string[] = [];
    const wtx = d.transaction(STORE, 'readwrite');
    for (const k of lsKeys()) {
      const v = localStorage.getItem(k);
      if (v === null) continue;
      if (!mem.has(k)) {
        mem.set(k, v);
        wtx.objectStore(STORE).put(v, k);
      }
      moved.push(k);
    }
    await new Promise<void>((res, rej) => {
      wtx.oncomplete = () => res();
      wtx.onerror = () => rej(wtx.error);
      wtx.onabort = () => rej(wtx.error);
    });
    // Only now that IndexedDB has them, free the shared localStorage.
    for (const k of moved) {
      try {
        localStorage.removeItem(k);
      } catch {
        /* the copy in IndexedDB is the one that counts */
      }
    }
    db = d;
  } catch (e) {
    console.warn('IndexedDB unavailable, using localStorage', e);
    db = null;
    mem.clear();
  }
  // Ask the browser not to evict our saves under storage pressure.
  try {
    void navigator.storage?.persist?.().catch(() => false);
  } catch {
    /* optional */
  }
}

export function describe(e: unknown): string {
  const name = (e as { name?: string } | null)?.name ?? '';
  if (name === 'QuotaExceededError') return 'Could not save: this browser\'s storage is full.';
  if (name === 'SecurityError') return 'Could not save: browser storage is blocked for this site.';
  return 'Could not save on this device.';
}

function write(key: string, value: string | null): void {
  if (!db) return;
  try {
    const tx = db.transaction(STORE, 'readwrite');
    const st = tx.objectStore(STORE);
    if (value === null) st.delete(key);
    else st.put(value, key);
    // Commit straight away: a save made while the page closes must not wait for the event loop.
    (tx as IDBTransaction & { commit?: () => void }).commit?.();
    const p = new Promise<void>((res) => {
      tx.oncomplete = () => res();
      tx.onabort = tx.onerror = () => {
        onError(describe(tx.error));
        res();
      };
    });
    inflight.add(p);
    void p.then(() => inflight.delete(p));
  } catch (e) {
    onError(describe(e));
  }
}

/** Resolves once every write started so far has reached disk (or failed). */
export async function flushStorage(): Promise<void> {
  await Promise.all([...inflight]);
}

export function kvGet(key: string): string | null {
  if (db) return mem.get(key) ?? null;
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** Returns false if the browser refused to store it (the player is told either way). */
export function kvSet(key: string, value: string): boolean {
  if (db) {
    mem.set(key, value);
    write(key, value);
    return true;
  }
  try {
    localStorage.setItem(key, value);
    return true;
  } catch (e) {
    onError(describe(e));
    return false;
  }
}

export function kvRemove(key: string): void {
  if (db) {
    mem.delete(key);
    write(key, null);
    return;
  }
  try {
    localStorage.removeItem(key);
  } catch {
    /* nothing to remove */
  }
}
