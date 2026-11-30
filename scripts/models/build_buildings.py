"""
Builds The Pale Lamps' signature buildings in Blender (the rest are composed in code by
makeBuilding in src/world/props.ts).

    <python with bpy> scripts/models/build_buildings.py [name …]

Writes src/assets/buildings/<name>.json and assets3d/<name>.blend. See docs/MODELS.md.

Authored straight in the game's axes: Y up, the origin at the centre of the footprint at
ground level, the street face towards -Z (north). One part per material, named
"<#colour>|<pattern>", where pattern is a surface from src/world/textures.ts or "-"
(and "glass" for stained glass, "lit" for a warm window, "gold" for gilding).
"""
import base64
import json
import math
import os
import struct
import sys

import bpy  # noqa: F401
import bmesh
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OUT = os.path.join(ROOT, 'src/assets/buildings')
BLEND = os.path.join(ROOT, 'assets3d')
TAU = math.tau

STONE = '#7e786e|stone'
STONE_D = '#5c5850|stone'
STONE_L = '#9a9284|stone'
SLATE = '#30353b|slate'
LEAD = '#4a5058|-'
DOOR = '#3a2416|planks'
IRON = '#1f2124|-'
GLASS = '#2a1e3a|glass'
LOUVRE = '#2a2620|planks'
CLOCK = '#e6dcc2|-'
GOLD = '#c9a24a|gold'
BRICK = '#5a3a2e|brick'
TIMBER = '#2c2018|-'
PLASTER = '#b4a88e|plaster'
TILE = '#5b3328|tiles'
LIT = '#2a2620|lit'
DARKWOOD = '#2a1c12|planks'

scene = None
GROUPS = {}


def reset():
    global scene, GROUPS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    GROUPS = {}


def bm_for(material):
    if material not in GROUPS:
        GROUPS[material] = bmesh.new()
    return GROUPS[material]


def tf(bm, verts, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    m = Matrix.Translation(Vector(loc)) @ Matrix.Rotation(rot[1], 4, 'Y') @ Matrix.Rotation(rot[0], 4, 'X') @ Matrix.Rotation(rot[2], 4, 'Z')
    m = m @ Matrix.Diagonal(Vector((*scale, 1)))
    bmesh.ops.transform(bm, matrix=m, verts=verts)


def box(mat, size, loc, rot=(0, 0, 0)):
    """A box by size, centred at loc."""
    bm = bm_for(mat)
    g = bmesh.ops.create_cube(bm, size=1.0)
    tf(bm, g['verts'], loc, rot, size)
    return g['verts']


def boxr(mat, x0, x1, y0, y1, z0, z1):
    """A box by its ranges."""
    return box(mat, (x1 - x0, y1 - y0, z1 - z0), ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))


def cyl(mat, r1, r2, h, seg, loc, rot=(0, 0, 0)):
    """A cone or cylinder standing on its base at loc, around y."""
    bm = bm_for(mat)
    g = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r1, radius2=r2, depth=h)
    vs = g['verts']
    # create_cone builds along Blender Z; turn it to stand up y.
    bmesh.ops.rotate(bm, verts=vs, cent=(0, 0, 0), matrix=Matrix.Rotation(-math.pi / 2, 3, 'X'))
    bmesh.ops.translate(bm, vec=(0, h / 2, 0), verts=vs)
    tf(bm, vs, loc, rot)
    return vs


def prism_xy(mat, outline, z0, z1):
    """Extrude a closed outline [(x, y), …] (counter-clockwise seen from -z) from z0 to z1."""
    bm = bm_for(mat)
    a = [bm.verts.new((x, y, z0)) for x, y in outline]
    b = [bm.verts.new((x, y, z1)) for x, y in outline]
    n = len(outline)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], b[i], b[j], a[j]))
    bm.faces.new(list(reversed(a)) if False else a)
    bm.faces.new(list(reversed(b)))
    return a + b


