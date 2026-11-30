"""
Builds the people of The Pale Lamps in Blender: a library of body parts the game assembles
into each person (src/actors/characterModel.ts).

    <python with bpy> scripts/models/build_people.py

Writes src/assets/people.json and assets3d/people.blend. See docs/MODELS.md.

Parts are authored straight in the game's axes (Y up, the figure faces +Z, feet at y = 0,
about 1.6 tall to the crown). Each part belongs to a bone (body, head, legL/R, shinL/R,
armL/R, foreL/R) and fills one colour *slot* the game paints per person (skin, coat, hair…)
or a fixed colour ("#rrggbb"). Positions are exported relative to the bone's pivot.

Shapes are lofted (rings of ellipses), lathed and subdivided, so coats taper at the waist,
skirts bell out with pleats, boots have toes and heads have ears, noses and eyes.
"""
import base64
import json
import math
import os
import struct
import sys

import bpy  # noqa: F401  (bpy first: it provides bmesh and mathutils)
import bmesh
from mathutils import Matrix, Vector

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OUT = os.path.join(ROOT, 'src/assets/people.json')
BLEND = os.path.join(ROOT, 'assets3d')
TAU = math.tau

# Pivots, in figure space (feet at the origin). Keep in step with the rig in characterModel.ts.
HIP_Y = 0.66
KNEE_Y = 0.36
SHOULDER_Y = 1.11
ELBOW_Y = 0.87
NECK_Y = 1.24
LEG_X = 0.1
ARM_X = 0.255

BONES = {
    'body': (0, 0, 0),
    'head': (0, NECK_Y, 0),
    'legL': (-LEG_X, HIP_Y, 0), 'legR': (LEG_X, HIP_Y, 0),
    'shinL': (-LEG_X, KNEE_Y, 0), 'shinR': (LEG_X, KNEE_Y, 0),
    'armL': (-ARM_X, SHOULDER_Y, 0), 'armR': (ARM_X, SHOULDER_Y, 0),
    'foreL': (-ARM_X - 0.01, ELBOW_Y, 0), 'foreR': (ARM_X + 0.01, ELBOW_Y, 0),
}
PARENT = {'shinL': 'legL', 'shinR': 'legR', 'foreL': 'armL', 'foreR': 'armR'}

SKULL = (0, 1.41, 0)

scene = None
PARTS = []  # (key, bone, slot, object)


def reset():
    global scene, PARTS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    PARTS = []


# ---------------------------------------------------------------- geometry helpers

def tf(bm, verts, loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)):
    m = Matrix.Translation(Vector(loc)) @ Matrix.Rotation(rot[1], 4, 'Y') @ Matrix.Rotation(rot[0], 4, 'X') @ Matrix.Rotation(rot[2], 4, 'Z')
    m = m @ Matrix.Diagonal(Vector((*scale, 1)))
    bmesh.ops.transform(bm, matrix=m, verts=verts)


def loft(bm, rings, seg=12, arc=None, caps=True, mod=None, ymod=None):
    """
    Rings of ellipses stacked up y: [(y, rx, rz, cx, cz), …] in increasing y. Angle 0 points
    to the front (+z). `arc` = (a0, a1) makes an open shell (no caps); `mod(a, y)` scales
    the radius (pleats, folds).
    """
    rings = sorted(rings, key=lambda r: r[0])
    closed = arc is None
    n = seg if closed else seg + 1
    R = []
    for ri, (y, rx, rz, cx, cz) in enumerate(rings):
        ring = []
        for i in range(n):
            a = (i / seg) * TAU if closed else arc[0] + (arc[1] - arc[0]) * i / seg
            k = 1 + (mod(a, y) if mod else 0)
            dy = ymod(a, ri) if ymod else 0.0
            ring.append(bm.verts.new((cx + math.sin(a) * rx * k, y + dy, cz + math.cos(a) * rz * k)))
        R.append(ring)
    faces = []
    for r in range(len(R) - 1):
        for i in range(seg):
            j = (i + 1) % n
            faces.append(bm.faces.new((R[r][i], R[r][j], R[r + 1][j], R[r + 1][i])))
    if closed and caps:
        for ring, (y, _, _, cx, cz), top in ((R[0], rings[0], False), (R[-1], rings[-1], True)):
            c = bm.verts.new((cx, y, cz))
            for i in range(n):
                a, b = ring[i], ring[(i + 1) % n]
                faces.append(bm.faces.new((a, b, c) if top else (b, a, c)))
    return [v for ring in R for v in ring]


