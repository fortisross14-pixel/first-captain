import * as THREE from 'three';
import { mat } from '../world/materials';
import people from '../assets/people.json';

export type HairStyle = 'short' | 'long' | 'bun' | 'bald' | 'wig' | 'curls';
export type HatKind = 'cap' | 'top' | 'bonnet' | 'bowler' | 'none';
export type WeaponKind = 'stick' | 'cudgel' | 'knife' | 'knuckles';

export interface Look {
  skin: number;
  hair: number;
  coat: number;
  trousers: number;
  shirt: number;
  boots: number;
  scarf?: number;
  hat: HatKind;
  hatColor?: number;
  /** Long skirt instead of trousers. */
  skirt?: boolean;
  /** 0.9–1.1 overall build. */
  build?: number;
  hairStyle?: HairStyle;
  /** Waistcoat colour. */
  vest?: number;
  /** Apron colour, for working people. */
  apron?: number;
  beard?: number;
  /** A cloak or cape over the shoulders. */
  cloak?: number;
  weapon?: WeaponKind;
  /** Iris colour. */
  eyes?: number;
  /** 0 child … 1 adult … 2 old: shrinks, greys and stoops. */
  age?: number;
}

export interface Rig {
  root: THREE.Group;
  body: THREE.Group;
  legL: THREE.Group;
  legR: THREE.Group;
  /** Knees: children of the legs. */
  shinL: THREE.Group;
  shinR: THREE.Group;
  armL: THREE.Group;
  armR: THREE.Group;
  /** Elbows: children of the arms. Hold things in `foreR` (the hand is about 0.31 below it). */
  foreL: THREE.Group;
  foreR: THREE.Group;
  head: THREE.Group;
}

// ---------------------------------------------------------------------------------------------
// The parts library, built in Blender (scripts/models/build_people.py → src/assets/people.json).

interface PartData { bone: string; slot: string; min: number[]; max: number[]; pos: string; nrm: string; idx: string }
interface Library { bones: Record<string, [number, number, number]>; parts: Record<string, PartData> }
const LIB = people as unknown as Library;

interface Decoded { pos: Float32Array; nrm: Float32Array; idx: Uint16Array; bone: string; slot: string }
const decoded = new Map<string, Decoded>();

function bytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function partData(key: string): Decoded {
  let d = decoded.get(key);
  if (d) return d;
  const p = LIB.parts[key];
  if (!p) throw new Error(`No body part ${key}`);
  const raw = bytes(p.pos);
  const q = new Uint16Array(raw.buffer, raw.byteOffset, raw.byteLength / 2);
  const pos = new Float32Array(q.length);
  for (let i = 0; i < q.length; i++) {
    const a = i % 3;
    pos[i] = p.min[a] + (q[i] / 65535) * (p.max[a] - p.min[a]);
  }
  const n8 = new Int8Array(bytes(p.nrm).buffer);
  const nrm = new Float32Array(n8.length);
  for (let i = 0; i < n8.length; i++) nrm[i] = n8[i] / 127;
  const ib = bytes(p.idx);
  const idx = new Uint16Array(ib.buffer, ib.byteOffset, ib.byteLength / 2);
  d = { pos, nrm, idx, bone: p.bone, slot: p.slot };
  decoded.set(key, d);
  return d;
}

/**
 * One material for every person: vertex colours, soft shading and a cool rim of light on the
 * silhouette, so people stand out from the cobbles at street zoom and in the fog.
 */
export const personMaterial = (() => {
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.78, metalness: 0 });
  m.userData.noMerge = true;
  m.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <opaque_fragment>',
      `{
        vec3 vd = isOrthographic ? vec3(0.0, 0.0, 1.0) : normalize(vViewPosition);
        float rimF = pow(1.0 - saturate(dot(normal, vd)), 3.0);
        outgoingLight += vec3(0.42, 0.52, 0.7) * rimF * 0.16 * (0.5 + 0.5 * saturate(normal.y + 0.3));
      }
      #include <opaque_fragment>`,
    );
  };
  return m;
})();

const shade = (c: number, k: number) => new THREE.Color(c).multiplyScalar(k).getHex();