def prism_yz(mat, outline, x0, x1):
    """Extrude an outline [(z, y), …] along x (for gables and roofs seen from the side)."""
    bm = bm_for(mat)
    a = [bm.verts.new((x0, y, z)) for z, y in outline]
    b = [bm.verts.new((x1, y, z)) for z, y in outline]
    n = len(outline)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(a)))
    bm.faces.new(b)
    return a + b


def arch(w, h, seg=6):
    """A pointed (lancet) arch outline, base at y = 0, width w, height h."""
    r = w * 0.85
    spring = h - math.sqrt(max(0.0, r * r - (r - w / 2) ** 2))
    pts = [(-w / 2, 0.0), (w / 2, 0.0)]
    # Right side up, then over the point, then the left side down.
    cx = w / 2 - r
    top = math.acos((r - w / 2) / r) if r > w / 2 else math.pi / 2
    for i in range(seg + 1):
        a = top * i / seg
        pts.append((cx + r * math.cos(a), spring + r * math.sin(a)))
    cx = -w / 2 + r
    for i in range(seg, -1, -1):
        a = top * i / seg
        pts.append((cx - r * math.cos(a), spring + r * math.sin(a)))
    # Drop the duplicated apex.
    out = []
    for p in pts:
        if not out or (abs(out[-1][0] - p[0]) > 1e-4 or abs(out[-1][1] - p[1]) > 1e-4):
            out.append(p)
    return out


def at(outline, dx, dy):
    return [(x + dx, y + dy) for x, y in outline]


def lancet(x, y, w, h, z, glass=GLASS, surround=STONE_L, depth=0.1, tracery=True):
    """A pointed window on a north face at depth z (the wall face), set in a stone surround."""
    prism_xy(surround, at(arch(w + 0.24, h + 0.18), x, y - 0.06), z - depth - 0.02, z + 0.02)
    prism_xy(glass, at(arch(w, h), x, y), z - depth - 0.03, z + 0.05)
    if tracery:
        boxr(STONE_D, x - 0.025, x + 0.025, y, y + h * 0.82, z - depth - 0.05, z + 0.07)
        boxr(STONE_D, x - w / 2, x + w / 2, y + h * 0.45, y + h * 0.45 + 0.05, z - depth - 0.05, z + 0.07)
    boxr(STONE_L, x - w / 2 - 0.18, x + w / 2 + 0.18, y - 0.14, y - 0.04, z - 0.16, z + 0.02)


def gable_roof(mat, x0, x1, zf, zb, y0, rise, over=0.22, thick=0.14):
    """A pitched roof, ridge along x, eaves at y0, front eave at zf (north), back at zb."""
    zm = (zf + zb) / 2
    outline = [(zf - over, y0 - over * rise / ((zb - zf) / 2)), (zm, y0 + rise), (zb + over, y0 - over * rise / ((zb - zf) / 2)),
               (zb + over, y0 - over * rise / ((zb - zf) / 2) + thick), (zm, y0 + rise + thick), (zf - over, y0 - over * rise / ((zb - zf) / 2) + thick)]
    prism_yz(mat, outline, x0 - over, x1 + over)


def gable_wall(mat, x0, x1, zf, zb, y0, rise):
    """The triangle of wall under a roof's end."""
    zm = (zf + zb) / 2
    prism_yz(mat, [(zf, y0), (zm, y0 + rise), (zb, y0)], x0, x1)


# ---------------------------------------------------------------- St. Botolph-by-the-River

