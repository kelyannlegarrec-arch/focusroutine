# -*- coding: utf-8 -*-
"""LE GÉANT - construction 3D procédurale + animation + rendu (Blender 4.0, EEVEE).

Usage :
  blender -b --factory-startup -P scene_giant.py -- render START END OUTDIR [scale] [step]
  blender -b --factory-startup -P scene_giant.py -- dump OUT.json
  blender -b --factory-startup -P scene_giant.py -- save OUT.blend

Tout est généré par code : maillages, matériaux, personnages, géant, village,
nuages, caméra. L'animation est calculée image par image (fonctions du temps),
ce qui rend chaque image indépendante et permet le rendu en parallèle.
"""
import bpy, bmesh, math, random, sys, json, os
from mathutils import Vector, Matrix, Euler, Quaternion

FPS = 30
TOTAL_FRAMES = 2400
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['render', '0', '1', '/tmp/r']
MODE = argv[0]

# ----------------------------------------------------------------- utilitaires
def clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)

def sstep(a, b, x):
    t = clamp((x - a) / (b - a)) if b != a else (1.0 if x >= b else 0.0)
    return t * t * (3 - 2 * t)

def sm5(t):
    t = clamp(t)
    return t * t * t * (t * (6 * t - 15) + 10)

def lerp(a, b, t):
    return a + (b - a) * t

def V(*a):
    return Vector(a if len(a) > 1 else a[0])

def vlerp(a, b, t):
    return Vector(a).lerp(Vector(b), t)

def wrap(a):
    while a > math.pi: a -= 2 * math.pi
    while a < -math.pi: a += 2 * math.pi
    return a

def alerp(a, b, t):
    return a + wrap(b - a) * t

def noise1(t, seed=0.0):
    return (math.sin(t * 13.1 + seed) * 0.5 + math.sin(t * 27.3 + seed * 2.1) * 0.3
            + math.sin(t * 7.7 + seed * 3.3) * 0.2)

def hexlin(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple((x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for x in c)

def HSEED(s):
    return sum(ord(c) * (i + 1) for i, c in enumerate(s))

# ----------------------------------------------------------------- scène vide
bpy.ops.wm.read_factory_settings(use_empty=True)
SC = bpy.context.scene
COLL = SC.collection

# ----------------------------------------------------------------- matériaux
MATS = {}

def principled(m):
    return m.node_tree.nodes.get('Principled BSDF')

def setin(node, name, val):
    if name in node.inputs:
        node.inputs[name].default_value = val

def mat(name, col, rough=0.42, spec=0.5, coat=0.0, emit=None, estr=0.0, metal=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = principled(m)
    setin(b, 'Base Color', (*hexlin(col), 1))
    setin(b, 'Roughness', rough)
    setin(b, 'Specular IOR Level', spec)
    setin(b, 'Metallic', metal)
    setin(b, 'Coat Weight', coat)
    setin(b, 'Coat Roughness', 0.15)
    if emit:
        setin(b, 'Emission Color', (*hexlin(emit), 1))
        setin(b, 'Emission Strength', estr)
    MATS[name] = m
    return m

def mat_noise(name, c1, c2, scale=0.08, rough=0.8, bump=0.0, detail=4.0, spec=0.3, coat=0.0, coords='Object'):
    """Matériau avec variation de couleur douce (herbe, route, peau du géant)."""
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = principled(m)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = scale
    nz.inputs['Detail'].default_value = detail
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[1].position = 0.65
    ramp.color_ramp.elements[0].color = (*hexlin(c1), 1)
    ramp.color_ramp.elements[1].color = (*hexlin(c2), 1)
    nt.links.new(tc.outputs[coords], nz.inputs['Vector'])
    nt.links.new(nz.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    setin(b, 'Roughness', rough)
    setin(b, 'Specular IOR Level', spec)
    setin(b, 'Coat Weight', coat)
    if bump > 0:
        bn = nt.nodes.new('ShaderNodeBump')
        bn.inputs['Strength'].default_value = bump
        nz2 = nt.nodes.new('ShaderNodeTexNoise')
        nz2.inputs['Scale'].default_value = scale * 6
        nt.links.new(tc.outputs[coords], nz2.inputs['Vector'])
        nt.links.new(nz2.outputs['Fac'], bn.inputs['Height'])
        nt.links.new(bn.outputs['Normal'], b.inputs['Normal'])
    MATS[name] = m
    return m

# ----------------------------------------------------------------- maillages
MESH = {}

def _finish(bm, name, smooth=True):
    if smooth:
        for f in bm.faces:
            f.smooth = True
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    MESH[name] = me
    return me

def m_sphere(u=32, v=16):
    k = 'sphere%d' % u
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0)
    return _finish(bm, k)

def m_cube():
    if 'cube' in MESH: return MESH['cube']
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    me = _finish(bm, 'cube', smooth=True)
    me.use_auto_smooth = True
    me.auto_smooth_angle = 0.6
    return me

def m_cyl(seg=24):
    k = 'cyl%d' % seg
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=1, radius2=1, depth=2)
    me = _finish(bm, k)
    return me

def m_cone(seg=24):
    k = 'cone%d' % seg
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=1, radius2=0, depth=2)
    return _finish(bm, k)

def m_capsule(r, L):
    """Capsule pivot en haut (z=0), s'étendant vers -Z sur une longueur L."""
    k = 'cap_%.3f_%.3f' % (r, L)
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=14, radius=r)
    ext = max(0.0, L - 2 * r)
    for vt in bm.verts:
        if vt.co.z < 0:
            vt.co.z -= ext
        vt.co.z -= r
    return _finish(bm, k)

def m_hemi():
    if 'hemi' in MESH: return MESH['hemi']
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
    kill = [vt for vt in bm.verts if vt.co.z < -0.02]
    bmesh.ops.delete(bm, geom=kill, context='VERTS')
    return _finish(bm, 'hemi')

def m_star(ro=1.0, ri=0.45, depth=0.35):
    if 'star' in MESH: return MESH['star']
    bm = bmesh.new()
    pts = []
    for i in range(10):
        a = math.pi / 2 + i * math.pi / 5
        r = ro if i % 2 == 0 else ri
        pts.append(bm.verts.new((r * math.cos(a), -depth / 2, r * math.sin(a))))
    face = bm.faces.new(pts)
    ex = bmesh.ops.extrude_face_region(bm, geom=[face])
    vs = [e for e in ex['geom'] if isinstance(e, bmesh.types.BMVert)]
    bmesh.ops.translate(bm, verts=vs, vec=(0, depth, 0))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish(bm, 'star', smooth=False)

def m_arc(a0=205, a1=335, tube=0.22, n=20, m=10):
    """Arc de tore dans le plan XZ (sourire)."""
    if 'arc' in MESH: return MESH['arc']
    bm = bmesh.new()
    rings = []
    for i in range(n + 1):
        th = math.radians(a0 + (a1 - a0) * i / n)
        c = Vector((math.cos(th), 0, math.sin(th)))
        ring = []
        for j in range(m):
            ph = 2 * math.pi * j / m
            off = tube * (math.cos(ph) * c + math.sin(ph) * Vector((0, 1, 0)))
            ring.append(bm.verts.new(c + off))
        rings.append(ring)
    for i in range(n):
        for j in range(m):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % m], rings[i + 1][(j + 1) % m], rings[i + 1][j]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish(bm, 'arc')

def m_plane():
    if 'plane' in MESH: return MESH['plane']
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=1.0)
    return _finish(bm, 'plane', smooth=False)

