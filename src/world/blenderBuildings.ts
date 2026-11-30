import * as THREE from 'three';
import church from '../assets/buildings/church.json';
import pub from '../assets/buildings/pub.json';
import { glow, mat } from './materials';
import { STAINED } from './props';
import type { Pattern } from './textures';

/** A signature building made in Blender (scripts/models/build_buildings.py). */
interface Model { name: string; w: number; d: number; parts: { color: string; pattern: string | null; min: number[]; max: number[]; pos: string }[] }

const MODELS: Record<string, Model> = { church: church as Model, pub: pub as Model };

function decode(p: Model['parts'][number]): THREE.BufferGeometry {
  const bin = atob(p.pos);
  const raw = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) raw[i] = bin.charCodeAt(i);
  const q = new Uint16Array(raw.buffer);
  const pos = new Float32Array(q.length);
  for (let i = 0; i < q.length; i++) {
    const a = i % 3;
    pos[i] = p.min[a] + (q[i] / 65535) * (p.max[a] - p.min[a]);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return g;
}

/**
 * The model as a group of meshes in the city's shared materials, so it takes the same brick,
 * stone and slate detail as everything else and merges into a few draw calls. Origin at the
 * centre of the footprint, street face north (-z).
 */
export function blenderBuilding(name: keyof typeof MODELS): THREE.Group {
  const m = MODELS[name];
  const g = new THREE.Group();
  for (const p of m.parts) {
    const color = parseInt(p.color.slice(1), 16);
    const material =
      p.pattern === 'glass' ? STAINED
      : p.pattern === 'lit' ? glow.windowLit
      : p.pattern === 'gold' ? mat(color, 0.35, 0.7)
      : mat(color, 0.9, 0, (p.pattern ?? undefined) as Pattern | undefined);
    const mesh = new THREE.Mesh(decode(p), material);
    mesh.castShadow = p.pattern !== 'glass';
    mesh.receiveShadow = true;
    g.add(mesh);
  }
  return g;
}