def church():
    """9 × 5 tiles; the tower at the west (left) end, the porch at x = -0.5, facing north."""
    W, D = 4.5, 2.5
    zf = -2.3  # the north face of the nave
    nave_x0, nave_x1 = -2.15, 4.4
    H = 5.0
    # Plinth and nave walls.
    boxr(STONE_D, -4.5, 4.5, 0, 0.45, -2.45, 2.45)
    boxr(STONE, nave_x0, nave_x1, 0.45, H, zf, 2.3)
    # A moulded string course and an eaves cornice.
    boxr(STONE_L, nave_x0, nave_x1, 1.25, 1.38, zf - 0.07, 2.3)
    boxr(STONE_L, nave_x0 - 0.05, nave_x1 + 0.05, H - 0.16, H, zf - 0.12, 2.42)
    # The roof, its gable ends, a lead ridge and a stone cross at the east end.
    gable_roof(SLATE, nave_x0, nave_x1, zf, 2.3, H, 2.8)
    gable_wall(STONE, nave_x1 - 0.3, nave_x1, zf, 2.3, H, 2.8)
    boxr(LEAD, nave_x0, nave_x1 + 0.2, H + 2.8 + 0.08, H + 2.8 + 0.2, -0.08, 0.08)
    boxr(STONE_L, nave_x1 + 0.0, nave_x1 + 0.12, H + 2.9, H + 3.7, -0.05, 0.05)
    boxr(STONE_L, nave_x1 + 0.0, nave_x1 + 0.12, H + 3.35, H + 3.47, -0.28, 0.28)
    # Buttresses between the bays, stepped back twice, with sloped caps.
    bays = [-1.35, 0.9, 2.6]
    for bx in [-1.6, 0.05, 1.75, 3.45, 4.25]:
        if abs(bx - (-0.5)) < 0.6:
            continue
        boxr(STONE_D, bx - 0.2, bx + 0.2, 0.0, 2.4, zf - 0.55, zf)
        boxr(STONE_D, bx - 0.17, bx + 0.17, 2.4, 3.9, zf - 0.38, zf)
        prism_yz(STONE_L, [(zf - 0.6, 2.4), (zf, 2.95), (zf, 2.4)], bx - 0.22, bx + 0.22)
        prism_yz(STONE_L, [(zf - 0.42, 3.9), (zf, 4.35), (zf, 3.9)], bx - 0.19, bx + 0.19)
    # Tall lancets in each bay.
    for bx in (0.9, 2.6, 3.85):
        lancet(bx, 1.55, 0.62, 2.7 if bx < 3.5 else 2.3, zf, depth=0.12)
    # The porch: a little gabled stone porch with a pointed door.
    px = -0.5
    boxr(STONE, px - 0.85, px + 0.85, 0.45, 2.9, zf - 0.42, zf + 0.05)
    gable_roof(SLATE, px - 0.85, px + 0.85, zf - 0.42, zf + 0.6, 2.9, 0.0001, over=0.0, thick=0.0)
    prism_xy(STONE, [(px - 0.95, 2.9), (px + 0.95, 2.9), (px, 3.85)], zf - 0.5, zf + 0.05)
    prism_xy(STONE_L, [(px - 1.05, 2.82), (px + 1.05, 2.82), (px, 3.95), ], zf - 0.56, zf - 0.46)
    prism_xy(STONE_L, at(arch(1.12, 2.15), px, 0.45), zf - 0.58, zf - 0.4)
    prism_xy(DOOR, at(arch(0.86, 1.95), px, 0.45), zf - 0.62, zf - 0.3)
    boxr(IRON, px - 0.4, px + 0.4, 1.0, 1.05, zf - 0.64, zf - 0.6)
    boxr(IRON, px - 0.4, px + 0.4, 1.7, 1.75, zf - 0.64, zf - 0.6)
    cyl(IRON, 0.04, 0.04, 0.04, 8, (px + 0.24, 1.3, zf - 0.66), rot=(math.pi / 2, 0, 0))
    boxr(STONE_L, px - 0.4, px + 0.4, 3.15, 3.25, zf - 0.6, zf - 0.5)  # a niche lintel
    prism_xy(STONE_D, at(arch(0.3, 0.55), px, 3.0), zf - 0.62, zf - 0.5)
    # Steps.
    boxr(STONE_L, px - 0.75, px + 0.75, 0.0, 0.15, zf - 0.85, zf - 0.4)
    boxr(STONE_L, px - 0.65, px + 0.65, 0.15, 0.3, zf - 0.7, zf - 0.4)
    boxr(STONE_L, px - 0.6, px + 0.6, 0.3, 0.45, zf - 0.56, zf - 0.4)

    # ---- The tower: three stages, a belfry, a pierced parapet with pinnacles, and a broach spire.
    tx0, tx1 = -4.45, -2.15
    tz0, tz1 = -2.45, -0.15
    tcx, tcz = (tx0 + tx1) / 2, (tz0 + tz1) / 2
    TH = 9.0
    boxr(STONE, tx0, tx1, 0.45, TH, tz0, tz1)
    for y in (3.2, 6.1):
        boxr(STONE_L, tx0 - 0.08, tx1 + 0.08, y, y + 0.14, tz0 - 0.08, tz1 + 0.08)
    # Clasping buttresses up the corners.
    for cx in (tx0, tx1):
        boxr(STONE_D, cx - 0.16, cx + 0.16, 0.0, 6.1, tz0 - 0.16, tz0 + 0.3)
    # A west lancet low down and the clock in the middle stage.
    lancet(tcx, 1.0, 0.5, 1.6, tz0)
    cyl(STONE_L, 0.58, 0.58, 0.08, 24, (tcx, 4.65, tz0 - 0.02), rot=(-math.pi / 2, 0, 0))
    cyl(CLOCK, 0.5, 0.5, 0.06, 24, (tcx, 4.65, tz0 - 0.07), rot=(-math.pi / 2, 0, 0))
    for k in range(12):
        a = k / 12 * TAU
        boxr(IRON, tcx + math.sin(a) * 0.42 - 0.02, tcx + math.sin(a) * 0.42 + 0.02, 4.65 + math.cos(a) * 0.42 - 0.04, 4.65 + math.cos(a) * 0.42 + 0.04, tz0 - 0.15, tz0 - 0.1)
    box(IRON, (0.04, 0.36, 0.02), (tcx + 0.06, 4.78, tz0 - 0.16), rot=(0, 0, -0.5))
    box(IRON, (0.05, 0.26, 0.02), (tcx - 0.08, 4.6, tz0 - 0.16), rot=(0, 0, 2.2))
    # Belfry: louvred pointed openings on each face.
    for face in ('n', 'w', 'e'):
        if face == 'n':
            prism_xy(STONE_L, at(arch(0.9, 1.9), tcx, 6.55), tz0 - 0.1, tz0 + 0.02)
            prism_xy(LOUVRE, at(arch(0.66, 1.7), tcx, 6.6), tz0 - 0.14, tz0 + 0.05)
            for k in range(6):
                boxr(STONE_D, tcx - 0.33, tcx + 0.33, 6.75 + k * 0.22, 6.8 + k * 0.22, tz0 - 0.18, tz0 - 0.12)
        else:
            x = tx0 if face == 'w' else tx1
            s = -1 if face == 'w' else 1
            bm = bm_for(LOUVRE)
            g = bmesh.ops.create_cube(bm, size=1.0)
            tf(bm, g['verts'], (x + s * 0.03, 7.4, tcz), (0, 0, 0), (0.1, 1.5, 0.66))
    # Parapet with battlements, and a pinnacle at each corner.
    boxr(STONE_L, tx0 - 0.12, tx1 + 0.12, TH - 0.1, TH + 0.1, tz0 - 0.12, tz1 + 0.12)
    for k in range(5):
        x = tx0 + 0.15 + k * (tx1 - tx0 - 0.3) / 4
        boxr(STONE, x - 0.14, x + 0.14, TH + 0.1, TH + 0.55, tz0 - 0.1, tz0 + 0.12)
        boxr(STONE, x - 0.14, x + 0.14, TH + 0.1, TH + 0.55, tz1 - 0.12, tz1 + 0.1)
    for z in (tz0 + 0.6, tz0 + 1.15, tz0 + 1.7):
        boxr(STONE, tx0 - 0.1, tx0 + 0.12, TH + 0.1, TH + 0.55, z - 0.14, z + 0.14)
        boxr(STONE, tx1 - 0.12, tx1 + 0.1, TH + 0.1, TH + 0.55, z - 0.14, z + 0.14)
    for cx in (tx0, tx1):
        for cz in (tz0, tz1):
            boxr(STONE_L, cx - 0.17, cx + 0.17, TH + 0.1, TH + 0.9, cz - 0.17, cz + 0.17)
            cyl(STONE_L, 0.17, 0.0, 0.9, 4, (cx, TH + 0.9, cz), rot=(0, math.pi / 4, 0))
            cyl(GOLD, 0.04, 0.0, 0.18, 6, (cx, TH + 1.78, cz))
    # Broach spire: octagonal, with triangular broaches at the corners and two tiers of lucarnes.
    SB, ST = TH + 0.1, TH + 6.4
    cyl(SLATE, 1.0, 0.03, ST - SB, 8, (tcx, SB, tcz), rot=(0, math.pi / 8, 0))
    for cx in (tx0 + 0.25, tx1 - 0.25):
        for cz in (tz0 + 0.25, tz1 - 0.25):
            cyl(SLATE, 0.42, 0.0, 1.3, 4, (cx, SB, cz), rot=(0, math.pi / 4, 0))
    for (ly, lr, lw) in ((SB + 1.1, 0.82, 0.32), (SB + 3.0, 0.48, 0.22)):
        for k, (dx, dz) in enumerate(((0, -1), (1, 0), (-1, 0))):
            cx, cz = tcx + dx * lr, tcz + dz * lr
            if dz:
                prism_xy(STONE_L, [(cx - lw / 2, ly), (cx + lw / 2, ly), (cx + lw / 2, ly + lw * 1.3), (cx, ly + lw * 2.1), (cx - lw / 2, ly + lw * 1.3)], cz - 0.25, cz + 0.12)
                prism_xy(LOUVRE, [(cx - lw / 3, ly + 0.05), (cx + lw / 3, ly + 0.05), (cx + lw / 3, ly + lw * 1.25), (cx - lw / 3, ly + lw * 1.25)], cz - 0.28, cz + 0.1)
            else:
                bm = bm_for(STONE_L)
                g = bmesh.ops.create_cube(bm, size=1.0)
                tf(bm, g['verts'], (cx, ly + lw * 0.8, cz), (0, 0, 0), (0.3, lw * 1.6, lw))
    # Weathercock.
    cyl(IRON, 0.02, 0.02, 0.7, 6, (tcx, ST - 0.05, tcz))
    cyl(GOLD, 0.07, 0.07, 0.06, 8, (tcx, ST + 0.35, tcz))
    box(GOLD, (0.34, 0.12, 0.03), (tcx + 0.04, ST + 0.55, tcz))
    box(GOLD, (0.08, 0.16, 0.03), (tcx + 0.18, ST + 0.62, tcz), rot=(0, 0, 0.4))
    boxr(IRON, tcx - 0.22, tcx + 0.22, ST + 0.38, ST + 0.41, tcz - 0.01, tcz + 0.01)
    boxr(IRON, tcx - 0.01, tcx + 0.01, ST + 0.38, ST + 0.41, tcz - 0.22, tcz + 0.22)
    # A railed churchyard edge along the front, and two old gravestones by the tower.
    for k in range(15):
        x = 0.4 + k * 0.28
        if 3.2 < x < 3.5:
            continue
        cyl(IRON, 0.018, 0.018, 0.8, 5, (x, 0.0, -2.44))
        cyl(GOLD, 0.03, 0.0, 0.08, 4, (x, 0.8, -2.44))
    boxr(IRON, 0.35, 4.45, 0.62, 0.66, -2.46, -2.42)
    boxr(IRON, 0.35, 4.45, 0.18, 0.22, -2.46, -2.42)
    return 9, 5