/** The colour of every slot for this look. */
function palette(look: Look): Record<string, number> {
  const hat = look.hatColor ?? 0x24201c;
  const old = (look.age ?? 1) > 1.5;
  const hair = old ? new THREE.Color(look.hair).lerp(new THREE.Color(0xb8b4ac), 0.6).getHex() : look.hair;
  return {
    skin: look.skin, skinDark: shade(look.skin, 0.88),
    blush: new THREE.Color(look.skin).lerp(new THREE.Color(0xd0706a), 0.16).getHex(),
    hair, hairDark: shade(hair, 0.78),
    coat: look.coat, coatDark: shade(look.coat, 0.68),
    trousers: look.trousers, trousersDark: shade(look.trousers, 0.66),
    shirt: look.shirt, shirtDark: shade(look.shirt, 0.82),
    boots: look.boots, bootsDark: shade(look.boots, 0.5), bootsLight: shade(look.boots, 1.5),
    hat, hatDark: shade(hat, 0.5),
    scarf: look.scarf ?? 0x6a2a2a, vest: look.vest ?? 0x2a2a30, apron: look.apron ?? 0xd8ccb0,
    cloak: look.cloak ?? 0x1a1a20, cloakDark: shade(look.cloak ?? 0x1a1a20, 0.75),
    beard: look.beard ?? hair, eyes: look.eyes ?? 0x3a2a1e,
  };
}

/** Which parts make up this person. */
function partsFor(look: Look): string[] {
  const woman = !!look.skirt;
  const k: string[] = [];
  for (const s of ['L', 'R']) {
    if (!woman) k.push(`thigh${s}`, `shin${s}`);
    k.push(`boot${s}`, `sole${s}`, `lace${s}`, `shoulder${s}`, `upper${s}`, `fore${s}`, `cuff${s}`, `hand${s}`);
  }
  if (woman) {
    k.push('torsoWoman', 'skirt', 'hem', 'sash', 'wButton0', 'wButton1', 'wButton2', 'wButton3');
    if (look.scarf === undefined && look.cloak === undefined) k.push('lace');
    if (look.apron !== undefined) k.push('apronWoman', 'bibWoman');
  } else {
    k.push('torsoMan', 'tailsMan', 'lapel-1', 'lapel1', 'pocket-1', 'pocket1', 'collarMan', 'shirtFront');
    if (look.scarf === undefined) k.push('cravat');
    if (look.vest !== undefined) k.push('vestMan', 'vestButton0', 'vestButton1', 'vestButton2');
    else k.push('button0', 'button1', 'button2');
    if (look.apron !== undefined) k.push('apronMan', 'apronTie');
  }
  if (look.scarf !== undefined) k.push('scarf');
  if (look.cloak !== undefined) k.push('cloak', 'cloakCollar');
  k.push('neck', 'skull', 'jaw', 'nose', 'mouth');
  for (const s of ['-1', '1']) k.push(`ear${s}`, `sclera${s}`, `iris${s}`, `pupil${s}`, `glint${s}`, `lid${s}`, `brow${s}`, `cheek${s}`);
  const style = look.hairStyle ?? (woman ? 'bun' : 'short');
  const hairParts: Record<HairStyle, string[]> = {
    short: ['hairShort'], long: ['hairLong'], bun: ['hairBun'], curls: ['hairCurls'], wig: ['hairCurls', 'wigQueue'], bald: ['hairBald'],
  };
  k.push(...hairParts[style]);
  if (look.beard !== undefined) k.push('beard', 'moustache');
  const hats: Record<HatKind, string[]> = {
    cap: ['capCrown', 'capPeak', 'capButton'], top: ['topBrim', 'topCrown', 'topBand'],
    bowler: ['bowlerBrim', 'bowlerDome', 'bowlerBand'], bonnet: ['bonnet', 'bonnetBrim', 'bonnetRibbon'], none: [],
  };
  k.push(...hats[look.hat]);
  return k;
}