def lathe(bm, profile, seg=14, cx=0, cz=0, caps=True, mod=None):
    """A solid of revolution from [(y, r), …]."""
    return loft(bm, [(y, r, r, cx, cz) for y, r in profile], seg, caps=caps, mod=mod)


def sphere(bm, r, loc, scale=(1, 1, 1), segs=12, rings=8, rot=(0, 0, 0)):
    g = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=rings, radius=r)
    tf(bm, g['verts'], loc, rot, scale)
    return g['verts']


def ico(bm, r, loc, scale=(1, 1, 1), sub=1):
    g = bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=r)
    tf(bm, g['verts'], loc, (0, 0, 0), scale)
    return g['verts']


def box(bm, size, loc, rot=(0, 0, 0), bevel=0.0):
    g = bmesh.ops.create_cube(bm, size=1.0)
    vs = g['verts']
    tf(bm, vs, loc, rot, size)
    if bevel:
        edges = list({e for v in vs for e in v.link_edges})
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=2, affect='EDGES', profile=0.5)
    return vs


def torus(bm, R, r, loc, segU=16, segV=6, scale=(1, 1, 1), rot=(0, 0, 0)):
    """A ring lying flat (around the y axis)."""
    rows = []
    for i in range(segU):
        a = i / segU * TAU
        row = []
        for j in range(segV):
            b = j / segV * TAU
            d = R + math.cos(b) * r
            row.append(bm.verts.new((math.sin(a) * d, math.sin(b) * r, math.cos(a) * d)))
        rows.append(row)
    for i in range(segU):
        for j in range(segV):
            a, b = rows[i][j], rows[(i + 1) % segU][j]
            c, d = rows[(i + 1) % segU][(j + 1) % segV], rows[i][(j + 1) % segV]
            bm.faces.new((a, d, c, b))
    vs = [v for row in rows for v in row]
    tf(bm, vs, loc, rot, scale)
    return vs


def cut(bm, keep):
    """Deletes the vertices for which keep(co) is false."""
    bad = [v for v in bm.verts if not keep(v.co)]
    bmesh.ops.delete(bm, geom=bad, context='VERTS')


def part(key, bone, slot, build, smooth=True, subsurf=0, solid=0.0):
    bm = bmesh.new()
    build(bm)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces) if not solid else None
    me = bpy.data.meshes.new(key)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.shade_smooth()
    else:
        me.shade_flat()
    ob = bpy.data.objects.new(key, me)
    scene.collection.objects.link(ob)
    if solid:
        m = ob.modifiers.new('solid', 'SOLIDIFY')
        m.thickness = solid
        m.offset = 0
    if subsurf:
        m = ob.modifiers.new('sub', 'SUBSURF')
        m.levels = subsurf
        m.render_levels = subsurf
    PARTS.append((key, bone, slot, ob))
    return ob


# ---------------------------------------------------------------- legs and boots

def legs():
    for side, sx in (('L', -1), ('R', 1)):
        x = sx * LEG_X
        part(f'thigh{side}', f'leg{side}', 'trousers', lambda bm, x=x: loft(bm, [
            (KNEE_Y - 0.02, 0.068, 0.07, x * 0.96, 0.0), (0.48, 0.076, 0.079, x * 0.98, 0.0),
            (0.6, 0.087, 0.09, x, 0.0), (HIP_Y + 0.05, 0.095, 0.095, x, 0.0)], seg=10))
        part(f'shin{side}', f'shin{side}', 'trousers', lambda bm, x=x: loft(bm, [
            (0.1, 0.074, 0.078, x * 0.95, 0.005), (0.16, 0.068, 0.07, x * 0.95, 0.0),
            (0.27, 0.064, 0.066, x * 0.96, 0.0), (KNEE_Y + 0.01, 0.07, 0.072, x * 0.96, 0.0)], seg=10))
        bootLeg(side, x)