# ---------------------------------------------------------------- The Copper Cup

def pub():
    """7 × 6 tiles, door in the middle, facing north: a jettied, timber-framed upper floor over a
    painted shopfront with big lit windows, a steep tiled roof with dormers, and a hanging sign."""
    W, D = 3.5, 3.0
    zf = -2.9
    GREEN = '#1e3a2c|-'
    GREEN_D = '#14281e|-'
    CREAM = '#cbbf9e|-'
    # Ground floor: brick sides and back, the painted frontage on the street.
    boxr(BRICK, -W, W, 0.0, 2.6, zf, D)
    boxr(STONE_D, -W - 0.04, W + 0.04, 0.0, 0.35, zf - 0.06, D)
    # Frontage: stall-risers, pilasters, big windows with mullions and a curved-top fanlight row.
    boxr(GREEN_D, -W + 0.05, W - 0.05, 0.0, 0.62, zf - 0.14, zf)
    for x in (-3.35, -2.0, -0.62, 0.62, 2.0, 3.35):
        boxr(GREEN, x - 0.12, x + 0.12, 0.0, 2.35, zf - 0.2, zf)
        boxr(CREAM, x - 0.15, x + 0.15, 2.0, 2.12, zf - 0.24, zf)
    for x0, x1 in ((-3.23, -2.12), (-1.88, -0.74), (0.74, 1.88), (2.12, 3.23)):
        boxr(LIT, x0, x1, 0.62, 1.95, zf - 0.1, zf - 0.02)
        boxr(GREEN, (x0 + x1) / 2 - 0.025, (x0 + x1) / 2 + 0.025, 0.62, 1.95, zf - 0.14, zf - 0.08)
        boxr(GREEN, x0, x1, 1.52, 1.57, zf - 0.14, zf - 0.08)
        boxr(GOLD, x0 + 0.05, x1 - 0.05, 0.63, 0.66, zf - 0.15, zf - 0.1)
    # The door: panelled, under a lit fanlight, with brass lanterns on brackets either side.
    boxr(GREEN_D, -0.55, 0.55, 0.0, 2.3, zf - 0.05, zf)
    boxr(DARKWOOD, -0.42, 0.42, 0.0, 1.8, zf - 0.1, zf - 0.03)
    for y0 in (0.2, 1.0):
        for x in (-0.2, 0.2):
            boxr(GREEN_D, x - 0.14, x + 0.14, y0, y0 + 0.62, zf - 0.13, zf - 0.08)
    boxr(LIT, -0.42, 0.42, 1.86, 2.18, zf - 0.08, zf - 0.02)
    for x in (-0.82, 0.82):
        boxr(IRON, x - 0.02, x + 0.02, 2.0, 2.04, zf - 0.42, zf)
        boxr(IRON, x - 0.1, x + 0.1, 1.62, 1.66, zf - 0.52, zf - 0.32)
        boxr(LIT, x - 0.08, x + 0.08, 1.66, 1.92, zf - 0.5, zf - 0.34)
        cyl(IRON, 0.12, 0.02, 0.12, 4, (x, 1.92, zf - 0.42), rot=(0, math.pi / 4, 0))
    # Fascia for the painted sign (the game adds the lettering) and a cornice.
    boxr(GREEN_D, -W, W, 2.12, 2.62, zf - 0.28, zf)
    boxr(CREAM, -W - 0.06, W + 0.06, 2.6, 2.7, zf - 0.36, zf)
    # Upper floor: jettied out over the street, plaster between black timbers.
    J = zf - 0.32
    UH0, UH1 = 2.7, 4.7
    boxr(PLASTER, -W - 0.1, W + 0.1, UH0, UH1, J, D)
    for x in [-W - 0.1 + k * (2 * W + 0.2) / 10 for k in range(11)]:
        boxr(TIMBER, x - 0.06, x + 0.06, UH0, UH1, J - 0.05, J + 0.01)
    for y in (UH0 + 0.05, (UH0 + UH1) / 2, UH1 - 0.06):
        boxr(TIMBER, -W - 0.12, W + 0.12, y - 0.06, y + 0.06, J - 0.06, J + 0.01)
    # Braces in the end bays.
    for x0, s in ((-W - 0.1, 1), (W + 0.1, -1)):
        box(TIMBER, (0.08, 1.15, 0.05), (x0 + s * 0.45, (UH0 + UH1) / 2 + 0.45, J - 0.03), rot=(0, 0, s * 0.62))
    # Two oriel windows on brackets.
    for ox in (-1.75, 1.75):
        boxr(TIMBER, ox - 0.75, ox + 0.75, 3.0, 3.1, J - 0.45, J)
        boxr(LIT, ox - 0.62, ox + 0.62, 3.1, 4.25, J - 0.4, J - 0.32)
        for x in (ox - 0.68, ox - 0.22, ox + 0.22, ox + 0.68):
            boxr(TIMBER, x - 0.04, x + 0.04, 3.1, 4.3, J - 0.46, J - 0.36)
        boxr(TIMBER, ox - 0.78, ox + 0.78, 4.28, 4.38, J - 0.5, J)
        prism_yz(TILE, [(J - 0.55, 4.38), (J, 4.6), (J, 4.38)], ox - 0.82, ox + 0.82)
        for x in (ox - 0.55, ox + 0.55):
            prism_yz(TIMBER, [(J - 0.4, 3.0), (J, 3.0), (J, 2.72)], x - 0.05, x + 0.05)
    # Roof: steep clay tiles with a jettied front, two dormers and chimney stacks at each end.
    gable_roof(TILE, -W - 0.1, W + 0.1, J, D, UH1, 2.4, over=0.28)
    for x in (-W - 0.1, W - 0.05):
        gable_wall(PLASTER, x, x + 0.15, J, D, UH1, 2.4)
    boxr(TIMBER, -W - 0.4, W + 0.4, UH1 + 2.42, UH1 + 2.56, -0.06 + (J + D) / 2 - 0.0, 0.06 + (J + D) / 2)
    for dx in (-0.9, 0.9):
        dz = J + 0.85
        boxr(PLASTER, dx - 0.45, dx + 0.45, UH1 + 0.2, UH1 + 1.3, dz - 0.05, dz + 0.8)
        boxr(LIT, dx - 0.3, dx + 0.3, UH1 + 0.35, UH1 + 1.05, dz - 0.09, dz)
        boxr(TIMBER, dx - 0.03, dx + 0.03, UH1 + 0.35, UH1 + 1.05, dz - 0.12, dz - 0.05)
        prism_xy(TILE, [(dx - 0.6, UH1 + 1.25), (dx + 0.6, UH1 + 1.25), (dx, UH1 + 1.75)], dz - 0.12, dz + 0.9)
    for cx in (-W + 0.35, W - 0.35):
        boxr(BRICK, cx - 0.4, cx + 0.4, UH1, UH1 + 3.6, 0.9, 1.5)
        boxr(STONE_L, cx - 0.48, cx + 0.48, UH1 + 3.6, UH1 + 3.72, 0.82, 1.58)
        for k in (-0.2, 0.2):
            cyl('#8a4a30|-', 0.09, 0.11, 0.36, 8, (cx + k, UH1 + 3.72, 1.2))
    # The hanging sign: an iron bracket, a board, and a copper cup.
    sx = 2.75
    boxr(IRON, sx - 0.04, sx + 0.04, 2.82, 2.9, zf - 1.15, J)
    box(IRON, (0.04, 0.04, 0.8), (sx, 3.05, zf - 0.75), rot=(-0.5, 0, 0))
    for z in (zf - 1.0, zf - 0.6):
        boxr(IRON, sx - 0.01, sx + 0.01, 2.65, 2.82, z - 0.01, z + 0.01)
    boxr(GREEN_D, sx - 0.05, sx + 0.05, 2.0, 2.66, zf - 1.15, zf - 0.45)
    boxr(GOLD, sx - 0.06, sx + 0.06, 2.02, 2.06, zf - 1.13, zf - 0.47)
    boxr(GOLD, sx - 0.06, sx + 0.06, 2.6, 2.64, zf - 1.13, zf - 0.47)
    COPPER = '#b8683a|gold'
    for side in (-1, 1):
        bm = bm_for(COPPER)
        g = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=10, radius1=0.08, radius2=0.14, depth=0.2)
        bmesh.ops.rotate(bm, verts=g['verts'], cent=(0, 0, 0), matrix=Matrix.Rotation(-math.pi / 2, 3, 'X'))
        tf(bm, g['verts'], (sx + side * 0.07, 2.38, zf - 0.8))
        cyl(COPPER, 0.025, 0.025, 0.1, 6, (sx + side * 0.07, 2.18, zf - 0.8))
        cyl(COPPER, 0.07, 0.07, 0.02, 8, (sx + side * 0.07, 2.16, zf - 0.8))
    # Barrels by the door and a chalkboard.
    for bx, bz in ((-1.25, zf - 0.45), (-1.6, zf - 0.38)):
        cyl('#6a4a2e|planks', 0.2, 0.2, 0.55, 10, (bx, 0.0, bz))
        for y in (0.08, 0.45):
            cyl(IRON, 0.21, 0.21, 0.04, 10, (bx, y, bz))
    box('#1a1a1a|-', (0.5, 0.65, 0.04), (1.3, 0.42, zf - 0.55), rot=(0.18, 0, 0))
    box(CREAM, (0.36, 0.03, 0.01), (1.3, 0.55, zf - 0.585), rot=(0.18, 0, 0))
    box(CREAM, (0.28, 0.03, 0.01), (1.3, 0.42, zf - 0.565), rot=(0.18, 0, 0))
    return 7, 6


