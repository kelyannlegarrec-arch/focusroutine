# -*- coding: utf-8 -*-
"""DANS CETTE VILLE, L'ÉCOLE EST INTERDITE ! - scène 3D procédurale, animation et rendu (Blender 4.0, EEVEE).

Usage :
  blender -b --factory-startup -P scene_ecole.py -- render START END OUTDIR [scale] [step] [samples]
  blender -b --factory-startup -P scene_ecole.py -- frames F1,F2,... OUTDIR [scale] [samples]
  blender -b --factory-startup -P scene_ecole.py -- dump OUT.json
  blender -b --factory-startup -P scene_ecole.py -- save OUT.blend [t]

Tout est généré par code : ville, école, couloir, classe, personnages, professeur,
lumières, caméra. Chaque image est une fonction pure du temps (rendu parallèle possible).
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


def m_arc2(key, a0, a1, tube, n=24, m=10):
    """Arc ou anneau de tore (plan XZ), mis en cache sous une clé."""
    if key in MESH: return MESH[key]
    bm = bmesh.new()
    full = abs((a1 - a0) - 360) < 1e-6
    rings = []
    cnt = n if full else n + 1
    for i in range(cnt):
        th = math.radians(a0 + (a1 - a0) * i / n)
        c = Vector((math.cos(th), 0, math.sin(th)))
        ring = []
        for j in range(m):
            ph = 2 * math.pi * j / m
            off = tube * (math.cos(ph) * c + math.sin(ph) * Vector((0, 1, 0)))
            ring.append(bm.verts.new(c + off))
        rings.append(ring)
    last = n if full else n
    for i in range(last):
        r0 = rings[i]
        r1 = rings[(i + 1) % cnt] if full else rings[i + 1]
        for j in range(m):
            bm.faces.new((r0[j], r0[(j + 1) % m], r1[(j + 1) % m], r1[j]))
    if not full:
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _finish(bm, key)

def m_rbox(bev=0.3):
    """Cube arrondi [-1,1]^3 (biseau intégré au maillage, sans modificateur)."""
    k = 'rbox%.2f' % bev
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.bevel(bm, geom=list(bm.verts) + list(bm.edges), offset=bev, segments=4,
                    affect='EDGES', profile=0.5, offset_type='OFFSET')
    me = _finish(bm, k, smooth=True)
    me.use_auto_smooth = True
    me.auto_smooth_angle = 1.0
    return me

def m_pyramid():
    if 'pyr' in MESH: return MESH['pyr']
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=4, radius1=1.414, radius2=0, depth=2)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 4, 3, 'Z'))
    return _finish(bm, 'pyr', smooth=False)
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


SPH = m_sphere()
SPH_LO = m_sphere(20, 12)
SPH_DECO = m_sphere(16, 10)
SPH_TINY = m_sphere(8, 6)
CUBE = m_cube()
CYL = m_cyl()
CYL8 = m_cyl(8)
CONE = m_cone()
RB = m_rbox(0.3)      # tête / corps arrondis
RBS = m_rbox(0.12)    # petits blocs
RBD = m_rbox(0.06)    # meubles

# ================================================================= MONDE / LUMIÈRES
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
cr.elements.new(0.12)
SKY_DAY = [(0.0, '#d8f1ff'), (0.12, '#8fd3ff'), (0.55, '#2f8fe8')]
SKY_NIGHT = [(0.0, '#2a3566'), (0.12, '#141d45'), (0.55, '#050918')]
AMB_DAY, AMB_NIGHT = '#b9dcff', '#5266a8'

def set_sky(k, amb_scale=1.0):
    els = sorted(cr.elements, key=lambda e: e.position)
    for el, (p, cd), (_, cn) in zip(els, SKY_DAY, SKY_NIGHT):
        a, b = hexlin(cd), hexlin(cn)
        el.color = (*[lerp(a[i], b[i], k) for i in range(3)], 1)
    a, b = hexlin(AMB_DAY), hexlin(AMB_NIGHT)
    w_bg_amb.inputs['Color'].default_value = (*[lerp(a[i], b[i], k) for i in range(3)], 1)
    w_bg_amb.inputs['Strength'].default_value = lerp(0.85, 0.42, k) * amb_scale
    w_bg_sky.inputs['Strength'].default_value = lerp(1.0, 0.9, k)

set_sky(0.0)

sun_data = bpy.data.lights.new('Sun', 'SUN')
sun_data.energy = 4.2
sun_data.angle = math.radians(2.5)
sun_data.color = (1.0, 0.95, 0.86)
sun_data.use_contact_shadow = True
sun_data.shadow_cascade_max_distance = 200
sun_data.shadow_cascade_count = 4
sun = bpy.data.objects.new('Sun', sun_data)
COLL.objects.link(sun)
SUN_DAY_DIR = Vector((-0.55, 0.3, -0.78)).normalized()
SUN_NIGHT_DIR = Vector((0.45, -0.6, -0.65)).normalized()
fill_d = bpy.data.lights.new('Fill', 'SUN')
fill_d.energy = 1.1
fill_d.color = (1.0, 0.93, 0.85)
fill_d.use_shadow = False
fill = bpy.data.objects.new('Fill', fill_d)
COLL.objects.link(fill)
fill.rotation_euler = Vector((0.3, 0.8, -0.45)).normalized().to_track_quat('-Z', 'Y').to_euler()

def point_light(name, loc, energy, color, radius=0.25, shadow=False):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy = energy
    d.color = color
    d.shadow_soft_size = radius
    d.use_shadow = shadow
    ob = bpy.data.objects.new(name, d)
    COLL.objects.link(ob)
    ob.location = loc
    return d

# ================================================================= RENDU
R = SC.render
R.engine = 'BLENDER_EEVEE'
R.resolution_x = 1080
R.resolution_y = 1920
R.resolution_percentage = 100
R.fps = FPS
R.image_settings.file_format = 'PNG'
R.image_settings.color_mode = 'RGB'
ee = SC.eevee
ee.taa_render_samples = 6
ee.use_gtao = True
ee.gtao_distance = 1.2
ee.gtao_factor = 1.2
ee.use_bloom = True
ee.bloom_threshold = 0.9
ee.bloom_intensity = 0.07
ee.bloom_radius = 5.0
ee.use_soft_shadows = True
ee.shadow_cascade_size = '4096'
ee.shadow_cube_size = '1024'
ee.light_threshold = 0.02
try:
    SC.view_settings.view_transform = 'AgX'
    SC.view_settings.look = 'AgX - Punchy'
except Exception:
    pass
SC.view_settings.exposure = 0.35

# ================================================================= VILLE
grass = mat_noise('grass', '#5cbf3f', '#8fdc4e', scale=0.045, rough=0.85, spec=0.25)
O('ground', m_plane(), grass, scl=(900, 900, 1))
road = mat_noise('road', '#e3c992', '#f0dcae', scale=0.12, rough=0.75, spec=0.3)
O('road', CUBE, road, loc=(0, -12, 0.02), scl=(3.2, 52, 0.03))
walk_m = mat_noise('sidewalk', '#d9d2c3', '#efe9dc', scale=0.3, rough=0.6)
for sx in (-1, 1):
    O('walk', CUBE, walk_m, loc=(sx * 4.35, -12, 0.07), scl=(1.15, 52, 0.07), bevel=0.04)
O('walk', CUBE, walk_m, loc=(0, 45.0, 0.06), scl=(5.5, 5.2, 0.06), bevel=0.04)   # parvis
dash_m = mat('dash', '#fff8e8', rough=0.6)
for i in range(-15, 10):
    O('dash', CUBE, dash_m, loc=(0, i * 4.0, 0.055), scl=(0.09, 0.8, 0.01), shadow=False)

HOUSES = []
WALLS = ['#ffb3c7', '#ffe17a', '#a8e4ff', '#bdf2a6', '#ffc98a', '#e3c8ff', '#fff3d9', '#ff9e8a', '#9ff0d8']
ROOFS = ['#e0475b', '#3b7be0', '#e86a3a', '#8b4fd6', '#2faa6b', '#e0508f', '#d94436', '#336fcc']
glass = mat('glass', '#4fb8f0', rough=0.08, spec=0.9, coat=1.0, emit='#bfe9ff', estr=0.15)
hwin_night = mat('hwin', '#4fb8f0', rough=0.08, spec=0.9, coat=1.0, emit='#ffd27a', estr=0.0)
frame_m = mat('frame', '#ffffff', rough=0.35)
door_cols = ['#8d5a3a', '#4a6fd1', '#3d9c5b', '#c0392b']

def make_house(x, y, face, seed, w=5.0, d=5.0, h=3.6, door=True):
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
        O('roof', CUBE, roofm, loc=(s * (w / 4 + 0.12), 0, h + hr / 2 + 0.12),
          rot=(0, -s * ang, 0), scl=(sl / 2, d / 2 + 0.45, 0.16), parent=root, bevel=0.1)
    O('ridge', CYL, roofm, loc=(0, 0, h + hr + 0.08), rot=(math.pi / 2, 0, 0),
      scl=(0.22, 0.22, d / 2 + 0.45), parent=root)
    if door:
        dc = door_cols[seed % len(door_cols)]
        O('door', CUBE, mat('door_' + dc, dc, rough=0.4, coat=0.3), loc=(0, -d / 2 - 0.02, 0.95),
          scl=(0.5, 0.09, 0.95), parent=root, bevel=0.12)
        O('knob', SPH_TINY, mat('gold', '#ffd24a', rough=0.2, metal=0.8), loc=(0.3, -d / 2 - 0.12, 0.95),
          scl=0.07, parent=root)
    wm = hwin_night if seed % 3 == 0 else glass
    for wx in (-1.45, 1.45):
        O('wf', CUBE, frame_m, loc=(wx, -d / 2 - 0.02, 2.2), scl=(0.55, 0.08, 0.55), parent=root, bevel=0.08)
        O('wg', CUBE, wm, loc=(wx, -d / 2 - 0.07, 2.2), scl=(0.42, 0.06, 0.42), parent=root)
    for sx in (-1, 1):
        O('wfs', CUBE, frame_m, loc=(sx * (w / 2 + 0.02), 0, 2.1), scl=(0.08, 0.55, 0.5), parent=root, bevel=0.06)
        O('wgs', CUBE, glass, loc=(sx * (w / 2 + 0.06), 0, 2.1), scl=(0.06, 0.42, 0.38), parent=root)
    if rnd.random() < 0.7:
        O('chim', CUBE, mat('chim', '#b5654a', rough=0.6), loc=(w / 4, d / 4, h + hr * 0.75),
          scl=(0.32, 0.32, 0.8), parent=root, bevel=0.06)
    O('step', CUBE, walk_m, loc=(0, -d / 2 - 0.45, 0.08), scl=(0.8, 0.4, 0.08), parent=root, bevel=0.03)
    HOUSES.append((root, seed))
    return root

HOUSE_Y = [-46 + 9.5 * i for i in range(9)]   # -46 ... 30
NOA_HOUSE = (8.6, -17.5)
seed = 1
for y in HOUSE_Y:
    make_house(8.6, y, -math.pi / 2, seed, door=(abs(y - NOA_HOUSE[1]) > 0.1)); seed += 1
    make_house(-8.6, y, math.pi / 2, seed); seed += 1
for y in [-50 + 11 * i for i in range(8)]:
    rnd = random.Random(seed)
    make_house(20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), -math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1
    make_house(-20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1

# porte animée de la maison du nouveau (s'ouvre vers la rue)
NOA_DOOR = E('noa_door_hinge', loc=(NOA_HOUSE[0] - 2.56, NOA_HOUSE[1] + 0.5, 0))
O('ndoor', CUBE, mat('door_n', '#4a6fd1', rough=0.4, coat=0.3), loc=(0, -0.5, 0.95), scl=(0.09, 0.5, 0.95),
  parent=NOA_DOOR, bevel=0.12)
O('nknob', SPH_TINY, mat('gold', '#ffd24a'), loc=(-0.1, -0.8, 0.95), scl=0.07, parent=NOA_DOOR)
indoor = mat('indoor', '#2a1608', rough=0.9, emit='#ffb45a', estr=0.0)
O('ndoorway', CUBE, indoor, loc=(NOA_HOUSE[0] - 2.505, NOA_HOUSE[1], 0.95), scl=(0.01, 0.5, 0.95), shadow=False)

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
for i in range(60):
    x = rnd.uniform(-90, 90)
    y = rnd.uniform(-80, 120)
    if abs(x) < 26 and y < 85:
        continue
    make_tree(x, y, rnd.uniform(1.0, 1.8), ts); ts += 1
bush_m = mat('bush', '#46b84a', rough=0.6, coat=0.2)
flower_ms = [mat('fl%d' % i, c, rough=0.4) for i, c in enumerate(['#ff5d8f', '#ffd23f', '#ffffff', '#b06bff'])]
rnd = random.Random(11)
for y in HOUSE_Y:
    for sx in (-1, 1):
        for k in range(2):
            bx, by = sx * rnd.uniform(5.7, 6.0), y + rnd.uniform(-2.0, 2.0)
            if sx > 0 and abs(by - NOA_HOUSE[1]) < 1.6:
                continue
            O('bush', SPH_DECO, bush_m, loc=(bx, by, 0.35), scl=(0.55, 0.55, 0.45))
            for q in range(3):
                O('flower', SPH_TINY, flower_ms[rnd.randrange(4)],
                  loc=(bx + rnd.uniform(-0.4, 0.4), by + rnd.uniform(-0.4, 0.4), 0.72), scl=0.09, shadow=False)
lamp_m = mat('lamp', '#38415a', rough=0.3, coat=0.5)
bulb_m = mat('bulb', '#fff2b0', rough=0.2, emit='#ffd98a', estr=0.6)
STREET_LIGHTS = []
for y in range(-48, 40, 16):
    for sx in (-1, 1):
        O('pole', CYL, lamp_m, loc=(sx * 3.9, y, 1.6), scl=(0.07, 0.07, 1.6))
        O('bulb', SPH_LO, bulb_m, loc=(sx * 3.9, y, 3.3), scl=0.22)
    if y > -40:
        STREET_LIGHTS.append(point_light('slamp', (3.6 if (y // 16) % 2 else -3.6, y, 3.0), 0.0,
                                         (1.0, 0.78, 0.45), 0.3, shadow=False))

HILL_COLS = ['#62c24a', '#4fb046', '#78cf55', '#3f9e48', '#86d65e']
rnd = random.Random(21)
for i in range(22):
    x = rnd.uniform(-260, 260)
    y = rnd.uniform(150, 300)
    sx, sy, sz = rnd.uniform(50, 110), rnd.uniform(35, 70), rnd.uniform(18, 42)
    hm = mat_noise('hill%d' % (i % 5), HILL_COLS[i % 5], HILL_COLS[(i + 2) % 5], scale=0.02, rough=0.8)
    O('hill', SPH, hm, loc=(x, y, -sz * 0.25), scl=(sx, sy, sz))
for i in range(14):
    x = rnd.uniform(-280, 280)
    y = rnd.uniform(-260, -140)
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
for i in range(24):
    c = (rnd.uniform(-160, 160), rnd.uniform(60, 330), rnd.uniform(55, 120))
    make_cloud(c, rnd.uniform(7, 16), 500 + i, rnd.uniform(0.6, 1.6))
for i in range(8):
    c = (rnd.uniform(-160, 160), rnd.uniform(-260, -120), rnd.uniform(50, 100))
    make_cloud(c, rnd.uniform(7, 14), 560 + i, rnd.uniform(0.6, 1.6))

# ciel de nuit : lune + étoiles
moon_m = mat('moon', '#f4f6ff', rough=0.9, emit='#e8eeff', estr=4.0)
MOON = O('moon', SPH, moon_m, loc=(-90, 330, 150), scl=12, shadow=False)
star_m2 = mat('starsky', '#ffffff', emit='#ffffff', estr=6.0)
rnd = random.Random(99)
for i in range(260):
    th = rnd.uniform(0, 2 * math.pi)
    el = rnd.uniform(0.18, 1.35)
    d = 600
    O('skystar', SPH_TINY, star_m2, loc=(d * math.cos(el) * math.cos(th), d * math.cos(el) * math.sin(th) + 100,
                                         d * math.sin(el)), scl=rnd.uniform(0.6, 1.5), shadow=False)

# ================================================================= ÉCOLE (extérieur)
SX0, SX1, SY0, SY1, SH = -15.0, 15.0, 53.5, 76.0, 8.4
WT = 0.35
sch_wall = mat_noise('sch_wall', '#6f6487', '#857a9c', scale=0.6, rough=0.75, spec=0.3, bump=0.15)
sch_trim = mat('sch_trim', '#d8cfe6', rough=0.5)
sch_roof = mat_noise('sch_roof', '#2e2540', '#3d3352', scale=0.5, rough=0.5, spec=0.4)
sch_base = mat('sch_base', '#4b4260', rough=0.7)
win_a = mat('win_a', '#26304a', rough=0.15, spec=0.8, coat=1.0, emit='#ffe08a', estr=0.0)
win_b = mat('win_b', '#26304a', rough=0.15, spec=0.8, coat=1.0, emit='#c8ff9a', estr=0.0)
door_big = mat('door_big', '#5a2f1f', rough=0.55, coat=0.2)
iron = mat('iron', '#1d1b24', rough=0.35, spec=0.6, metal=0.6)
SCHOOL_STATIC = []

def S(*a, **k):
    ob = O(*a, **k)
    SCHOOL_STATIC.append(ob)
    return ob

def wall_box(x0, x1, y0, y1, z0, z1, m):
    return S('swall', CUBE, m, loc=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
             scl=((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2))

DOOR_HALF, DOOR_H = 1.25, 3.0
# façade avant (avec ouverture de porte)
NWX0, NWX1, NWZ0, NWZ1 = -6.38, -4.82, 4.6, 6.8
wall_box(SX0, NWX0, SY0, SY0 + WT, 0, SH, sch_wall)
wall_box(NWX1, -DOOR_HALF, SY0, SY0 + WT, 0, SH, sch_wall)
wall_box(NWX0, NWX1, SY0, SY0 + WT, 0, NWZ0, sch_wall)
wall_box(NWX0, NWX1, SY0, SY0 + WT, NWZ1, SH, sch_wall)
wall_box(DOOR_HALF, SX1, SY0, SY0 + WT, 0, SH, sch_wall)
wall_box(-DOOR_HALF, DOOR_HALF, SY0, SY0 + WT, DOOR_H, SH, sch_wall)
wall_box(SX0, SX1, SY1 - WT, SY1, 0, SH, sch_wall)
wall_box(SX0, SX0 + WT, SY0, SY1, 0, SH, sch_wall)
wall_box(SX1 - WT, SX1, SY0, SY1, 0, SH, sch_wall)
# soubassement, corniches
S('base', CUBE, sch_base, loc=(-8.1, SY0 - 0.06, 0.45), scl=(6.9, 0.1, 0.45))
S('base', CUBE, sch_base, loc=(8.1, SY0 - 0.06, 0.45), scl=(6.9, 0.1, 0.45))
for z in (4.0, SH):
    S('cornice', CUBE, sch_trim, loc=(0, SY0 - 0.12, z), scl=(15.3, 0.2, 0.16), bevel=0.05)
# toit à deux pans (faîtage selon X)
roof_h = 4.2
ang = math.atan2(roof_h, (SY1 - SY0) / 2)
sl = math.hypot(roof_h, (SY1 - SY0) / 2) + 0.6
for s in (-1, 1):
    S('sroof', CUBE, sch_roof, loc=(0, (SY0 + SY1) / 2 + s * ((SY1 - SY0) / 4 + 0.1), SH + roof_h / 2 + 0.1),
      rot=(s * ang, 0, 0), scl=(15.6, sl / 2, 0.2), bevel=0.08)
gab = S('sgable', m_prism(), sch_wall, loc=(0, (SY0 + SY1) / 2, SH), rot=(0, 0, math.pi / 2),
        scl=((SY1 - SY0) / 2 - 0.05, 14.9, roof_h))
# tour de l'horloge (sur le toit)
S('tower', CUBE, sch_wall, loc=(0, 56.2, 10.8), scl=(2.6, 2.5, 3.6), bevel=0.1)
S('towerroof', m_pyramid(), sch_roof, loc=(0, 56.2, 15.4), scl=(3.1, 3.0, 1.9))
S('clockrim', CYL, sch_trim, loc=(0, 53.62, 11.4), rot=(math.pi / 2, 0, 0), scl=(1.5, 1.5, 0.08))
clock_face = mat('clockface', '#f3ecd6', rough=0.5, emit='#fff3c4', estr=0.0)
S('clockface', CYL, clock_face, loc=(0, 53.55, 11.4), rot=(math.pi / 2, 0, 0), scl=(1.3, 1.3, 0.06))
CLOCK_HANDS = []
for L, wdt in ((0.95, 0.07), (0.7, 0.1)):
    hinge = E('chand', loc=(0, 53.45, 11.4))
    O('chandm', CUBE, iron, loc=(0, 0, L / 2), scl=(wdt, 0.03, L / 2), parent=hinge)
    CLOCK_HANDS.append(hinge)
# fenêtres de façade
SCH_WINDOWS = []
WIN_X = [-12.0, -9.0, -5.6, 5.6, 9.0, 12.0]
NOA_WIN = (-5.6, 5.7)   # fenêtre de la fin (étage)
for row, z in enumerate((1.9, 5.7)):
    for i, x in enumerate(WIN_X):
        if (x, z) == NOA_WIN:
            for (fx, fz, hx, hz) in ((x, z - 1.18, 0.95, 0.07), (x, z + 1.18, 0.95, 0.07),
                                     (x - 0.88, z, 0.07, 1.25), (x + 0.88, z, 0.07, 1.25)):
                S('swf', CUBE, sch_trim, loc=(fx, SY0 - 0.05, fz), scl=(hx, 0.12, hz))
            continue
        S('swf', CUBE, sch_trim, loc=(x, SY0 - 0.05, z), scl=(0.95, 0.12, 1.25), bevel=0.05)
        m = win_a if (i + row) % 2 == 0 else win_b
        S('swg', CUBE, m, loc=(x, SY0 - 0.13, z), scl=(0.78, 0.06, 1.08))
        S('swbar', CUBE, sch_trim, loc=(x, SY0 - 0.2, z), scl=(0.05, 0.03, 1.08))
        S('swbar', CUBE, sch_trim, loc=(x, SY0 - 0.2, z + 0.15), scl=(0.78, 0.03, 0.05))
# fenêtres latérales
for x in (SX0 - 0.05, SX1 + 0.05):
    for y in (58.0, 62.5, 67.0, 71.5):
        for z in (1.9, 5.7):
            S('swf', CUBE, sch_trim, loc=(x, y, z), scl=(0.12, 0.95, 1.25))
            S('swg', CUBE, win_a if int(y) % 2 else win_b, loc=(x + (0.08 if x > 0 else -0.08), y, z),
              scl=(0.06, 0.78, 1.08))
# fenêtre de la fin : ouverture sombre + pièce noire derrière
S('nwback', CUBE, mat('voidroom', '#050507', rough=1.0), loc=(NOA_WIN[0], SY0 + 1.6, NOA_WIN[1]),
  scl=(1.4, 0.05, 1.6))
S('nwfloor', CUBE, mat('voidroom', '#050507'), loc=(NOA_WIN[0], SY0 + 0.9, NOA_WIN[1] - 1.2), scl=(1.4, 0.75, 0.05))
S('nwceil', CUBE, mat('voidroom', '#050507'), loc=(NOA_WIN[0], SY0 + 0.9, NOA_WIN[1] + 1.3), scl=(1.4, 0.75, 0.05))
for sx in (-1, 1):
    S('nwside', CUBE, mat('voidroom', '#050507'), loc=(NOA_WIN[0] + sx * 1.0, SY0 + 0.9, NOA_WIN[1]),
      scl=(0.05, 0.75, 1.6))
# porche, colonnes, enseigne
for sx in (-1, 1):
    S('pillar', CYL, sch_trim, loc=(sx * 1.85, SY0 - 0.55, 1.75), scl=(0.24, 0.24, 1.75))
S('porch', CUBE, sch_trim, loc=(0, SY0 - 0.5, 3.6), scl=(2.4, 0.7, 0.14), bevel=0.05)
S('pedi', m_prism(), sch_trim, loc=(0, SY0 - 0.5, 3.74), scl=(2.4, 0.6, 0.8))
S('step1', CUBE, walk_m, loc=(0, SY0 - 0.45, 0.1), scl=(2.2, 0.6, 0.1), bevel=0.03)
S('step2', CUBE, walk_m, loc=(0, SY0 - 0.95, 0.05), scl=(2.6, 0.5, 0.05), bevel=0.03)
S('signb', CUBE, mat('signb', '#2b2238', rough=0.5), loc=(0, SY0 - 0.12, 4.75), scl=(3.0, 0.08, 0.5), bevel=0.04)

def text_obj(name, body, loc, size, m, rot=(math.pi / 2, 0, 0), extrude=0.03):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    ob = bpy.data.objects.new(name, cu)
    COLL.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(m)
    return ob

sign_txt = mat('signtxt', '#f7e7b0', rough=0.4, emit='#ffe9a8', estr=0.3)
text_obj('sign', 'ÉCOLE', (0, SY0 - 0.22, 4.75), 0.72, sign_txt)
# portes d'entrée (deux battants)
PORCH = point_light('porch', (0, SY0 - 1.0, 3.25), 0.0, (1.0, 0.72, 0.4), 0.2, shadow=True)
S('porchlamp', SPH_LO, mat('porchbulb', '#ffe0a0', emit='#ffc860', estr=3.0), loc=(0, SY0 - 0.75, 3.4), scl=0.12)
DOORS_FRONT = []
for sx in (-1, 1):
    hinge = E('fdoor', loc=(sx * DOOR_HALF, SY0 + 0.18, 0))
    O('fdl', CUBE, door_big, loc=(-sx * DOOR_HALF / 2, 0, DOOR_H / 2), scl=(DOOR_HALF / 2 - 0.01, 0.07, DOOR_H / 2 - 0.01),
      parent=hinge, bevel=0.03)
    for zz in (0.8, 2.1):
        O('fdp', CUBE, mat('door_panel', '#4a2416', rough=0.6), loc=(-sx * DOOR_HALF / 2, -0.08, zz),
          scl=(DOOR_HALF / 2 - 0.18, 0.02, 0.45), parent=hinge)
    O('fdk', SPH_TINY, mat('gold', '#ffd24a'), loc=(-sx * (DOOR_HALF - 0.2), -0.12, 1.3), scl=0.07, parent=hinge)
    DOORS_FRONT.append(hinge)

# clôture + portail
FY = 49.5
yard = mat_noise('yard', '#7d8a5c', '#97a06e', scale=0.2, rough=0.9)
S('yard', CUBE, yard, loc=(0, 64.5, 0.012), scl=(16.5, 15.0, 0.01))
S('path', CUBE, walk_m, loc=(0, 51.4, 0.04), scl=(1.5, 2.0, 0.04))
def fence_line(p0, p1, spacing):
    p0, p1 = Vector(p0), Vector(p1)
    n = max(1, int((p1 - p0).length / spacing))
    for i in range(n + 1):
        p = p0.lerp(p1, i / n)
        S('fbar', CYL8, iron, loc=(p.x, p.y, 1.1), scl=(0.035, 0.035, 1.1))
        S('ftip', m_cone(8), iron, loc=(p.x, p.y, 2.3), scl=(0.07, 0.07, 0.12))
    mid = (p0 + p1) / 2
    L = (p1 - p0).length / 2
    rz = math.atan2(p1.y - p0.y, p1.x - p0.x)
    for z in (0.35, 1.85):
        S('frail', CUBE, iron, loc=(mid.x, mid.y, z), rot=(0, 0, rz), scl=(L, 0.03, 0.04))

fence_line((-17, FY), (-2.1, FY), 0.42)
fence_line((2.1, FY), (17, FY), 0.42)
fence_line((-17, FY), (-17, 80), 0.9)
fence_line((17, FY), (17, 80), 0.9)
stone = mat_noise('stone', '#8d8698', '#a39cad', scale=1.2, rough=0.8)
for sx in (-1, 1):
    S('gpost', CUBE, stone, loc=(sx * 2.1, FY, 1.35), scl=(0.3, 0.3, 1.35), bevel=0.04)
    S('gcap', SPH_LO, stone, loc=(sx * 2.1, FY, 2.85), scl=0.32)
GATES = []
for sx in (-1, 1):
    hinge = E('gate', loc=(sx * 1.8, FY, 0))
    for k in range(5):
        xx = -sx * (0.15 + k * 0.36)
        O('gbar', CYL8, iron, loc=(xx, 0, 1.15), scl=(0.035, 0.035, 1.05), parent=hinge)
        O('gtip', m_cone(8), iron, loc=(xx, 0, 2.3), scl=(0.07, 0.07, 0.12), parent=hinge)
    for z in (0.4, 1.2, 1.9):
        O('grail', CUBE, iron, loc=(-sx * 0.9, 0, z), scl=(0.9, 0.03, 0.04), parent=hinge)
    GATES.append(hinge)
sign_red = mat('signred', '#c62828', rough=0.4, coat=0.4)
gsign = O('gsign', CUBE, sign_red, loc=(-1.0, -0.06, 1.55), scl=(0.62, 0.025, 0.3), parent=GATES[1], bevel=0.02)
st = text_obj('gsigntxt', 'INTERDIT', (-1.0, -0.1, 1.55), 0.24, mat('white_txt', '#ffffff', emit='#ffffff', estr=0.4))
st.parent = GATES[1]
st.location = (-1.0, -0.1, 1.55)
# arbres morts autour de l'école
dead = mat('deadwood', '#3b2f2a', rough=0.8)
for (x, y, s, sd) in ((-12, 51.5, 1.2, 1), (12.5, 51.0, 1.1, 2), (-15.8, 78, 1.4, 3), (15.5, 79, 1.3, 4)):
    rnd = random.Random(sd)
    S('dtrunk', CYL, dead, loc=(x, y, 1.8 * s), scl=(0.18 * s, 0.18 * s, 1.8 * s))
    for k in range(5):
        a = rnd.uniform(0, 2 * math.pi)
        tilt = rnd.uniform(0.5, 1.0)
        L = rnd.uniform(0.8, 1.6) * s
        z0 = rnd.uniform(2.0, 3.4) * s
        d = Vector((math.cos(a) * math.sin(tilt), math.sin(a) * math.sin(tilt), math.cos(tilt)))
        S('dbranch', CYL8, dead, loc=Vector((x, y, z0)) + d * L / 2, rot=d.to_track_quat('Z', 'Y').to_euler(),
          scl=(0.06 * s, 0.06 * s, L / 2))

# ================================================================= ÉCOLE (intérieur)
CX0, CX1 = -2.0, 2.0             # couloir
CL_X0, CL_Y0 = SX0 + WT, 59.8    # classe : x [-14.65, -2.15], y [59.8, 75.65]
IY0, IY1 = SY0 + WT, SY1 - WT
CEIL = 3.6
DOOR_Y = 66.0                    # porte de la classe (mur x = -2)
tiles = bpy.data.materials.new('tiles')
tiles.use_nodes = True
_nt = tiles.node_tree
_b = principled(tiles)
_tc = _nt.nodes.new('ShaderNodeTexCoord')
_ck = _nt.nodes.new('ShaderNodeTexChecker')
_ck.inputs['Scale'].default_value = 0.0
_ck.inputs['Color1'].default_value = (*hexlin('#4a5560'), 1)
_ck.inputs['Color2'].default_value = (*hexlin('#9aa3a8'), 1)
_mp = _nt.nodes.new('ShaderNodeMapping')
_mp.inputs['Scale'].default_value = (1.25, 1.25, 1.25)
_nt.links.new(_tc.outputs['Object'], _mp.inputs['Vector'])
_nt.links.new(_mp.outputs['Vector'], _ck.inputs['Vector'])
_ck.inputs['Scale'].default_value = 1.0
_nt.links.new(_ck.outputs['Color'], _b.inputs['Base Color'])
setin(_b, 'Roughness', 0.25)
setin(_b, 'Specular IOR Level', 0.6)
MATS['tiles'] = tiles
INTERIOR = []

def I(*a, **k):
    ob = O(*a, **k)
    INTERIOR.append(ob)
    return ob

def ibox(x0, x1, y0, y1, z0, z1, m, name='iwall'):
    return I(name, CUBE, m, loc=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
             scl=((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2))

wall_up = mat_noise('iwall_up', '#8fae98', '#a3bfa9', scale=0.8, rough=0.8, spec=0.2)
wall_low = mat('iwall_low', '#3f5a52', rough=0.5, coat=0.2)
ceil_m = mat('ceil', '#c9cfc6', rough=0.9)
floor_ob = ibox(SX0 + WT, SX1 - WT, IY0, IY1, 0.0, 0.05, tiles, 'ifloor')
ibox(SX0 + WT, SX1 - WT, IY0, IY1, CEIL, CEIL + 0.2, ceil_m, 'iceil')
# murs du couloir : x = -2 (porte de classe) et x = +2
for (y0, y1) in ((IY0, DOOR_Y - 0.6), (DOOR_Y + 0.6, IY1)):
    ibox(CX0 - 0.15, CX0, y0, y1, 0.05, 1.1, wall_low)
    ibox(CX0 - 0.15, CX0, y0, y1, 1.1, CEIL, wall_up)
ibox(CX0 - 0.15, CX0, DOOR_Y - 0.6, DOOR_Y + 0.6, 2.4, CEIL, wall_up)
ibox(CX1, CX1 + 0.15, IY0, IY1, 0.05, 1.1, wall_low)
ibox(CX1, CX1 + 0.15, IY0, IY1, 1.1, CEIL, wall_up)
ibox(CX0, CX1, IY1 - 0.1, IY1, 0.05, CEIL, wall_up)
# intérieur des murs de façade côté couloir (teinte intérieure)
ibox(CX0, -DOOR_HALF, IY0, IY0 + 0.05, 0.05, CEIL, wall_up)
ibox(DOOR_HALF, CX1, IY0, IY0 + 0.05, 0.05, CEIL, wall_up)
ibox(-DOOR_HALF, DOOR_HALF, IY0, IY0 + 0.05, DOOR_H, CEIL, wall_up)
# mur de la classe (y = 59.8) et murs intérieurs de la classe
ibox(CL_X0, CX0 - 0.15, CL_Y0 - 0.15, CL_Y0, 0.05, CEIL, wall_up)
ibox(CL_X0, CL_X0 + 0.05, CL_Y0, IY1, 0.05, CEIL, wall_up)
ibox(CL_X0, CX0 - 0.15, IY1 - 0.05, IY1, 0.05, CEIL, wall_up)
# plinthes
for (x0, x1, y0, y1) in ((CX0 + 0.0, CX0 + 0.04, IY0, IY1), (CX1 - 0.04, CX1, IY0, IY1)):
    ibox(x0, x1, y0, y1, 0.05, 0.2, mat('plinth', '#2c3a35'))
# portes fermées dans le couloir
cdoor = mat('cdoor', '#6b4a33', rough=0.5, coat=0.2)
cdglass = mat('cdglass', '#1b2230', rough=0.1, coat=1.0)
for (x, y) in ((CX0 + 0.02, 57.2), (CX1 - 0.02, 58.5), (CX1 - 0.02, 64.5), (CX1 - 0.02, 70.5)):
    I('cdoor', CUBE, cdoor, loc=(x, y, 1.2), scl=(0.04, 0.6, 1.2), bevel=0.02)
    I('cdglass', CUBE, cdglass, loc=(x, y, 1.75), scl=(0.05, 0.3, 0.3))
    I('cdframe', CUBE, mat('cdframe', '#d6cbb5'), loc=(x, y, 2.45), scl=(0.05, 0.72, 0.06))
# casiers
locker = mat('locker', '#4a6f96', rough=0.35, spec=0.6, coat=0.4)
locker2 = mat('locker2', '#3d5c80', rough=0.35, spec=0.6, coat=0.4)
vent = mat('vent', '#1c2a3a', rough=0.5)
y = 59.6
k = 0
while y < 63.6:
    I('locker', CUBE, locker if k % 2 else locker2, loc=(CX1 - 0.28, y, 0.98), scl=(0.25, 0.22, 0.93), bevel=0.015)
    for vz in (1.6, 1.68, 1.76):
        I('vent', CUBE, vent, loc=(CX1 - 0.54, y, vz), scl=(0.01, 0.12, 0.012))
    I('lhandle', CUBE, iron, loc=(CX1 - 0.54, y - 0.13, 1.05), scl=(0.015, 0.015, 0.08))
    y += 0.46
    k += 1
y = 65.5
k = 0
while y < 70.0:
    I('locker', CUBE, locker if k % 2 else locker2, loc=(CX1 - 0.28, y, 0.98), scl=(0.25, 0.22, 0.93), bevel=0.015)
    for vz in (1.6, 1.68, 1.76):
        I('vent', CUBE, vent, loc=(CX1 - 0.54, y, vz), scl=(0.01, 0.12, 0.012))
    y += 0.46
    k += 1
# affiches
for (x, y, z, c, sx) in ((CX0 + 0.03, 60.5, 1.75, '#ffcf3a', 1), (CX0 + 0.03, 62.6, 1.6, '#ff7b7b', 1),
                         (CX0 + 0.03, 71.0, 1.7, '#7bd6ff', 1), (CX1 - 0.03, 73.0, 1.7, '#c79bff', -1)):
    I('poster', CUBE, mat('poster_' + c, c, rough=0.7), loc=(x, y, z), rot=(0.0, 0, 0.0), scl=(0.01, 0.38, 0.5))
    I('poster2', CUBE, mat('posterdk', '#2b2b2b', rough=0.7), loc=(x + 0.01 * sx, y, z + 0.1), scl=(0.01, 0.25, 0.06))
# horloge / sonnerie
bell_m = mat('bell', '#d32f2f', rough=0.2, spec=0.8, coat=1.0, metal=0.3)
BELL_POS = Vector((CX1 - 0.05, 62.6, 2.75))
I('bellbase', CUBE, iron, loc=BELL_POS + Vector((0.02, 0, 0)), scl=(0.03, 0.14, 0.14))
BELL = O('belldome', m_hemi(), bell_m, loc=BELL_POS + Vector((-0.02, 0, 0)), rot=(0, -math.pi / 2, 0), scl=0.22)
BELL_HAMMER = E('bellhammer', loc=BELL_POS + Vector((-0.05, 0, -0.32)))
O('bhstick', CUBE, iron, loc=(0, 0, 0.12), scl=(0.012, 0.012, 0.12), parent=BELL_HAMMER)
O('bhball', SPH_TINY, iron, loc=(0, 0, 0.25), scl=0.04, parent=BELL_HAMMER)
# plafonniers + lumières du couloir
lamp_fx = mat('lampfx', '#e8fff0', rough=0.3, emit='#dfffe8', estr=0.0)
CORR_LIGHTS = []
for y in (57.0, 61.5, 66.0, 70.5):
    I('lampfx', CUBE, lamp_fx, loc=(0, y, CEIL - 0.06), scl=(0.25, 0.9, 0.05))
    CORR_LIGHTS.append(point_light('corr', (0, y, CEIL - 0.35), 0.0, (0.82, 1.0, 0.86), 0.35, shadow=(y < 64)))
# fenêtre de fond du couloir (clair de lune)
moonwin = mat('moonwin', '#1a2a50', rough=0.1, emit='#6f8fff', estr=0.0)
I('mwin', CUBE, moonwin, loc=(0, IY1 - 0.12, 2.1), scl=(0.9, 0.02, 0.8))
# ----- la classe
board = mat('board', '#1f3d2e', rough=0.85)
wood = mat_noise('wood', '#7a4d2c', '#93623a', scale=3.0, rough=0.55, spec=0.4)
desk_top = mat('desktop', '#b98a5a', rough=0.45, coat=0.3)
chalk = mat('chalk', '#f4f4ee', rough=0.9, emit='#f4f4ee', estr=0.05)
I('board', CUBE, board, loc=(CL_X0 + 0.08, 67.5, 1.85), scl=(0.03, 4.0, 0.9))
I('bframe', CUBE, wood, loc=(CL_X0 + 0.07, 67.5, 1.85), scl=(0.02, 4.12, 1.0))
I('btray', CUBE, wood, loc=(CL_X0 + 0.16, 67.5, 0.93), scl=(0.08, 4.0, 0.025))
rnd = random.Random(5)
# écritures étranges (symboles)
for i in range(70):
    yy = rnd.uniform(63.8, 71.2)
    zz = rnd.uniform(1.1, 2.6)
    if rnd.random() < 0.35:
        I('csym', m_arc2('ring', 0, 360, 0.12, 18, 6), chalk, loc=(CL_X0 + 0.12, yy, zz), rot=(0, 0, math.pi / 2),
          scl=rnd.uniform(0.04, 0.1))
    else:
        I('cstroke', CUBE, chalk, loc=(CL_X0 + 0.12, yy, zz), rot=(rnd.uniform(-1.2, 1.2), 0, 0),
          scl=(0.004, rnd.uniform(0.04, 0.2), 0.008))
btxt = text_obj('btxt', 'RESTE.  RESTE.  RESTE.', (CL_X0 + 0.13, 67.6, 2.45), 0.32, chalk,
                rot=(math.pi / 2, 0, math.pi / 2), extrude=0.002)
btxt2 = text_obj('btxt2', 'TU ES DES NÔTRES', (CL_X0 + 0.13, 67.4, 1.45), 0.36, chalk,
                 rot=(math.pi / 2, 0, math.pi / 2), extrude=0.002)
# bureau du professeur
TDESK = Vector((-12.3, DOOR_Y, 0))
I('tdesk', RBD, wood, loc=TDESK + Vector((0, 0, 0.78)), scl=(0.45, 0.95, 0.05))
I('tdeskf', CUBE, wood, loc=TDESK + Vector((0.4, 0, 0.42)), scl=(0.03, 0.9, 0.34))
for sy in (-1, 1):
    I('tdeskside', CUBE, wood, loc=TDESK + Vector((0, sy * 0.9, 0.4)), scl=(0.42, 0.03, 0.38))
I('tbook', CUBE, mat('book', '#6a1b1b', rough=0.6), loc=TDESK + Vector((-0.05, 0.35, 0.86)), rot=(0, 0, 0.3),
  scl=(0.16, 0.22, 0.035))
I('tapple', SPH_LO, mat('apple', '#c62828', rough=0.3, coat=0.8), loc=TDESK + Vector((0.05, -0.55, 0.9)), scl=0.07)
I('tchair', CUBE, wood, loc=(-13.15, DOOR_Y, 0.5), scl=(0.27, 0.3, 0.04))
I('tchairb', CUBE, wood, loc=(-13.42, DOOR_Y, 0.95), scl=(0.03, 0.3, 0.45))
desk_lamp_m = mat('desklamp', '#2a4d3a', rough=0.3, metal=0.4)
I('dlamp', m_cone(), desk_lamp_m, loc=TDESK + Vector((-0.15, -0.75, 1.15)), scl=(0.14, 0.14, 0.12))
I('dlampp', CYL8, desk_lamp_m, loc=TDESK + Vector((-0.15, -0.75, 0.95)), scl=(0.02, 0.02, 0.17))
# bureaux des élèves
DESK_X = [-10.2, -8.4, -6.6, -4.8]
DESK_Y = [64.75, 67.25]
SEATS = []
for xi, x in enumerate(DESK_X):
    for yi, y in enumerate(DESK_Y):
        I('sdesk', RBD, desk_top, loc=(x - 0.45, y, 0.68), scl=(0.3, 0.5, 0.03))
        for (dx, dy) in ((-0.25, -0.42), (-0.25, 0.42), (0.2, -0.42), (0.2, 0.42)):
            I('sleg', CYL8, iron, loc=(x - 0.45 + dx * 0.9, y + dy, 0.34), scl=(0.02, 0.02, 0.33))
        I('schair', CUBE, wood, loc=(x + 0.12, y, 0.42), scl=(0.22, 0.24, 0.03))
        I('schairb', CUBE, wood, loc=(x + 0.34, y, 0.72), scl=(0.025, 0.22, 0.27))
        SEATS.append((x, y))
# fenêtres de la classe (mur nord) : lune
for x in (-11.0, -6.5):
    I('cwin', CUBE, moonwin, loc=(x, IY1 - 0.07, 2.0), scl=(1.0, 0.02, 0.9))
    I('cwinf', CUBE, sch_trim, loc=(x, IY1 - 0.06, 2.0), scl=(1.08, 0.015, 0.98))
# horloge de classe aux aiguilles folles
I('cclock', CYL, mat('cclock', '#f0ead8', rough=0.5), loc=(CL_X0 + 0.1, 70.9, 3.0), rot=(0, math.pi / 2, 0),
  scl=(0.28, 0.28, 0.03))
CCLOCK_HAND = E('cchand', loc=(CL_X0 + 0.14, 70.9, 3.0))
O('cchandm', CUBE, iron, loc=(0, 0, 0.11), scl=(0.01, 0.015, 0.11), parent=CCLOCK_HAND)
# lumières de la classe
CLASS_LIGHTS = [point_light('cl1', (-6.0, 64.5, CEIL - 0.3), 0.0, (0.75, 1.0, 0.7), 0.4, shadow=True),
                point_light('cl2', (-10.0, 68.0, CEIL - 0.3), 0.0, (0.75, 1.0, 0.7), 0.4, shadow=False)]
DESK_LIGHT = point_light('dl', TDESK + Vector((-0.1, -0.7, 1.0)), 0.0, (1.0, 0.6, 0.3), 0.1, shadow=False)
I('clfx', CUBE, lamp_fx, loc=(-6.0, 64.5, CEIL - 0.06), scl=(0.9, 0.25, 0.05))
I('clfx', CUBE, lamp_fx, loc=(-10.0, 68.0, CEIL - 0.06), scl=(0.9, 0.25, 0.05))
# porte de la classe (s'ouvre vers l'intérieur de la classe)
CLASS_DOOR = E('cldoor', loc=(CX0 - 0.07, DOOR_Y - 0.6, 0))
O('cldl', CUBE, cdoor, loc=(0, 0.6, 1.2), scl=(0.04, 0.59, 1.19), parent=CLASS_DOOR, bevel=0.02)
O('cldg', CUBE, cdglass, loc=(0, 0.6, 1.75), scl=(0.05, 0.3, 0.3), parent=CLASS_DOOR)
O('cldk', SPH_TINY, mat('gold', '#ffd24a'), loc=(0.07, 1.05, 1.1), scl=0.05, parent=CLASS_DOOR)

# ================================================================= PERSONNAGES (style bloc arrondi)
def skin_mat(c):
    return mat('skin_' + c, c, rough=0.45, spec=0.45, coat=0.25)

def cloth_mat(c):
    return mat('cloth_' + c, c, rough=0.55, spec=0.35, coat=0.1)

eye_white = mat('eyewhite', '#ffffff', rough=0.15, spec=0.6, coat=0.6)
eye_black = mat('eyeblack', '#14161c', rough=0.1, coat=1.0)
eye_hl = mat('eyehl', '#ffffff', rough=0.1, emit='#ffffff', estr=2.0)
glow_eye = mat('gloweye', '#e8f6ff', rough=0.2, emit='#d8f0ff', estr=0.0)
mouth_m = mat('mouth', '#5a1b23', rough=0.4)
blush_m = mat('blush', '#ff8aa0', rough=0.5)
CHARS = {}

def build_char(cid, cfg):
    s = cfg.get('scale', 1.0)
    skin = skin_mat(cfg['skin'])
    shirt = cloth_mat(cfg['shirt'])
    pants = cloth_mat(cfg['pants'])
    shoes = cloth_mat(cfg['shoes'])
    hairm = mat('hair_' + cfg['hair_col'], cfg['hair_col'], rough=0.35, spec=0.55, coat=0.4)
    root = E('ch_' + cid)
    sroot = E('chs_' + cid, parent=root)
    sroot.scale = (s, s, s)
    objs = []
    def A(*a, **k):
        ob = O(*a, **k)
        objs.append(ob)
        return ob
    A('body', RB, shirt, loc=(0, 0, 0.69), scl=(0.24, 0.165, 0.23), parent=sroot)
    A('pants', RB, pants, loc=(0, 0, 0.47), scl=(0.235, 0.16, 0.08), parent=sroot)
    if cfg.get('hoodie'):
        A('hood', RB, shirt, loc=(0, 0.15, 0.9), scl=(0.2, 0.08, 0.09), parent=sroot)
        A('pocket', RBS, cloth_mat(cfg['hoodie']), loc=(0, -0.17, 0.6), scl=(0.15, 0.01, 0.06), parent=sroot)
        for sx in (-1, 1):
            A('string', CYL8, cloth_mat('#ffffff'), loc=(sx * 0.06, -0.17, 0.82), scl=(0.012, 0.012, 0.06), parent=sroot)
    if cfg.get('backpack'):
        bp = cloth_mat(cfg['backpack'])
        A('bag', RB, bp, loc=(0, 0.23, 0.7), scl=(0.19, 0.09, 0.2), parent=sroot)
        A('bagp', RBS, cloth_mat('#ffd23f'), loc=(0, 0.33, 0.64), scl=(0.12, 0.025, 0.08), parent=sroot)
        for sx in (-1, 1):
            A('strap', CUBE, bp, loc=(sx * 0.12, -0.168, 0.74), scl=(0.03, 0.01, 0.16), parent=sroot)
    if cfg.get('tie'):
        A('tie', CUBE, cloth_mat(cfg['tie']), loc=(0, -0.168, 0.74), scl=(0.03, 0.008, 0.14), parent=sroot)
        A('collar', RBS, cloth_mat('#ffffff'), loc=(0, -0.12, 0.9), scl=(0.12, 0.05, 0.03), parent=sroot)
    neck = E('neck', loc=(0, 0, 0.92), parent=sroot)
    hc = E('hc', loc=(0, 0, 0.35), parent=neck)
    A('head', RB, skin, loc=(0, 0, 0), scl=(0.36, 0.33, 0.34), parent=hc)
    A('nose', SPH_LO, skin, loc=(0, -0.34, -0.06), scl=(0.04, 0.03, 0.032), parent=hc)
    for sx in (-1, 1):
        A('ear', RBS, skin, loc=(sx * 0.37, 0.0, -0.03), scl=(0.035, 0.06, 0.075), parent=hc)
        if not cfg.get('glow'):
            A('blush', SPH_LO, blush_m, loc=(sx * 0.22, -0.326, -0.11), scl=(0.06, 0.012, 0.032), parent=hc, shadow=False)
    eyes, pupils, hls = [], [], []
    for sx in (-1, 1):
        ep = E('eye', loc=(sx * 0.14, -0.325, 0.03), parent=hc)
        A('ew', SPH, glow_eye if cfg.get('glow') else eye_white, scl=(0.09, 0.04, 0.105), parent=ep)
        pupils.append(A('ep', SPH, eye_black, loc=(0, -0.03, -0.01), scl=(0.056, 0.025, 0.066), parent=ep))
        hls.append(A('eh', SPH_LO, eye_hl, loc=(0.022, -0.055, 0.025), scl=0.018, parent=ep, shadow=False))
        eyes.append(ep)
    brows = []
    for sx in (-1, 1):
        brows.append(A('brow', RBS, hairm, loc=(sx * 0.14, -0.335, 0.17), scl=(0.07, 0.018, 0.017), parent=hc))
    smile = A('smile', m_arc(), mouth_m, loc=(0, -0.33, -0.13), scl=(0.07, 0.07, 0.07), parent=hc)
    omouth = A('omouth', SPH, mouth_m, loc=(0, -0.33, -0.18), scl=(0.045, 0.02, 0.055), parent=hc)
    hs = cfg['hair']
    if hs in ('long', 'pigtails', 'bun', 'short', 'spiky'):
        A('hcap', RB, hairm, loc=(0, 0.06, 0.19), scl=(0.385, 0.33, 0.19), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.0), scl=(0.375, 0.17, 0.28), parent=hc)
        for bx in (-0.2, 0.0, 0.2):
            A('bang', RBS, hairm, loc=(bx, -0.31, 0.27), scl=(0.11, 0.06, 0.07), parent=hc)
    if hs == 'curly':
        # grosse coiffure bouclée (personnage principal)
        rnd = random.Random(42)
        pts = []
        for i in range(30):
            th = rnd.uniform(0, 2 * math.pi)
            ph = rnd.uniform(0.0, 1.25)
            d = Vector((math.cos(th) * math.sin(ph), math.sin(th) * math.sin(ph) * 0.95, math.cos(ph)))
            if d.y < -0.55 and d.z < 0.55:
                continue
            pts.append(d)
        for d in pts:
            A('curl', SPH_DECO, hairm, loc=Vector((d.x * 0.38, d.y * 0.36 + 0.04, d.z * 0.3 + 0.16)),
              scl=random.Random(int(d.x * 1000)).uniform(0.13, 0.17), parent=hc)
        for bx in (-0.22, -0.08, 0.07, 0.21):
            A('fcurl', SPH_DECO, hairm, loc=(bx, -0.3, 0.27), scl=(0.1, 0.08, 0.09), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.21, 0.02), scl=(0.37, 0.15, 0.27), parent=hc)
    elif hs == 'spiky':
        for dv in ((0, 0.1, 1), (0.6, 0.2, 0.8), (-0.6, 0.2, 0.8), (0.3, 0.8, 0.6), (-0.3, 0.8, 0.6)):
            d = Vector(dv).normalized()
            A('spike', CONE, hairm, loc=d * 0.42 + Vector((0, 0.05, 0.12)), rot=d.to_track_quat('Z', 'Y').to_euler(),
              scl=(0.13, 0.13, 0.26), parent=hc)
    elif hs == 'long':
        A('hlong', RB, hairm, loc=(0, 0.19, -0.28), scl=(0.38, 0.14, 0.42), parent=hc)
        for sx in (-1, 1):
            A('lock', RB, hairm, loc=(sx * 0.37, -0.08, -0.2), scl=(0.07, 0.14, 0.36), parent=hc)
    elif hs == 'pigtails':
        for sx in (-1, 1):
            A('tail', SPH, hairm, loc=(sx * 0.47, 0.08, 0.05), scl=(0.15, 0.15, 0.24), parent=hc)
            A('tie', SPH_LO, cloth_mat('#ff4081'), loc=(sx * 0.39, 0.08, 0.12), scl=0.05, parent=hc)
    elif hs == 'bun':
        A('bunb', SPH, hairm, loc=(0, 0.1, 0.45), scl=0.16, parent=hc)
    elif hs == 'afro':
        A('afro', SPH, hairm, loc=(0, 0.06, 0.14), scl=(0.5, 0.48, 0.44), parent=hc)
    elif hs == 'cap':
        A('hback', RB, hairm, loc=(0, 0.2, 0.02), scl=(0.37, 0.15, 0.2), parent=hc)
        capm = cloth_mat(cfg.get('cap_col', '#1e88e5'))
        A('capd', RB, capm, loc=(0, 0.01, 0.25), scl=(0.39, 0.36, 0.135), parent=hc)
        A('capb', SPH_LO, capm, loc=(0, 0.0, 0.39), scl=0.04, parent=hc)
        A('brim', RBS, capm, loc=(0, -0.38, 0.19), rot=(0.1, 0, 0), scl=(0.24, 0.16, 0.02), parent=hc)
    elif hs == 'bald':
        for sx in (-1, 1):
            A('tuftw', RB, hairm, loc=(sx * 0.35, 0.1, 0.02), scl=(0.06, 0.18, 0.14), parent=hc)
        A('stache', RB, hairm, loc=(0, -0.345, -0.1), scl=(0.12, 0.03, 0.035), parent=hc)
        gl = m_arc2('ring', 0, 360, 0.12, 18, 6)
        for sx in (-1, 1):
            A('glass', gl, eye_black, loc=(sx * 0.14, -0.37, 0.03), scl=0.1, parent=hc)
    elif hs == 'slick':
        A('hcap', RB, hairm, loc=(0, 0.05, 0.22), scl=(0.37, 0.35, 0.14), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.02), scl=(0.36, 0.15, 0.24), parent=hc)
    arms = []
    for sx in (-1, 1):
        sh = E('shoulder', loc=(sx * 0.27, 0, 0.86), parent=sroot)
        A('arm', m_capsule(0.065, 0.33), shirt, parent=sh)
        A('hand', SPH_LO, skin, loc=(0, 0, -0.355), scl=0.072, parent=sh)
        arms.append(sh)
    legs = []
    for sx in (-1, 1):
        hp = E('hip', loc=(sx * 0.11, 0, 0.42), parent=sroot)
        A('leg', m_capsule(0.075, 0.32), pants, parent=hp)
        A('shoe', RBS, shoes, loc=(0, -0.04, -0.345), scl=(0.085, 0.13, 0.06), parent=hp)
        legs.append(hp)
    if cfg.get('cane'):
        cane = E('cane', loc=(0, 0, -0.36), parent=arms[1])
        A('canes', CYL8, mat('canew', '#6d4c41', rough=0.5), loc=(0, -0.04, -0.3), scl=(0.018, 0.018, 0.34),
          parent=cane)
    CHARS[cid] = dict(root=root, sroot=sroot, neck=neck, hc=hc, eyes=eyes, pupils=pupils, hls=hls, brows=brows,
                      smile=smile, omouth=omouth, arms=arms, legs=legs, scale=s, cfg=cfg, objs=objs, vis=True)

CHAR_CFG = {
    # le nouveau : grosse coiffure bouclée, sweat jaune, sac rouge
    'noa':  dict(skin='#ffc49a', hair='curly', hair_col='#5a3420', shirt='#ffc81f', hoodie='#f0b400',
                 pants='#2c4fa3', shoes='#ffffff', backpack='#e53935'),
    'mia':  dict(skin='#ffc4a0', hair='long', hair_col='#8e4fe0', shirt='#ff6fae', pants='#5a2d82', shoes='#ffffff'),
    'papy': dict(skin='#ffbe98', hair='bald', hair_col='#f4f4f4', shirt='#8d6e63', pants='#5d4037', shoes='#3e2723',
                 scale=1.12, cane=True),
    'tom':  dict(skin='#c98b5e', hair='cap', hair_col='#2b1d14', cap_col='#1e88e5', shirt='#43c463', pants='#3b3b4f',
                 shoes='#e53935'),
    'max':  dict(skin='#f1c27d', hair='spiky', hair_col='#3e7bff', shirt='#ab47bc', pants='#263238', shoes='#ffca28'),
    'lina': dict(skin='#ffc9a6', hair='pigtails', hair_col='#ffcc33', shirt='#29b6f6', pants='#ffffff', shoes='#ef5350',
                 scale=0.92),
    'kim':  dict(skin='#ffc4a0', hair='bun', hair_col='#222222', shirt='#ff5252', pants='#ffffff', shoes='#7e57c2',
                 scale=0.92),
    'zoe':  dict(skin='#8d5a3b', hair='afro', hair_col='#2a1a12', shirt='#ff7043', pants='#26a69a', shoes='#fff176'),
}
# élèves de la classe : teint pâle, uniforme, yeux lumineux
STUDENT_HAIR = [('short', '#3b2a1e'), ('long', '#1f1f1f'), ('cap', '#2a2a2a'), ('bun', '#4a3020'),
                ('spiky', '#2d2d3a'), ('pigtails', '#3a2a1a'), ('afro', '#1d1510')]
STUDENTS = []
for i in range(7):
    hs, hc_ = STUDENT_HAIR[i]
    cid = 'st%d' % i
    CHAR_CFG[cid] = dict(skin='#cfc7dc', hair=hs, hair_col=hc_, cap_col='#3b4466', shirt='#3b4466', pants='#5b5f6e',
                         shoes='#22232a', tie='#7a1f2b', glow=True, scale=0.95 + 0.04 * (i % 3))
    STUDENTS.append(cid)
# le nouveau, à la fenêtre, à la fin
CHAR_CFG['noa_w'] = dict(CHAR_CFG['noa'], skin='#d9cdd6', glow=True)
for cid, cfg in CHAR_CFG.items():
    build_char(cid, cfg)

def set_visible(cid, v):
    c = CHARS[cid]
    if c['vis'] == v:
        return
    for ob in c['objs']:
        ob.hide_render = not v
    c['vis'] = v

# ----------------------------------------------------------------- LE PROFESSEUR
T = {}
t_skin = skin_mat('#b3a6cc')
t_suit = cloth_mat('#2a2438')
t_hair = mat('t_hair', '#121016', rough=0.3, spec=0.7, coat=0.7)
t_eye = mat('t_eye', '#f2efe6', rough=0.2, emit='#ffc828', estr=0.0)
t_teeth = mat('t_teeth', '#fffdf2', rough=0.3, coat=0.4)
troot = E('teacher')
tsroot = E('tsroot', parent=troot)
T['root'], T['sroot'] = troot, tsroot
T['objs'] = []
def TA(*a, **k):
    ob = O(*a, **k)
    T['objs'].append(ob)
    return ob
TA('tbody', RB, t_suit, loc=(0, 0, 1.42), scl=(0.27, 0.17, 0.4), parent=tsroot)
TA('tshirt', CUBE, cloth_mat('#e8e4ef'), loc=(0, -0.168, 1.62), scl=(0.09, 0.01, 0.2), parent=tsroot)
TA('ttie', CUBE, cloth_mat('#8e1022'), loc=(0, -0.18, 1.55), scl=(0.035, 0.01, 0.22), parent=tsroot)
TA('tpants', RB, t_suit, loc=(0, 0, 1.0), scl=(0.25, 0.16, 0.08), parent=tsroot)
T['legs'] = []
for sx in (-1, 1):
    hp = E('thip', loc=(sx * 0.12, 0, 0.98), parent=tsroot)
    TA('tleg', m_capsule(0.085, 0.95), t_suit, parent=hp)
    TA('tshoe', RBS, cloth_mat('#111111'), loc=(0, -0.06, -0.97), scl=(0.09, 0.16, 0.06), parent=hp)
    T['legs'].append(hp)
T['arms'] = []
for sx in (-1, 1):
    sh = E('tsh', loc=(sx * 0.31, 0, 1.75), parent=tsroot)
    TA('tarm', m_capsule(0.07, 0.8), t_suit, parent=sh)
    hand = E('thand', loc=(0, 0, -0.82), parent=sh)
    TA('tpalm', SPH_LO, t_skin, loc=(0, 0, -0.03), scl=(0.07, 0.05, 0.09), parent=hand)
    for k, fx in enumerate((-0.045, -0.015, 0.015, 0.045)):
        TA('tfing', m_capsule(0.014, 0.17), t_skin, loc=(fx, 0, -0.08), parent=hand)
    T['arms'].append(sh)
tneck = E('tneck', loc=(0, 0, 1.82), parent=tsroot)
T['neck'] = tneck
T['neckm'] = TA('tneckm', CYL, t_skin, loc=(0, 0, 0.1), scl=(0.065, 0.065, 0.1), parent=tneck)
thc = E('thc', loc=(0, 0, 0.32), parent=tneck)
T['hc'] = thc
TA('thead', RB, t_skin, loc=(0, 0, 0), scl=(0.27, 0.25, 0.34), parent=thc)
TA('thair', RB, t_hair, loc=(0, 0.04, 0.27), scl=(0.28, 0.27, 0.09), parent=thc)
TA('thairb', RB, t_hair, loc=(0, 0.18, 0.06), scl=(0.275, 0.1, 0.25), parent=thc)
TA('tnose', RBS, t_skin, loc=(0, -0.27, -0.03), scl=(0.03, 0.05, 0.07), parent=thc)
ring = m_arc2('ring', 0, 360, 0.12, 18, 6)
T['eyes'], T['pupils'] = [], []
for sx in (-1, 1):
    TA('tglass', ring, eye_black, loc=(sx * 0.11, -0.27, 0.06), scl=0.085, parent=thc)
    ew = TA('teye', SPH, t_eye, loc=(sx * 0.11, -0.25, 0.06), scl=(0.065, 0.03, 0.06), parent=thc)
    T['eyes'].append(ew)
    T['pupils'].append(TA('tpup', SPH_LO, eye_black, loc=(sx * 0.11, -0.276, 0.06), scl=(0.012, 0.008, 0.045),
                          parent=thc))
T['brows'] = []
for sx in (-1, 1):
    T['brows'].append(TA('tbrow', RBS, t_hair, loc=(sx * 0.11, -0.262, 0.17), rot=(0, sx * 0.35, 0),
                         scl=(0.07, 0.015, 0.015), parent=thc))
T['mline'] = TA('tmline', CUBE, mouth_m, loc=(0, -0.255, -0.17), scl=(0.06, 0.01, 0.008), parent=thc)
grin = E('tgrin', loc=(0, -0.248, -0.1), parent=thc)
T['grin'] = grin
TA('tgrinm', m_arc2('grin', 200, 340, 0.2, 24, 8), mouth_m, scl=(1.0, 0.3, 1.0), parent=grin)
for i in range(11):
    th = math.radians(210 + 120 * i / 10)
    TA('ttooth', CUBE, t_teeth, loc=(math.cos(th) * 1.0, -0.12, math.sin(th) * 1.0 + 0.1), rot=(0, -th - math.pi / 2, 0),
       scl=(0.07, 0.05, 0.11), parent=grin)
grin.scale = (0.001, 0.001, 0.001)

# ================================================================= fusion des décors statiques
bpy.context.view_layer.update()
for root, _ in HOUSES:
    merge_objects(_descendants(root), 'house_m', root)
for root, _ in TREES:
    merge_objects(_descendants(root), 'tree_m', root)
CLOUD_M = []
for root, _, _ in CLOUDS:
    cm = merge_objects(_descendants(root), 'cloud_m', root)
    cm.visible_shadow = False
    CLOUD_M.append(cm)
statics = [ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
           and ob.name.split('.')[0] in ('bush', 'pole', 'bulb', 'walk', 'hill', 'road')]
merge_objects(statics, 'static_m')
merge_objects([ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
               and ob.name.split('.')[0] in ('flower', 'dash')], 'static_ns').visible_shadow = False
STARS = merge_objects([ob for ob in list(COLL.objects) if ob.type == 'MESH' and ob.name.startswith('skystar')],
                      'stars_m')
STARS.visible_shadow = False
SCHOOL_M = merge_objects(SCHOOL_STATIC, 'school_m')
INTERIOR_M = merge_objects(INTERIOR, 'interior_m')
print('OBJETS APRES FUSION :', len(COLL.objects))

# ================================================================= ANIMATION
NIGHT0, NIGHT1 = 31.0, 75.9
BLACK_T = 73.2

def is_night(t):
    return NIGHT0 <= t < NIGHT1

def day_play(t):
    """Les enfants jouent (et ne sont pas figés)."""
    return t < 23.3 or t >= NIGHT1

def heading_to(p, q):
    p, q = Vector(p), Vector(q)
    return math.atan2(q[0] - p[0], -(q[1] - p[1]))

def fwd(h):
    return Vector((math.sin(h), -math.cos(h), 0))

# ----- trajectoires (t, x, y) ; un même instant répété = saut (coupe)
PATHS = {
    'noa': [(0, 0.6, -40.0), (19.0, 0.6, -26.0), (21.3, 0.4, -8.9), (31.0, 0.4, -8.9),
            (31.0001, 6.6, NOA_HOUSE[1]), (31.5, 6.6, NOA_HOUSE[1]), (32.9, 4.6, NOA_HOUSE[1]), (34.1, 4.6, NOA_HOUSE[1]),
            (35.6, 1.2, -14.6), (37.5, 1.0, -7.0), (37.5001, 0.4, 40.6), (40.6, 0.15, 48.3), (42.3, 0.15, 48.3),
            (44.2, 0.1, 52.55), (47.2, 0.1, 52.55), (51.0, 0.0, 61.0), (55.5, 0.0, 61.0), (57.0, -0.75, DOOR_Y),
            (59.6, -0.75, DOOR_Y), (60.9, -2.55, DOOR_Y)],
    'mia':  [(0, -2.8, -6.2)],
    'papy': [(0, -6.0, 0.6), (7.7, -6.0, 0.6), (10.2, -3.9, -4.4)],
    'tom':  [(0, -1.4, -3.0), (23.5, -1.4, -3.0), (24.5, -0.5, -6.4), (31.0, -0.5, -6.4), (31.0001, -1.4, -3.0)],
    'max':  [(0, 2.6, -3.0)],
    'zoe':  [(0, 3.7, -5.6)],
}
CIRCLE = {'lina': (Vector((2.9, -10.2)), 1.25, 0.0), 'kim': (Vector((2.9, -10.2)), 1.25, math.pi)}
OMEGA = 2.3

def path_eval(p, t):
    if t <= p[0][0]:
        return Vector((p[0][1], p[0][2])), Vector((0, 0)), 0.0
    dist = 0.0
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        if t1 - t0 < 0.01:
            continue
        seg = math.hypot(x1 - x0, y1 - y0)
        if t < t1:
            u = (t - t0) / (t1 - t0)
            return (Vector((lerp(x0, x1, u), lerp(y0, y1, u))),
                    Vector(((x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0))), dist + seg * u)
        dist += seg
    return Vector((p[-1][1], p[-1][2])), Vector((0, 0)), dist

def last_heading(p, t):
    h = None
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        if t0 > t:
            break
        if t1 - t0 >= 0.01 and math.hypot(x1 - x0, y1 - y0) > 1e-3:
            h = math.atan2(x1 - x0, -(y1 - y0))
    return h

def stop_time(p, t):
    ts = 0.0
    for i in range(len(p) - 1):
        t0, x0, y0 = p[i]
        t1, x1, y1 = p[i + 1]
        if t0 > t:
            break
        if t1 - t0 < 0.01 or math.hypot(x1 - x0, y1 - y0) > 1e-3:
            ts = t1
    return ts

def circle_theta(cid, t):
    c, r, ph = CIRCLE[cid]
    if t < 23.3:
        th = OMEGA * t
    elif t < NIGHT1:
        th = OMEGA * 23.3 + OMEGA * 0.35 * (1 - math.exp(-(t - 23.3) / 0.35))
    else:
        th = OMEGA * t
    return th + ph

# ----- expressions
EXP_PARAMS = {
    # yeux, pupille, sourcils(haut), angle sourcils, sourire, bouche O
    'happy':      (1.0, 1.0, 0.00, 0.0, 1.0, 0.0),
    'joy':        (1.1, 1.05, 0.05, 0.1, 1.5, 0.0),
    'neutral':    (1.0, 1.0, 0.0, 0.0, 0.25, 0.0),
    'surprised':  (1.25, 0.75, 0.06, 0.0, 0.0, 1.0),
    'scared':     (1.28, 0.62, 0.05, 0.4, 0.0, 0.8),
    'terrified':  (1.38, 0.5, 0.08, 0.5, 0.0, 1.15),
    'curious':    (1.08, 1.0, 0.03, -0.15, 0.4, 0.0),
    'worried':    (1.05, 0.9, 0.03, 0.35, 0.0, 0.3),
    'serious':    (0.92, 1.0, -0.02, -0.3, 0.0, 0.0),
    'determined': (0.95, 1.0, -0.02, -0.35, 0.25, 0.0),
    'blank':      (1.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    'eerie':      (1.0, 0.0, -0.02, -0.2, 0.7, 0.0),
}
EXPR = {
    'noa': [(0, 'happy'), (21.3, 'curious'), (23.35, 'surprised'), (24.6, 'worried'), (27.8, 'determined'),
            (31.0, 'determined'), (33.0, 'curious'), (37.5, 'determined'), (39.45, 'scared'), (41.9, 'determined'),
            (47.3, 'worried'), (51.25, 'terrified'), (53.6, 'scared'), (55.5, 'worried'), (57.3, 'surprised'),
            (60.45, 'terrified'), (62.5, 'scared'), (66.85, 'terrified')],
    'mia': [(0, 'happy'), (8.3, 'curious'), (10.4, 'worried'), (14.0, 'scared'), (19.0, 'happy'), (23.35, 'worried'),
            (NIGHT1, 'joy')],
    'papy': [(0, 'serious'), (13.0, 'worried')],
    'tom': [(0, 'joy'), (23.35, 'surprised'), (24.4, 'serious'), (NIGHT1, 'joy')],
    '_kid': [(0, 'joy'), (23.35, 'surprised'), (24.3, 'worried'), (NIGHT1, 'joy')],
    '_student': [(0, 'blank'), (73.2, 'eerie')],
    'noa_w': [(0, 'blank'), (78.25, 'eerie')],
}

def expr_at(cid, t):
    tl = EXPR.get(cid) or (EXPR['_student'] if cid.startswith('st') else EXPR['_kid'])
    cur, prev, tc = tl[0][1], tl[0][1], 0.0
    for tt, name in tl:
        if t >= tt:
            prev, cur, tc = cur, name, tt
    k = sstep(tc, tc + 0.25, t)
    a, b = EXP_PARAMS[prev], EXP_PARAMS[cur]
    return [lerp(a[i], b[i], k) for i in range(6)]

# ----- état d'un personnage (fonction pure du temps, mise en cache)
_STATE = {}

def school_pt():
    return Vector((0, 56, 6))

def teacher_head_world(t):
    rise = sm5((t - 70.6) / 2.2)
    stretch = sm5((t - 71.4) / 1.8)
    sz = 1.0 + 0.12 * stretch
    L = lerp(0.2, 0.75, stretch)
    return Vector((-13.1, DOOR_Y, lerp(-0.5, 0.0, rise) + sz * (1.82 + L + 0.12)))

def look_target(cid, t, pos):
    noa = noa_head(t)
    if cid == 'noa':
        if t < 21.3:
            return None
        if t < 27.8:
            return cstate('tom', t)['pos'] + Vector((0, 0, 1.25)) if t >= 23.4 else Vector((-0.5, -3.5, 1.2))
        if t < 31.0:
            return school_pt()
        if 33.0 <= t < 34.1:
            side = -1 if t < 33.55 else 1
            return pos + Vector((side * 5, -0.5 * side, 1.3))
        if 37.5 <= t < 42.3:
            return Vector((0, 54, 4.5 + 2 * sstep(39.4, 40.5, t)))
        if 51.2 <= t < 52.15:
            return BELL_POS
        if 52.15 <= t < 55.5:
            return Vector((0.0, 53.5, 1.4))
        if 57.0 <= t < 60.4:
            return Vector((-3.0, DOOR_Y, 1.3))
        if t >= 60.4:
            if t < 62.0:
                return Vector((-6.5, DOOR_Y, 1.0))
            return teacher_head_world(t)
        return None
    if cid == 'mia':
        if 8.0 <= t < 10.4:
            return Vector((-3.6, -4.6, 1.5)) if t > 9.0 else Vector((-1.0, -3.0, 1.0))
        if 10.4 <= t < 14.0:
            return Vector((-3.9, -4.4, 1.7))
        if 14.0 <= t < 19.0:
            return school_pt()
        if 23.35 <= t < 31:
            return noa
        return None
    if cid == 'papy':
        if t < 10.2:
            return None
        if t < 14.0:
            return Vector((-2.8, -6.2, 1.1))
        if t < 23.35:
            return school_pt()
        return noa
    if cid in ('tom', 'max', 'zoe', 'lina', 'kim') and 23.35 <= t < 31:
        return noa
    if cid == 'tom' and day_play(t):
        return BALL_POS(t)
    if cid == 'max' and day_play(t):
        return BALL_POS(t)
    return None

def noa_head(t):
    p, _, _ = path_eval(PATHS['noa'], t)
    return Vector((p.x, p.y, 1.3))

def cstate(cid, t):
    key = (cid, round(t, 4))
    if key in _STATE:
        return _STATE[key]
    c = CHARS[cid]
    s = c['scale']
    st = dict(pos=Vector((0, 0, 0)), heading=0.0, moving=False, run=False, dist=0.0, speed=0.0, hop=0.0, sit=False,
              visible=True)
    if cid in CIRCLE:
        cc, r, ph = CIRCLE[cid]
        th = circle_theta(cid, t)
        th2 = circle_theta(cid, t + 0.05)
        p = cc + Vector((math.cos(th), math.sin(th))) * r
        p2 = cc + Vector((math.cos(th2), math.sin(th2))) * r
        v = (p2 - p) / 0.05
        st['pos'] = Vector((p.x, p.y, 0))
        st['speed'] = v.length
        st['dist'] = r * th
        st['moving'] = v.length > 0.2
        st['run'] = v.length > 2.0
        st['heading'] = math.atan2(v.x, -v.y) if v.length > 0.05 else heading_to((p.x, p.y), (0.4, -8.9))
        if not day_play(t):
            hd = math.atan2(v.x, -v.y) if v.length > 0.05 else st['heading']
            st['heading'] = alerp(math.atan2(-math.sin(th), math.cos(th)) if False else hd,
                                  heading_to((p.x, p.y), (0.4, -8.9)), sstep(23.5, 24.2, t))
        st['visible'] = not is_night(t)
    elif cid.startswith('st'):
        i = int(cid[2:])
        seats = [s_ for s_ in SEATS if s_ != (DESK_X[-1], DESK_Y[1])]
        x, y = seats[i]
        st['pos'] = Vector((x + 0.12, y, 0.0))
        st['heading'] = -math.pi / 2       # face au tableau (-X)
        st['sit'] = True
        st['visible'] = 44.0 <= t < NIGHT1
    elif cid == 'noa_w':
        st['pos'] = Vector((NOA_WIN[0], SY0 + 0.75, NOA_WIN[1] - 1.18))
        st['heading'] = 0.0
        st['visible'] = t >= NIGHT1
    else:
        p = PATHS[cid]
        pos, vel, dist = path_eval(p, t)
        st['pos'] = Vector((pos.x, pos.y, 0))
        st['speed'] = vel.length
        st['dist'] = dist
        st['moving'] = vel.length > 0.05
        st['run'] = vel.length > 3.3
        if st['moving']:
            acc = Vector((0, 0))
            for dt in (-0.15, -0.07, 0, 0.07, 0.15):
                pe = path_eval(p, t + dt)
                acc += pe[1]
            st['heading'] = math.atan2(acc.x, -acc.y) if acc.length > 1e-3 else 0.0
        else:
            hm = last_heading(p, t)
            st['heading'] = hm if hm is not None else 0.0
        # orientations de repos
        if cid == 'noa':
            if 31.0 <= t < 31.5:
                st['heading'] = -math.pi / 2
            if 47.2 > t >= 44.2:
                st['heading'] = 0.0 + math.pi
            if 52.15 <= t < 55.5:
                st['heading'] = alerp(math.pi, 0.0, sstep(52.15, 52.55, t))
            if 57.0 <= t < 59.6:
                st['heading'] = alerp(st['heading'], -math.pi / 2, sstep(57.0, 57.4, t))
            if t >= 60.9:
                st['heading'] = -math.pi / 2
            st['visible'] = 19.0 <= t < NIGHT1
        elif cid == 'papy':
            st['visible'] = 7.6 <= t < 31.0
            st['run'] = False
        elif cid in ('mia', 'max', 'zoe', 'tom'):
            st['visible'] = not is_night(t)
            if cid == 'mia':
                st['heading'] = heading_to((pos.x, pos.y), (0.4, -3.0))
                if 9.4 <= t < 14.3:
                    st['heading'] = alerp(st['heading'], heading_to((pos.x, pos.y), (-3.9, -4.4)),
                                          sstep(9.4, 10.0, t) * (1 - sstep(13.8, 14.3, t)))
            if cid == 'max':
                st['heading'] = heading_to((pos.x, pos.y), (-1.4, -3.0))
            if cid == 'tom' and not st['moving']:
                st['heading'] = heading_to((pos.x, pos.y), (2.6, -3.0)) if day_play(t) else \
                    heading_to((pos.x, pos.y), (0.4, -8.9))
            if cid == 'zoe':
                st['heading'] = heading_to((pos.x, pos.y), (0.0, -5.0))
                if day_play(t):
                    st['hop'] = 0.32 * abs(math.sin(math.pi * t / 0.55))
        # rotation progressive vers la cible au repos
    tgt = look_target(cid, t, st['pos'])
    st['target'] = tgt
    if not st['moving'] and not st['sit'] and tgt is not None and cid in ('mia', 'papy', 'tom', 'max', 'zoe') \
            and not day_play(t):
        h_t = heading_to(st['pos'], tgt)
        st['heading'] = alerp(st['heading'], h_t, sstep(23.4, 24.1, t) if t < 31 else 1.0)
    if cid == 'papy' and 10.2 <= t and not st['moving']:
        st['heading'] = alerp(st['heading'], heading_to(st['pos'], (-2.8, -6.2)), sstep(10.2, 10.8, t))
        if 14.0 <= t < 23.35:
            st['heading'] = alerp(st['heading'], heading_to(st['pos'], (0, 56)), sstep(14.0, 14.8, t))
    _STATE[key] = st
    return st

# ----- ballon
ball = O('ball', SPH, mat('ballm', '#ff3d3d', rough=0.3, coat=0.8), scl=0.13)
O('ballstripe', m_arc2('ring', 0, 360, 0.12, 18, 6), mat('ballw', '#ffffff', rough=0.3), scl=1.0, parent=ball)
TOM_P, MAX_P = Vector((-1.4, -3.0, 0.95)), Vector((2.6, -3.0, 0.95))

def BALL_POS(t):
    if not day_play(t):
        tp = cstate('tom', t)
        return tp['pos'] + fwd(tp['heading']) * 0.28 + Vector((0, 0, 0.78))
    per = 2.6
    u = (t % per) / per
    if u < 0.5:
        a, b, k = TOM_P, MAX_P, u / 0.5
    else:
        a, b, k = MAX_P, TOM_P, (u - 0.5) / 0.5
    p = a.lerp(b, k)
    p.z += 1.3 * math.sin(math.pi * k)
    return p

# ----- application sur un personnage
def set_char(cid, t):
    c = CHARS[cid]
    st = cstate(cid, t)
    set_visible(cid, st['visible'])
    if not st['visible']:
        c['root'].location = (0, 0, -80)
        return st
    s = c['scale']
    pos, heading = st['pos'], st['heading']
    moving, run = st['moving'], st['run']
    stride = 1.5 if run else 0.85
    phase = st['dist'] / stride * 2 * math.pi
    amp_leg = (0.95 if run else 0.55) if moving else 0.0
    amp_arm = (1.1 if run else 0.5) if moving else 0.0
    bob = (0.07 if run else 0.03) * abs(math.sin(phase)) if moving else 0.0
    lean = 0.25 if run else (0.05 if moving else 0.0)
    # marche furtive la nuit
    if cid == 'noa' and is_night(t) and moving:
        lean = 0.12
        amp_arm = 0.35
    breathe = 1.0 + 0.012 * math.sin(t * 2.4 + HSEED(cid) % 7)
    c['root'].location = pos + Vector((0, 0, bob + st['hop']))
    c['root'].rotation_euler = (0, 0, heading)
    c['sroot'].rotation_euler = (lean, 0, 0)
    c['sroot'].scale = (s, s, s * breathe)
    sit = st['sit']
    for i, hp in enumerate(c['legs']):
        sg = 1 if i == 0 else -1
        if sit:
            hp.rotation_euler = (-1.45, 0, 0)
        elif st['hop'] > 0:
            hp.rotation_euler = (sg * 0.15 - 0.25 * (st['hop'] / 0.32), 0, 0)
        else:
            hp.rotation_euler = (sg * amp_leg * math.sin(phase), 0, 0)
    es, ps, br, ba, sm, om = expr_at(cid, t)
    for i, sh in enumerate(c['arms']):
        sg = 1 if i == 0 else -1
        rx = -sg * amp_arm * math.sin(phase)
        ry = sg * 0.15
        if run and om > 0.5:
            rx = lerp(rx, -2.4 + 0.3 * math.sin(t * 13 + i * 2), 0.8)
        if cid in ('tom', 'max') and day_play(t):
            # rattraper / lancer le ballon
            per = 2.6
            u = (t % per) / per
            near = (abs(u - (0.0 if cid == 'tom' else 0.5)) if cid == 'max' else min(u, 1 - u))
            if cid == 'max':
                near = abs(u - 0.5)
            k = 1 - sstep(0.06, 0.2, near)
            rx = lerp(rx, -1.35, k)
            ry = lerp(ry, sg * 0.35, k)
        if cid == 'tom' and 23.3 <= t < NIGHT1:
            rx, ry = -0.9, sg * 0.45     # tient le ballon
        if st['hop'] > 0:
            rx = -2.6 + 0.2 * math.sin(t * 11 + i)
            ry = sg * 0.4
        if cid == 'papy' and i == 1:
            rx, ry = -0.35, 0.1
        if cid == 'noa':
            if 44.5 <= t < 47.2:              # pousse la porte
                k = sstep(44.5, 44.9, t) * (1 - sstep(46.9, 47.2, t))
                rx = lerp(rx, -1.45, k)
                ry = lerp(ry, sg * 0.05, k)
            if 21.4 <= t < 23.3 and i == 1:   # geste en posant la question
                k = sstep(21.4, 21.7, t) * (1 - sstep(23.0, 23.3, t))
                rx = lerp(rx, -1.0 + 0.15 * math.sin(t * 6), k)
            if es > 1.3:                      # terrifié : mains vers le visage
                rx = lerp(rx, -2.2, 0.7)
                ry = lerp(ry, -sg * 0.35, 0.7)
        if cid == 'mia' and 8.35 <= t < 10.2 and i == 0:
            k = sstep(8.35, 8.6, t) * (1 - sstep(9.9, 10.2, t))
            rx = lerp(rx, -1.2, k)
        if sit:
            rx, ry = -0.9, sg * 0.05
        if not moving and not sit and st['hop'] == 0:
            rx += 0.04 * math.sin(t * 1.7 + i)
        sh.rotation_euler = (rx, ry, 0)
    # tête
    tgt = st['target']
    hy, hp_ = 0.0, 0.0
    if tgt is not None:
        hw = pos + Vector((0, 0, 1.3 * s))
        d = tgt - hw
        hy = clamp(wrap(math.atan2(d.x, -d.y) - heading), -1.2, 1.2)
        hp_ = clamp(-math.atan2(d.z, math.hypot(d.x, d.y)), -0.75, 0.6)
    if cid.startswith('st'):
        i = int(cid[2:])
        k = sm5((t - 60.4 - 0.05 * i) / 0.3)
        hy = math.pi * k * (1 if i % 2 else -1)
        hp_ = 0.12 * (1 - k) + (-0.08) * k
        if t >= BLACK_T:
            hy = math.pi * (1 if i % 2 else -1)
    if cid == 'noa' and 33.0 <= t < 34.1:
        hy = 0.9 * math.sin((t - 33.0) / 1.1 * 2 * math.pi)
    if cid == 'noa_w':
        hp_ = 0.12
        hy = 0.08 * math.sin(t * 0.7)
    if moving:
        hp_ += 0.03 * math.sin(phase * 2)
    if es > 1.3 and not cid.startswith('st'):
        hy += 0.025 * math.sin(t * 31)
    c['neck'].rotation_euler = (hp_, 0, hy)
    # visage
    blink = 1.0
    bp = 3.1 + (HSEED(cid) % 13) * 0.17
    ph = (t + (HSEED(cid) % 17) * 0.23) % bp
    if ph < 0.13 and es < 1.2 and not c['cfg'].get('glow'):
        blink = max(0.08, abs(ph - 0.065) / 0.065)
    if es > 1.25:
        es += 0.02 * math.sin(t * 30)
    for i, ep in enumerate(c['eyes']):
        ep.scale = (es, es, es * blink)
        c['pupils'][i].scale = (0.056 * ps, 0.025, 0.066 * ps) if ps > 0.02 else (0, 0, 0)
        c['pupils'][i].hide_render = ps <= 0.02
        c['hls'][i].hide_render = ps <= 0.02
    for i, b in enumerate(c['brows']):
        sg = -1 if i == 0 else 1
        b.location.z = 0.17 + br
        b.rotation_euler = (0, sg * ba, 0)
    # bouche qui parle
    talk = talk_amount(cid, t)
    om = max(om, talk)
    if talk > 0.05:
        sm = min(sm, 0.3)
    c['smile'].scale = (0.07, 0.07, 0.07 * clamp(sm, 0.01, 2.0)) if sm > 0.02 else (0, 0, 0)
    c['omouth'].scale = (0.045 * (0.8 + 0.2 * om), 0.02, 0.055 * om) if om > 0.02 else (0, 0, 0)
    c['smile'].hide_render = sm <= 0.02
    c['omouth'].hide_render = om <= 0.02
    st['phase'] = phase
    return st

SPEAKER = {'d01': 'mia', 'd02': 'papy', 'd03': 'noa', 'd04': 'tom', 'd05': 'teacher', 'd06': 'teacher'}
TALK_WIN = {'mia': [(8.35, 10.0)], 'papy': [(10.35, 13.85)], 'noa': [(21.4, 23.2)], 'tom': [(24.55, 27.5)],
            'teacher': [(64.1, 66.7), (73.45, 75.8)]}

def talk_amount(cid, t):
    for a, b in TALK_WIN.get(cid, []):
        if a <= t < b:
            v = 0.5 + 0.5 * math.sin(t * 23.0 + 1.3 * math.sin(t * 7.1))
            return 0.35 + 0.65 * v * v
    return 0.0

# ----- professeur
def set_teacher(t):
    vis = 44.0 <= t < NIGHT1
    for ob in T['objs']:
        ob.hide_render = not vis
    if not vis:
        troot.location = (0, 0, -80)
        return
    rise = sm5((t - 70.6) / 2.2)
    stretch = sm5((t - 71.4) / 1.8)
    troot.location = (-13.15, DOOR_Y, lerp(-0.5, 0.0, rise))
    troot.rotation_euler = (0, 0, math.pi / 2)    # face aux élèves (+X)
    tsroot.scale = (1.0, 1.0, 1.0 + 0.12 * stretch)
    for i, hp in enumerate(T['legs']):
        hp.rotation_euler = (lerp(-1.45, 0.0, rise), 0, 0)
    # bras : écrit, puis s'appuie, puis se lève en tendant les mains
    for i, sh in enumerate(T['arms']):
        sg = 1 if i == 0 else -1
        rx = -0.7 + (0.08 * math.sin(t * 9) if (i == 1 and t < 62.0) else 0.0)
        ry = sg * 0.12
        k = sstep(71.6, 72.8, t)
        rx = lerp(rx, -1.1, k)
        ry = lerp(ry, sg * 0.35, k)
        sh.rotation_euler = (rx, ry, 0)
    # cou qui s'allonge
    L = lerp(0.2, 0.75, stretch)
    T['neckm'].location = (0, 0, L / 2)
    T['neckm'].scale = (0.065, 0.065, L / 2)
    T['hc'].location = (0, 0, L + 0.12)
    # tête : baissée (écrit) -> se relève lentement vers le nouveau
    up = sm5((t - 62.0) / 2.0)
    pitch = lerp(0.6, -0.05, up)
    yaw = lerp(-0.25, 0.08, up)
    if t >= 70.6:
        pitch = lerp(-0.05, 0.35, sstep(71.5, 73.0, t))   # regarde vers le bas, vers le nouveau
    T['neck'].rotation_euler = (pitch, 0, yaw + 0.015 * math.sin(t * 2.0))
    # visage
    glow = sstep(66.6, 67.0, t)
    flick = 1.0
    setin(principled(t_eye), 'Emission Strength', 0.0 + 9.0 * glow * flick + (14.0 if t >= BLACK_T else 0.0))
    g = sm5((t - 66.75) / 0.25)
    T['grin'].scale = (0.16 * g + 0.001, 0.16 * g + 0.001, 0.1 * g + 0.001)
    T['grin'].hide_render = g < 0.01
    talk = talk_amount('teacher', t)
    T['mline'].hide_render = g > 0.5
    T['mline'].scale = (0.06, 0.01, 0.008 + 0.03 * talk)
    if g > 0.5:
        T['grin'].scale = (0.16 * g + 0.02 * talk, 0.16, 0.1 * g + 0.04 * talk)
    for i, p in enumerate(T['pupils']):
        p.scale = (0.012, 0.008, lerp(0.045, 0.06, glow))
    for i, b in enumerate(T['brows']):
        sg = 1 if i == 0 else -1
        b.rotation_euler = (0, sg * lerp(0.25, 0.55, glow), 0)

# ----- environnement : jour / nuit, portes, lumières
def flicker(t, seed, base=1.0, depth=0.0, rate=1.0):
    n = noise1(t * 3.1 * rate, seed)
    v = base
    if n > 0.62:
        v *= (1 - depth)
    return v

def door_angles(t):
    front = 1.55 * sm5((t - 44.6) / 2.4) * (1 - sm5((t - 52.0) / 0.14))
    front_r = 0.55 * sm5((t - 44.9) / 2.2) * (1 - sm5((t - 52.0) / 0.14))
    cls = 1.7 * sm5((t - 57.4) / 1.9)
    gate = 1.25 * sm5((t - 41.85) / 0.9)
    house = -1.55 * sm5((t - 31.05) / 0.5) * (1 - sm5((t - 33.3) / 0.5))
    return front, front_r, cls, gate, house

def set_env(t):
    night = is_night(t)
    k = 1.0 if night else 0.0
    black = t >= BLACK_T and night
    set_sky(k, 0.05 if black else 1.0)
    sun.rotation_euler = (SUN_NIGHT_DIR if night else SUN_DAY_DIR).to_track_quat('-Z', 'Y').to_euler()
    sun_data.energy = (0.0 if black else 0.9) if night else 4.2
    PORCH.energy = (180.0 * flicker(t, 31.0, 1.0, 0.7, 1.2)) if (37.4 <= t < 52.0) else 0.0
    sun_data.color = (0.62, 0.72, 1.0) if night else (1.0, 0.95, 0.86)
    fill_d.energy = (0.0 if black else 0.12) if night else 1.1
    fill_d.color = (0.6, 0.7, 1.0) if night else (1.0, 0.93, 0.85)
    SC.view_settings.exposure = 0.55 if night else 0.35
    MOON.hide_render = not night
    STARS.hide_render = not night
    for cm in CLOUD_M:
        cm.hide_render = night
    for r, c, sp in CLOUDS:
        r.location = (c.x + sp * t, c.y, c.z + 0.6 * math.sin(t * 0.2 + c.x))
    for r, sd in TREES:
        r.rotation_euler = (0.02 * math.sin(t * 0.9 + sd), 0.015 * math.sin(t * 0.7 + sd), 0)
    for L in STREET_LIGHTS:
        L.energy = 260.0 if (night and t < 47.5) else 0.0
    setin(principled(bulb_m), 'Emission Strength', 9.0 if night else 0.6)
    setin(principled(hwin_night), 'Emission Strength', 2.5 if night else 0.15)
    setin(principled(indoor), 'Emission Strength', 1.2 * sstep(31.0, 31.3, t) * (1 - sstep(33.3, 33.8, t)))
    # fenêtres de l'école : allumées la nuit, vacillantes
    wa = 0.0
    wb = 0.0
    if night and not black:
        wa = 5.0 * flicker(t, 3.0, 1.0, 0.85, 1.4)
        wb = 4.0 * flicker(t, 7.0, 1.0, 0.9, 1.1)
        if 39.4 <= t < 40.2:
            wa *= 1.8
            wb *= 1.8
    setin(principled(win_a), 'Emission Strength', wa)
    setin(principled(win_b), 'Emission Strength', wb)
    setin(principled(clock_face), 'Emission Strength', 1.5 if night else 0.0)
    for i, h in enumerate(CLOCK_HANDS):
        h.rotation_euler = (0, (t * (0.05 if i == 0 else 0.004) + i * 2.0) * (-1), 0)
    # portes
    front, front_r, cls, gate, house = door_angles(t)
    DOORS_FRONT[0].rotation_euler = (0, 0, front)
    DOORS_FRONT[1].rotation_euler = (0, 0, -front_r)
    CLASS_DOOR.rotation_euler = (0, 0, cls)
    GATES[0].rotation_euler = (0, 0, gate)
    GATES[1].rotation_euler = (0, 0, -gate * 0.8)
    NOA_DOOR.rotation_euler = (0, 0, house)
    # lumières intérieures
    inside_on = 44.0 <= t < BLACK_T
    for i, L in enumerate(CORR_LIGHTS):
        e = 90.0
        if 47.0 <= t < 57.5:
            e *= flicker(t, 11.0 + i * 3, 1.0, 0.92, 1.6 + 0.3 * i)
        if 51.2 <= t < 53.0:
            e *= 0.25 + 0.75 * (int(t * 15 + i) % 2)
        L.energy = e if inside_on else 0.0
    setin(principled(lamp_fx), 'Emission Strength', 4.0 if inside_on else 0.0)
    for i, L in enumerate(CLASS_LIGHTS):
        e = 70.0 * sstep(57.4, 58.2, t)
        if 66.8 <= t < 67.4:
            e *= 0.2 + 0.8 * (int(t * 18) % 2)
        if 70.0 <= t < BLACK_T:
            e *= flicker(t, 21.0 + i, 1.0, 0.8, 2.0)
        L.energy = e if inside_on else 0.0
    DESK_LIGHT.energy = (25.0 if inside_on else 0.0)
    setin(principled(moonwin), 'Emission Strength', 0.0 if black else (1.2 if night else 0.0))
    setin(principled(sign_txt), 'Emission Strength', 0.3 if not night else 0.8)
    # yeux lumineux des élèves
    ge = 0.0
    if 44.0 <= t < NIGHT1:
        ge = 2.5 * sstep(60.4, 60.7, t) + (10.0 if t >= BLACK_T else 0.0)
    if t >= NIGHT1:
        ge = 6.0 * sstep(78.2, 78.5, t) + 0.6
    setin(principled(glow_eye), 'Emission Strength', ge)
    # sonnerie
    ring = 51.2 <= t < 53.0
    BELL_HAMMER.rotation_euler = (0, 0, 0.0) if not ring else (0.35 * (1 if int(t * 30) % 2 else -1), 0, 0)
    BELL.scale = (0.22 * (1.0 + (0.03 if ring and int(t * 30) % 2 else 0.0)),) * 3
    CCLOCK_HAND.rotation_euler = (t * (6.0 if 51.2 <= t < 53 else 0.8), 0, 0)
    # ballon
    bp = BALL_POS(t)
    ball.location = bp
    ball.rotation_euler = (t * 7, t * 3, 0)
    ball.hide_render = is_night(t)

# ================================================================= CAMÉRA
cam_data = bpy.data.cameras.new('Cam')
cam_data.sensor_fit = 'VERTICAL'
cam_data.sensor_height = 36.0
cam_data.clip_start = 0.05
cam_data.clip_end = 2000
cam = bpy.data.objects.new('Cam', cam_data)
COLL.objects.link(cam)
SC.camera = cam

def head_of(cid, t, dz=0.0):
    st = cstate(cid, t)
    return st['pos'] + Vector((0, 0, 1.28 * CHARS[cid]['scale'] + dz))

def front_of(cid, t, dist, side=0.0, dz=0.0):
    st = cstate(cid, t)
    h = st['heading']
    f = fwd(h)
    r = Vector((math.cos(h), math.sin(h), 0))
    return head_of(cid, t) + f * dist + r * side + Vector((0, 0, dz))

def behind_of(cid, t, dist, side=0.0, dz=0.0):
    return front_of(cid, t, -dist, side, dz)

def shot(t):
    """(position, cible, focale, tremblement, f-stop DOF ou None)"""
    # ---------------- S1 : survol rapide vers la ville
    if t < 4.5:
        u = sm5(t / 4.5)
        loc = vlerp((-8, -95, 46), (2.8, -22, 6.5), u)
        tgt = vlerp((0, 10, 0), (0.5, -4.0, 1.4), u)
        return loc, tgt, lerp(22, 26, u), 0.0, None
    if t < 6.6:
        u = sm5((t - 4.5) / 2.1)
        loc = vlerp((-3.4, -13.6, 1.25), (-2.6, -12.6, 1.3), u)
        tgt = vlerp((1.2, -6.0, 1.0), (0.6, -3.0, 1.3), u)
        return loc, tgt, 24, 0.0, None
    if t < 8.0:
        u = sm5((t - 6.6) / 1.4)
        loc = vlerp((0.9, -12.0, 1.4), (0.7, -11.0, 1.5), u)
        return loc, Vector((0, 54, 5.5)), lerp(30, 62, u), 0.0, None
    # ---------------- S2 : la règle
    if t < 10.25:
        loc = front_of('mia', t, 1.55, 0.35, 0.05)
        return loc, head_of('mia', t, -0.05), 34, 0.0, 2.8
    if t < 14.1:
        u = (t - 10.25) / 3.85
        # par-dessus l'épaule de Mia, sur le papy
        m = head_of('mia', t)
        pp = head_of('papy', t, -0.05)
        d = (pp - m)
        d.z = 0
        d.normalize()
        side = Vector((d.y, -d.x, 0))
        mid = (m + pp) / 2
        loc = mid + side * lerp(3.6, 3.3, u) + Vector((0, 0, 0.2))
        return loc, mid - Vector((0, 0, 0.2)), 25, 0.0, None
    if t < 19.0:
        u = sm5((t - 14.1) / 4.9)
        loc = vlerp((-0.9, -6.5, 1.5), (-0.6, -3.0, 1.6), u)
        tgt = Vector((0, 54, lerp(4.0, 2.6, u)))
        return loc, tgt, lerp(26, 70, u), 0.0, None
    # ---------------- S3 : le nouveau
    if t < 21.4:
        u = (t - 19.0) / 2.4
        loc = front_of('noa', t, 2.4, -0.4, -0.55)
        return loc, head_of('noa', t, -0.15), 28, 0.0, None
    if t < 23.35:
        loc = front_of('noa', t, 1.3, 0.25, 0.0)
        return loc, head_of('noa', t, -0.05), 36, 0.0, 2.8
    if t < 24.6:
        u = sm5((t - 23.35) / 1.25)
        loc = behind_of('noa', t, 1.6, 0.6, 0.3)
        tgt = vlerp((0.6, -3.5, 1.0), (0.2, -4.6, 1.1), u)
        return loc, tgt, lerp(24, 30, u), 0.0, None
    if t < 27.75:
        u = (t - 24.6) / 3.15
        loc = front_of('tom', t, lerp(1.6, 1.25, u), -0.3, 0.02)
        return loc, head_of('tom', t, -0.05), 36, 0.0, 2.8
    if t < 31.0:
        u = sm5((t - 27.75) / 3.25)
        loc = behind_of('noa', t, lerp(2.2, 1.8, u), -0.55, 0.55)
        tgt = Vector((0, 56, lerp(4.0, 5.0, u)))
        return loc, tgt, lerp(30, 48, u), 0.0, None
    # ---------------- S4 : la nuit
    if t < 34.1:
        u = sm5((t - 31.0) / 3.1)
        loc = vlerp((1.6, -21.5, 1.3), (1.9, -20.8, 1.4), u)
        tgt = vlerp((6.0, -17.6, 1.2), (4.8, -17.5, 1.2), u)
        return loc, tgt, 30, 0.0, None
    if t < 37.5:
        u = (t - 34.1) / 3.4
        loc = behind_of('noa', t, 2.3, 0.3, 0.15) - Vector((0, 0, 0.55))
        tgt = head_of('noa', t, -0.1) + fwd(cstate('noa', t)['heading']) * 3
        return loc, tgt, 26, 0.0, None
    if t < 41.5:
        u = sm5((t - 37.5) / 4.0)
        loc = vlerp((2.8, 36.0, 0.45), (1.9, 39.5, 0.6), u)
        tgt = vlerp((0, 54, 5.8), (0, 54, 4.6), u)
        return loc, tgt, lerp(22, 25, u), 0.0, None
    if t < 44.2:
        loc = behind_of('noa', t, 2.0, 0.45, 0.1)
        tgt = Vector((0, 54, 2.2))
        return loc, tgt, 28, 0.0, None
    # ---------------- S5 : l'entrée
    if t < 47.2:
        u = sm5((t - 44.2) / 3.0)
        loc = vlerp((0.45, 51.0, 1.95), (0.4, 51.35, 1.9), u)
        tgt = Vector((-0.3, 56.5, 1.2))
        return loc, tgt, 24, 0.0, None
    if t < 51.15:
        p = head_of('noa', t)
        loc = Vector((0.35, p.y - 2.0, 1.75))
        tgt = Vector((0.0, p.y + 4.0, 1.4))
        return loc, tgt, 22, 0.03, None
    if t < 52.1:
        u = sm5((t - 51.15) / 0.95)
        loc = BELL_POS + Vector((-1.3, -0.9, -0.35))
        return loc, BELL_POS, lerp(30, 42, u), 0.25, None
    if t < 55.5:
        u = (t - 52.1) / 3.4
        p = head_of('noa', t)
        loc = Vector((0.15, p.y - lerp(1.5, 1.15, u), 1.42))
        return loc, p + Vector((0, 0, -0.05)), 32, 0.06 + 0.2 * (1 - sstep(52.1, 52.6, t)), 2.2
    if t < 57.0:
        loc = behind_of('noa', t, 1.8, 0.25, 0.25)
        return loc, head_of('noa', t) + fwd(cstate('noa', t)['heading']) * 3, 26, 0.02, None
    # ---------------- S6 : le secret
    if t < 59.6:
        u = sm5((t - 57.0) / 2.6)
        loc = Vector((1.45, DOOR_Y + 0.75, 1.65))
        return loc, Vector((-2.2, DOOR_Y - 0.1, 1.25)), lerp(24, 28, u), 0.0, None
    if t < 62.0:
        u = sm5((t - 59.6) / 2.4)
        p = head_of('noa', t)
        loc = Vector((p.x + 0.9, DOOR_Y + 0.28, 2.25))
        tgt = Vector((-8.5, DOOR_Y - 0.15, 0.7))
        return loc, tgt, lerp(22, 25, u), 0.18 * sstep(60.4, 60.6, t) * (1 - sstep(60.9, 61.4, t)), None
    if t < 64.1:
        u = sm5((t - 62.0) / 2.1)
        th = teacher_head_world(t)
        loc = vlerp((-6.2, DOOR_Y + 0.5, 1.5), (-7.6, DOOR_Y + 0.4, 1.6), u)
        return loc, th + Vector((0, 0, -0.1)), 40, 0.0, 2.8
    if t < 66.8:
        th = teacher_head_world(t)
        u = (t - 64.1) / 2.7
        loc = vlerp((-10.4, DOOR_Y - 0.45, 1.75), (-10.9, DOOR_Y - 0.35, 1.8), u)
        return loc, th + Vector((0, 0, -0.08)), 40, 0.0, 2.4
    if t < 70.0:
        th = teacher_head_world(t)
        u = sm5((t - 66.8) / 3.2)
        loc = vlerp(th + Vector((1.6, -0.15, -0.1)), th + Vector((0.9, -0.05, -0.05)), u)
        return loc, th + Vector((0, 0, -0.06)), 40, 0.1 * (1 - sstep(66.8, 67.6, t)), 2.0
    # ---------------- S7 : le rebondissement
    if t < 71.6:
        u = (t - 70.0) / 1.6
        p = head_of('noa', t)
        loc = p + Vector((-lerp(1.5, 1.25, u), 0.15, 0.02))
        return loc, p + Vector((0, 0, -0.05)), 36, 0.08, 2.0
    if t < BLACK_T:
        u = sm5((t - 71.6) / 1.6)
        th = teacher_head_world(t)
        loc = vlerp((-9.4, DOOR_Y + 0.25, 0.55), (-9.0, DOOR_Y + 0.3, 0.5), u)
        return loc, th + Vector((0, 0, -0.4)), 24, 0.05, None
    if t < NIGHT1:
        u = sm5((t - BLACK_T) / (NIGHT1 - BLACK_T))
        loc = vlerp((-3.2, DOOR_Y, 1.4), (-6.0, DOOR_Y, 1.45), u)
        return loc, Vector((-12.5, DOOR_Y, 1.6)), 26, 0.04, None
    # ---------------- fin : le lendemain matin
    if t < 77.6:
        u = sm5((t - NIGHT1) / 1.7)
        loc = vlerp((6.5, -16.0, 2.2), (4.6, -14.0, 2.6), u)
        tgt = vlerp((1.0, -5.0, 1.0), (0.5, 4.0, 2.0), u)
        return loc, tgt, 24, 0.0, None
    u = sm5((t - 77.6) / 2.2)
    wpt = Vector((NOA_WIN[0], SY0, NOA_WIN[1] - 0.05))
    loc = vlerp((-2.0, 40.0, 3.0), (-5.0, 49.5, 5.0), u)
    return loc, wpt, lerp(30, 42, u), 0.0, None

def set_cam(t):
    loc, tgt, lens, shk, fstop = shot(t)
    loc, tgt = Vector(loc), Vector(tgt)
    if shk > 0:
        loc = loc + Vector((noise1(t * 1.7, 1) * 0.25, noise1(t * 1.5, 2) * 0.2, noise1(t * 1.9, 3) * 0.2)) * shk
        tgt = tgt + Vector((noise1(t * 1.3, 4), noise1(t * 1.1, 5), noise1(t * 1.6, 6))) * shk * 0.6
    loc = loc + Vector((math.sin(t * 0.9) * 0.02, 0, math.sin(t * 1.3) * 0.02))
    d = tgt - loc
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
    _STATE.clear()
    set_env(t)
    set_teacher(t)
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
    ee.taa_render_samples = int(argv[4]) if len(argv) > 4 else 6
    os.makedirs(out, exist_ok=True)
    for f in [int(x) for x in argv[1].split(',')]:
        update(f / FPS)
        R.filepath = os.path.join(out, 'p_%05d.png' % f)
        bpy.ops.render.render(write_still=True)
        print('FRAME', f, flush=True)
elif MODE == 'render':
    start, end, out = int(argv[1]), int(argv[2]), argv[3]
    scale = float(argv[4]) if len(argv) > 4 else 1.0
    step = int(argv[5]) if len(argv) > 5 else 1
    samples = int(argv[6]) if len(argv) > 6 else 6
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
            if not inf.get('visible', True) or 'phase' not in inf:
                prev.pop(cid, None)
                continue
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