def bootLeg(side, x):
    xb = x * 0.95
    # The boot: a rounded last with the toe forward, a shaft up the ankle, a sole and heel.
    part(f'boot{side}', f'shin{side}', 'boots', lambda bm: (
        box(bm, (0.13, 0.1, 0.24), (xb, 0.065, 0.045), bevel=0.035),
        loft(bm, [(0.05, 0.068, 0.07, xb, 0.0), (0.17, 0.068, 0.07, xb, 0.0)], seg=10),
    ), subsurf=1)
    part(f'sole{side}', f'shin{side}', 'bootsDark', lambda bm: (
        box(bm, (0.14, 0.03, 0.26), (xb, 0.015, 0.045), bevel=0.012),
        box(bm, (0.12, 0.03, 0.06), (xb, 0.03, -0.055)),
    ), smooth=False)
    part(f'lace{side}', f'shin{side}', 'bootsLight', lambda bm: box(bm, (0.05, 0.03, 0.08), (xb, 0.118, 0.1), rot=(-0.6, 0, 0), bevel=0.008))


# ---------------------------------------------------------------- torsos

def coat_mod(a, y):
    return 0.0


def torso_man():
    part('torsoMan', 'body', 'coat', lambda bm: loft(bm, [
        (0.62, 0.205, 0.15, 0, 0.0), (0.74, 0.198, 0.145, 0, 0.0), (0.86, 0.2, 0.148, 0, 0.005),
        (0.98, 0.214, 0.155, 0, 0.012), (1.07, 0.232, 0.158, 0, 0.008), (1.14, 0.222, 0.148, 0, 0.0),
        (1.19, 0.15, 0.115, 0, 0.0), (1.22, 0.08, 0.075, 0, 0.0)], seg=14), subsurf=1)
    # Frock-coat skirts: cut away at the front, long at the back, with soft folds.
    part('tailsMan', 'body', 'coat', lambda bm: loft(bm, [
        (0.34, 0.25, 0.205, 0, -0.03), (0.5, 0.232, 0.182, 0, -0.012), (0.68, 0.209, 0.155, 0, 0.0)],
        seg=18, arc=(0.32, TAU - 0.32), mod=lambda a, y: 0.025 * math.sin(a * 6) * max(0.0, 0.66 - y) * 3,
        ymod=lambda a, ri: (0.2 if ri == 0 else 0.1 if ri == 1 else 0.0) * max(0.0, math.cos(a)) ** 1.5), solid=0.02, subsurf=1)
    # Lapels: two wedges forming a V down the chest, and a stand collar.
    for sx in (-1, 1):
        part(f'lapel{sx}', 'body', 'coatDark', lambda bm, sx=sx: _lapel(bm, sx), smooth=False, solid=0.016)
        part(f'pocket{sx}', 'body', 'coatDark', lambda bm, sx=sx: box(bm, (0.1, 0.035, 0.02), (sx * 0.13, 0.72, 0.145), rot=(0, sx * 0.35, 0), bevel=0.006))
    part('collarMan', 'body', 'coatDark', lambda bm: loft(bm, [(1.16, 0.125, 0.105, 0, -0.005), (1.23, 0.11, 0.095, 0, -0.01)], seg=14, arc=(0.55, TAU - 0.55)), solid=0.018)
    part('shirtFront', 'body', 'shirt', lambda bm: _plate(bm, [(-0.06, 1.17), (0.06, 1.17), (0.0, 0.93)], 0.168, tilt=0.12), smooth=False, solid=0.01)
    part('cravat', 'body', 'shirtDark', lambda bm: (
        ico(bm, 0.03, (0, 1.155, 0.168), (1.3, 0.8, 0.7)),
        box(bm, (0.04, 0.09, 0.015), (0, 1.09, 0.171), bevel=0.006),
    ))
    for i, y in enumerate((0.95, 0.86, 0.77)):
        part(f'button{i}', 'body', '#c8b080', lambda bm, y=y: ico(bm, 0.013, (0.05, y, 0.155 + (0.006 if y > 0.9 else 0)), (1, 1, 0.6)))
    # Waistcoat, shown when a person has one.
    part('vestMan', 'body', 'vest', lambda bm: _plate(bm, [(-0.085, 1.06), (-0.03, 1.12), (0.0, 0.98), (0.03, 1.12), (0.085, 1.06), (0.09, 0.76), (-0.09, 0.76)], 0.158, tilt=0.06), smooth=False, solid=0.012)
    for i, y in enumerate((0.95, 0.88, 0.81)):
        part(f'vestButton{i}', 'body', '#c8b080', lambda bm, y=y: ico(bm, 0.011, (0.0, y, 0.168), (1, 1, 0.6)))