BUILDINGS = {'church': church, 'pub': pub}


# ---------------------------------------------------------------- export

def b64(data: bytes) -> str:
    return base64.b64encode(data).decode('ascii')


def export(name, w, d):
    parts = []
    tris = 0
    for mname, bm in GROUPS.items():
        me = bpy.data.meshes.new(mname)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bm.to_mesh(me)
        ob = bpy.data.objects.new(mname, me)
        scene.collection.objects.link(ob)
        # Flat shading in the game: three corners per triangle, no sharing.
        verts = [tuple(v.co) for f in bm.faces for v in f.verts]
        bm.free()
        lo = [min(v[a] for v in verts) for a in range(3)]
        hi = [max(v[a] for v in verts) for a in range(3)]
        pos = b''.join(struct.pack('<HHH', *[int(round((v[a] - lo[a]) / max(1e-9, hi[a] - lo[a]) * 65535)) for a in range(3)]) for v in verts)
        col, pat = mname.split('|')
        parts.append({'color': col, 'pattern': None if pat == '-' else pat, 'min': [round(c, 5) for c in lo], 'max': [round(c, 5) for c in hi], 'pos': b64(pos)})
        tris += len(verts) // 3
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f'{name}.json'), 'w') as fh:
        json.dump({'name': name, 'w': w, 'd': d, 'triangles': tris, 'parts': parts}, fh, separators=(',', ':'))
    os.makedirs(BLEND, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BLEND, f'{name}.blend'))
    print(name, tris, 'triangles')


if __name__ == '__main__':
    for n in sys.argv[1:] or list(BUILDINGS):
        reset()
        w, d = BUILDINGS[n]()
        export(n, w, d)
