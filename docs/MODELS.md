# Models

How The Pale Lamps is drawn. Same approach as the user's newer games (Island Resort Tycoon, BattleQuest 3D): models are built by Blender scripts, and the scripts are the source; the `.blend` files in `assets3d/` are kept for reference.

| What | Where | How |
|---|---|---|
| People | `scripts/models/build_people.py` → `src/assets/people.json` | A library of body parts lofted, lathed and subdivided in Blender. `src/actors/characterModel.ts` picks the parts for a look, paints each part's colour slot (skin, coat, hair…), and merges them into one mesh per bone. |
| Signature buildings: St. Botolph's, the Copper Cup | `scripts/models/build_buildings.py` → `src/assets/buildings/*.json` | Built in Blender, one part per material; `src/world/blenderBuildings.ts` draws them in the city's shared materials. |
| Everything else | `src/world/props.ts` (`makeBuilding`), `src/world/saltwharf.ts` | Composed in code. |
| Surfaces | `src/world/textures.ts` | Brick, slate, pantiles, setts, flagstones, cut stone, plaster and planks, painted on canvases at start-up and multiplied in by world position (no UVs), so they survive merging. Use `mat(colour, roughness, metalness, pattern)`. |

## Rebuilding

The scripts need Python with Blender's `bpy` module (Blender 5.x):

```bash
python3.13 -m venv .bpy && .bpy/bin/pip install bpy
.bpy/bin/python scripts/models/build_people.py
.bpy/bin/python scripts/models/build_buildings.py          # all, or: church pub
```

Each run rewrites the JSON the game imports. `preview/people.html` (open it under `npm run dev`) shows a line-up of residents: `?top` from above, `?walk=1&turn=1.2` mid-stride, `?kids`, `?old`.

## Conventions

- Authored straight in the game's axes: Y up, people face +Z with feet at y = 0 (about 1.6 tall to the crown); buildings have their origin at the centre of the footprint on the ground, street face north (-Z).
- People: each part has a bone (body, head, legL/R, shinL/R, armL/R, foreL/R; pivots in `BONES`, kept in step with the rig) and a slot or a fixed `#rrggbb`. Hats, hair and clothes are separate parts chosen by the look.
- Buildings: material names are `"#colour|pattern"`; pattern is a surface above, `-`, `glass` (stained glass), `lit` (a warm window that glows at night) or `gold`.
- Positions are 16-bit within each part's bounds; people's normals are 8-bit; buildings are flat-shaded.