def _lapel(bm, sx):
    # A thin wedge on the chest from the collar down to the top button.
    pts = [(sx * 0.03, 1.18), (sx * 0.13, 1.15), (sx * 0.1, 1.04), (sx * 0.07, 0.92), (sx * 0.035, 1.02)]
    _plate(bm, pts, 0.16, tilt=0.1)


def _plate(bm, pts, z, tilt=0.0):
    """A flat polygon on the front of the chest (x, y) at depth z, leaning back with height."""
    vs = [bm.verts.new((x, y, z + (y - 1.0) * -tilt * 0.4 - x * x * 0.9)) for x, y in pts]
    bm.faces.new(vs)
    return vs


def torso_woman():
    part('torsoWoman', 'body', 'coat', lambda bm: loft(bm, [
        (0.64, 0.17, 0.13, 0, 0.0), (0.74, 0.163, 0.124, 0, 0.0), (0.86, 0.178, 0.135, 0, 0.008),
        (0.98, 0.205, 0.152, 0, 0.018), (1.07, 0.218, 0.152, 0, 0.012), (1.14, 0.205, 0.142, 0, 0.0),
        (1.19, 0.14, 0.108, 0, 0.0), (1.22, 0.075, 0.07, 0, 0.0)], seg=14), subsurf=1)
    # A bell skirt with soft pleats.
    pleat = lambda a, y: 0.045 * math.sin(a * 8) * max(0.0, (0.64 - y)) * 1.6  # noqa: E731
    part('skirt', 'body', 'trousers', lambda bm: loft(bm, [
        (0.03, 0.375, 0.355, 0, -0.01), (0.12, 0.365, 0.345, 0, -0.01), (0.3, 0.325, 0.3, 0, -0.005),
        (0.48, 0.262, 0.235, 0, 0.0), (0.62, 0.195, 0.155, 0, 0.0), (0.7, 0.172, 0.132, 0, 0.0)], seg=18, mod=pleat), subsurf=1)
    part('hem', 'body', 'trousersDark', lambda bm: loft(bm, [(0.02, 0.383, 0.363, 0, -0.01), (0.075, 0.38, 0.36, 0, -0.01)], seg=18, mod=lambda a, y: 0.045 * math.sin(a * 8) * 0.6 * 1.6), subsurf=1)
    part('sash', 'body', 'coatDark', lambda bm: loft(bm, [(0.66, 0.178, 0.138, 0, 0.0), (0.73, 0.172, 0.132, 0, 0.0)], seg=14), subsurf=1)
    part('lace', 'body', '#e6dece', lambda bm: loft(bm, [(1.15, 0.155, 0.125, 0, 0.0), (1.2, 0.125, 0.1, 0, 0.0), (1.215, 0.1, 0.085, 0, 0.0)], seg=16, arc=(0.0, TAU - 0.0001), mod=lambda a, y: 0.06 * math.sin(a * 12)), solid=0.01)
    for i, y in enumerate((1.1, 1.02, 0.94, 0.86)):
        part(f'wButton{i}', 'body', '#d8ccb0', lambda bm, y=y: ico(bm, 0.011, (0, y, 0.15 + (0.012 if 0.9 < y < 1.05 else 0)), (1, 1, 0.6)))


def aprons():
    # Over a skirt: a curved panel from the waist to the shins, and a bib.
    part('apronWoman', 'body', 'apron', lambda bm: loft(bm, [
        (0.16, 0.345, 0.325, 0, 0.0), (0.34, 0.31, 0.29, 0, 0.0), (0.5, 0.25, 0.228, 0, 0.0), (0.68, 0.182, 0.145, 0, 0.0)],
        seg=8, arc=(-0.85, 0.85)), solid=0.012, subsurf=1)
    part('bibWoman', 'body', 'apron', lambda bm: _plate(bm, [(-0.09, 0.98), (0.09, 0.98), (0.11, 0.7), (-0.11, 0.7)], 0.148, tilt=0.15), smooth=False, solid=0.012)
    # Over trousers: a work apron from the chest to the knees.
    part('apronMan', 'body', 'apron', lambda bm: loft(bm, [
        (0.42, 0.235, 0.2, 0, 0.0), (0.62, 0.222, 0.172, 0, 0.0), (0.8, 0.215, 0.165, 0, 0.012), (0.98, 0.22, 0.172, 0, 0.018)],
        seg=8, arc=(-0.8, 0.8)), solid=0.012, subsurf=1)
    part('apronTie', 'body', 'apron', lambda bm: loft(bm, [(0.7, 0.21, 0.158, 0, 0.0), (0.74, 0.208, 0.156, 0, 0.0)], seg=14), subsurf=1)