def m_prism():
    """Pignon triangulaire : base [-1,1] en X, profondeur [-1,1] en Y, hauteur 1."""
    if 'prism' in MESH: return MESH['prism']
    bm = bmesh.new()
    a = [bm.verts.new(p) for p in [(-1, -1, 0), (1, -1, 0), (0, -1, 1)]]
    b = [bm.verts.new(p) for p in [(-1, 1, 0), (1, 1, 0), (0, 1, 1)]]
    bm.faces.new(a)
    bm.faces.new(b[::-1])
    for i in range(3):
        j = (i + 1) % 3
        bm.faces.new((a[i], b[i], b[j], a[j]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish(bm, 'prism', smooth=False)

# ----------------------------------------------------------------- objets
def O(name, mesh, material=None, loc=(0, 0, 0), rot=(0, 0, 0), scl=(1, 1, 1), parent=None,
      bevel=0.0, shadow=True):
    if isinstance(scl, (int, float)):
        scl = (scl, scl, scl)
    ob = bpy.data.objects.new(name, mesh)
    COLL.objects.link(ob)
    if material is not None and mesh is not None:
        if len(mesh.materials) == 0:
            mesh.materials.append(material)
        ob.material_slots[0].link = 'OBJECT'
        ob.material_slots[0].material = material
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    ob.scale = scl
    if bevel > 0:
        md = ob.modifiers.new('bev', 'BEVEL')
        md.width = bevel
        md.segments = 3
        md.limit_method = 'NONE'
        md.affect = 'EDGES'
        md.harden_normals = False
        ws = ob.modifiers.new('ws', 'WEIGHTED_NORMAL')
    if not shadow:
        ob.visible_shadow = False
    return ob

def E(name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    ob = bpy.data.objects.new(name, None)
    COLL.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    return ob

SPH = m_sphere()
SPH_LO = m_sphere(20, 12)
SPH_DECO = m_sphere(16, 10)
SPH_TINY = m_sphere(8, 6)
CUBE = m_cube()
CYL = m_cyl()
CONE = m_cone()

# ----------------------------------------------------------------- monde / ciel
world = bpy.data.worlds.new('World')
SC.world = world
world.use_nodes = True
wn = world.node_tree
for n in list(wn.nodes):
    wn.nodes.remove(n)
w_out = wn.nodes.new('ShaderNodeOutputWorld')
w_tc = wn.nodes.new('ShaderNodeTexCoord')
w_sep = wn.nodes.new('ShaderNodeSeparateXYZ')
w_ramp = wn.nodes.new('ShaderNodeValToRGB')
w_bg_sky = wn.nodes.new('ShaderNodeBackground')
w_bg_amb = wn.nodes.new('ShaderNodeBackground')
w_lp = wn.nodes.new('ShaderNodeLightPath')
w_mix = wn.nodes.new('ShaderNodeMixShader')
wn.links.new(w_tc.outputs['Generated'], w_sep.inputs['Vector'])
wn.links.new(w_sep.outputs['Z'], w_ramp.inputs['Fac'])
wn.links.new(w_ramp.outputs['Color'], w_bg_sky.inputs['Color'])
wn.links.new(w_lp.outputs['Is Camera Ray'], w_mix.inputs['Fac'])
wn.links.new(w_bg_amb.outputs['Background'], w_mix.inputs[1])
wn.links.new(w_bg_sky.outputs['Background'], w_mix.inputs[2])
wn.links.new(w_mix.outputs['Shader'], w_out.inputs['Surface'])
cr = w_ramp.color_ramp
cr.elements[0].position = 0.0
cr.elements[1].position = 0.55
e_mid = cr.elements.new(0.12)
SKY_DAY = [(0.0, '#d8f1ff'), (0.12, '#8fd3ff'), (0.55, '#2f8fe8')]
SKY_DUSK = [(0.0, '#ffb07a'), (0.12, '#c05a8a'), (0.55, '#26205a')]
AMB_DAY, AMB_DUSK = '#b9dcff', '#6a4c8a'

def set_sky(k):
    els = sorted(cr.elements, key=lambda e: e.position)
    for el, (p, cd), (_, cn) in zip(els, SKY_DAY, SKY_DUSK):
        a, b = hexlin(cd), hexlin(cn)
        el.color = (*[lerp(a[i], b[i], k) for i in range(3)], 1)
    a, b = hexlin(AMB_DAY), hexlin(AMB_DUSK)
    w_bg_amb.inputs['Color'].default_value = (*[lerp(a[i], b[i], k) for i in range(3)], 1)
    w_bg_amb.inputs['Strength'].default_value = lerp(0.85, 0.45, k)
    w_bg_sky.inputs['Strength'].default_value = lerp(1.0, 0.8, k)

set_sky(0.0)

# Soleil
sun_data = bpy.data.lights.new('Sun', 'SUN')
sun_data.energy = 4.2
sun_data.angle = math.radians(2.5)
sun_data.color = (1.0, 0.95, 0.86)
sun_data.use_contact_shadow = True
sun_data.shadow_cascade_max_distance = 260
sun_data.shadow_cascade_count = 4
sun_data.shadow_cascade_fade = 0.15
sun = bpy.data.objects.new('Sun', sun_data)
COLL.objects.link(sun)
LIGHT_DIR = Vector((-0.55, 0.25, -0.8)).normalized()  # direction de propagation
sun.rotation_euler = LIGHT_DIR.to_track_quat('-Z', 'Y').to_euler()

# Lumière de remplissage douce (côté caméra)
fill_d = bpy.data.lights.new('Fill', 'SUN')
fill_d.energy = 1.1
fill_d.color = (1.0, 0.93, 0.85)
fill_d.use_shadow = False
fill = bpy.data.objects.new('Fill', fill_d)
COLL.objects.link(fill)
fill.rotation_euler = Vector((0.3, -0.8, -0.45)).normalized().to_track_quat('-Z', 'Y').to_euler()

# ----------------------------------------------------------------- rendu
R = SC.render
R.engine = 'BLENDER_EEVEE'
R.resolution_x = 1080
R.resolution_y = 1920
R.resolution_percentage = 100
R.fps = FPS
R.image_settings.file_format = 'PNG'
R.image_settings.color_mode = 'RGB'
R.film_transparent = False
ee = SC.eevee
ee.taa_render_samples = 12
ee.use_gtao = True
ee.gtao_distance = 1.5
ee.gtao_factor = 1.2
ee.use_bloom = True
ee.bloom_threshold = 1.0
ee.bloom_intensity = 0.06
ee.bloom_radius = 5.0
ee.use_soft_shadows = True
ee.shadow_cascade_size = '4096'
ee.shadow_cube_size = '1024'
ee.use_ssr = False
try:
    SC.view_settings.view_transform = 'AgX'
    SC.view_settings.look = 'AgX - Punchy'
except Exception:
    try:
        SC.view_settings.view_transform = 'Filmic'
    except Exception:
        pass
SC.view_settings.exposure = 0.35

# ----------------------------------------------------------------- sol, route
grass = mat_noise('grass', '#5cbf3f', '#8fdc4e', scale=0.045, rough=0.85, spec=0.25)
O('ground', m_plane(), grass, loc=(0, 0, 0), scl=(900, 900, 1))
road = mat_noise('road', '#e3c992', '#f0dcae', scale=0.12, rough=0.75, spec=0.3)
O('road', CUBE, road, loc=(0, -5, 0.02), scl=(3.2, 140, 0.03))
walk_m = mat_noise('sidewalk', '#d9d2c3', '#efe9dc', scale=0.3, rough=0.6)
for sx in (-1, 1):
    O('walk', CUBE, walk_m, loc=(sx * 4.35, -5, 0.07), scl=(1.15, 140, 0.07), bevel=0.04)
dash_m = mat('dash', '#fff8e8', rough=0.6)
for i in range(-30, 20):
    O('dash', CUBE, dash_m, loc=(0, i * 4.0, 0.055), scl=(0.09, 0.8, 0.01), shadow=False)

# ----------------------------------------------------------------- maisons
HOUSES = []
WALLS = ['#ffb3c7', '#ffe17a', '#a8e4ff', '#bdf2a6', '#ffc98a', '#e3c8ff', '#fff3d9', '#ff9e8a', '#9ff0d8']
ROOFS = ['#e0475b', '#3b7be0', '#e86a3a', '#8b4fd6', '#2faa6b', '#e0508f', '#d94436', '#336fcc']
glass = mat('glass', '#4fb8f0', rough=0.08, spec=0.9, coat=1.0, emit='#bfe9ff', estr=0.15)
frame_m = mat('frame', '#ffffff', rough=0.35)
door_cols = ['#8d5a3a', '#4a6fd1', '#3d9c5b', '#c0392b']

def make_house(x, y, face, seed, w=5.0, d=5.0, h=3.6):
    rnd = random.Random(seed)
    wc = WALLS[seed % len(WALLS)]
    rc = ROOFS[(seed * 3 + 1) % len(ROOFS)]
    wall = mat('wall_' + wc, wc, rough=0.5, spec=0.35, coat=0.15)
    roofm = mat('roof_' + rc, rc, rough=0.32, spec=0.6, coat=0.5)
    root = E('house', loc=(x, y, 0), rot=(0, 0, face))
    O('hb', CUBE, wall, loc=(0, 0, h / 2), scl=(w / 2, d / 2, h / 2), parent=root, bevel=0.18)
    hr = rnd.uniform(1.8, 2.5)
    O('gable', m_prism(), wall, loc=(0, 0, h), scl=(w / 2, d / 2 - 0.02, hr), parent=root)
    ang = math.atan2(hr, w / 2)
    sl = math.hypot(hr, w / 2) + 0.45
    for s in (-1, 1):
        cx = s * (w / 4 + 0.12)
        O('roof', CUBE, roofm, loc=(cx, 0, h + hr / 2 + 0.12),
          rot=(0, -s * ang, 0), scl=(sl / 2, d / 2 + 0.45, 0.16), parent=root, bevel=0.1)
    O('ridge', CYL, roofm, loc=(0, 0, h + hr + 0.08), rot=(math.pi / 2, 0, 0),
      scl=(0.22, 0.22, d / 2 + 0.45), parent=root)
    dc = door_cols[seed % len(door_cols)]
    O('door', CUBE, mat('door_' + dc, dc, rough=0.4, coat=0.3), loc=(0, -d / 2 - 0.02, 0.95),
      scl=(0.5, 0.09, 0.95), parent=root, bevel=0.12)
    O('knob', SPH_TINY, mat('gold', '#ffd24a', rough=0.2, metal=0.8), loc=(0.3, -d / 2 - 0.12, 0.95),
      scl=0.07, parent=root)
    for wx in (-1.45, 1.45):
        O('wf', CUBE, frame_m, loc=(wx, -d / 2 - 0.02, 2.2), scl=(0.55, 0.08, 0.55), parent=root, bevel=0.08)
        O('wg', CUBE, glass, loc=(wx, -d / 2 - 0.07, 2.2), scl=(0.42, 0.06, 0.42), parent=root)
    # fenêtres latérales
    for sx in (-1, 1):
        O('wfs', CUBE, frame_m, loc=(sx * (w / 2 + 0.02), 0, 2.1), scl=(0.08, 0.55, 0.5), parent=root, bevel=0.06)
        O('wgs', CUBE, glass, loc=(sx * (w / 2 + 0.06), 0, 2.1), scl=(0.06, 0.42, 0.38), parent=root)
    if rnd.random() < 0.7:
        O('chim', CUBE, mat('chim', '#b5654a', rough=0.6), loc=(w / 4, d / 4, h + hr * 0.75),
          scl=(0.32, 0.32, 0.8), parent=root, bevel=0.06)
    # petite marche
    O('step', CUBE, walk_m, loc=(0, -d / 2 - 0.45, 0.08), scl=(0.8, 0.4, 0.08), parent=root, bevel=0.03)
    HOUSES.append((root, seed))
    return root

HOUSE_Y = [-46 + 9.5 * i for i in range(9)]   # -46 ... 30
seed = 1
for y in HOUSE_Y:
    make_house(8.6, y, -math.pi / 2, seed); seed += 1
    make_house(-8.6, y + 0.0, math.pi / 2, seed); seed += 1
for y in [-50 + 11 * i for i in range(8)]:
    rnd = random.Random(seed)
    make_house(20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), -math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1
    make_house(-20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1
# maisons au fond, derrière la place
for i, (x, y) in enumerate([(-14, 42), (14, 44), (-26, 52), (26, 50), (-6, 60), (8, 66)]):
    make_house(x, y, math.atan2(x, -(y - 10)) if False else (0.0 if x == 0 else math.copysign(0.4, x)), 40 + i)

# ----------------------------------------------------------------- arbres, buissons, lampadaires
TREES = []
trunk_m = mat('trunk', '#8a5a36', rough=0.7)
LEAVES = [mat('leaf%d' % i, c, rough=0.55, spec=0.35, coat=0.2) for i, c in
          enumerate(['#3fae49', '#57c84d', '#2e9c4f', '#7bd357'])]

def make_tree(x, y, s, seed):
    rnd = random.Random(seed)
    root = E('tree', loc=(x, y, 0))
    O('trunk', CYL, trunk_m, loc=(0, 0, 1.1 * s), scl=(0.22 * s, 0.22 * s, 1.1 * s), parent=root)
    lm = LEAVES[seed % 4]
    for k in range(3):
        O('leaf', SPH_DECO, lm, loc=(rnd.uniform(-0.5, 0.5) * s, rnd.uniform(-0.5, 0.5) * s, (2.6 + k * 0.6) * s),
          scl=(1.25 - k * 0.25) * s, parent=root)
    TREES.append((root, seed))

ts = 300
for y in HOUSE_Y:
    for sx in (-1, 1):
        make_tree(sx * 9.6, y + 4.75, random.Random(ts).uniform(0.9, 1.25), ts); ts += 1
rnd = random.Random(7)
for i in range(70):
    x = rnd.uniform(-90, 90)
    y = rnd.uniform(-80, 120)
    if abs(x) < 26 and y < 70:
        continue
    make_tree(x, y, rnd.uniform(1.0, 1.8), ts); ts += 1
bush_m = mat('bush', '#46b84a', rough=0.6, coat=0.2)
flower_ms = [mat('fl%d' % i, c, rough=0.4, emit=None) for i, c in enumerate(['#ff5d8f', '#ffd23f', '#ffffff', '#b06bff'])]
rnd = random.Random(11)
for y in HOUSE_Y:
    for sx in (-1, 1):
        for k in range(2):
            bx, by = sx * rnd.uniform(5.7, 6.0), y + rnd.uniform(-2.0, 2.0)
            O('bush', SPH_DECO, bush_m, loc=(bx, by, 0.35), scl=(0.55, 0.55, 0.45))
            for q in range(3):
                O('flower', SPH_TINY, flower_ms[rnd.randrange(4)],
                  loc=(bx + rnd.uniform(-0.4, 0.4), by + rnd.uniform(-0.4, 0.4), 0.72), scl=0.09, shadow=False)
lamp_m = mat('lamp', '#38415a', rough=0.3, coat=0.5)
bulb_m = mat('bulb', '#fff2b0', rough=0.2, emit='#fff2b0', estr=0.6)
for y in range(-48, 40, 16):
    for sx in (-1, 1):
        O('pole', CYL, lamp_m, loc=(sx * 3.9, y, 1.6), scl=(0.07, 0.07, 1.6))
        O('bulb', SPH_LO, bulb_m, loc=(sx * 3.9, y, 3.3), scl=0.22)

# ----------------------------------------------------------------- collines, nuages
HILL_COLS = ['#62c24a', '#4fb046', '#78cf55', '#3f9e48', '#86d65e']
rnd = random.Random(21)
for i in range(18):
    x = rnd.uniform(-260, 260)
    y = rnd.uniform(150, 300)
    sx, sy, sz = rnd.uniform(50, 110), rnd.uniform(35, 70), rnd.uniform(18, 42)
    hm = mat_noise('hill%d' % (i % 5), HILL_COLS[i % 5], HILL_COLS[(i + 2) % 5], scale=0.02, rough=0.8)
    O('hill', SPH, hm, loc=(x, y, -sz * 0.25), scl=(sx, sy, sz))
for i in range(14):   # collines de l'ouest (fin du film)
    x = rnd.uniform(-330, -170)
    y = rnd.uniform(-140, 220)
    sx, sy, sz = rnd.uniform(35, 70), rnd.uniform(50, 90), rnd.uniform(18, 34)
    hm = mat_noise('hill%d' % (i % 5), HILL_COLS[i % 5], HILL_COLS[(i + 2) % 5], scale=0.02, rough=0.8)
    O('hill', SPH, hm, loc=(x, y, -sz * 0.2), scl=(sx, sy, sz))
for i in range(10):   # collines est / arrière
    x = rnd.uniform(140, 280)
    y = rnd.uniform(-200, 150)
    hm = mat_noise('hill%d' % (i % 5), HILL_COLS[i % 5], HILL_COLS[(i + 2) % 5], scale=0.02, rough=0.8)
    O('hill', SPH, hm, loc=(x, y, -6), scl=(rnd.uniform(40, 80), rnd.uniform(40, 80), rnd.uniform(16, 30)))

cloud_m = mat('cloud', '#ffffff', rough=0.95, spec=0.1, emit='#eaf4ff', estr=0.35)
CLOUDS = []

def make_cloud(c, size, seed, speed):
    rnd = random.Random(seed)
    root = E('cloud', loc=c)
    n = rnd.randint(6, 10)
    for k in range(n):
        a = k / n * 2 * math.pi
        r = rnd.uniform(0.2, 1.0) * size
        s = rnd.uniform(0.45, 0.8) * size
        O('cp', SPH_DECO, cloud_m, loc=(math.cos(a) * r * 1.5, math.sin(a) * r * 0.6, rnd.uniform(0, 0.25) * size),
          scl=(s, s * 0.85, s * 0.7), parent=root, shadow=False)
    O('cp', SPH_DECO, cloud_m, loc=(0, 0, 0.2 * size), scl=(size * 1.1, size * 0.8, size * 0.75), parent=root, shadow=False)
    CLOUDS.append((root, Vector(c), speed))

rnd = random.Random(33)
for i in range(26):
    c = (rnd.uniform(-160, 160), rnd.uniform(40, 330), rnd.uniform(55, 120))
    make_cloud(c, rnd.uniform(7, 16), 500 + i, rnd.uniform(0.6, 1.6))
for i in range(10):   # nuages proches du géant
    c = (rnd.uniform(-45, 45), rnd.uniform(40, 80), rnd.uniform(42, 75))
    make_cloud(c, rnd.uniform(4, 8), 600 + i, rnd.uniform(0.4, 1.0))
for i in range(12):   # côté ouest
    c = (rnd.uniform(-320, -120), rnd.uniform(-150, 200), rnd.uniform(60, 120))
    make_cloud(c, rnd.uniform(10, 18), 700 + i, rnd.uniform(0.5, 1.2))

# ----------------------------------------------------------------- géants lointains (rebondissement final)
FAR = []
far_m = mat('farbody', '#1f2a36', rough=0.6, spec=0.2)
far_eye = mat('fareye', '#ff3b1f', rough=0.3, emit='#ff4a1a', estr=18.0)
for i, (x, y, s, eyec) in enumerate([(-230, -45, 1.4, '#ff3b1f'), (-270, 45, 1.8, '#ffcc00'), (-225, 130, 1.3, '#ff3b1f')]):
    root = E('far', loc=(x, y, -200))
    O('fh', SPH, far_m, loc=(0, 0, 0), scl=(20 * s, 18 * s, 19 * s), parent=root, shadow=False)
    O('fs', SPH, far_m, loc=(0, 0, -26 * s), scl=(34 * s, 22 * s, 18 * s), parent=root, shadow=False)
    em = mat('fareye%d' % i, eyec, rough=0.3, emit=eyec, estr=22.0)
    eyes = []
    for ex in (-1, 1):
        # les yeux regardent vers l'est (+X) : vers le village
        eo = O('fe', SPH, em, loc=(17.5 * s, ex * 7 * s, 3 * s), scl=(1.5 * s, 3.2 * s, 2.6 * s), parent=root, shadow=False)
        eyes.append(eo)
    FAR.append((root, eyes, Vector((x, y)), s, 75.6 + i * 0.55))

# ----------------------------------------------------------------- PERSONNAGES
def skin_mat(c):
    return mat('skin_' + c, c, rough=0.45, spec=0.45, coat=0.25)

def cloth_mat(c):
    return mat('cloth_' + c, c, rough=0.55, spec=0.35, coat=0.1)

eye_white = mat('eyewhite', '#ffffff', rough=0.15, spec=0.6, coat=0.6)
eye_black = mat('eyeblack', '#14161c', rough=0.1, coat=1.0)
eye_hl = mat('eyehl', '#ffffff', rough=0.1, emit='#ffffff', estr=2.0)
mouth_m = mat('mouth', '#5a1b23', rough=0.4)
blush_m = mat('blush', '#ff8aa0', rough=0.5)
star_m = mat('star', '#ffd21a', rough=0.25, spec=0.7, coat=0.6, emit='#ffcf1a', estr=0.4)
CHARS = {}

def build_char(cid, cfg):
    s = cfg.get('scale', 1.0)
    skin = skin_mat(cfg['skin'])
    shirt = cloth_mat(cfg['shirt'])
    pants = cloth_mat(cfg['pants'])
    shoes = cloth_mat(cfg['shoes'])
    hairm = mat('hair_' + cfg['hair_col'], cfg['hair_col'], rough=0.35, spec=0.55, coat=0.4)
    root = E('ch_' + cid)
    sroot = E('chs_' + cid, parent=root)  # porte l'échelle et l'inclinaison
    sroot.scale = (s, s, s)
    body = O('body', SPH, shirt, loc=(0, 0, 0.68), scl=(0.25, 0.21, 0.28), parent=sroot)
    O('pants', SPH, pants, loc=(0, 0, 0.47), scl=(0.235, 0.2, 0.14), parent=sroot)
    if cfg.get('star'):
        O('cstar', m_star(), star_m, loc=(0, -0.215, 0.7), scl=0.075, parent=sroot)
    neck = E('neck', loc=(0, 0, 0.93), parent=sroot)
    hc = E('hc', loc=(0, 0, 0.36), parent=neck)
    O('head', SPH, skin, loc=(0, 0, 0), scl=(0.41, 0.39, 0.38), parent=hc)
    O('nose', SPH_LO, skin, loc=(0, -0.395, -0.05), scl=(0.045, 0.035, 0.035), parent=hc)
    for sx in (-1, 1):
        O('ear', SPH_LO, skin, loc=(sx * 0.4, 0.02, -0.02), scl=(0.06, 0.05, 0.09), parent=hc)
        O('blush', SPH_LO, blush_m, loc=(sx * 0.235, -0.315, -0.1), scl=(0.06, 0.02, 0.035), parent=hc, shadow=False)
    eyes = []
    pupils = []
    for sx in (-1, 1):
        ep = E('eye', loc=(sx * 0.15, -0.31, 0.04), parent=hc)
        O('ew', SPH, eye_white, scl=0.105, parent=ep)
        pupils.append(O('ep', SPH, eye_black, loc=(0, -0.085, 0), scl=(0.065, 0.035, 0.075), parent=ep))
        O('eh', SPH_LO, eye_hl, loc=(0.025, -0.112, 0.03), scl=0.02, parent=ep, shadow=False)
        eyes.append(ep)
    brows = []
    for sx in (-1, 1):
        b = O('brow', SPH_LO, hairm, loc=(sx * 0.15, -0.345, 0.19), scl=(0.075, 0.025, 0.022), parent=hc)
        brows.append(b)
    smile = O('smile', m_arc(), mouth_m, loc=(0, -0.37, -0.1), scl=(0.085, 0.085, 0.085), parent=hc)
    omouth = O('omouth', SPH, mouth_m, loc=(0, -0.365, -0.17), scl=(0.05, 0.03, 0.065), parent=hc)
    # cheveux
    hs = cfg['hair']
    if hs in ('spiky', 'long', 'pigtails', 'bun', 'short'):
        O('hcap', SPH, hairm, loc=(0, 0.08, 0.15), scl=(0.43, 0.40, 0.36), parent=hc)
        for bx in (-0.16, 0.0, 0.16):
            O('bang', SPH_LO, hairm, loc=(bx, -0.27, 0.27), scl=(0.12, 0.08, 0.08), parent=hc)
    if hs == 'spiky':
        for dv in ((0, 0.15, 1), (0.55, 0.3, 0.8), (-0.55, 0.3, 0.8), (0.3, 0.85, 0.55), (-0.3, 0.85, 0.55),
                   (0, 1.0, 0.25), (0.8, 0.45, 0.35), (-0.8, 0.45, 0.35), (0.25, -0.35, 0.95), (-0.2, -0.2, 1.0)):
            d = Vector(dv).normalized()
            q = d.to_track_quat('Z', 'Y')
            O('spike', CONE, hairm, loc=d * 0.5 + Vector((0, 0.05, 0.1)), rot=q.to_euler(),
              scl=(0.15, 0.15, 0.34), parent=hc)
    elif hs == 'long':
        O('hback', SPH, hairm, loc=(0, 0.18, -0.15), scl=(0.42, 0.26, 0.55), parent=hc)
        for sx in (-1, 1):
            O('lock', SPH, hairm, loc=(sx * 0.36, -0.05, -0.2), scl=(0.1, 0.14, 0.38), parent=hc)
    elif hs == 'pigtails':
        for sx in (-1, 1):
            O('tail', SPH, hairm, loc=(sx * 0.48, 0.08, 0.05), scl=(0.16, 0.16, 0.24), parent=hc)
            O('tie', SPH_LO, cloth_mat('#ff4081'), loc=(sx * 0.38, 0.08, 0.12), scl=0.05, parent=hc)
    elif hs == 'bun':
        O('bunb', SPH, hairm, loc=(0, 0.1, 0.46), scl=0.17, parent=hc)
    elif hs == 'afro':
        O('afro', SPH, hairm, loc=(0, 0.06, 0.16), scl=(0.52, 0.5, 0.46), parent=hc)
    elif hs == 'cap':
        O('hcap', SPH, hairm, loc=(0, 0.1, 0.1), scl=(0.42, 0.38, 0.34), parent=hc)
        capm = cloth_mat(cfg.get('cap_col', '#1e88e5'))
        O('capd', m_hemi(), capm, loc=(0, 0.02, 0.12), scl=(0.43, 0.42, 0.36), parent=hc)
        O('brim', CYL, capm, loc=(0, -0.33, 0.17), rot=(0.12, 0, 0), scl=(0.24, 0.2, 0.018), parent=hc)
    elif hs == 'bald':
        for sx in (-1, 1):
            O('tuftw', SPH, hairm, loc=(sx * 0.37, 0.12, 0.02), scl=(0.1, 0.18, 0.15), parent=hc)
        O('stache', SPH_LO, hairm, loc=(0, -0.385, -0.1), scl=(0.12, 0.04, 0.035), parent=hc)
        O('glasses', m_arc(), eye_black, loc=(0, -0.38, 0.12), rot=(0, 0, 0), scl=(0.0, 0, 0), parent=hc)
    # bras
    arms = []
    for sx in (-1, 1):
        sh = E('shoulder', loc=(sx * 0.25, 0, 0.84), parent=sroot)
        O('arm', m_capsule(0.062, 0.34), shirt, parent=sh)
        O('hand', SPH_LO, skin, loc=(0, 0, -0.36), scl=0.075, parent=sh)
        arms.append(sh)
    legs = []
    for sx in (-1, 1):
        hp = E('hip', loc=(sx * 0.1, 0, 0.42), parent=sroot)
        O('leg', m_capsule(0.072, 0.32), pants, parent=hp)
        O('shoe', SPH_LO, shoes, loc=(0, -0.04, -0.345), scl=(0.085, 0.12, 0.065), parent=hp)
        legs.append(hp)
    CHARS[cid] = dict(root=root, sroot=sroot, neck=neck, hc=hc, eyes=eyes, pupils=pupils, brows=brows,
                      smile=smile, omouth=omouth, arms=arms, legs=legs, scale=s, cfg=cfg)

CHAR_CFG = {
    'leo':  dict(skin='#ffb98f', hair='spiky', hair_col='#ff7a1a', shirt='#e8322f', pants='#2c4fa3', shoes='#ffffff', star=True),
    'mia':  dict(skin='#ffc4a0', hair='long', hair_col='#8e4fe0', shirt='#ffd23f', pants='#ff6fae', shoes='#5a2d82'),
    'tom':  dict(skin='#c98b5e', hair='cap', hair_col='#2b1d14', cap_col='#1e88e5', shirt='#43c463', pants='#3b3b4f', shoes='#e53935'),
    'papy': dict(skin='#ffbe98', hair='bald', hair_col='#f4f4f4', shirt='#8d6e63', pants='#5d4037', shoes='#3e2723', scale=1.05),
    'zoe':  dict(skin='#8d5a3b', hair='afro', hair_col='#2a1a12', shirt='#ff7043', pants='#26a69a', shoes='#fff176'),
    'lina': dict(skin='#ffc9a6', hair='pigtails', hair_col='#ffcc33', shirt='#29b6f6', pants='#ffffff', shoes='#ef5350', scale=0.9),
    'max':  dict(skin='#f1c27d', hair='short', hair_col='#3e7bff', shirt='#ab47bc', pants='#263238', shoes='#ffca28'),
    'nina': dict(skin='#ffc2a0', hair='bun', hair_col='#ff4f8b', shirt='#66bb6a', pants='#5c6bc0', shoes='#ffffff'),
    'sam':  dict(skin='#e0ac69', hair='short', hair_col='#5d3a1a', shirt='#ffeb3b', pants='#1565c0', shoes='#212121'),
    'eva':  dict(skin='#ffc8a8', hair='long', hair_col='#6d3b1f', shirt='#00bfa5', pants='#37474f', shoes='#ffffff'),
    'kim':  dict(skin='#ffc4a0', hair='bun', hair_col='#222222', shirt='#ff5252', pants='#ffffff', shoes='#7e57c2', scale=0.92),
    'bob':  dict(skin='#c68642', hair='cap', hair_col='#111111', cap_col='#ff9800', shirt='#3949ab', pants='#8d6e63', shoes='#ffffff'),
}
for cid, cfg in CHAR_CFG.items():
    build_char(cid, cfg)

# ----------------------------------------------------------------- LE GÉANT
gbody = mat_noise('gbody', '#6f7680', '#8d949e', scale=0.25, rough=0.38, spec=0.5, bump=0.25, coat=0.25)
gbelly = mat_noise('gbelly', '#a3aab3', '#b8bec6', scale=0.3, rough=0.4, spec=0.5, coat=0.25)
ggreen = mat_noise('ggreen', '#4fbf3a', '#6fd84f', scale=0.18, rough=0.3, spec=0.55, coat=0.45)
gdark = mat('gdark', '#2f6b25', rough=0.4)
gmouth = mat('gmouth', '#4a1218', rough=0.35)
gtongue = mat('gtongue', '#e0607a', rough=0.35)
giris = mat('giris', '#ffb300', rough=0.15, spec=0.7, coat=1.0, emit='#ffb300', estr=0.0)
gstar = mat('gstar', '#ffd21a', rough=0.2, spec=0.7, coat=0.8, emit='#ffcf1a', estr=0.5)
gnail = mat('gnail', '#c9ced6', rough=0.3, coat=0.5)

G = {}
groot = E('giant_root')
G['root'] = groot
O('torso', SPH, gbody, loc=(0, 0, 10), scl=(8.6, 7.2, 11), parent=groot)
O('belly', SPH, gbelly, loc=(0, -3.4, 8.6), scl=(6.6, 4.6, 7.8), parent=groot)
O('chest', SPH, gbody, loc=(0, -1.0, 15.5), scl=(10.5, 6.8, 6.0), parent=groot)
for sx in (-1, 1):
    O('shoulderball', SPH, gbody, loc=(sx * 9.6, 0.4, 16.8), scl=5.0, parent=groot)
    # plaques sur le corps (aspect massif)
    O('plate', SPH, gbelly, loc=(sx * 5.5, -4.4, 15.8), scl=(3.2, 1.6, 2.4), parent=groot)
# jambes (pivot de hanche)
G['hips'] = []
for sx in (-1, 1):
    hp = E('ghip', loc=(sx * 4.6, -0.5, 2.0), parent=groot)
    O('thigh', m_capsule(3.6, 12.0), gbody, parent=hp)
    kn = E('gknee', loc=(0, 0, -11.0), parent=hp)
    O('shin', m_capsule(3.1, 11.0), gbody, parent=kn)
    O('foot', SPH, gbody, loc=(0, -2.2, -11.0), scl=(3.4, 5.2, 2.6), parent=kn)
    for k in (-1, 0, 1):
        O('toe', SPH_LO, gnail, loc=(k * 1.7, -7.0, -11.3), scl=(0.9, 0.9, 0.7), parent=kn)
    G['hips'].append((hp, kn))

# tête : pivot de cou + centre de tête (matrices calculées à la main)
headc = E('g_headc')
G['headc'] = headc
O('ghead', SPH, ggreen, loc=(0, 0, 0), scl=(8.6, 8.0, 8.1), parent=headc)
O('gchin', SPH, ggreen, loc=(0, -2.2, -4.6), scl=(6.4, 5.8, 4.4), parent=headc)
for sx in (-1, 1):
    O('gear', SPH, ggreen, loc=(sx * 8.4, 0.6, 0.2), scl=(1.5, 1.2, 2.4), parent=headc)
    O('gearin', SPH_LO, gdark, loc=(sx * 8.9, 0.1, 0.2), scl=(0.6, 0.6, 1.4), parent=headc)
    O('gcheek', SPH_LO, blush_m, loc=(sx * 5.3, -5.9, -2.2), scl=(1.6, 0.45, 0.95), parent=headc, shadow=False)
G['eyes'], G['lids'], G['brows'], G['lowlids'] = [], [], [], []
for sx in (-1, 1):
    ep = E('geye', loc=(sx * 3.15, -6.2, 0.9), parent=headc)
    O('gew', SPH, eye_white, scl=2.35, parent=ep)
    O('giris', SPH, giris, loc=(0, -1.92, 0), scl=(1.3, 0.55, 1.3), parent=ep)
    pup = O('gpup', SPH, eye_black, loc=(0, -2.42, 0), scl=(0.75, 0.1, 0.82), parent=ep)
    O('ghl', SPH_LO, eye_hl, loc=(0.55, -2.5, 0.6), scl=(0.32, 0.12, 0.32), parent=ep, shadow=False)
    G['eyes'].append((ep, pup))
    lp = E('glidp', loc=(sx * 3.15, -6.2, 0.9), parent=headc)
    O('glid', m_hemi(), ggreen, scl=2.72, parent=lp)
    O('glash', m_arc(), gdark, loc=(0, 1.15, 2.55), rot=(-math.pi / 2, 0, 0), scl=(1.5, 1.5, 0.9), parent=lp)
    G['lids'].append(lp)
    llp = E('glowp', loc=(sx * 3.15, -6.2, 0.9), parent=headc)
    O('glow', m_hemi(), ggreen, rot=(math.pi, 0, 0), scl=2.58, parent=llp)
    G['lowlids'].append(llp)
    bw = O('gbrow', SPH, gdark, loc=(sx * 3.2, -6.95, 4.0), scl=(2.0, 0.6, 0.48), parent=headc)
    G['brows'].append(bw)
G['smile'] = O('gsmile', m_arc(), gmouth, loc=(0, -7.55, -1.2), scl=(2.2, 2.2, 1.4), parent=headc)
G['omouth'] = O('gomouth', SPH, gmouth, loc=(0, -7.3, -3.6), scl=(2.4, 0.9, 0.01), parent=headc)
G['tongue'] = O('gtongue', SPH_LO, gtongue, loc=(0, -7.4, -4.6), scl=(1.4, 0.6, 0.01), parent=headc)
G['star'] = O('gstar', m_star(), gstar, loc=(0, -6.85, 4.9), rot=(-0.65, 0, 0), scl=1.25, parent=headc)

# bras (segments posés en coordonnées monde par IK)
CAP_UP = m_capsule(3.1, 17.5)
CAP_FO = m_capsule(2.8, 17.0)
G['arm'] = {}
for side in (-1, 1):
    up = O('gup', CAP_UP, gbody)
    fo = O('gfo', CAP_FO, gbody)
    el = O('gelb', SPH, gbody, scl=3.0)
    hand = E('ghand')
    O('palm', SPH, gbody, loc=(0, 2.8, 0), scl=(3.4, 3.6, 1.55), parent=hand)
    O('palmin', SPH, gbelly, loc=(0, 2.9, 0.45), scl=(2.7, 2.8, 1.25), parent=hand)
    fingers = []
    for k, fx in enumerate((-2.1, -0.7, 0.7, 2.1)):
        fp = E('gfp', loc=(fx, 5.4, 0), parent=hand)
        L = 4.2 if k in (1, 2) else 3.7
        O('gfinger', m_capsule(0.92, L), gbody, parent=fp)
        fingers.append(fp)
    tp = E('gtp', loc=(-side * 2.9, 2.2, 0.3), parent=hand)
    O('gthumb', m_capsule(1.0, 3.6), gbody, parent=tp)
    G['arm'][side] = dict(up=up, fo=fo, el=el, hand=hand, fingers=fingers, thumb=tp)

# ----------------------------------------------------------------- optimisation : fusion des décors statiques
def _descendants(ob):
    out = []
    for c in ob.children:
        out.append(c)
        out.extend(_descendants(c))
    return out

def merge_objects(objs, name, ref=None):
    """Fusionne des objets maillés (modificateurs appliqués) en un seul, dans le repère de ref."""
    dg = bpy.context.evaluated_depsgraph_get()
    inv = ref.matrix_world.inverted() if ref is not None else Matrix.Identity(4)
    bm = bmesh.new()
    mats = []
    for ob in objs:
        if ob.type != 'MESH':
            continue
        ev = ob.evaluated_get(dg)
        tmp = bpy.data.meshes.new_from_object(ev)
        mt = ob.material_slots[0].material if ob.material_slots else None
        if mt not in mats:
            mats.append(mt)
        mi = mats.index(mt)
        tmp.transform(inv @ ob.matrix_world)
        for poly in tmp.polygons:
            poly.material_index = mi
        bm.from_mesh(tmp)
        bpy.data.meshes.remove(tmp)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for mt in mats:
        me.materials.append(mt)
    me.use_auto_smooth = True
    me.auto_smooth_angle = 0.6
    nob = bpy.data.objects.new(name, me)
    COLL.objects.link(nob)
    if ref is not None:
        nob.parent = ref
    for ob in objs:
        bpy.data.objects.remove(ob, do_unlink=True)
    return nob

bpy.context.view_layer.update()
for root, _ in HOUSES:
    merge_objects(_descendants(root), 'house_m', root)
for root, _ in TREES:
    merge_objects(_descendants(root), 'tree_m', root)
for root, _, _ in CLOUDS:
    shadowless = _descendants(root)
    m_ = merge_objects(shadowless, 'cloud_m', root)
    m_.visible_shadow = False
statics = [ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
           and ob.name.split('.')[0] in ('bush', 'pole', 'bulb', 'walk', 'hill', 'road')]
merge_objects(statics, 'static_m')
shadowless = [ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
              and ob.name.split('.')[0] in ('flower', 'dash')]
merge_objects(shadowless, 'static_ns').visible_shadow = False
print('OBJETS APRES FUSION :', len(COLL.objects))

# ================================================================= ANIMATION
# ----- trajectoires des habitants : (t, x, y)
LEO_START = (0.4, -11.0)
LEO_STOP1 = (0.4, -5.5)
LEO_STOP2 = (0.4, 8.0)

PATHS = {
    'leo':  [(0, 0.4, -11.0), (5.0, 0.4, -5.5), (30.6, 0.4, -5.5), (41.2, 0.4, 8.0)],
    'mia':  [(0, -2.0, 1.0), (5.1, -2.0, -6.0), (34.0, -2.0, -6.0), (36.0, -1.3, 0.5), (50.3, -1.3, 0.5),
             (54.4, -1.0, -13.0), (57.0, -12.5, -13.0), (62.0, -40, -13.0)],
    'tom':  [(0, 2.3, -14.0), (5.2, 2.3, -7.6), (34.2, 2.3, -7.6), (36.3, 1.6, 0.0), (50.9, 1.6, 0.0),
             (52.6, 4.0, 6.2), (55.5, 16.0, 6.2), (62.0, 40, 6.2)],
    'papy': [(0, -4.2, -2.0), (5.0, -1.4, -2.0), (49.6, -1.4, -2.0), (51.6, -4.0, -3.2), (57.0, -15.0, -3.2), (66, -40, -3.2)],
    'zoe':  [(0, -1.0, 0.5), (5.0, -2.4, 4.6), (50.2, -2.4, 4.6), (55.5, -0.6, -15.0), (58.0, -0.6, -24.0), (66, -0.6, -60)],
    'lina': [(0, 5.0, 9.0), (5.3, 1.8, 5.0), (50.0, 1.8, 5.0), (52.5, 4.5, 1.5), (56.0, 15, 1.5), (62, 40, 1.5)],
    'max':  [(0, -2.6, 16.0), (5.2, -2.0, 10.5), (49.8, -2.0, 10.5), (51.8, -4.6, 6.2), (55.0, -16, 6.2), (62, -40, 6.2)],
    'nina': [(0, 3.6, -1.0), (5.1, 3.6, 3.5), (50.6, 3.6, 3.5), (52.2, 4.6, -3.2), (55.6, 16, -3.2), (62, 40, -3.2)],
    'sam':  [(0, 1.0, 22.0), (5.4, 1.4, 16.0), (50.2, 1.4, 16.0), (52.3, 4.6, 15.7), (55.5, 16, 15.7), (62, 40, 15.7)],
    'eva':  [(0, -4.4, 12.0), (5.2, -4.2, 18.0), (50.4, -4.2, 18.0), (52.0, -5.0, 15.7), (55.4, -16, 15.7), (62, -40, 15.7)],
    'kim':  [(0, 4.2, -12.0), (5.3, 4.4, -1.5), (50.1, 4.4, -1.5), (51.6, 3.2, -12.75), (54.4, 16, -12.75), (62, 40, -12.75)],
    'bob':  [(0, -3.8, -16.0), (5.0, -3.8, -10.5), (50.5, -3.8, -10.5), (52.5, -0.8, -22.0), (56.0, -0.8, -38.0), (66, -0.8, -70)],
}

def path_eval(p, t):
    """Retourne (pos2d, vitesse2d, distance parcourue)."""
    if t <= p[0][0]:
        return Vector((p[0][1], p[0][2])), Vector((0, 0)), 0.0
    dist = 0.0
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if t < t1:
            u = (t - t0) / (t1 - t0)
            pos = Vector((lerp(x0, x1, u), lerp(y0, y1, u)))
            vel = Vector(((x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)))
            return pos, vel, dist + seg_len * u
        dist += seg_len
    return Vector((p[-1][1], p[-1][2])), Vector((0, 0)), dist

def last_move_heading(p, t):
    h = 0.0
    found = False
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        if t0 > t:
            break
        if math.hypot(x1 - x0, y1 - y0) > 1e-3:
            h = math.atan2(x1 - x0, -(y1 - y0))
            found = True
    return h if found else None

def stop_time(p, t):
    """Instant où le personnage s'est arrêté (début du segment immobile courant)."""
    ts = 0.0
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        if t0 > t:
            break
        if math.hypot(x1 - x0, y1 - y0) > 1e-3:
            ts = t1
    return ts

# ----- expressions : (t, nom)
EXPR = {
    'leo': [(0, 'happy'), (4.9, 'surprised'), (8.6, 'amazed'), (28.0, 'curious'), (30.6, 'determined'),
            (38.0, 'surprised'), (43.6, 'scared'), (49.0, 'determined'), (58.4, 'surprised'), (63.2, 'scared'),
            (64.8, 'amazed'), (67.8, 'happy'), (73.6, 'joy'), (75.6, 'surprised')],
    '_default': [(0, 'happy'), (4.95, 'surprised'), (9.0, 'amazed'), (36.0, 'scared'), (38.0, 'surprised'),
                 (43.6, 'scared')],
}
EXPR['mia'] = [(0, 'happy'), (4.95, 'surprised'), (9.0, 'amazed'), (34.0, 'scared'), (43.6, 'scared')]
EXPR['tom'] = [(0, 'happy'), (4.95, 'surprised'), (9.0, 'amazed'), (34.0, 'scared'), (43.6, 'scared')]

EXP_PARAMS = {
    # yeux, pupille, sourcils(haut), angle sourcils, sourire, bouche O
    'happy':      (1.0, 1.0, 0.00, 0.0, 1.0, 0.0),
    'surprised':  (1.28, 0.75, 0.07, 0.0, 0.0, 1.0),
    'amazed':     (1.2, 0.9, 0.05, 0.0, 0.0, 0.6),
    'scared':     (1.3, 0.62, 0.05, 0.4, 0.0, 0.85),
    'curious':    (1.1, 1.0, 0.03, -0.15, 0.4, 0.0),
    'determined': (0.95, 1.0, -0.02, -0.35, 0.25, 0.0),
    'joy':        (1.1, 1.05, 0.06, 0.1, 1.5, 0.0),
}

def expr_at(cid, t):
    tl = EXPR.get(cid, EXPR['_default'])
    cur, prev, tc = tl[0][1], tl[0][1], 0.0
    for tt, name in tl:
        if t >= tt:
            prev, cur, tc = cur, name, tt
    k = sstep(tc, tc + 0.25, t)
    a, b = EXP_PARAMS[prev], EXP_PARAMS[cur]
    return [lerp(a[i], b[i], k) for i in range(6)]

# ----- regard : (t0, t1, cible)
def look_target(cid, t):
    gh = giant_head_world(t)
    if cid == 'leo':
        if t >= 75.7: return Vector((-250, 45, 40))
        if t < 4.9: return None
        if t < 30.6: return gh
        if t < 41.2: return gh
        return gh
    # les autres
    if t < 4.95: return None
    if 34.0 <= t < 37.6 and cid in ('mia', 'tom'):
        return char_pos('leo', t) + Vector((0, 0, 1.0))
    return gh

ARMS = {
    'mia': [(35.2, 38.2, 'stop')],
    'tom': [(35.4, 38.0, 'stop')],
    'leo': [(73.8, 75.4, 'cheer'), (66.5, 69.5, 'reach')],
}

def arm_mode(cid, t):
    for t0, t1, m in ARMS.get(cid, []):
        if t0 <= t < t1:
            return m, sstep(t0, t0 + 0.3, t) * (1 - sstep(t1 - 0.3, t1, t))
    return None, 0.0

# ----- LE GÉANT : état en fonction du temps
GP0 = Vector((82, -140, 70))
GP1 = Vector((0, 48, 26))
GP2 = Vector((0, 40, 19))       # descend pour tendre la main
GP3 = Vector((0, 42, 22))       # soulève Léo

GPM = Vector((27.6, -18.4, 40.0))   # au-dessus des habitants à t=5.0 (ombre sur la rue)
GVM = Vector((-5.0, 11.0, -2.5))

def _herm(p0, v0, p1, v1, t0, t1, t):
    h = t1 - t0
    s_ = clamp((t - t0) / h)
    s2, s3 = s_ * s_, s_ * s_ * s_
    return (p0 * (2 * s3 - 3 * s2 + 1) + v0 * h * (s3 - 2 * s2 + s_)
            + p1 * (-2 * s3 + 3 * s2) + v1 * h * (s3 - s2))

def hermite_path(t):
    if t < 5.0:
        return _herm(GP0, Vector((0, 0, 0)), GPM, GVM, 1.6, 5.0, t)
    return _herm(GPM, GVM, GP1, Vector((0, 0, 0)), 5.0, 8.2, t)

def giant_root_state(t):
    """position, (tangage, lacet, roulis)."""
    pitch, yaw, roll = 0.0, 0.0, 0.0
    bob = 0.9 * math.sin(t * 0.8)
    if t < 8.2:
        pos = hermite_path(t)
        u = clamp((t - 1.6) / 6.6)
        pitch = 0.18 * (1 - u)
        roll = 0.05 * math.sin(t * 0.7)
    elif t < 64.6:
        pos = GP1.copy()
    elif t < 71.6:
        u = sm5((t - 64.6) / 3.6)
        pos = vlerp(GP1, GP2, u)
        pitch = 0.32 * u
    else:
        u = sm5((t - 71.6) / 3.4)
        pos = vlerp(GP2, GP3, u)
        pitch = lerp(0.32, 0.12, u)
    pos = pos + Vector((0, 0, bob * (1 - sstep(64.6, 66, t) * 0.7)))
    yaw += 0.03 * math.sin(t * 0.5)
    # réveil : étirement
    st = sstep(46.8, 48.0, t) * (1 - sstep(49.0, 50.5, t))
    pitch -= 0.08 * st
    # tremblement / secousse au réveil
    if 38.4 < t < 39.0:
        roll += 0.01 * math.sin(t * 40)
    return pos, (pitch, yaw, roll)

def root_matrix(t):
    pos, (p, y, r) = giant_root_state(t)
    return Matrix.Translation(pos) @ Euler((p, r, y), 'XYZ').to_matrix().to_4x4()

NECK_LOCAL = Vector((0, -0.6, 20.2))
HEAD_OFF = Vector((0, -0.4, 8.6))

def head_angles(t):
    """tangage (+ = vers le bas), lacet, roulis de la tête (relatifs au corps)."""
    # sommeil
    pitch, yaw, roll = 0.32, 0.0, 0.14
    breath = 0.02 * math.sin(t * 1.3)
    pitch += breath
    # petit mouvement à 40s
    pitch += 0.05 * sstep(39.8, 40.4, t) * (1 - sstep(40.6, 41.4, t))
    roll -= 0.06 * sstep(39.8, 40.4, t) * (1 - sstep(40.6, 41.4, t))
    # réveil : la tête se relève
    w = sstep(44.2, 46.5, t)
    pitch = lerp(pitch, 0.02, w)
    roll = lerp(roll, 0.0, w)
    # regarde autour (S5)
    la = sstep(48.5, 49.5, t) * (1 - sstep(56.5, 58.0, t))
    yaw += la * (0.35 * math.sin((t - 48.5) * 0.9))
    pitch += la * 0.12 * math.sin((t - 48.5) * 0.6 + 1)
    # se tourne vers Léo (S6+)
    k = sstep(58.2, 60.6, t)
    if k > 0:
        tgt_p, tgt_y = aim_head_at(t, char_pos('leo', t) + Vector((0, 0, 1.0)))
        pitch = lerp(pitch, tgt_p, k)
        yaw = lerp(yaw, tgt_y, k)
        roll = lerp(roll, 0.0, k) + 0.05 * sstep(66, 68, t)   # tête penchée tendre
    return pitch, yaw, roll

def aim_head_at(t, P):
    M = root_matrix(t)
    neck_w = M @ NECK_LOCAL
    inv = M.to_3x3().inverted()
    d = inv @ (P - neck_w)
    yaw = math.atan2(d.x, -d.y)
    pitch = math.atan2(-d.z, math.hypot(d.x, d.y))
    return clamp(pitch, -0.5, 0.95), clamp(yaw, -0.9, 0.9)

def head_matrix(t):
    M = root_matrix(t)
    p, y, r = head_angles(t)
    Mn = Matrix.Translation(NECK_LOCAL) @ Euler((p, r, y), 'XYZ').to_matrix().to_4x4()
    return M @ Mn @ Matrix.Translation(HEAD_OFF)

def giant_head_world(t):
    return head_matrix(t).to_translation()

def giant_eye_world(t, side=1):
    return head_matrix(t) @ Vector((side * 3.15, -6.2 - 2.4, 0.9))

def lid_angle(t):
    """Angle de la paupière supérieure : ~95° fermée, -40° ouverte."""
    closed, opened = 1.55, -1.25
    a = closed
    # papillonnement
    for tc, dur, amt in ((41.2, 0.5, 0.35), (42.2, 0.35, 0.5), (42.8, 0.4, 0.6)):
        a -= amt * math.sin(math.pi * clamp((t - tc) / dur)) if tc < t < tc + dur else 0.0
    o = sm5((t - 43.9) / 1.2)
    a = lerp(a, opened, o)
    # clignements une fois réveillé
    for tb in (52.3, 56.0, 63.6, 69.0, 77.2):
        if tb < t < tb + 0.28:
            a = lerp(a, closed, math.sin(math.pi * (t - tb) / 0.28))
    # plissement des yeux en souriant
    a = lerp(a, 0.25, sstep(73.8, 74.6, t) * 0.6)
    return a

def low_lid_angle(t):
    return lerp(0.55, 1.0, sm5((t - 43.9) / 1.2))

def giant_face(t):
    """sourire, bouche ouverte, sourcils, pupille, éclat de l'étoile."""
    smile = 0.25
    smile = lerp(smile, 0.0, sstep(44, 45, t))           # réveil neutre
    yawn = sstep(46.6, 47.6, t) * (1 - sstep(49.2, 50.4, t))  # bâillement / grondement
    smile = lerp(smile, 1.0, sstep(66.2, 68.0, t))
    smile = lerp(smile, 1.25, sstep(73.6, 74.4, t))
    brow = 0.0 + 0.9 * sstep(43.9, 45.0, t) - 0.7 * sstep(58.5, 60.5, t) + 0.9 * sstep(65, 67, t)
    pupil = 1.0
    pupil = lerp(pupil, 0.6, sstep(61.0, 62.0, t))
    pupil = lerp(pupil, 1.25, sstep(64.8, 66.0, t))
    glow = 0.5 + 30.0 * sstep(73.6, 74.8, t) * (0.85 + 0.15 * math.sin(t * 9))
    glow = lerp(glow, 10.0, sstep(75.8, 77.0, t))
    return smile, yawn, brow, pupil, glow

def gaze(t):
    """Rotation des yeux (lacet, tangage)."""
    yw, pt = 0.0, 0.0
    if 45 < t < 58:
        yw = 0.35 * math.sin((t - 45) * 1.7) * sstep(45, 46, t)
        pt = 0.12 * math.sin((t - 45) * 1.1)
    if t > 58.6:
        k = sstep(58.6, 59.6, t)
        yw, pt = lerp(yw, 0.0, k), lerp(pt, 0.08, k)
    return yw, pt

# ---- mains du géant : poignet, direction des doigts F, normale de paume N, flexion
SHOULDER_L = {-1: Vector((-9.8, 0.4, 17.2)), 1: Vector((9.8, 0.4, 17.2))}

def palm_point(t):
    """Point de la paume droite où se tient Léo (monde)."""
    Mh = hand_matrix(t, 1)
    return Mh @ Vector((0, 2.8, 1.6))

def hand_target(t, side):
    M = root_matrix(t)
    rest_local = Vector((side * 13.0, -3.5, -6.0))
    wrist = M @ rest_local
    F = (M.to_3x3() @ Vector((side * 0.25, -0.2, -1))).normalized()
    N = (M.to_3x3() @ Vector((-side, 0, 0))).normalized()
    curl = 0.25
    # sommeil : léger balancement
    wrist = wrist + Vector((0, 0.6 * math.sin(t * 0.8 + side), 0))
    # tic des doigts à 38.5s (main droite)
    if side == 1:
        curl += 0.7 * math.sin(math.pi * clamp((t - 38.2) / 0.5)) if 38.2 < t < 38.7 else 0
        curl += 0.5 * math.sin(math.pi * clamp((t - 38.9) / 0.35)) if 38.9 < t < 39.25 else 0
    # étirement au réveil
    st = sstep(46.8, 48.0, t) * (1 - sstep(49.0, 50.5, t))
    if st > 0:
        up = M @ Vector((side * 24.0, -6.0, 24.0))
        wrist = wrist.lerp(up, st)
        F = F.lerp((M.to_3x3() @ Vector((side, 0, 0.6))).normalized(), st).normalized()
        curl = lerp(curl, -0.1, st)
    if side == 1 and t > 63.8:
        # tendre la main vers Léo : paume vers le ciel, doigts vers Léo
        palm_ground_wrist = Vector((0.7, 18.6, 1.65))
        Fg, Ng = Vector((0, -1, 0)), Vector((0, 0, 1))
        k = sm5((t - 64.4) / 4.2)
        mid = M @ Vector((14.0, -10.0, 0.0))
        if k < 0.5:
            w = mid.lerp(wrist, 1 - k * 2) if False else wrist.lerp(mid, k * 2)
        else:
            w = mid.lerp(palm_ground_wrist, (k - 0.5) * 2)
        wrist = w
        F = F.lerp(Fg, sstep(0.2, 0.8, k)).normalized()
        N = N.lerp(Ng, sstep(0.2, 0.8, k)).normalized()
        curl = lerp(curl, 0.15, k)
        # soulèvement (S7)
        lu = sm5((t - 71.6) / 3.2)
        if lu > 0:
            up = Vector((4.5, 20.5, 39.5))
            ctrl = Vector((3.0, 16.0, 18.0))
            a = palm_ground_wrist.lerp(ctrl, lu)
            b = ctrl.lerp(up, lu)
            wrist = a.lerp(b, lu)
            F = Vector((0, -1, 0)).lerp(Vector((-0.25, -1, 0.05)), lu).normalized()
            N = Vector((0, 0, 1))
        curl = lerp(curl, 0.35, sstep(74.0, 75.0, t))
    return wrist, F, N, curl

def hand_matrix(t, side):
    wrist, F, N, curl = hand_target(t, side)
    N = (N - F * F.dot(N)).normalized()
    X = F.cross(N).normalized()
    m = Matrix((X, F, N)).transposed().to_4x4()
    m.translation = wrist
    return m

def ik2(S, T, a, b, pole):
    d = (T - S)
    dist = d.length
    dn = d.normalized()
    if dist >= (a + b) * 0.999:
        k = dist / (a + b)
        E_ = S + dn * a * k
        return E_, k
    cosA = clamp((a * a + dist * dist - b * b) / (2 * a * dist), -1, 1)
    sinA = math.sqrt(1 - cosA * cosA)
    perp = (pole - dn * pole.dot(dn))
    if perp.length < 1e-6:
        perp = Vector((0, 0, 1))
    perp.normalize()
    E_ = S + dn * (a * cosA) + perp * (a * sinA)
    return E_, 1.0

def seg_matrix(P1, P2, L, r_scale=1.0):
    d = P2 - P1
    q = d.normalized().to_track_quat('-Z', 'Y')
    return Matrix.Translation(P1) @ q.to_matrix().to_4x4() @ Matrix.Diagonal((r_scale, r_scale, d.length / L, 1))

# ---------------------------------------------------------------- positions habitants
def char_pos(cid, t):
    if cid == 'leo' and t >= 70.0:
        # saut sur la main puis transport
        p_hand = palm_point(t)
        if t < 70.6:
            u = (t - 70.0) / 0.6
            a = Vector((0.4, 8.0, 0.0))
            fing = Vector((0.6, 10.6, 2.45))
            p = a.lerp(fing, u)
            p.z += 1.2 * math.sin(math.pi * u)
            return p
        if t < 71.6:
            u = sstep(70.6, 71.6, t)
            fing = Vector((0.6, 10.6, 2.45))
            return fing.lerp(palm_point(71.6), u)
        return p_hand
    pos, vel, dist = path_eval(PATHS[cid], t)
    return Vector((pos.x, pos.y, 0.0))

# ---------------------------------------------------------------- mise à jour : personnages
def set_char(cid, t):
    c = CHARS[cid]
    p = PATHS[cid]
    pos2, vel, dist = path_eval(p, t)
    speed = vel.length
    pos = char_pos(cid, t)
    run = speed > 2.4
    moving = speed > 0.05
    if cid == 'leo' and 70.0 <= t < 71.6:
        moving, run, speed = True, False, 2.0
        dist = (t - 70.0) * 2.0 + 40.0
    # orientation
    tgt = look_target(cid, t)
    if moving:
        # moyenne de la vitesse autour de t (virages doux)
        acc = Vector((0, 0))
        for dt in (-0.2, -0.1, 0, 0.1, 0.2):
            acc += path_eval(p, t + dt)[1]
        if cid == 'leo' and t >= 70:
            acc = Vector((0, 1))
        heading = math.atan2(acc.x, -acc.y) if acc.length > 1e-3 else 0.0
    else:
        hm = last_move_heading(p, t)
        if hm is None:
            hm = 0.0
        if tgt is not None:
            d = tgt - pos
            ht = math.atan2(d.x, -d.y)
            heading = alerp(hm, ht, sstep(stop_time(p, t), stop_time(p, t) + 0.8, t))
        else:
            heading = hm
    if cid == 'leo' and t >= 71.6:
        d = giant_head_world(t) - pos
        heading = math.atan2(d.x, -d.y)
        heading = alerp(heading, math.atan2(-1, -0.15), sstep(75.7, 76.6, t))
    # cycle de marche
    stride = 1.5 if run else 0.85
    phase = dist / stride * 2 * math.pi
    amp_leg = (0.95 if run else 0.55) if moving else 0.0
    amp_arm = (1.1 if run else 0.55) if moving else 0.0
    bob = (0.07 if run else 0.03) * abs(math.sin(phase)) if moving else 0.0
    lean = 0.28 if run else (0.05 if moving else 0.0)
    breathe = 1.0 + 0.012 * math.sin(t * 2.4 + HSEED(cid) % 7)
    c['root'].location = pos + Vector((0, 0, bob))
    c['root'].rotation_euler = (0, 0, heading)
    c['sroot'].rotation_euler = (lean, 0, 0)
    s = c['scale']
    c['sroot'].scale = (s, s, s * breathe)
    for i, hp in enumerate(c['legs']):
        sg = 1 if i == 0 else -1
        hp.rotation_euler = (sg * amp_leg * math.sin(phase), 0, 0)
    mode, mk = arm_mode(cid, t)
    for i, sh in enumerate(c['arms']):
        sg = 1 if i == 0 else -1          # i=0 : bras gauche (x<0)
        out = 0.18
        rx = -sg * amp_arm * math.sin(phase)
        ry = sg * out
        if run and expr_at(cid, t)[5] > 0.5 and t > 43:
            # panique : bras en l'air
            rx = lerp(rx, -2.6 + 0.35 * math.sin(t * 14 + i * 2), 0.85)
            ry = sg * 0.45
        if mode == 'stop':
            rx = lerp(rx, -1.5 + 0.15 * math.sin(t * 11 + i), mk)
            ry = lerp(ry, sg * 0.25, mk)
        elif mode == 'cheer':
            rx = lerp(rx, -2.8 + 0.25 * math.sin(t * 9 + i * 1.5), mk)
            ry = lerp(ry, sg * 0.5, mk)
        elif mode == 'reach' and i == 1:
            rx = lerp(rx, -1.25, mk)
        if not moving and mode is None:
            rx += 0.04 * math.sin(t * 1.7 + i)
        sh.rotation_euler = (rx, ry, 0)
    # tête
    hy, hpitch = 0.0, 0.0
    if tgt is not None:
        hw = pos + Vector((0, 0, 1.3 * s))
        d = tgt - hw
        hy = wrap(math.atan2(d.x, -d.y) - heading)
        hpitch = -math.atan2(d.z, math.hypot(d.x, d.y))
        hy = clamp(hy, -1.1, 1.1)
        hpitch = clamp(hpitch, -0.75, 0.5)
        k = sstep(4.9, 5.6, t) if t < 8 else 1.0
        hy *= k
        hpitch *= k
    if run:
        # en courant : regarde un peu derrière soi de temps en temps
        hy += 0.5 * math.sin(t * 2.2 + len(cid)) * sstep(50, 51, t)
        hpitch = lerp(hpitch, -0.1, 0.7)
    # petit hochement en marchant
    hpitch += 0.03 * math.sin(phase * 2) if moving else 0
    c['neck'].rotation_euler = (hpitch, 0, hy)
    # expression
    es, ps, br, ba, sm, om = expr_at(cid, t)
    if expr_at(cid, t)[0] > 1.25:   # tremblement de peur
        es += 0.02 * math.sin(t * 30)
    blink = 1.0
    bp = 3.1 + (HSEED(cid) % 13) * 0.17
    ph = (t + (HSEED(cid) % 17) * 0.23) % bp
    if ph < 0.13 and es < 1.2:
        blink = max(0.08, abs(ph - 0.065) / 0.065)
    for i, ep in enumerate(c['eyes']):
        ep.scale = (es, es, es * blink)
        c['pupils'][i].scale = (0.065 * ps, 0.035, 0.075 * ps)
        # regard vers la cible (léger)
        ep.rotation_euler = (clamp(hpitch * 0.0, -0.3, 0.3), 0, 0)
    for i, b in enumerate(c['brows']):
        sg = -1 if i == 0 else 1
        b.location.z = 0.19 + br
        b.rotation_euler = (0, sg * ba, 0)
    c['smile'].scale = (0.085, 0.085, 0.085 * clamp(sm, 0.01, 2.0)) if sm > 0.02 else (0, 0, 0)
    c['omouth'].scale = (0.05 * (0.8 + 0.2 * om), 0.03, 0.065 * om) if om > 0.02 else (0, 0, 0)
    c['smile'].hide_render = sm <= 0.02
    c['omouth'].hide_render = om <= 0.02
    return dict(phase=phase, moving=moving, run=run, pos=pos)

# ---------------------------------------------------------------- mise à jour : géant
def set_giant(t):
    M = root_matrix(t)
    pos, (p, y, r) = giant_root_state(t)
    groot.matrix_world = M
    # respiration
    br = 1.0 + 0.025 * math.sin(t * 1.3)
    groot.scale = (1.0, 1.0 * br, 1.0)
    # jambes ballantes
    for i, (hp, kn) in enumerate(G['hips']):
        sg = 1 if i == 0 else -1
        sway = 0.06 * math.sin(t * 0.8 + i)
        fold = 0.35 * sstep(64.6, 67.5, t) * (1 - sstep(71.6, 74, t) * 0.5)
        hp.rotation_euler = (0.75 + sway + fold, 0, sg * 0.08)
        kn.rotation_euler = (-1.05 - 0.4 * fold + 0.05 * math.sin(t * 0.8 + 1 + i), 0, 0)
    Mh = head_matrix(t)
    headc.matrix_world = Mh
    smile, yawn, brow, pupil, glow = giant_face(t)
    la = lid_angle(t)
    for lp in G['lids']:
        lp.rotation_euler = (la, 0, 0)
    ll = low_lid_angle(t)
    for lp in G['lowlids']:
        lp.rotation_euler = (ll, 0, 0)
    gy, gpt = gaze(t)
    for i, (ep, pup) in enumerate(G['eyes']):
        conv = 0.22 * (1 if i == 0 else -1)
        ep.rotation_euler = (gpt, 0, gy + conv)
        pup.scale = (0.75 * pupil, 0.1, 0.82 * pupil)
    for i, b in enumerate(G['brows']):
        sg = -1 if i == 0 else 1
        b.location.z = 4.0 + 0.6 * brow
        b.rotation_euler = (0, sg * (0.15 - 0.25 * clamp(brow, -1, 1)), 0)
    G['smile'].scale = (2.2 + 0.4 * smile, 2.2, 1.4 * max(0.05, smile)) if smile > 0.02 else (0, 0, 0)
    G['smile'].hide_render = smile <= 0.02
    G['omouth'].scale = (2.4, 0.9, 2.6 * yawn + 0.01)
    G['omouth'].hide_render = yawn < 0.02
    G['tongue'].scale = (1.4, 0.6, 0.7 * yawn + 0.01)
    G['tongue'].hide_render = yawn < 0.02
    setin(principled(gstar), 'Emission Strength', glow)
    setin(principled(star_m), 'Emission Strength', 0.4 + 28.0 * sstep(73.6, 74.8, t) * (0.85 + 0.15 * math.sin(t * 9 + 1)))
    setin(principled(giris), 'Emission Strength', 1.5 * sstep(43.9, 45, t) * (1 - sstep(64, 66, t)) + 0.3)
    # bras
    for side in (-1, 1):
        A = G['arm'][side]
        S = M @ SHOULDER_L[side]
        wrist, F, N, curl = hand_target(t, side)
        pole = (M.to_3x3() @ Vector((side * 1.0, 0.8, -0.2)))
        if side == 1 and t > 64:
            pole = Vector((1.0, 0.6, 0.5))
        Eb, k = ik2(S, wrist, 17.0 * 0.92, 16.5 * 0.92, pole)
        A['up'].matrix_world = seg_matrix(S, Eb, 17.5)
        A['fo'].matrix_world = seg_matrix(Eb, wrist, 17.0)
        A['el'].location = Eb
        Mh2 = hand_matrix(t, side)
        A['hand'].matrix_world = Mh2
        for j, fp in enumerate(A['fingers']):
            fp.rotation_euler = (math.pi / 2 + curl * (1.0 + 0.15 * j), 0, 0)
        A['thumb'].rotation_euler = (math.pi / 2 + curl * 0.5, 0, side * 0.6)

# ---------------------------------------------------------------- environnement animé
HOUSE_BASE = {id(r): (r.location.copy(), r.rotation_euler.copy()) for r, _ in HOUSES}

def quake(t):
    a = 0.0
    a += 0.6 * math.sin(math.pi * clamp((t - 43.6) / 0.9)) if 43.6 < t < 44.5 else 0
    a += sstep(46.4, 47.2, t) * (1 - sstep(56.5, 58.0, t)) * (0.85 + 0.15 * math.sin(t * 3))
    a += 0.7 * math.sin(math.pi * clamp((t - 68.4) / 0.9)) if 68.4 < t < 69.3 else 0
    a += 0.3 * math.sin(math.pi * clamp((t - 38.3) / 0.5)) if 38.3 < t < 38.8 else 0
    return a

def set_env(t):
    q = quake(t)
    for r, sd in HOUSES:
        loc, rot = HOUSE_BASE[id(r)]
        r.rotation_euler = (rot.x + q * 0.035 * noise1(t * 1.3, sd), rot.y + q * 0.035 * noise1(t * 1.1, sd + 3),
                            rot.z + q * 0.01 * noise1(t, sd + 7))
        r.location = (loc.x, loc.y, loc.z + q * 0.05 * abs(noise1(t * 2, sd)))
    for r, sd in TREES:
        r.rotation_euler = (0.02 * math.sin(t * 0.9 + sd) + q * 0.06 * noise1(t, sd), q * 0.05 * noise1(t, sd + 1), 0)
    for r, c, sp in CLOUDS:
        r.location = (c.x + sp * t, c.y, c.z + 0.6 * math.sin(t * 0.2 + c.x))
    # crépuscule à la fin
    dusk = sstep(75.2, 77.2, t)
    set_sky(dusk)
    sun_data.energy = lerp(4.2, 2.2, dusk)
    sun_data.color = tuple(lerp(a, b, dusk) for a, b in zip((1.0, 0.95, 0.86), (1.0, 0.55, 0.35)))
    fill_d.energy = lerp(1.1, 0.5, dusk)
    SC.view_settings.exposure = lerp(0.35, 0.15, dusk)
    # géants lointains
    for root, eyes, xy, s, te in FAR:
        rise = sm5((t - 75.3) / 2.0)
        root.location = (xy.x, xy.y, lerp(-120, 34 * s, rise))
        op = sm5((t - te) / 0.5)
        for e in eyes:
            e.scale = (1.5 * s, 3.2 * s, max(0.001, 2.6 * s * op))
            e.hide_render = op < 0.01

# ---------------------------------------------------------------- CAMÉRA
cam_data = bpy.data.cameras.new('Cam')
cam_data.sensor_fit = 'VERTICAL'
cam_data.sensor_height = 36.0
cam_data.clip_start = 0.1
cam_data.clip_end = 2000
cam = bpy.data.objects.new('Cam', cam_data)
COLL.objects.link(cam)
SC.camera = cam

def head_of(cid, t, dz=0.0):
    return char_pos(cid, t) + Vector((0, 0, 1.3 * CHARS[cid]['scale'] + dz))

def shot(t):
    """Retourne (position, cible, focale, tremblement, ouverture DOF ou None)."""
    L = char_pos('leo', t)
    gh = giant_head_world(t)
    # ---------- S1
    if t < 3.6:
        u = sm5(t / 3.6)
        loc = vlerp((7, -70, 34), (2.5, -24, 7), u)
        tgt = vlerp((0, -4, 0), (0, -6, 2.5), u)
        return loc, tgt, 20, 0.0, None
    if t < 6.4:
        u = (t - 3.6) / 2.8
        loc = L + Vector((-1.2, -3.8, 1.9 - 0.4 * sstep(4.6, 6.0, t)))
        tgt = L + Vector((0, 4, lerp(1.1, 4.5, sstep(4.7, 6.2, t))))
        return loc, tgt, 22, 0.15 * sstep(4.4, 5.2, t), None
    if t < 8.0:
        u = sm5((t - 6.4) / 1.6)
        h = head_of('leo', t)
        loc = h + vlerp((0.9, 2.4, -0.45), (0.55, 1.6, -0.4), u)
        return loc, h + Vector((0, 0, 0.12)), 30, 0.05, 2.0
    # ---------- S2
    if t < 12.0:
        u = sm5((t - 8.0) / 4.0)
        loc = vlerp((1.8, -15.5, 1.0), (1.8, -19.0, 3.4), u)
        d0 = (Vector((0, -10, -0.5)) - loc).normalized()
        d1 = (gh + Vector((0, 0, -8)) - loc).normalized()
        k = sm5((t - 8.9) / 2.0)
        d = d0.lerp(d1, k).normalized()
        return loc, loc + d * 30, lerp(30, 19, k), 0.0, None
    if t < 13.3:
        h = head_of('mia', t)
        u = (t - 12.0) / 1.3
        loc = h + Vector((-0.9, 1.9, -0.5)) + Vector((0, -0.25, 0)) * u
        return loc, h + Vector((0, 0, 0.2)), 26, 0.0, 2.2
    if t < 14.6:
        h = head_of('papy', t)
        u = (t - 13.3) / 1.3
        loc = h + Vector((1.1, 1.7, -0.6)) + Vector((-0.1, -0.25, 0)) * u
        return loc, h + Vector((0, 0, 0.25)), 26, 0.0, 2.2
    if t < 18.0:
        u = sm5((t - 14.6) / 3.4)
        loc = vlerp((-2.5, -66, 2.2), (-2.5, -60, 4.0), u)
        return loc, Vector((0, 10, 23)), 24, 0.0, None
    # ---------- S3
    if t < 24.0:
        u = (t - 18.0) / 6.0
        a = lerp(-0.55, 0.35, sm5(u))
        R_ = lerp(30, 25, u)
        loc = gh + Vector((R_ * math.sin(a), -R_ * math.cos(a), -6 + 2 * u))
        return loc, gh + Vector((0, 0, -1.5)), 32, 0.0, None
    if t < 26.8:
        u = (t - 24.0) / 2.8
        loc = Vector((-4.8, -15.5 + u * 1.2, 1.1))
        return loc, Vector((0, 6, 9 + u * 2)), 20, 0.0, None
    if t < 28.6:
        u = sm5((t - 26.8) / 1.8)
        Mh = head_matrix(t)
        star = Mh @ Vector((0, -6.85, 4.9))
        fwd = (Mh.to_3x3() @ Vector((0, -1, 0.55))).normalized()
        loc = star + fwd * lerp(14, 8.5, u)
        return loc, star, 40, 0.0, None
    if t < 30.0:
        u = sm5((t - 28.6) / 1.4)
        h = head_of('leo', t)
        chest = char_pos('leo', t) + Vector((0, 0, 0.85))
        loc = h + vlerp((0.3, 1.7, -0.6), (0.2, 1.25, -0.55), u)
        return loc, chest.lerp(h, 0.55), 32, 0.0, 2.0
    # ---------- S4
    if t < 34.5:
        u = (t - 30.0) / 4.5
        loc = L + Vector((1.2, -3.0 - 0.4 * u, 1.2))
        return loc, L + Vector((-0.2, 4.0, 3.2)), 24, 0.0, None
    if t < 37.5:
        u = (t - 34.5) / 3.0
        mid = (char_pos('mia', t) + char_pos('tom', t)) * 0.5
        loc = mid + Vector((0.4, -3.2 + u * 0.6, 1.2))
        return loc, L + Vector((0, 2, 2.5)), 24, 0.0, None
    if t < 40.0:
        u = (t - 37.5) / 2.5
        hw = hand_matrix(t, 1) @ Vector((0, 4.5, 0))
        loc = hw + Vector((7.0 - u, -15.0 + u, 1.5))
        return loc, hw + Vector((-0.5, 0, 1.0 + u * 2)), 34, 0.25 * quake(t), None
    if t < 43.0:
        u = sm5((t - 40.0) / 3.0)
        Mh = head_matrix(t)
        eyes = Mh @ Vector((0, -6.2, 0.9))
        fwd = (Mh.to_3x3() @ Vector((0, -1, 0))).normalized()
        loc = eyes + fwd * lerp(42, 15, u) + Vector((0, 0, -1.5))
        return loc, eyes, lerp(30, 45, u), 0.0, None
    # ---------- S5
    if t < 47.0:
        u = (t - 43.0) / 4.0
        Mh = head_matrix(t)
        e = Mh @ Vector((0, -7.0, 0.9))
        fwd = (Mh.to_3x3() @ Vector((0, -1, 0))).normalized()
        loc = e + fwd * lerp(15, 11.5, u) + Vector((0, 0, -0.5))
        return loc, e, 40, 0.15 * quake(t), None
    if t < 50.5:
        u = (t - 47.0) / 3.5
        loc = Vector((-4.5, -20 + u, 2.2))
        return loc, Vector((0, 14, 16)), 20, 0.5 * quake(t), None
    if t < 54.5:
        m = char_pos('mia', t)
        loc = m + Vector((0.7, -3.6, 1.1))
        return loc, m + Vector((0, 0, 0.9)), 24, 0.35 * quake(t) + 0.08, None
    if t < 58.0:
        u = sm5((t - 54.5) / 3.5)
        loc = L + Vector((-2.0, lerp(-7, -9, u), lerp(7, 9.5, u)))
        return loc, L + Vector((0, 0, 0.6)), 24, 0.3 * quake(t), None
    # ---------- S6
    if t < 61.0:
        u = (t - 58.0) / 3.0
        loc = L + Vector((0.9, -2.3 + 0.3 * u, 0.55))
        return loc, gh + Vector((0, 0, -4)), 20, 0.0, None
    if t < 63.2:
        u = sm5((t - 61.0) / 2.2)
        Mh = head_matrix(t)
        eyes = Mh @ Vector((0, -6.2, 0.9))
        d = (head_of('leo', t) - eyes).normalized()
        loc = eyes + d * lerp(17, 13, u)
        return loc, eyes, 40, 0.0, None
    if t < 64.6:
        h = head_of('leo', t)
        u = (t - 63.2) / 1.4
        loc = h + Vector((0.2, 1.15 - 0.15 * u, -0.3))
        return loc, h + Vector((0, 0, 0.05)), 32, 0.0, 2.0
    if t < 70.0:
        u = sm5((t - 64.6) / 5.4)
        loc = vlerp((-2.4, -1.5, 1.5), (-2.0, 1.0, 2.0), u)
        tgt = vlerp((0, 20, 17), (0.6, 13, 2.2), sm5((t - 64.8) / 4.4))
        return loc, tgt, 22, 0.4 * quake(t), None
    # ---------- S7
    if t < 73.6:
        u = sm5((t - 70.0) / 3.6)
        lp = char_pos('leo', t)
        k = sm5((t - 71.4) / 2.2)
        loc = lp + vlerp((-1.6, -6.0, 1.2), (-5.0, -10.0, 0.5), k)
        tgt = lp.lerp(gh, lerp(0.3, 0.25, k))
        return loc, tgt, lerp(19, 23, k), 0.0, None
    if t < 75.4:
        u = (t - 73.6) / 1.8
        lp = char_pos('leo', t)
        loc = lp + Vector((-3.0 - u, -9.0 - u, 2.6))
        return loc, lp.lerp(gh, 0.25), 27, 0.0, None
    u = sm5((t - 75.4) / 4.6)
    lp = char_pos('leo', t)
    loc = lp + vlerp((2.2, 0.9, 1.75), (5.5, -1.6, 2.8), u)
    tgt = vlerp(lp + Vector((0, 0, 1.3)), Vector((-250, 45, 30)), sm5((t - 75.5) / 2.2))
    return loc, tgt, 24, 0.0, None

def set_cam(t):
    loc, tgt, lens, shk, fstop = shot(t)
    if shk > 0:
        loc = loc + Vector((noise1(t * 1.7, 1) * 0.25, noise1(t * 1.5, 2) * 0.2, noise1(t * 1.9, 3) * 0.2)) * shk
        tgt = tgt + Vector((noise1(t * 1.3, 4), noise1(t * 1.1, 5), noise1(t * 1.6, 6))) * shk * 0.6
    # léger flottement « caméra à l'épaule »
    loc = loc + Vector((math.sin(t * 0.9) * 0.03, 0, math.sin(t * 1.3) * 0.03))
    d = (tgt - loc)
    cam.location = loc
    cam.rotation_euler = d.normalized().to_track_quat('-Z', 'Y').to_euler()
    cam_data.lens = lens
    if fstop:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_distance = d.length
        cam_data.dof.aperture_fstop = fstop
    else:
        cam_data.dof.use_dof = False
    return loc

def update(t):
    set_env(t)
    set_giant(t)
    info = {}
    for cid in CHARS:
        info[cid] = set_char(cid, t)
    camloc = set_cam(t)
    return info, camloc

# ================================================================= exécution
if MODE == 'frames':
    out = argv[2]
    scale = float(argv[3]) if len(argv) > 3 else 0.4
    R.resolution_percentage = int(scale * 100)
    ee.taa_render_samples = 6
    for f in [int(x) for x in argv[1].split(',')]:
        update(f / FPS)
        R.filepath = os.path.join(out, 'p_%05d.png' % f)
        bpy.ops.render.render(write_still=True)
        print('FRAME', f, flush=True)
if MODE == 'render':
    start, end, out = int(argv[1]), int(argv[2]), argv[3]
    scale = float(argv[4]) if len(argv) > 4 else 1.0
    step = int(argv[5]) if len(argv) > 5 else 1
    samples = int(argv[6]) if len(argv) > 6 else 12
    R.resolution_percentage = int(round(scale * 100))
    ee.taa_render_samples = samples
    os.makedirs(out, exist_ok=True)
    import time
    for f in range(start, end, step):
        fn = os.path.join(out, 'f_%05d.png' % f)
        if os.path.exists(fn) and os.path.getsize(fn) > 1000:
            continue
        t0 = time.time()
        update(f / FPS)
        R.filepath = fn
        bpy.ops.render.render(write_still=True)
        print('FRAME %d %.2fs' % (f, time.time() - t0), flush=True)
elif MODE == 'dump':
    out = argv[1]
    data = {'steps': [], 'cam': []}
    prev = {}
    for f in range(TOTAL_FRAMES):
        t = f / FPS
        info, camloc = update(t)
        data['cam'].append([round(camloc.x, 2), round(camloc.y, 2), round(camloc.z, 2)])
        for cid, inf in info.items():
            ph = inf['phase']
            if cid in prev and inf['moving']:
                if math.floor(ph / math.pi) != math.floor(prev[cid] / math.pi):
                    dcam = (inf['pos'] - camloc).length
                    data['steps'].append([round(t, 3), cid, round(dcam, 2), bool(inf['run'])])
            prev[cid] = ph
    with open(out, 'w') as fh:
        json.dump(data, fh)
    print('DUMP OK', len(data['steps']))
elif MODE == 'save':
    update(float(argv[2]) if len(argv) > 2 else 20.0)
    bpy.ops.wm.save_as_mainfile(filepath=argv[1])
