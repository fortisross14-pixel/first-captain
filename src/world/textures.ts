import * as THREE from 'three';

/**
 * Surface detail for the city: brick, slate, roof tiles, cobbles, flagstones, cut stone,
 * plaster and planks. Every pattern is painted on a canvas at start-up (no image files) as a
 * grey detail map around mid-grey, then multiplied into a material's colour by *world
 * position*, so it needs no UVs and survives the merging of buildings into a few meshes:
 *
 *  - flat faces (the street, flat roofs) take the pattern from above (x, z);
 *  - upright and sloped faces take it along the face (across, up), so brick courses and
 *    slate rows always run level whichever way a building faces.
 *
 * Walls also gather grime towards the pavement, as London walls do.
 */
export type Pattern = 'brick' | 'plaster' | 'slate' | 'tiles' | 'cobble' | 'flag' | 'stone' | 'planks';

const SIZE = 256;

function rng(seed: number) {
  let t = seed >>> 0;
  return () => {
    t = (t + 0x6d2b79f5) >>> 0;
    let r = Math.imul(t ^ (t >>> 15), t | 1);
    r ^= r + Math.imul(r ^ (r >>> 7), r | 61);
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

/** Tileable value noise on a `cells`-wide lattice, 0..1. */
function noise(cells: number, seed: number): (x: number, y: number) => number {
  const r = rng(seed);
  const g = Array.from({ length: cells * cells }, () => r());
  const at = (i: number, j: number) => g[(((j % cells) + cells) % cells) * cells + (((i % cells) + cells) % cells)];
  return (x, y) => {
    const fx = (x / SIZE) * cells;
    const fy = (y / SIZE) * cells;
    const i = Math.floor(fx);
    const j = Math.floor(fy);
    const u = fx - i;
    const v = fy - j;
    const su = u * u * (3 - 2 * u);
    const sv = v * v * (3 - 2 * v);
    const a = at(i, j), b = at(i + 1, j), c = at(i, j + 1), d = at(i + 1, j + 1);
    return a + (b - a) * su + (c - a) * sv + (a - b - c + d) * su * sv;
  };
}

/** Jittered cells (tileable): distance to the nearest and second-nearest point, and which. */
function cells(n: number, seed: number) {
  const r = rng(seed);
  const g = Math.max(2, Math.round(Math.sqrt(n)));
  const step = SIZE / g;
  const pts = Array.from({ length: g * g }, (_, i) => [((i % g) + 0.2 + r() * 0.6) * step, (Math.floor(i / g) + 0.2 + r() * 0.6) * step]);
  return (x: number, y: number) => {
    const ci = Math.floor(x / step);
    const cj = Math.floor(y / step);
    let d1 = 1e9, d2 = 1e9, id = 0;
    for (let dj = -1; dj <= 1; dj++)
      for (let di = -1; di <= 1; di++) {
        const i = ci + di, j = cj + dj;
        const wi = ((i % g) + g) % g, wj = ((j % g) + g) % g;
        const k = wj * g + wi;
        const dd = (x - (pts[k][0] + (i - wi) * step)) ** 2 + (y - (pts[k][1] + (j - wj) * step)) ** 2;
        if (dd < d1) { d2 = d1; d1 = dd; id = k; } else if (dd < d2) d2 = dd;
      }
    return { d1: Math.sqrt(d1), d2: Math.sqrt(d2), id };
  };
}

type Painter = (x: number, y: number) => number;

/** Courses of blocks: `rows` per tile, `cols` per row, every other row offset by half. */
function courses(rows: number, cols: number, mortar: number, seed: number, tone: number, mortarV: number, bevel = 0): Painter {
  const n = noise(64, seed);
  const r = rng(seed + 1);
  const shades = Array.from({ length: rows * cols }, () => r());
  return (x, y) => {
    const rv = (y / SIZE) * rows;
    const row = Math.floor(rv);
    const fy = rv - row;
    const cu = (x / SIZE) * cols + (row % 2) * 0.5;
    const col = ((Math.floor(cu) % cols) + cols) % cols;
    const fx = cu - Math.floor(cu);
    const edge = Math.min(fx * cols, (1 - fx) * cols, fy * rows * (cols / rows), (1 - fy) * rows * (cols / rows));
    let v = 0.5 + (shades[row * cols + col] - 0.5) * tone + (n(x, y) - 0.5) * 0.18;
    if (bevel) v += (fy - 0.5) * -bevel;
    if (fx < mortar || fx > 1 - mortar * 0.6 || fy < mortar * (cols / rows) * 1.6) v = mortarV + (n(x * 2, y * 2) - 0.5) * 0.1;
    else if (edge < 0.06) v -= 0.05;
    return v;
  };
}

const PAINTERS: Record<Pattern, () => Painter> = {
  // London stock brick: small courses, pale lime mortar, every brick a little different.
  brick: () => courses(10, 4, 0.045, 3, 0.32, 0.7),
  plaster: () => {
    const big = noise(6, 7);
    const mid = noise(24, 8);
    const fine = noise(128, 9);
    return (x, y) => 0.5 + (big(x, y) - 0.5) * 0.25 + (mid(x, y) - 0.5) * 0.15 + (fine(x, y) - 0.5) * 0.16;
  },
  // Welsh slate: long thin rows, overlapping, each slate's lower edge in shadow.
  slate: () => {
    const base = courses(9, 5, 0.025, 11, 0.28, 0.3, 0.22);
    return (x, y) => {
      const fy = ((y / SIZE) * 9) % 1;
      return base(x, y) - (fy < 0.12 ? 0.16 : 0);
    };
  },
  // Clay pantiles: rounded rows, staggered, with a shadow under each course.
  tiles: () => {
    const n = noise(32, 13);
    return (x, y) => {
      const rv = (y / SIZE) * 8;
      const row = Math.floor(rv);
      const fy = rv - row;
      const cu = (x / SIZE) * 8 + (row % 2) * 0.5;
      const fx = cu - Math.floor(cu);
      let v = 0.4 + Math.sin(fx * Math.PI) * 0.24 + (1 - fy) * 0.14;
      if (fy < 0.12) v -= 0.28;
      if (fx < 0.04 || fx > 0.96) v -= 0.12;
      return v + (n(x, y) - 0.5) * 0.15;
    };
  },
  // Granite setts: rounded stones in sandy joints.
  cobble: () => {
    const c = cells(36, 17);
    const n = noise(64, 18);
    const r = rng(19);
    const shades = Array.from({ length: 64 }, () => r());
    return (x, y) => {
      const { d1, d2, id } = c(x, y);
      const edge = d2 - d1;
      let v = 0.56 + (shades[id] - 0.5) * 0.24 + (n(x, y) - 0.5) * 0.12 - Math.min(1, d1 / 26) * 0.12;
      if (edge < 5) v -= 0.34 * (1 - edge / 5);
      return v;
    };
  },
  flag: () => courses(2, 2, 0.02, 23, 0.2, 0.32),
  // Cut stone for churches and plinths.
  stone: () => courses(5, 2, 0.022, 29, 0.22, 0.62),
  planks: () => {
    const grain = noise(128, 31);
    const r = rng(32);
    const boards = 6;
    const shades = Array.from({ length: boards * 3 }, () => r());
    return (x, y) => {
      const bv = (y / SIZE) * boards;
      const b = Math.floor(bv);
      const fy = bv - b;
      const seg = Math.floor(((x + b * 91) % SIZE) / (SIZE / 3));
      let v = 0.44 + shades[b * 3 + seg] * 0.16 + (grain(x * 0.25, y * 2) - 0.5) * 0.24;
      if (fy < 0.07) v -= 0.28;
      if ((x + b * 91) % (SIZE / 3) < 2) v -= 0.22;
      return v;
    };
  },
};

/** World units each pattern repeats over, and how strongly it shows. */
const SCALE: Record<Pattern, { size: number; strength: number; grime: number }> = {
  brick: { size: 1.4, strength: 0.75, grime: 1 },
  plaster: { size: 3, strength: 0.6, grime: 1 },
  slate: { size: 2.2, strength: 0.85, grime: 0 },
  tiles: { size: 2.4, strength: 0.8, grime: 0 },
  cobble: { size: 1.6, strength: 0.85, grime: 0 },
  flag: { size: 2.0, strength: 0.6, grime: 0 },
  stone: { size: 2.4, strength: 0.6, grime: 1 },
  planks: { size: 1.5, strength: 0.7, grime: 0 },
};

const textures = new Map<Pattern, THREE.Texture>();

function texture(p: Pattern): THREE.Texture {
  let t = textures.get(p);
  if (t) return t;
  const paint = PAINTERS[p]();
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = SIZE;
  const ctx = canvas.getContext('2d')!;
  const img = ctx.createImageData(SIZE, SIZE);
  for (let y = 0; y < SIZE; y++)
    for (let x = 0; x < SIZE; x++) {
      const v = Math.max(0, Math.min(255, Math.round(paint(x, y) * 255)));
      const i = (y * SIZE + x) * 4;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
  ctx.putImageData(img, 0, 0);
  t = new THREE.CanvasTexture(canvas);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 4;
  t.generateMipmaps = true;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  textures.set(p, t);
  return t;
}

/** Multiplies a world-projected pattern into a material's colour (it keeps its own settings). */
export function withDetail<T extends THREE.Material>(m: T, pattern: Pattern): T {
  const s = SCALE[pattern];
  const map = texture(pattern);
  m.userData.pattern = pattern;
  m.onBeforeCompile = (shader) => {
    shader.uniforms.uDetail = { value: map };
    shader.uniforms.uDetailScale = { value: 1 / s.size };
    shader.uniforms.uDetailStrength = { value: s.strength };
    shader.uniforms.uGrime = { value: s.grime };
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vDW;\nvarying vec3 vDN;')
      .replace(
        '#include <worldpos_vertex>',
        `#include <worldpos_vertex>
        {
          mat4 dm = modelMatrix;
          #ifdef USE_INSTANCING
            dm = modelMatrix * instanceMatrix;
          #endif
          vDW = (dm * vec4(transformed, 1.0)).xyz;
          vDN = normalize(mat3(dm) * objectNormal);
        }`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vDW;\nvarying vec3 vDN;\nuniform sampler2D uDetail;\nuniform float uDetailScale;\nuniform float uDetailStrength;\nuniform float uGrime;')
      .replace(
        '#include <map_fragment>',
        `#include <map_fragment>
        {
          vec3 dn = normalize(vDN);
          vec2 duv;
          if (abs(dn.y) > 0.72) duv = vDW.xz;
          else {
            vec2 t = normalize(vec2(-dn.z, dn.x) + 1e-5);
            duv = vec2(dot(vDW.xz, t), -vDW.y);
          }
          float d = texture2D(uDetail, duv * uDetailScale).r;
          diffuseColor.rgb *= mix(1.0, d * 2.0, uDetailStrength);
          // Soot and splash-back near the pavement; a little under the eaves.
          float g = (1.0 - smoothstep(0.0, 1.4, vDW.y)) * 0.32 * uGrime * (1.0 - abs(dn.y));
          diffuseColor.rgb *= 1.0 - g;
        }`,
      );
  };
  m.customProgramCacheKey = () => `detail-${pattern}`;
  return m;
}