def neckwear():
    part('scarf', 'body', 'scarf', lambda bm: (
        torus(bm, 0.115, 0.045, (0, 1.18, 0.005), scale=(1.05, 1, 0.95)),
        box(bm, (0.075, 0.2, 0.03), (0.06, 1.05, 0.165), rot=(0.12, 0, 0.1), bevel=0.012),
    ), subsurf=1)
    part('cloak', 'body', 'cloak', lambda bm: loft(bm, [
        (0.38, 0.35, 0.31, 0, -0.03), (0.66, 0.3, 0.255, 0, -0.02), (0.92, 0.262, 0.205, 0, -0.01), (1.1, 0.248, 0.185, 0, 0.0), (1.18, 0.2, 0.15, 0, 0.0)],
        seg=16, arc=(0.75, TAU - 0.75), mod=lambda a, y: 0.04 * math.sin(a * 6) * max(0, 0.95 - y) * 2), solid=0.02, subsurf=1)
    part('cloakCollar', 'body', 'cloakDark', lambda bm: loft(bm, [(1.13, 0.245, 0.185, 0, 0.0), (1.22, 0.2, 0.16, 0, -0.01), (1.27, 0.16, 0.14, 0, -0.02)], seg=16, arc=(0.6, TAU - 0.6)), solid=0.02, subsurf=1)
    part('neck', 'body', 'skinDark', lambda bm: lathe(bm, [(1.15, 0.058), (1.31, 0.054)], seg=10))


# ---------------------------------------------------------------- arms

def arms():
    for side, sx in (('L', -1), ('R', 1)):
        x = sx * ARM_X
        part(f'shoulder{side}', f'arm{side}', 'coat', lambda bm, x=x, sx=sx: sphere(bm, 0.085, (x - sx * 0.035, SHOULDER_Y + 0.0, 0), (1.1, 0.7, 1.0), 12, 8))
        part(f'upper{side}', f'arm{side}', 'coat', lambda bm, x=x, sx=sx: loft(bm, [
            (ELBOW_Y - 0.02, 0.058, 0.06, x + sx * 0.01, 0.0), (0.98, 0.064, 0.067, x + sx * 0.004, 0.0), (SHOULDER_Y + 0.01, 0.072, 0.075, x, 0.0)], seg=10))
        xf = x + sx * 0.01
        part(f'fore{side}', f'fore{side}', 'coat', lambda bm, xf=xf: loft(bm, [
            (0.645, 0.056, 0.058, xf, 0.01), (0.76, 0.055, 0.057, xf, 0.005), (ELBOW_Y + 0.02, 0.058, 0.06, xf, 0.0)], seg=10))
        part(f'cuff{side}', f'fore{side}', 'shirt', lambda bm, xf=xf: loft(bm, [(0.615, 0.054, 0.056, xf, 0.012), (0.655, 0.062, 0.064, xf, 0.012)], seg=10))
        part(f'hand{side}', f'fore{side}', 'skin', lambda bm, xf=xf, sx=sx: (
            box(bm, (0.065, 0.085, 0.055), (xf, 0.565, 0.015), bevel=0.02),
            ico(bm, 0.02, (xf - sx * 0.032, 0.585, 0.035), (0.8, 1.3, 0.9)),
        ), subsurf=1)


# ---------------------------------------------------------------- heads