/** Merges the parts of one bone into a single vertex-coloured geometry. */
function boneGeometry(keys: string[], colours: Record<string, number>, sx: number): THREE.BufferGeometry {
  let nv = 0;
  let ni = 0;
  const ds = keys.map((k) => partData(k));
  for (const d of ds) {
    nv += d.pos.length / 3;
    ni += d.idx.length;
  }
  const pos = new Float32Array(nv * 3);
  const nrm = new Float32Array(nv * 3);
  const col = new Float32Array(nv * 3);
  const idx = nv > 65535 ? new Uint32Array(ni) : new Uint16Array(ni);
  const c = new THREE.Color();
  let vo = 0;
  let io = 0;
  for (const d of ds) {
    const fixed = d.slot.startsWith('#');
    c.setHex(fixed ? parseInt(d.slot.slice(1), 16) : colours[d.slot] ?? 0xff00ff, THREE.SRGBColorSpace);
    const n = d.pos.length / 3;
    for (let i = 0; i < n; i++) {
      const o = (vo + i) * 3;
      pos[o] = d.pos[i * 3] * sx;
      pos[o + 1] = d.pos[i * 3 + 1];
      pos[o + 2] = d.pos[i * 3 + 2] * sx;
      nrm[o] = d.nrm[i * 3];
      nrm[o + 1] = d.nrm[i * 3 + 1];
      nrm[o + 2] = d.nrm[i * 3 + 2];
      col[o] = c.r;
      col[o + 1] = c.g;
      col[o + 2] = c.b;
    }
    for (let i = 0; i < d.idx.length; i++) idx[io + i] = d.idx[i] + vo;
    vo += n;
    io += d.idx.length;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  g.computeBoundingSphere();
  return g;
}

/** Simple held things (built in code: they are small). */
function weaponMesh(kind: WeaponKind): THREE.Object3D {
  const m = (geo: THREE.BufferGeometry, color: number, x: number, y: number, z: number, rx = 0) => {
    const mesh = new THREE.Mesh(geo, mat(color, 0.7));
    mesh.position.set(x, y, z);
    mesh.rotation.x = rx;
    mesh.castShadow = true;
    return mesh;
  };
  const g = new THREE.Group();
  if (kind === 'stick') g.add(m(new THREE.CylinderGeometry(0.014, 0.018, 0.9, 6), 0x4a3020, 0, -0.36, 0.06, 0.15), m(new THREE.IcosahedronGeometry(0.03, 1), 0x2a1a10, 0, 0.1, 0.05));
  else if (kind === 'cudgel') g.add(m(new THREE.CylinderGeometry(0.045, 0.02, 0.42, 7), 0x5a3a22, 0, -0.46, 0.08, 0.5));
  else if (kind === 'knife') g.add(m(new THREE.BoxGeometry(0.02, 0.16, 0.008), 0xc8ccd0, 0, -0.42, 0.06), m(new THREE.BoxGeometry(0.03, 0.07, 0.02), 0x3a2a1a, 0, -0.33, 0.06));
  else g.add(m(new THREE.TorusGeometry(0.04, 0.012, 5, 10), 0x8a8a90, 0, -0.31, 0.045));
  return g;
}

/**
 * A person about 1.6 tall, feet at y = 0, facing +z, assembled from the Blender parts library:
 * a tapered frock coat or a bodice and bell skirt, boots with toes, a face with eyes, nose,
 * ears and brows, hair styles and hats. Each bone is one mesh in one shared material, so a
 * person costs about ten draw calls whatever they wear.
 */
export function createCharacter(look: Look): Rig {
  const s = look.build ?? 1;
  const colours = palette(look);
  const byBone = new Map<string, string[]>();
  for (const k of partsFor(look)) {
    const b = partData(k).bone;
    (byBone.get(b) ?? byBone.set(b, []).get(b)!).push(k);
  }
  const groups: Record<string, THREE.Group> = {};
  const B = LIB.bones;
  for (const name of Object.keys(B)) {
    const g = new THREE.Group();
    g.name = name;
    groups[name] = g;
  }
  const at = (name: string, parent: string) => {
    const p = B[name];
    const q = B[parent];
    groups[name].position.set((p[0] - q[0]) * (name.startsWith('arm') ? s : 1), p[1] - q[1], p[2] - q[2]);
  };
  const root = new THREE.Group();
  const body = groups.body;
  root.add(body);
  for (const n of ['head', 'legL', 'legR', 'armL', 'armR']) {
    at(n, 'body');
    body.add(groups[n]);
  }
  for (const [n, p] of [['shinL', 'legL'], ['shinR', 'legR'], ['foreL', 'armL'], ['foreR', 'armR']] as const) {
    at(n, p);
    groups[p].add(groups[n]);
  }
  for (const [bone, keys] of byBone) {
    const mesh = new THREE.Mesh(boneGeometry(keys, colours, bone === 'body' ? s : 1), personMaterial);
    mesh.castShadow = true;
    groups[bone].add(mesh);
  }
  if (look.weapon) groups.foreR.add(weaponMesh(look.weapon));

  const head = groups.head;
  // Heads a touch big, toy-like, so faces and hats read from the street camera.
  head.scale.setScalar(1.12);
  // Age: children are small with big heads; the old are a little bent.
  const age = look.age ?? 1;
  if (age < 1) {
    const k = 0.55 + age * 0.45;
    body.scale.setScalar(k);
    head.scale.setScalar(1.12 * (1 + (1 - age) * 0.35));
  } else if (age > 1.5) {
    body.rotation.x = 0.08;
    head.rotation.x = 0.1;
  }
  return {
    root, body, head,
    legL: groups.legL, legR: groups.legR, shinL: groups.shinL, shinR: groups.shinR,
    armL: groups.armL, armR: groups.armR, foreL: groups.foreL, foreR: groups.foreR,
  };
}

/** Procedural walk / idle animation. `stride` 0 = idle, 1 = full walk. */
export function animateRig(rig: Rig, phase: number, stride: number, t: number): void {
  const sw = Math.sin(phase);
  const swing = sw * 0.6 * stride;
  rig.legL.rotation.x = swing;
  rig.legR.rotation.x = -swing;
  // Knees bend as each foot comes through, and stay soft when standing.
  rig.shinL.rotation.x = Math.max(0, -Math.cos(phase)) * 0.8 * stride + 0.04;
  rig.shinR.rotation.x = Math.max(0, Math.cos(phase)) * 0.8 * stride + 0.04;
  rig.armL.rotation.x = -swing * 0.75;
  rig.armR.rotation.x = swing * 0.75;
  rig.armL.rotation.z = -0.07;
  rig.armR.rotation.z = 0.07;
  // Elbows: a little bend that grows on the forward swing.
  rig.foreL.rotation.x = -0.18 - Math.max(0, -sw) * 0.35 * stride;
  rig.foreR.rotation.x = -0.18 - Math.max(0, sw) * 0.35 * stride;
  const breathe = Math.sin(t * 1.8) * 0.012 * (1 - stride);
  rig.body.position.y = Math.abs(Math.cos(phase)) * 0.035 * stride + breathe;
  rig.body.rotation.x = 0.05 * stride;
  rig.body.rotation.y = Math.sin(phase) * 0.06 * stride;
  rig.head.rotation.y = Math.sin(t * 0.5) * 0.15 * (1 - stride) - Math.sin(phase) * 0.05 * stride;
}

/** Body language: how people react to what just happened. */
export type Reaction = 'laugh' | 'love' | 'angry' | 'sad' | 'shock' | 'wave' | 'cheer' | 'talk' | 'shrug' | 'nod';

/**
 * Plays a reaction on top of the walk/idle pose. `k` runs 0 → 1 over the reaction; it eases in
 * and out at the ends so people settle back into whatever they were doing.
 */
export function poseReaction(rig: Rig, kind: Reaction, k: number, t: number): void {
  const w = Math.min(1, k * 6, (1 - k) * 5);
  const mix = (o: { rotation: THREE.Euler }, axis: 'x' | 'y' | 'z', v: number) => {
    o.rotation[axis] += (v - o.rotation[axis]) * w;
  };
  switch (kind) {
    case 'laugh': {
      const shake = Math.sin(t * 22) * 0.06;
      mix(rig.head, 'x', -0.45 + shake);
      mix(rig.body, 'x', -0.12 + Math.sin(t * 11) * 0.05);
      mix(rig.armL, 'x', -0.7);
      mix(rig.foreL, 'x', -1.3);
      mix(rig.armR, 'x', -0.5 + Math.sin(t * 11) * 0.25);
      mix(rig.foreR, 'x', -1.2);
      rig.body.position.y += Math.abs(Math.sin(t * 11)) * 0.04 * w;
      break;
    }
    case 'love': {
      mix(rig.head, 'z', 0.25);
      mix(rig.head, 'x', 0.12);
      mix(rig.armL, 'x', -0.55);
      mix(rig.armR, 'x', -0.55);
      mix(rig.armL, 'z', 0.25);
      mix(rig.armR, 'z', -0.25);
      mix(rig.foreL, 'x', -1.7);
      mix(rig.foreR, 'x', -1.7);
      rig.body.position.y += Math.max(0, Math.sin(k * Math.PI * 3)) * 0.07 * w;
      mix(rig.body, 'y', Math.sin(t * 3) * 0.12);
      break;
    }
    case 'angry': {
      mix(rig.body, 'x', 0.18);
      mix(rig.head, 'x', -0.1);
      mix(rig.head, 'y', Math.sin(t * 14) * 0.25);
      mix(rig.armL, 'x', -0.35);
      mix(rig.armR, 'x', -1.9 - Math.sin(t * 10) * 0.35);
      mix(rig.foreR, 'x', -0.6);
      mix(rig.foreL, 'x', -1.2);
      mix(rig.armL, 'z', -0.25);
      rig.body.position.y -= Math.max(0, Math.sin(t * 10)) * 0.03 * w;
      break;
    }
    case 'sad': {
      mix(rig.head, 'x', 0.5);
      mix(rig.body, 'x', 0.12);
      mix(rig.armL, 'x', 0.1);
      mix(rig.armR, 'x', 0.1);
      mix(rig.foreL, 'x', -0.05);
      mix(rig.foreR, 'x', -0.05);
      rig.body.position.y -= 0.04 * w;
      break;
    }
    case 'shock': {
      const jump = Math.max(0, Math.sin(Math.min(1, k * 4) * Math.PI)) * 0.12;
      rig.body.position.y += jump * w;
      mix(rig.body, 'x', -0.2);
      mix(rig.head, 'x', -0.25);
      mix(rig.armL, 'x', -2.3);
      mix(rig.armR, 'x', -2.3);
      mix(rig.armL, 'z', -0.4);
      mix(rig.armR, 'z', 0.4);
      mix(rig.foreL, 'x', -0.5);
      mix(rig.foreR, 'x', -0.5);
      break;
    }
    case 'wave': {
      mix(rig.armR, 'x', -0.4);
      mix(rig.armR, 'z', 2.5);
      mix(rig.foreR, 'z', Math.sin(t * 12) * 0.5);
      mix(rig.foreR, 'x', -0.3);
      mix(rig.head, 'z', -0.1);
      break;
    }
    case 'cheer': {
      mix(rig.armL, 'z', -2.6);
      mix(rig.armR, 'z', 2.6);
      mix(rig.foreL, 'x', -0.3);
      mix(rig.foreR, 'x', -0.3);
      mix(rig.head, 'x', -0.3);
      rig.body.position.y += Math.abs(Math.sin(t * 9)) * 0.1 * w;
      break;
    }
    case 'talk': {
      mix(rig.armR, 'x', -0.7 - Math.sin(t * 5) * 0.35);
      mix(rig.foreR, 'x', -1.0 + Math.sin(t * 7) * 0.3);
      mix(rig.armL, 'x', -0.3 + Math.sin(t * 4 + 1) * 0.2);
      mix(rig.foreL, 'x', -0.8);
      mix(rig.head, 'x', Math.sin(t * 6) * 0.1);
      break;
    }
    case 'shrug': {
      mix(rig.armL, 'z', -0.5);
      mix(rig.armR, 'z', 0.5);
      mix(rig.foreL, 'x', -1.4);
      mix(rig.foreR, 'x', -1.4);
      mix(rig.head, 'z', 0.2);
      rig.body.position.y += 0.03 * w;
      break;
    }
    case 'nod': {
      mix(rig.head, 'x', 0.25 + Math.sin(t * 9) * 0.2);
      break;
    }
  }
}