def head():
    sx0, sy0, sz0 = SKULL
    part('skull', 'head', 'skin', lambda bm: (
        sphere(bm, 0.19, SKULL, (1.0, 1.08, 0.98), 18, 12),
    ))
    # A jaw and chin under the skull, so faces aren't plain balls.
    part('jaw', 'head', 'skin', lambda bm: sphere(bm, 0.14, (0, 1.32, 0.04), (1.0, 0.7, 0.95), 14, 8))
    for sx in (-1, 1):
        part(f'ear{sx}', 'head', 'skinDark', lambda bm, sx=sx: sphere(bm, 0.032, (sx * 0.183, 1.39, -0.02), (0.42, 1.0, 0.7), 10, 6))
        ex = sx * 0.068
        part(f'sclera{sx}', 'head', '#f4efe6', lambda bm, ex=ex: sphere(bm, 0.032, (ex, 1.425, 0.158), (1.15, 0.95, 0.55), 10, 6))
        part(f'iris{sx}', 'head', 'eyes', lambda bm, ex=ex: sphere(bm, 0.021, (ex, 1.423, 0.17), (1, 1.05, 0.5), 10, 6))
        part(f'pupil{sx}', 'head', '#0e0a08', lambda bm, ex=ex: sphere(bm, 0.011, (ex, 1.423, 0.177), (1, 1, 0.5), 8, 5))
        part(f'glint{sx}', 'head', '#ffffff', lambda bm, ex=ex, sx=sx: sphere(bm, 0.0055, (ex + 0.007, 1.432, 0.181), (1, 1, 0.5), 6, 4), smooth=False)
        part(f'lid{sx}', 'head', 'skinDark', lambda bm, ex=ex: sphere(bm, 0.035, (ex, 1.438, 0.152), (1.15, 0.5, 0.6), 10, 6))
        part(f'brow{sx}', 'head', 'hairDark', lambda bm, ex=ex, sx=sx: box(bm, (0.072, 0.018, 0.02), (ex + sx * 0.004, 1.478, 0.163), rot=(0.15, 0, -sx * 0.14), bevel=0.007))
        part(f'cheek{sx}', 'head', 'blush', lambda bm, sx=sx: sphere(bm, 0.035, (sx * 0.108, 1.36, 0.135), (1.1, 0.6, 0.5), 8, 5))
    part('nose', 'head', 'skinDark', lambda bm: (
        sphere(bm, 0.028, (0, 1.385, 0.183), (0.8, 1.35, 1.0), 10, 7),
        sphere(bm, 0.022, (0, 1.36, 0.19), (1.1, 0.8, 0.9), 10, 6),
    ))
    part('mouth', 'head', '#7a3a32', lambda bm: sphere(bm, 0.04, (0, 1.318, 0.164), (1.0, 0.22, 0.4), 10, 5))


def hair():
    S = SKULL

    def shell(bm, r=0.2, front=1.465, back=1.29, scale=(1.03, 1.08, 1.02)):
        sphere(bm, r, S, scale, 18, 12)
        cut(bm, lambda co: co.y > back and not (co.y < front and co.z > 0.06) and not (co.y < 1.43 and abs(co.x) > 0.15 and co.z > -0.02))

    part('hairShort', 'head', 'hair', lambda bm: (shell(bm),
        box(bm, (0.035, 0.09, 0.05), (-0.188, 1.39, 0.045), bevel=0.012), box(bm, (0.035, 0.09, 0.05), (0.188, 1.39, 0.045), bevel=0.012),
        sphere(bm, 0.07, (0.05, 1.555, 0.125), (1.8, 0.5, 0.8), 10, 6)))
    part('hairLong', 'head', 'hair', lambda bm: (shell(bm, front=1.47, back=1.2),
        loft(bm, [(1.06, 0.17, 0.07, 0, -0.1), (1.2, 0.2, 0.09, 0, -0.1), (1.36, 0.21, 0.12, 0, -0.06)], seg=12, arc=(math.pi * 0.42, math.pi * 1.58), mod=lambda a, y: 0.05 * math.sin(a * 9)),
        sphere(bm, 0.05, (-0.16, 1.3, -0.07), (0.6, 1.9, 0.9), 8, 6), sphere(bm, 0.05, (0.16, 1.3, -0.07), (0.6, 1.9, 0.9), 8, 6)), solid=0.0, subsurf=1)
    part('hairBun', 'head', 'hair', lambda bm: (shell(bm, front=1.48),
        sphere(bm, 0.085, (0, 1.53, -0.17), (1, 0.95, 0.9), 12, 8),
        torus(bm, 0.07, 0.022, (0, 1.53, -0.17), scale=(1, 1, 1), rot=(math.pi / 2 - 0.5, 0, 0))))
    part('hairCurls', 'head', 'hair', lambda bm: (shell(bm),
        *[ico(bm, 0.052, (math.sin(a) * 0.19, y, math.cos(a) * 0.17 - 0.02)) for a, y in
          [(a0 + k * 0.5, yy) for yy, a0 in ((1.5, 1.2), (1.38, 1.4), (1.28, 1.6)) for k in range(int((TAU - 2 * a0 + 0.5) / 0.5) + 1)]],
        *[ico(bm, 0.05, (x, 1.575, z)) for x, z in ((-0.08, 0.06), (0.06, 0.08), (0.0, -0.04), (-0.1, -0.08), (0.1, -0.06))]))
    part('wigQueue', 'head', '#1a1a1a', lambda bm: (box(bm, (0.05, 0.13, 0.04), (0, 1.27, -0.2), bevel=0.01), torus(bm, 0.03, 0.012, (0, 1.36, -0.2), rot=(math.pi / 2, 0, 0))))
    part('hairBald', 'head', 'hair', lambda bm: (
        sphere(bm, 0.07, (-0.17, 1.4, -0.05), (0.5, 0.9, 1.4), 10, 6), sphere(bm, 0.07, (0.17, 1.4, -0.05), (0.5, 0.9, 1.4), 10, 6),
        sphere(bm, 0.09, (0, 1.36, -0.15), (1.6, 0.7, 0.6), 10, 6)))
    # Beard and moustache.
    part('beard', 'head', 'beard', lambda bm: (
        sphere(bm, 0.165, (0, 1.32, 0.045), (1.08, 0.82, 1.0), 16, 10),
        cut(bm, lambda co: co.z > 0.0 and co.y < 1.365 and not (co.y > 1.3 and abs(co.x) < 0.06 and co.z > 0.12)),
        sphere(bm, 0.06, (0, 1.24, 0.12), (1.3, 1.0, 0.8), 10, 6)), solid=0.025, subsurf=1)
    part('moustache', 'head', 'beard', lambda bm: (
        sphere(bm, 0.045, (-0.032, 1.338, 0.183), (1.1, 0.42, 0.55), 8, 5, rot=(0, 0, 0.25)),
        sphere(bm, 0.045, (0.032, 1.338, 0.183), (1.1, 0.42, 0.55), 8, 5, rot=(0, 0, -0.25))))


def _poke_brim(bm):
    """A band around the face, from the hood forward and outward (angle 0 is the crown)."""
    seg = 16
    rows = []
    for z, R in ((0.09, 0.225), (0.2, 0.25)):
        row = []
        for i in range(seg + 1):
            a = -2.0 + 4.0 * i / seg
            row.append(bm.verts.new((math.sin(a) * R, 1.43 + math.cos(a) * R * 1.02, z - 0.03 * (1 - math.cos(a)))))
        rows.append(row)
    for i in range(seg):
        bm.faces.new((rows[0][i], rows[0][i + 1], rows[1][i + 1], rows[1][i]))


def hats():
    part('capCrown', 'head', 'hat', lambda bm: loft(bm, [
        (1.525, 0.205, 0.215, 0, 0.0), (1.565, 0.222, 0.232, 0, 0.025), (1.6, 0.195, 0.205, 0, 0.04), (1.625, 0.06, 0.06, 0, 0.03)], seg=16), subsurf=1)
    part('capPeak', 'head', 'hatDark', lambda bm: (
        sphere(bm, 0.13, (0, 1.53, 0.19), (1.0, 0.12, 0.55), 14, 6, rot=(0.12, 0, 0)),
        cut(bm, lambda co: co.z > 0.14)), solid=0.012)
    part('capButton', 'head', 'hatDark', lambda bm: ico(bm, 0.022, (0, 1.628, 0.03), (1, 0.6, 1)))
    # Top hat: a curled brim and a crown that bells out a little at the top.
    part('topBrim', 'head', 'hat', lambda bm: loft(bm, [
        (1.53, 0.29, 0.27, 0, 0.0), (1.55, 0.29, 0.27, 0, 0.0)], seg=20, mod=None), subsurf=1)
    part('topCrown', 'head', 'hat', lambda bm: loft(bm, [
        (1.54, 0.165, 0.155, 0, 0.0), (1.7, 0.16, 0.15, 0, 0.0), (1.86, 0.176, 0.166, 0, 0.0), (1.875, 0.172, 0.162, 0, 0.0)], seg=18), subsurf=1)
    part('topBand', 'head', 'hatDark', lambda bm: loft(bm, [(1.548, 0.17, 0.16, 0, 0.0), (1.605, 0.167, 0.157, 0, 0.0)], seg=18), subsurf=1)
    part('bowlerBrim', 'head', 'hat', lambda bm: (
        loft(bm, [(1.535, 0.245, 0.235, 0, 0.0), (1.55, 0.245, 0.235, 0, 0.0)], seg=20),
        torus(bm, 0.245, 0.016, (0, 1.552, 0), segU=20, scale=(1, 1, 0.96))), subsurf=1)
    part('bowlerDome', 'head', 'hat', lambda bm: (
        sphere(bm, 0.185, (0, 1.55, 0), (1.0, 0.9, 0.95), 18, 12),
        cut(bm, lambda co: co.y > 1.545)), subsurf=1)
    part('bowlerBand', 'head', 'hatDark', lambda bm: loft(bm, [(1.55, 0.188, 0.178, 0, 0.0), (1.585, 0.186, 0.176, 0, 0.0)], seg=18), subsurf=1)
    # Bonnet: a hood over the back and top of the head, framing the face, tied under the chin.
    part('bonnet', 'head', 'hat', lambda bm: (
        sphere(bm, 0.24, (0, 1.45, -0.03), (1.0, 1.0, 1.05), 18, 12),
        cut(bm, lambda co: co.z < 0.1 + max(0.0, (1.45 - co.y)) * 0.6 and co.y > 1.27)), solid=0.02, subsurf=1)
    part('bonnetBrim', 'head', 'hat', lambda bm: _poke_brim(bm), solid=0.016, subsurf=1)
    part('bonnetRibbon', 'head', '#7a2a2a', lambda bm: (
        box(bm, (0.024, 0.15, 0.02), (-0.15, 1.27, 0.09), rot=(0, 0, -0.35), bevel=0.006),
        box(bm, (0.024, 0.15, 0.02), (0.15, 1.27, 0.09), rot=(0, 0, 0.35), bevel=0.006),
        sphere(bm, 0.03, (-0.035, 1.215, 0.13), (1.4, 0.8, 0.6), 8, 5), sphere(bm, 0.03, (0.035, 1.215, 0.13), (1.4, 0.8, 0.6), 8, 5),
        ico(bm, 0.018, (0, 1.215, 0.14))))


# ---------------------------------------------------------------- export

def b64(data: bytes) -> str:
    return base64.b64encode(data).decode('ascii')


def export():
    dg = bpy.context.evaluated_depsgraph_get()
    parts = {}
    total = 0
    for key, bone, slot, ob in PARTS:
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        piv = BONES[bone]
        verts, norms, idx, keys = [], [], [], {}
        cn = me.corner_normals
        for tri in me.loop_triangles:
            for li in tri.loops:
                vi = me.loops[li].vertex_index
                n = cn[li].vector
                k = (vi, round(n.x, 2), round(n.y, 2), round(n.z, 2))
                i = keys.get(k)
                if i is None:
                    i = keys[k] = len(verts)
                    co = me.vertices[vi].co
                    verts.append((co.x - piv[0], co.y - piv[1], co.z - piv[2]))
                    norms.append((n.x, n.y, n.z))
                idx.append(i)
        ev.to_mesh_clear()
        lo = [min(v[a] for v in verts) for a in range(3)]
        hi = [max(v[a] for v in verts) for a in range(3)]
        pos = b''.join(struct.pack('<HHH', *[int(round((v[a] - lo[a]) / max(1e-9, hi[a] - lo[a]) * 65535)) for a in range(3)]) for v in verts)
        nrm = b''.join(struct.pack('<bbb', *[max(-127, min(127, int(round(c * 127)))) for c in n]) for n in norms)
        ind = struct.pack(f'<{len(idx)}H', *idx)
        parts[key] = {'bone': bone, 'slot': slot, 'min': [round(c, 5) for c in lo], 'max': [round(c, 5) for c in hi], 'pos': b64(pos), 'nrm': b64(nrm), 'idx': b64(ind)}
        total += len(idx) // 3
    data = {'bones': BONES, 'parent': PARENT, 'parts': parts}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w') as fh:
        json.dump(data, fh, separators=(',', ':'))
    os.makedirs(BLEND, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BLEND, 'people.blend'))
    print(f'{len(parts)} parts, {total} triangles in all, {os.path.getsize(OUT) // 1024} KB')


if __name__ == '__main__':
    reset()
    legs()
    torso_man()
    torso_woman()
    aprons()
    neckwear()
    arms()
    head()
    hair()
    hats()
    export()
