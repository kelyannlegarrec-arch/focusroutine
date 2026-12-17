# -*- coding: utf-8 -*-
"""DANS CETTE VILLE, PERSONNE NE DOIT REGARDER PAR LA FENÊTRE À MINUIT ! - scène 3D procédurale (Blender 4.0, EEVEE).

Usage :
  blender -b --factory-startup -P scene_minuit.py -- render START END OUTDIR [scale] [step] [samples]
  blender -b --factory-startup -P scene_minuit.py -- frames F1,F2,... OUTDIR [scale] [samples]
  blender -b --factory-startup -P scene_minuit.py -- dump OUT.json
  blender -b --factory-startup -P scene_minuit.py -- save OUT.blend [t]

Tout est généré par code : ville, volets, tour de l'horloge, maison et chambre de Hugo, personnages,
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


# ================================================================= TEMPS DU FILM (story.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from story import MIDNIGHT, KNOCKS, LIGHT_ON, MORNING, LINES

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
SKY_DUSK = [(0.0, '#ffb07a'), (0.12, '#d77a8e'), (0.55, '#3a3d8c')]
SKY_NIGHT = [(0.0, '#26305e'), (0.12, '#121a40'), (0.55, '#040816')]
AMB_DAY, AMB_DUSK, AMB_NIGHT = '#b9dcff', '#c9a0b8', '#4a5c9c'

def _tri(k, a, b, c):
    if k < 0.5:
        return a, b, k / 0.5
    return b, c, (k - 0.5) / 0.5

def set_sky(k, amb_scale=1.0):
    els = sorted(cr.elements, key=lambda e: e.position)
    for i, el in enumerate(els):
        p, q, u = _tri(k, SKY_DAY[i][1], SKY_DUSK[i][1], SKY_NIGHT[i][1])
        a, b = hexlin(p), hexlin(q)
        el.color = (*[lerp(a[j], b[j], u) for j in range(3)], 1)
    p, q, u = _tri(k, AMB_DAY, AMB_DUSK, AMB_NIGHT)
    a, b = hexlin(p), hexlin(q)
    w_bg_amb.inputs['Color'].default_value = (*[lerp(a[j], b[j], u) for j in range(3)], 1)
    w_bg_amb.inputs['Strength'].default_value = lerp(0.85, 0.4, k) * amb_scale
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
SUN_DUSK_DIR = Vector((-0.85, 0.35, -0.28)).normalized()
SUN_NIGHT_DIR = Vector((0.45, -0.6, -0.65)).normalized()
SUN_MORNING_DIR = Vector((-0.75, 0.15, -0.45)).normalized()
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

def spot_light(name, loc, target, energy, color, size_deg=60, radius=0.3, shadow=True):
    d = bpy.data.lights.new(name, 'SPOT')
    d.energy = energy
    d.color = color
    d.spot_size = math.radians(size_deg)
    d.spot_blend = 0.6
    d.shadow_soft_size = radius
    d.use_shadow = shadow
    ob = bpy.data.objects.new(name, d)
    COLL.objects.link(ob)
    ob.location = loc
    ob.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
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

def text_obj(name, body, loc, size, m, rot=(math.pi / 2, 0, 0), extrude=0.03, parent=None, align='CENTER'):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    cu.size = size
    cu.extrude = extrude
    cu.align_x = align
    cu.align_y = 'CENTER'
    ob = bpy.data.objects.new(name, cu)
    COLL.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(m)
    return ob

# ================================================================= VILLE
grass = mat_noise('grass', '#5cbf3f', '#8fdc4e', scale=0.045, rough=0.85, spec=0.25)
O('ground', m_plane(), grass, scl=(900, 900, 1))
road = mat_noise('road', '#5d6270', '#6e7382', scale=0.12, rough=0.75, spec=0.3)
O('road', CUBE, road, loc=(0, -12, 0.02), scl=(3.2, 52, 0.03))
walk_m = mat_noise('sidewalk', '#d9d2c3', '#efe9dc', scale=0.3, rough=0.6)
for sx in (-1, 1):
    O('walk', CUBE, walk_m, loc=(sx * 4.35, -12, 0.07), scl=(1.15, 52, 0.07), bevel=0.04)
plaza_m = mat_noise('plaza', '#cfc6b4', '#e2dac8', scale=0.25, rough=0.65)
O('walk', CUBE, plaza_m, loc=(0, 48.0, 0.05), scl=(12.0, 8.5, 0.05), bevel=0.04)   # place de l'horloge
dash_m = mat('dash', '#fff8e8', rough=0.6)
for i in range(-15, 10):
    O('dash', CUBE, dash_m, loc=(0, i * 4.0, 0.055), scl=(0.09, 0.8, 0.01), shadow=False)

HOUSES = []
WALLS = ['#ffb3c7', '#ffe17a', '#a8e4ff', '#bdf2a6', '#ffc98a', '#e3c8ff', '#fff3d9', '#ff9e8a', '#9ff0d8']
ROOFS = ['#e0475b', '#3b7be0', '#e86a3a', '#8b4fd6', '#2faa6b', '#e0508f', '#d94436', '#336fcc']
SHUT_COLS = ['#2e7d32', '#1565c0', '#6d4c41', '#c62828', '#ffffff', '#37474f']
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
    for wx in (-1.45, 1.45):
        O('wf', CUBE, frame_m, loc=(wx, -d / 2 - 0.02, 2.2), scl=(0.55, 0.08, 0.55), parent=root, bevel=0.08)
        O('wg', CUBE, hwin_night, loc=(wx, -d / 2 - 0.07, 2.2), scl=(0.42, 0.06, 0.42), parent=root)
    for sx in (-1, 1):
        O('wfs', CUBE, frame_m, loc=(sx * (w / 2 + 0.02), 0, 2.1), scl=(0.08, 0.55, 0.5), parent=root, bevel=0.06)
        O('wgs', CUBE, glass, loc=(sx * (w / 2 + 0.06), 0, 2.1), scl=(0.06, 0.42, 0.38), parent=root)
    if rnd.random() < 0.7:
        O('chim', CUBE, mat('chim', '#b5654a', rough=0.6), loc=(w / 4, d / 4, h + hr * 0.75),
          scl=(0.32, 0.32, 0.8), parent=root, bevel=0.06)
    O('step', CUBE, walk_m, loc=(0, -d / 2 - 0.45, 0.08), scl=(0.8, 0.4, 0.08), parent=root, bevel=0.03)
    HOUSES.append(dict(root=root, seed=seed, d=d, x=x, y=y, face=face))
    return root

HOUSE_Y = [-46 + 9.5 * i for i in range(9)]   # -46 ... 30
HUGO_Y = -17.5
seed = 1
for y in HOUSE_Y:
    if abs(y - HUGO_Y) > 0.1:
        make_house(8.6, y, -math.pi / 2, seed)
    seed += 1
    make_house(-8.6, y, math.pi / 2, seed); seed += 1
for y in [-50 + 11 * i for i in range(8)]:
    rnd = random.Random(seed)
    make_house(20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), -math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1
    make_house(-20 + rnd.uniform(-1, 1), y + rnd.uniform(-2, 2), math.pi / 2 + rnd.uniform(-0.3, 0.3), seed,
               w=rnd.uniform(4.5, 6), h=rnd.uniform(3.2, 4.4)); seed += 1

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
        make_tree(sx * 9.6 if not (sx > 0 and abs(y - HUGO_Y) < 0.1) else 12.6, y + 4.75,
                  random.Random(ts).uniform(0.9, 1.25), ts); ts += 1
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
            if abs(by - y) < 1.0 or (sx > 0 and abs(y - HUGO_Y) < 0.1):
                continue
            O('bush', SPH_DECO, bush_m, loc=(bx, by, 0.35), scl=(0.55, 0.55, 0.45))
            for q in range(3):
                O('flower', SPH_TINY, flower_ms[rnd.randrange(4)],
                  loc=(bx + rnd.uniform(-0.4, 0.4), by + rnd.uniform(-0.4, 0.4), 0.72), scl=0.09, shadow=False)
# petites clôtures de jardin
picket = mat('picket', '#ffffff', rough=0.45)
for y in HOUSE_Y:
    for sx in (-1, 1):
        for side in (-1, 1):
            y0 = y + side * 1.0
            y1 = y + side * 4.4
            n = 8
            for i in range(n + 1):
                yy = lerp(y0, y1, i / n)
                O('pick', CUBE, picket, loc=(sx * 5.55, yy, 0.42), scl=(0.04, 0.06, 0.38))
            O('prail', CUBE, picket, loc=(sx * 5.55, (y0 + y1) / 2, 0.55), scl=(0.03, abs(y1 - y0) / 2, 0.035))
lamp_m = mat('lamp', '#38415a', rough=0.3, coat=0.5)
bulb_m = mat('bulb', '#fff2b0', rough=0.2, emit='#ffd98a', estr=0.6)
STREET_LIGHTS = []
for y in range(-48, 40, 16):
    for sx in (-1, 1):
        O('pole', CYL, lamp_m, loc=(sx * 3.9, y, 1.6), scl=(0.07, 0.07, 1.6))
        O('pole', CUBE, lamp_m, loc=(sx * 3.65, y, 3.2), scl=(0.3, 0.05, 0.05))
        O('bulb', SPH_LO, bulb_m, loc=(sx * 3.4, y, 3.1), scl=0.2)
    if y > -40:
        STREET_LIGHTS.append(point_light('slamp', (3.4 if (y // 16) % 2 else -3.4, y, 2.9), 0.0,
                                         (1.0, 0.78, 0.45), 0.3, shadow=False))
# lampadaire juste devant la maison de Hugo (éclaire le double)
DOUBLE_LAMP = point_light('dlamp', (3.4, -16.0, 2.85), 0.0, (1.0, 0.8, 0.5), 0.25, shadow=True)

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

moon_m = mat('moon', '#f4f6ff', rough=0.9, emit='#e8eeff', estr=4.0)
MOON = O('moon', SPH, moon_m, loc=(-150, -40, 120), scl=12, shadow=False)
star_m2 = mat('starsky', '#ffffff', emit='#ffffff', estr=6.0)
rnd = random.Random(99)
for i in range(300):
    th = rnd.uniform(0, 2 * math.pi)
    el = rnd.uniform(0.15, 1.35)
    d = 600
    O('skystar', SPH_TINY, star_m2, loc=(d * math.cos(el) * math.cos(th), d * math.cos(el) * math.sin(th),
                                         d * math.sin(el)), scl=rnd.uniform(0.6, 1.5), shadow=False)

# ================================================================= TOUR DE L'HORLOGE (place)
TOWER = Vector((0.0, 50.0, 0.0))
tw_wall = mat_noise('tw_wall', '#c98f6b', '#d9a27e', scale=0.5, rough=0.7, bump=0.1)
tw_trim = mat('tw_trim', '#f2e6cf', rough=0.5)
tw_roof = mat('tw_roof', '#3b4f8f', rough=0.35, spec=0.6, coat=0.4)
iron = mat('iron', '#1d1b24', rough=0.35, spec=0.6, metal=0.6)
TOWER_OBJS = []

def TW(*a, **k):
    ob = O(*a, **k)
    TOWER_OBJS.append(ob)
    return ob

TW('tbase', CUBE, tw_wall, loc=TOWER + Vector((0, 0, 7.5)), scl=(2.6, 2.6, 7.5), bevel=0.08)
TW('tplinth', CUBE, tw_trim, loc=TOWER + Vector((0, 0, 0.5)), scl=(3.0, 3.0, 0.5), bevel=0.06)
for z in (5.0, 9.6, 15.0):
    TW('tband', CUBE, tw_trim, loc=TOWER + Vector((0, 0, z)), scl=(2.75, 2.75, 0.18), bevel=0.04)
TW('tbelfry', CUBE, tw_wall, loc=TOWER + Vector((0, 0, 16.6)), scl=(2.3, 2.3, 1.6), bevel=0.06)
for sx in (-1, 1):
    for sy in (-1, 1):
        TW('tcol', CUBE, tw_trim, loc=TOWER + Vector((sx * 2.2, sy * 2.2, 16.6)), scl=(0.22, 0.22, 1.7))
TW('troof', m_pyramid(), tw_roof, loc=TOWER + Vector((0, 0, 20.0)), scl=(3.0, 3.0, 2.2))
TW('tspire', CYL8, iron, loc=TOWER + Vector((0, 0, 22.8)), scl=(0.05, 0.05, 0.8))
TW('tdoor', CUBE, mat('tdoor', '#5a2f1f', rough=0.55), loc=TOWER + Vector((0, -2.62, 1.4)), scl=(0.8, 0.05, 1.4),
   bevel=0.05)
CLOCK_C = TOWER + Vector((0, -2.66, 12.2))
TW('clockrim', CYL, tw_trim, loc=CLOCK_C + Vector((0, 0.02, 0)), rot=(math.pi / 2, 0, 0), scl=(2.05, 2.05, 0.1))
clock_face = mat('clockface', '#f6efd9', rough=0.5, emit='#fff1c2', estr=0.0)
TW('clockface', CYL, clock_face, loc=CLOCK_C + Vector((0, -0.06, 0)), rot=(math.pi / 2, 0, 0), scl=(1.8, 1.8, 0.06))
for i in range(12):
    a = i / 12 * 2 * math.pi
    L = 0.22 if i % 3 == 0 else 0.12
    TW('tick', CUBE, iron, loc=CLOCK_C + Vector((math.sin(a) * 1.55, -0.14, math.cos(a) * 1.55)),
       rot=(0, a, 0), scl=(0.05, 0.02, L / 2))
CLOCK_HANDS = []
for L, wdt in ((1.45, 0.07), (1.0, 0.11)):   # minutes, heures
    hinge = E('chand', loc=CLOCK_C + Vector((0, -0.2, 0)))
    O('chandm', CUBE, iron, loc=(0, 0, L / 2 - 0.15), scl=(wdt, 0.03, L / 2), parent=hinge)
    CLOCK_HANDS.append(hinge)
O('chub', SPH_LO, iron, loc=CLOCK_C + Vector((0, -0.24, 0)), scl=0.12)
# bancs + parterres autour de la place
bench_m = mat('bench', '#7a4a2b', rough=0.55)
for sx in (-1, 1):
    for yy in (42.5, 53.0):
        TW('bench', CUBE, bench_m, loc=(sx * 7.0, yy, 0.5), scl=(0.3, 1.0, 0.05))
        TW('benchb', CUBE, bench_m, loc=(sx * 7.25, yy, 0.8), scl=(0.05, 1.0, 0.25))
        TW('benchl', CUBE, iron, loc=(sx * 7.0, yy, 0.25), scl=(0.25, 0.9, 0.22))

# panneau de la règle (trottoir de droite)
SIGN_P = Vector((5.15, -11.0, 0))
sign_board = mat('signboard', '#fff4d6', rough=0.5)
sign_red = mat('signred', '#c62828', rough=0.4, coat=0.4)
sign_txt = mat('signtxt', '#1b1b1b', rough=0.6)
for dy in (-0.85, 0.85):
    O('spost', CYL8, iron, loc=SIGN_P + Vector((0, dy, 1.1)), scl=(0.05, 0.05, 1.1))
O('sboard', CUBE, sign_red, loc=SIGN_P + Vector((0, 0, 2.05)), scl=(0.05, 1.08, 0.72), bevel=0.03)
O('sboard2', CUBE, sign_board, loc=SIGN_P + Vector((-0.03, 0, 2.05)), scl=(0.04, 0.98, 0.62))
SROT = (math.pi / 2, 0, -math.pi / 2)
text_obj('stxt0', 'RÈGLE DE LA VILLE', SIGN_P + Vector((-0.09, 0, 2.5)), 0.17, sign_red, rot=SROT, extrude=0.01)
for i, ln in enumerate(('INTERDIT DE REGARDER', 'PAR LA FENÊTRE', 'APRÈS MINUIT !')):
    text_obj('stxt%d' % (i + 1), ln, SIGN_P + Vector((-0.09, 0, 2.17 - i * 0.24)), 0.16 if i < 2 else 0.2,
             sign_txt if i < 2 else sign_red, rot=SROT, extrude=0.01)

# ================================================================= MAISON DE HUGO (2 étages)
HX0, HX1, HY0, HY1 = 6.0, 11.2, -20.1, -13.9
WT = 0.2
FZ, CZ, TOPZ = 3.3, 6.0, 6.2
WIN_Y0, WIN_Y1, WIN_Z0, WIN_Z1 = -18.05, -16.95, 3.95, 5.25
WIN_C = Vector((HX0, (WIN_Y0 + WIN_Y1) / 2, (WIN_Z0 + WIN_Z1) / 2))
DOOR_Y0, DOOR_Y1, DOOR_Z1 = -18.05, -16.95, 2.25
h_wall = mat('hwall', '#ffe6a3', rough=0.5, spec=0.35, coat=0.15)
h_roof = mat('hroof', '#c0392b', rough=0.32, spec=0.6, coat=0.5)
H_STATIC = []

def HB(x0, x1, y0, y1, z0, z1, m, name='hwall', bevel=0.0):
    ob = O(name, CUBE, m, loc=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
           scl=((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2), bevel=bevel)
    H_STATIC.append(ob)
    return ob

# façade (x = 6.0 .. 6.2) avec porte et fenêtre de la chambre
HB(HX0, HX0 + WT, HY0, WIN_Y0, 0, TOPZ, h_wall)
HB(HX0, HX0 + WT, WIN_Y1, HY1, 0, TOPZ, h_wall)
HB(HX0, HX0 + WT, WIN_Y0, WIN_Y1, DOOR_Z1, WIN_Z0, h_wall)
HB(HX0, HX0 + WT, WIN_Y0, WIN_Y1, WIN_Z1, TOPZ, h_wall)
HB(HX1 - WT, HX1, HY0, HY1, 0, TOPZ, h_wall)
HB(HX0, HX1, HY0, HY0 + WT, 0, TOPZ, h_wall)
HB(HX0, HX1, HY1 - WT, HY1, 0, TOPZ, h_wall)
HB(HX0 + WT, HX1 - WT, HY0 + WT, HY1 - WT, FZ - 0.1, FZ, mat('slab', '#8a7a6a'))
HB(HX0 + WT, HX1 - WT, HY0 + WT, HY1 - WT, CZ, CZ + 0.15, mat('ceilslab', '#d8d2c8'))
HB(HX0 - 0.06, HX0 + 0.02, HY0 - 0.06, HY1 + 0.06, FZ - 0.18, FZ - 0.02, frame_m, 'hband')
# toit à deux pans, pignon côté rue
HCX, HCY = (HX0 + HX1) / 2, (HY0 + HY1) / 2
hw2 = (HY1 - HY0) / 2
hr = 2.4
H_STATIC.append(O('hgable', m_prism(), h_wall, loc=(HCX, HCY, TOPZ), rot=(0, 0, math.pi / 2),
                  scl=(hw2, (HX1 - HX0) / 2 - 0.02, hr)))
ang = math.atan2(hr, hw2)
sl = math.hypot(hr, hw2) + 0.45
for s in (-1, 1):
    H_STATIC.append(O('hroof', CUBE, h_roof, loc=(HCX, HCY + s * (hw2 / 2 + 0.12), TOPZ + hr / 2 + 0.12),
                      rot=(s * ang, 0, 0), scl=((HX1 - HX0) / 2 + 0.45, sl / 2, 0.16), bevel=0.1))
H_STATIC.append(O('hridge', CYL, h_roof, loc=(HCX, HCY, TOPZ + hr + 0.08), rot=(0, math.pi / 2, 0),
                  scl=(0.22, 0.22, (HX1 - HX0) / 2 + 0.45)))
H_STATIC.append(O('hchim', CUBE, mat('chim', '#b5654a'), loc=(HX1 - 1.2, HCY + 1.4, TOPZ + 2.0),
                  scl=(0.32, 0.32, 1.0), bevel=0.06))
# cadres porte et fenêtre, rebord, jardinière
for (y0, y1, z0, z1) in ((WIN_Y0, WIN_Y1, WIN_Z0, WIN_Z1),):
    HB(HX0 - 0.08, HX0 + 0.02, y0 - 0.1, y0, z0 - 0.1, z1 + 0.1, frame_m, 'hwf')
    HB(HX0 - 0.08, HX0 + 0.02, y1, y1 + 0.1, z0 - 0.1, z1 + 0.1, frame_m, 'hwf')
    HB(HX0 - 0.08, HX0 + 0.02, y0, y1, z1, z1 + 0.1, frame_m, 'hwf')
    HB(HX0 - 0.22, HX0 + 0.25, y0 - 0.15, y1 + 0.15, z0 - 0.08, z0, frame_m, 'hsill')
HB(HX0 - 0.08, HX0 + 0.02, DOOR_Y0 - 0.12, DOOR_Y0, 0, DOOR_Z1 + 0.12, frame_m, 'hdf')
HB(HX0 - 0.08, HX0 + 0.02, DOOR_Y1, DOOR_Y1 + 0.12, 0, DOOR_Z1 + 0.12, frame_m, 'hdf')
HB(HX0 - 0.08, HX0 + 0.02, DOOR_Y0, DOOR_Y1, DOOR_Z1, DOOR_Z1 + 0.12, frame_m, 'hdf')
HB(HX0 - 0.9, HX0, DOOR_Y0 - 0.35, DOOR_Y1 + 0.35, 0.0, 0.14, walk_m, 'hstep', bevel=0.03)
HB(HX0 - 0.95, HX0 - 0.0, DOOR_Y0 - 0.5, DOOR_Y1 + 0.5, 2.55, 2.65, h_roof, 'hporch', bevel=0.03)
# fenêtres décoratives du rez-de-chaussée et des côtés (vitres seules)
for yy in (-19.25, -15.0):
    HB(HX0 - 0.06, HX0 + 0.02, yy - 0.55, yy + 0.55, 1.05, 2.25, frame_m, 'hgf')
    HB(HX0 - 0.1, HX0 - 0.04, yy - 0.45, yy + 0.45, 1.15, 2.15, hwin_night, 'hgg')
    HB(HX0 - 0.12, HX0 - 0.08, yy - 0.03, yy + 0.03, 1.15, 2.15, frame_m, 'hgm')
# couloir derrière la chambre (y = -14.9 .. -14.1), mur de séparation avec porte (x = 9.95 .. 10.95)
ROOM_Y1 = -15.1
RDOOR_X0, RDOOR_X1, RDOOR_Z1 = 9.95, 10.9, FZ + 2.15
HB(HX0 + WT, RDOOR_X0, ROOM_Y1, ROOM_Y1 + 0.15, FZ, CZ, h_wall, 'hpart')
HB(RDOOR_X1, HX1 - WT, ROOM_Y1, ROOM_Y1 + 0.15, FZ, CZ, h_wall, 'hpart')
HB(RDOOR_X0, RDOOR_X1, ROOM_Y1, ROOM_Y1 + 0.15, RDOOR_Z1, CZ, h_wall, 'hpart')
hall_m = mat('hall', '#ffe2b0', rough=0.8, emit='#ffcf8a', estr=0.0)
HB(RDOOR_X0 - 0.4, RDOOR_X1 + 0.4, HY1 - WT - 0.03, HY1 - WT, FZ, CZ, hall_m, 'hallw')
# entrée sombre derrière la porte d'entrée
indoor = mat('indoor', '#2a1608', rough=0.9, emit='#ffb45a', estr=0.0)
HB(HX0 + WT, HX0 + 1.6, DOOR_Y0 - 0.4, DOOR_Y1 + 0.4, 0.0, 0.05, mat('ifloor', '#6b4a33'), 'hentry')
HB(HX0 + 1.6, HX0 + 1.65, DOOR_Y0 - 0.4, DOOR_Y1 + 0.4, 0.0, FZ - 0.1, indoor, 'hentry')
HB(HX0 + WT, HX0 + 1.6, DOOR_Y0 - 0.45, DOOR_Y0 - 0.4, 0.0, FZ - 0.1, indoor, 'hentry')
HB(HX0 + WT, HX0 + 1.6, DOOR_Y1 + 0.4, DOOR_Y1 + 0.45, 0.0, FZ - 0.1, indoor, 'hentry')
# porte d'entrée animée (s'ouvre vers la rue)
FRONT_DOOR = E('fdoor_hinge', loc=(HX0 - 0.02, DOOR_Y0, 0))
O('fdoor', CUBE, mat('door_h', '#2f6fd6', rough=0.4, coat=0.3), loc=(-0.05, (DOOR_Y1 - DOOR_Y0) / 2, DOOR_Z1 / 2),
  scl=(0.05, (DOOR_Y1 - DOOR_Y0) / 2 - 0.01, DOOR_Z1 / 2 - 0.01), parent=FRONT_DOOR, bevel=0.03)
O('fknob', SPH_TINY, mat('gold', '#ffd24a'), loc=(-0.12, DOOR_Y1 - DOOR_Y0 - 0.15, 1.05), scl=0.06, parent=FRONT_DOOR)
PORCH_LAMP = point_light('porch', (HX0 - 0.45, DOOR_Y1 + 0.55, 2.35), 0.0, (1.0, 0.75, 0.45), 0.15, shadow=False)
H_STATIC.append(O('porchbulb', SPH_LO, mat('porchbulb', '#ffe0a0', emit='#ffc860', estr=0.0),
                  loc=(HX0 - 0.12, DOOR_Y1 + 0.55, 2.35), scl=0.1))
text_obj('hnum', '13', (HX0 - 0.06, DOOR_Y0 - 0.45, 2.0), 0.3, mat('numtxt', '#3a2a1a'),
         rot=(math.pi / 2, 0, -math.pi / 2), extrude=0.01)

# ----------------------------------------------------------------- la chambre (x 6.2..11.0, y -19.9..-15.1)
RX0, RX1, RY0, RY1 = HX0 + WT, HX1 - WT, HY0 + WT, ROOM_Y1
wallp = mat_noise('wallpaper', '#8fb8e8', '#a6c8f0', scale=1.2, rough=0.8, spec=0.2)
floor_w = mat_noise('floorwood', '#9a6a40', '#b07c4e', scale=2.5, rough=0.5, spec=0.4, coat=0.2)
ceil_w = mat('ceilw', '#f4f1ea', rough=0.9)
ROOM = []

def RB_(x0, x1, y0, y1, z0, z1, m, name='rbox', bevel=0.0, mesh=None):
    ob = O(name, mesh or CUBE, m, loc=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
           scl=((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2), bevel=bevel)
    ROOM.append(ob)
    return ob

RB_(RX0, RX1, RY0, RY1, FZ - 0.02, FZ, floor_w, 'rfloor')
RB_(RX0, RX1, RY0, RY1, CZ - 0.02, CZ, ceil_w, 'rceil')
# doublage intérieur (papier peint) ; mur de façade découpé autour de la fenêtre
L = 0.015
RB_(RX0, RX0 + L, RY0, WIN_Y0, FZ, CZ, wallp)
RB_(RX0, RX0 + L, WIN_Y1, RY1, FZ, CZ, wallp)
RB_(RX0, RX0 + L, WIN_Y0, WIN_Y1, FZ, WIN_Z0, wallp)
RB_(RX0, RX0 + L, WIN_Y0, WIN_Y1, WIN_Z1, CZ, wallp)
RB_(RX1 - L, RX1, RY0, RY1, FZ, CZ, wallp)
RB_(RX0, RX1, RY0, RY0 + L, FZ, CZ, wallp)
RB_(RX0, RDOOR_X0, RY1 - L, RY1, FZ, CZ, wallp)
RB_(RDOOR_X1, RX1, RY1 - L, RY1, FZ, CZ, wallp)
RB_(RDOOR_X0, RDOOR_X1, RY1 - L, RY1, RDOOR_Z1, CZ, wallp)
# ébrasement de la fenêtre
RB_(HX0, RX0 + L, WIN_Y0 - 0.02, WIN_Y0, WIN_Z0, WIN_Z1, frame_m)
RB_(HX0, RX0 + L, WIN_Y1, WIN_Y1 + 0.02, WIN_Z0, WIN_Z1, frame_m)
RB_(HX0, RX0 + 0.12, WIN_Y0 - 0.1, WIN_Y1 + 0.1, WIN_Z0 - 0.04, WIN_Z0, frame_m)
# plinthes
plinth = mat('plinth', '#ffffff', rough=0.4)
RB_(RX0, RX1, RY0 + L, RY0 + 0.04, FZ, FZ + 0.12, plinth)
RB_(RX1 - 0.04, RX1 - L, RY0, RY1, FZ, FZ + 0.12, plinth)
# lit (tête contre le mur y = -19.9)
BED_X0, BED_X1, BED_Y0, BED_Y1 = 8.7, 9.9, RY0, -17.8
BED_TOP = FZ + 0.52
bed_wood = mat('bedwood', '#8d5a3a', rough=0.5, coat=0.2)
RB_(BED_X0, BED_X1, BED_Y0, BED_Y1, FZ + 0.12, FZ + 0.32, bed_wood, 'bedframe', mesh=RBD)
for (x, y) in ((BED_X0 + 0.05, BED_Y1 - 0.05), (BED_X1 - 0.05, BED_Y1 - 0.05)):
    RB_(x - 0.05, x + 0.05, y - 0.05, y + 0.05, FZ, FZ + 0.15, bed_wood, 'bedleg')
RB_(BED_X0 - 0.03, BED_X1 + 0.03, BED_Y0, BED_Y0 + 0.08, FZ, FZ + 1.05, bed_wood, 'headboard', mesh=RBD)
RB_(BED_X0 + 0.03, BED_X1 - 0.03, BED_Y0 + 0.08, BED_Y1 - 0.03, FZ + 0.32, FZ + 0.47, mat('mattress', '#f4f4f4'), 'matt',
    mesh=RBS)
duvet = mat('duvet', '#1e63c6', rough=0.75)
RB_(BED_X0 - 0.02, BED_X1 + 0.02, BED_Y0 + 0.6, BED_Y1 + 0.02, FZ + 0.4, BED_TOP, duvet, 'duvet', mesh=RBS)
RB_(BED_X0 + 0.15, BED_X1 - 0.15, BED_Y0 + 0.12, BED_Y0 + 0.5, FZ + 0.46, FZ + 0.6, mat('pillow', '#ffffff'), 'pillow',
    mesh=RB)
for i in range(4):
    RB_(BED_X0 - 0.02, BED_X1 + 0.02, BED_Y0 + 0.75 + i * 0.32, BED_Y0 + 0.8 + i * 0.32, BED_TOP - 0.005, BED_TOP + 0.005,
        mat('duvetstripe', '#f4c430'), 'dstripe')
# table de nuit + lampe + réveil
NS = (10.6, -19.55)
RB_(NS[0] - 0.28, NS[0] + 0.28, NS[1] - 0.28, NS[1] + 0.28, FZ, FZ + 0.55, mat('nightstand', '#f0e2c8'), 'ns', mesh=RBD)
RB_(NS[0] - 0.24, NS[0] + 0.24, NS[1] + 0.27, NS[1] + 0.29, FZ + 0.32, FZ + 0.46, bed_wood, 'nsdrawer')
ROOM.append(O('nslampb', CYL, mat('lampbase', '#3a3a44'), loc=(NS[0] + 0.12, NS[1] - 0.12, FZ + 0.62), scl=(0.03, 0.03, 0.07)))
nslamp_m = mat('nslampshade', '#fff3c4', rough=0.6, emit='#ffd48a', estr=0.0)
ROOM.append(O('nslamps', m_cone(), nslamp_m, loc=(NS[0] + 0.12, NS[1] - 0.12, FZ + 0.78), scl=(0.12, 0.12, 0.1)))
CLOCK_POS = Vector((NS[0] - 0.08, NS[1] + 0.08, FZ + 0.63))
RB_(CLOCK_POS.x - 0.13, CLOCK_POS.x + 0.13, CLOCK_POS.y - 0.05, CLOCK_POS.y + 0.05, FZ + 0.55, FZ + 0.71,
    mat('clockbody', '#16161c', rough=0.3, coat=0.6), 'clockbody', mesh=RBS)
clock_txt_m = mat('clocktxt', '#ff2a2a', rough=0.3, emit='#ff2a2a', estr=6.0)
CLOCK_TXT = text_obj('clocktxt', '23:59', CLOCK_POS + Vector((0, 0.053, 0.0)), 0.085, clock_txt_m,
                     rot=(math.pi / 2, 0, math.pi), extrude=0.002)
CLOCK_LIGHT = point_light('clocklight', CLOCK_POS + Vector((0, 0.25, 0.05)), 0.0, (1.0, 0.15, 0.1), 0.05)
# bureau + chaise + écran
DESK = (7.6, -15.45)
RB_(DESK[0] - 0.7, DESK[0] + 0.7, DESK[1] - 0.32, DESK[1] + 0.32, FZ + 0.72, FZ + 0.77, mat('desk', '#ffffff', rough=0.4),
    'desk', mesh=RBD)
for dx in (-0.62, 0.62):
    RB_(DESK[0] + dx - 0.04, DESK[0] + dx + 0.04, DESK[1] - 0.28, DESK[1] + 0.28, FZ, FZ + 0.72,
        mat('desk', '#ffffff'), 'deskleg')
RB_(DESK[0] - 0.32, DESK[0] + 0.32, DESK[1] + 0.1, DESK[1] + 0.14, FZ + 0.85, FZ + 1.22, mat('monitor', '#15151a', coat=0.6),
    'monitor', mesh=RBS)
RB_(DESK[0] - 0.29, DESK[0] + 0.29, DESK[1] + 0.095, DESK[1] + 0.1, FZ + 0.88, FZ + 1.19,
    mat('screen', '#0d1a2e', emit='#2a7fff', estr=0.0), 'screen')
RB_(DESK[0] - 0.03, DESK[0] + 0.03, DESK[1] + 0.1, DESK[1] + 0.16, FZ + 0.77, FZ + 0.86, mat('monitor', '#15151a'), 'mstand')
RB_(DESK[0] - 0.22, DESK[0] + 0.22, DESK[1] - 0.2, DESK[1] + 0.0, FZ + 0.77, FZ + 0.79, mat('keyb', '#e0e0e0'), 'kb')
RB_(DESK[0] - 0.25, DESK[0] + 0.25, DESK[1] - 0.95, DESK[1] - 0.5, FZ + 0.42, FZ + 0.48, mat('chair', '#e53935', coat=0.3),
    'chair', mesh=RBS)
RB_(DESK[0] - 0.25, DESK[0] + 0.25, DESK[1] - 1.0, DESK[1] - 0.93, FZ + 0.48, FZ + 1.0, mat('chair', '#e53935'), 'chairb',
    mesh=RBS)
RB_(DESK[0] - 0.03, DESK[0] + 0.03, DESK[1] - 0.75, DESK[1] - 0.69, FZ, FZ + 0.42, iron, 'chairp')
# armoire, étagère, posters, tapis, ballon
RB_(RX1 - 0.6, RX1 - 0.02, -17.7, -16.2, FZ, FZ + 2.1, mat('wardrobe', '#f0e2c8', rough=0.5), 'wardrobe', mesh=RBD)
RB_(RX1 - 0.62, RX1 - 0.6, -16.97, -16.93, FZ + 0.05, FZ + 2.05, bed_wood, 'wardline')
for yy in (-17.15, -16.75):
    RB_(RX1 - 0.65, RX1 - 0.61, yy - 0.02, yy + 0.02, FZ + 1.0, FZ + 1.2, mat('gold', '#ffd24a'), 'whandle')
RB_(RX0 + 0.02, RX0 + 0.3, -19.6, -18.5, FZ + 1.6, FZ + 1.64, bed_wood, 'shelf')
for i, c in enumerate(('#e53935', '#43a047', '#fbc02d', '#1e88e5', '#8e24aa')):
    RB_(RX0 + 0.05, RX0 + 0.27, -19.55 + i * 0.13, -19.46 + i * 0.13, FZ + 1.64, FZ + 1.64 + 0.22 + 0.03 * (i % 2),
        mat('book' + c, c), 'book')
for (x, y, w, hgt, c, ax) in ((RX1 - L - 0.005, -18.6, 0.38, 0.55, '#ff9800', 'x'), (9.3, RY0 + L + 0.005, 0.4, 0.55, '#00bcd4', 'y'),
                              (7.3, RY0 + L + 0.005, 0.32, 0.45, '#e91e63', 'y'), (RX1 - L - 0.005, -15.8, 0.3, 0.42, '#8bc34a', 'x')):
    if ax == 'x':
        RB_(x - 0.005, x + 0.005, y - w, y + w, FZ + 1.5, FZ + 1.5 + 2 * hgt, mat('poster' + c, c, rough=0.7), 'poster')
        RB_(x - 0.009, x - 0.004, y - w * 0.6, y + w * 0.6, FZ + 1.7, FZ + 1.95, mat('posterw', '#ffffff'), 'poster2')
    else:
        RB_(x - w, x + w, y - 0.005, y + 0.005, FZ + 1.5, FZ + 1.5 + 2 * hgt, mat('poster' + c, c, rough=0.7), 'poster')
        RB_(x - w * 0.6, x + w * 0.6, y + 0.004, y + 0.009, FZ + 1.7, FZ + 1.95, mat('posterw', '#ffffff'), 'poster2')
rug = O('rug', CYL, mat_noise('rug', '#ffb74d', '#ffcc80', scale=3.0, rough=0.9), loc=(7.9, -17.3, FZ + 0.01),
        scl=(1.0, 1.0, 0.012))
ROOM.append(rug)
ROOM.append(O('rball', SPH, mat('rball', '#ffffff', rough=0.4), loc=(RX1 - 0.4, -15.5, FZ + 0.16), scl=0.16))
# plafonnier
ceil_lamp_m = mat('ceillamp', '#fffbe8', rough=0.3, emit='#ffe9b8', estr=0.0)
ROOM.append(O('ceillamp', CYL, ceil_lamp_m, loc=(8.5, -17.5, CZ - 0.06), scl=(0.35, 0.35, 0.05)))
ROOM_LIGHT = point_light('roomlight', (8.5, -17.5, CZ - 0.45), 0.0, (1.0, 0.85, 0.62), 0.5, shadow=True)
ROOM_FILL = point_light('roomfill', (7.2, -16.4, FZ + 1.8), 0.0, (1.0, 0.85, 0.65), 0.6, shadow=False)
NS_LIGHT = point_light('nslight', (NS[0] + 0.12, NS[1] - 0.12, FZ + 0.9), 0.0, (1.0, 0.78, 0.5), 0.1, shadow=False)
HALL_LIGHT = point_light('halllight', (10.4, -14.5, FZ + 2.0), 0.0, (1.0, 0.82, 0.55), 0.3, shadow=False)
# clair de lune par la fenêtre + lumière de nuit froide dans la chambre
MOON_SPOT = spot_light('moonspot', (2.2, -18.6, 8.2), (8.8, -17.2, FZ + 0.2), 0.0, (0.55, 0.68, 1.0), 40, 0.4)
NIGHT_FILL = point_light('nightfill', (8.4, -17.2, FZ + 2.2), 0.0, (0.45, 0.55, 1.0), 1.5, shadow=False)
MORNING_SPOT = spot_light('morningspot', (1.0, -16.2, 7.2), (9.0, -17.8, FZ + 0.3), 0.0, (1.0, 0.85, 0.65), 45, 0.6)
# rideaux (deux pans ondulés, pivot sur le bord extérieur)
CUR_X, CUR_ZT, CUR_ZB = RX0 + 0.13, WIN_Z1 + 0.22, WIN_Z0 - 0.28
CUR_W = 0.95
curtain_m = mat('curtain', '#2b3f8f', rough=0.85, spec=0.2, emit='#7f9cff', estr=0.0)

def m_curtain():
    bm = bmesh.new()
    n = 28
    rows = []
    for zi, z in enumerate((0.0, -(CUR_ZT - CUR_ZB))):
        row = []
        for i in range(n + 1):
            u = i / n
            row.append(bm.verts.new((0.035 * math.sin(u * 2 * math.pi * 4.5), u * CUR_W, z)))
        rows.append(row)
    for i in range(n):
        bm.faces.new((rows[0][i], rows[0][i + 1], rows[1][i + 1], rows[1][i]))
    return _finish(bm, 'curtain')

CUR_MESH = m_curtain()
RB_(CUR_X - 0.02, CUR_X + 0.02, WIN_Y0 - 0.5, WIN_Y1 + 0.5, CUR_ZT + 0.02, CUR_ZT + 0.06, iron, 'rod')
CURTAINS = []
for side in (-1, 1):
    hinge = E('curhinge', loc=(CUR_X, (WIN_Y0 - 0.42) if side < 0 else (WIN_Y1 + 0.42), CUR_ZT))
    O('curtainpanel', CUR_MESH, curtain_m, parent=hinge)
    hinge.scale = (1, -1 if side > 0 else 1, 1)
    CURTAINS.append(hinge)
# porte de la chambre (pivot côté x = 9.95, s'ouvre vers la chambre)
ROOM_DOOR = E('rdoor_hinge', loc=(RDOOR_X0 + 0.02, RY1 + 0.07, FZ))
O('rdoor', CUBE, mat('rdoorm', '#ffffff', rough=0.4, coat=0.2), loc=((RDOOR_X1 - RDOOR_X0) / 2, 0, (RDOOR_Z1 - FZ) / 2),
  scl=((RDOOR_X1 - RDOOR_X0) / 2 - 0.01, 0.04, (RDOOR_Z1 - FZ) / 2 - 0.01), parent=ROOM_DOOR, bevel=0.02)
O('rknob', SPH_TINY, mat('gold', '#ffd24a'), loc=(RDOOR_X1 - RDOOR_X0 - 0.12, -0.07, 1.0), scl=0.05, parent=ROOM_DOOR)

# ================================================================= PERSONNAGES
def skin_mat(c):
    return mat('skin_' + c, c, rough=0.45, spec=0.45, coat=0.25)

def cloth_mat(c):
    return mat('cloth_' + c, c, rough=0.55, spec=0.35, coat=0.1)

eye_white = mat('eyewhite', '#ffffff', rough=0.15, spec=0.6, coat=0.6)
eye_black = mat('eyeblack', '#14161c', rough=0.1, coat=1.0)
eye_hl = mat('eyehl', '#ffffff', rough=0.1, emit='#ffffff', estr=2.0)
mouth_m = mat('mouth', '#5a1b23', rough=0.4)
blush_m = mat('blush', '#ff8aa0', rough=0.5)
teeth_m = mat('teeth', '#fffdf2', rough=0.3, coat=0.4)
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
    if cfg.get('logo'):
        A('logo', RBS, cloth_mat(cfg['logo']), loc=(0, -0.168, 0.74), scl=(0.07, 0.01, 0.05), parent=sroot)
    if cfg.get('apron'):
        A('apron', RBS, cloth_mat(cfg['apron']), loc=(0, -0.168, 0.62), scl=(0.17, 0.01, 0.2), parent=sroot)
    neck = E('neck', loc=(0, 0, 0.92), parent=sroot)
    hc = E('hc', loc=(0, 0, 0.35), parent=neck)
    A('head', RB, skin, loc=(0, 0, 0), scl=(0.36, 0.33, 0.34), parent=hc)
    A('nose', SPH_LO, skin, loc=(0, -0.34, -0.06), scl=(0.04, 0.03, 0.032), parent=hc)
    for sx in (-1, 1):
        A('ear', RBS, skin, loc=(sx * 0.37, 0.0, -0.03), scl=(0.035, 0.06, 0.075), parent=hc)
        A('blush', SPH_LO, blush_m, loc=(sx * 0.22, -0.326, -0.11), scl=(0.06, 0.012, 0.032), parent=hc, shadow=False)
    eyes, pupils, hls = [], [], []
    for sx in (-1, 1):
        ep = E('eye', loc=(sx * 0.14, -0.325, 0.03), parent=hc)
        A('ew', SPH, eye_white, scl=(0.09, 0.04, 0.105), parent=ep)
        pupils.append(A('ep', SPH, eye_black, loc=(0, -0.03, -0.01), scl=(0.056, 0.025, 0.066), parent=ep))
        hls.append(A('eh', SPH_LO, eye_hl, loc=(0.022, -0.055, 0.025), scl=0.018, parent=ep, shadow=False))
        eyes.append(ep)
    brows = []
    for sx in (-1, 1):
        brows.append(A('brow', RBS, hairm, loc=(sx * 0.14, -0.335, 0.17), scl=(0.07, 0.018, 0.017), parent=hc))
    smile = A('smile', m_arc(), mouth_m, loc=(0, -0.33, -0.13), scl=(0.07, 0.07, 0.07), parent=hc)
    omouth = A('omouth', SPH, mouth_m, loc=(0, -0.33, -0.18), scl=(0.045, 0.02, 0.055), parent=hc)
    # grand sourire inquiétant (avec dents) : utilisé seulement par le double
    grin = E('grin', loc=(0, -0.325, -0.1), parent=hc)
    A('grinm', m_arc2('grin', 200, 340, 0.2, 24, 8), mouth_m, scl=(1.0, 0.3, 1.0), parent=grin)
    for i in range(9):
        th = math.radians(212 + 116 * i / 8)
        A('tooth', CUBE, teeth_m, loc=(math.cos(th) * 1.0, -0.1, math.sin(th) * 1.0 + 0.1), rot=(0, -th - math.pi / 2, 0),
          scl=(0.075, 0.05, 0.12), parent=grin)
    grin.scale = (0.001, 0.001, 0.001)
    hs = cfg['hair']
    if hs in ('long', 'pigtails', 'bun', 'short', 'spiky', 'messy'):
        A('hcap', RB, hairm, loc=(0, 0.06, 0.19), scl=(0.385, 0.33, 0.19), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.0), scl=(0.375, 0.17, 0.28), parent=hc)
        for bx in (-0.2, 0.0, 0.2):
            A('bang', RBS, hairm, loc=(bx, -0.31, 0.27), scl=(0.11, 0.06, 0.07), parent=hc)
    if hs == 'messy':
        rnd = random.Random(HSEED(cid) if not cfg.get('hair_seed') else cfg['hair_seed'])
        for k in range(7):
            a = -0.9 + 1.8 * k / 6
            d = Vector((math.sin(a) * 0.8, rnd.uniform(-0.2, 0.3), 0.7)).normalized()
            A('tuft', CONE, hairm, loc=d * 0.33 + Vector((0, 0.02, 0.12)), rot=d.to_track_quat('Z', 'Y').to_euler(),
              scl=(0.1, 0.1, 0.17), parent=hc)
        A('fringe', RB, hairm, loc=(0.06, -0.3, 0.25), rot=(0, 0.25, 0), scl=(0.3, 0.07, 0.08), parent=hc)
    elif hs == 'spiky':
        for dv in ((0, 0.1, 1), (0.6, 0.2, 0.8), (-0.6, 0.2, 0.8), (0.3, 0.8, 0.6), (-0.3, 0.8, 0.6)):
            d = Vector(dv).normalized()
            A('spike', CONE, hairm, loc=d * 0.42 + Vector((0, 0.05, 0.12)), rot=d.to_track_quat('Z', 'Y').to_euler(),
              scl=(0.13, 0.13, 0.26), parent=hc)
    elif hs == 'long':
        A('hlong', RB, hairm, loc=(0, 0.19, -0.28), scl=(0.38, 0.14, 0.42), parent=hc)
        for sx in (-1, 1):
            A('lock', RB, hairm, loc=(sx * 0.37, -0.02, -0.2), scl=(0.06, 0.12, 0.32), parent=hc)
    elif hs == 'pigtails':
        for sx in (-1, 1):
            A('tail', SPH, hairm, loc=(sx * 0.47, 0.08, 0.05), scl=(0.15, 0.15, 0.24), parent=hc)
            A('tie', SPH_LO, cloth_mat('#ff4081'), loc=(sx * 0.39, 0.08, 0.12), scl=0.05, parent=hc)
    elif hs == 'bun':
        A('bunb', SPH, hairm, loc=(0, 0.1, 0.45), scl=0.16, parent=hc)
    elif hs == 'cap':
        A('hback', RB, hairm, loc=(0, 0.2, 0.02), scl=(0.37, 0.15, 0.2), parent=hc)
        capm = cloth_mat(cfg.get('cap_col', '#1e88e5'))
        A('capd', RB, capm, loc=(0, 0.01, 0.25), scl=(0.39, 0.36, 0.135), parent=hc)
        A('capb', SPH_LO, capm, loc=(0, 0.0, 0.39), scl=0.04, parent=hc)
        A('brim', RBS, capm, loc=(0, -0.38, 0.19), rot=(0.1, 0, 0), scl=(0.24, 0.16, 0.02), parent=hc)
    elif hs == 'afro':
        A('afro', SPH, hairm, loc=(0, 0.06, 0.14), scl=(0.5, 0.48, 0.44), parent=hc)
    elif hs == 'bald':
        for sx in (-1, 1):
            A('tuftw', RB, hairm, loc=(sx * 0.35, 0.1, 0.02), scl=(0.06, 0.18, 0.14), parent=hc)
        A('stache', RB, hairm, loc=(0, -0.345, -0.1), scl=(0.12, 0.03, 0.035), parent=hc)
    elif hs == 'slick':
        A('hcap', RB, hairm, loc=(0, 0.05, 0.22), scl=(0.37, 0.35, 0.14), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.02), scl=(0.36, 0.15, 0.24), parent=hc)
        if cfg.get('beard'):
            A('beard', RB, hairm, loc=(0, -0.25, -0.24), scl=(0.3, 0.12, 0.12), parent=hc)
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
    CHARS[cid] = dict(root=root, sroot=sroot, neck=neck, hc=hc, eyes=eyes, pupils=pupils, hls=hls, brows=brows,
                      smile=smile, omouth=omouth, grin=grin, arms=arms, legs=legs, scale=s, cfg=cfg, objs=objs, vis=True)

HUGO_CFG = dict(skin='#ffc49a', hair='messy', hair_col='#7a4521', hair_seed=77, shirt='#e02b2b', hoodie='#b71c1c',
                pants='#1e1e24', shoes='#f2f2f2')
CHAR_CFG = {
    'hugo':   HUGO_CFG,
    'double': dict(HUGO_CFG),
    'tim':    dict(skin='#ffd2ad', hair='short', hair_col='#f7cf45', shirt='#2f80ed', logo='#ffffff', pants='#1b4f9c',
                   shoes='#ffffff'),
    'mere':   dict(skin='#f1c27d', hair='long', hair_col='#6b3a1f', shirt='#8e44ad', pants='#34495e', shoes='#2c2c2c',
                   scale=1.22),
    'kid':    dict(skin='#ffc9a6', hair='pigtails', hair_col='#ffcc33', shirt='#ff7aa8', pants='#ffffff', shoes='#ef5350',
                   scale=0.82),
    'maman':  dict(skin='#ffc4a0', hair='bun', hair_col='#3b2416', shirt='#26a69a', pants='#455a64', shoes='#2c2c2c',
                   apron='#f5f5f5', scale=1.22),
    'papa':   dict(skin='#ffbe98', hair='slick', hair_col='#2b1d14', beard=True, shirt='#5c6bc0', pants='#37474f',
                   shoes='#3e2723', scale=1.3),
    'w1':     dict(skin='#c98b5e', hair='cap', hair_col='#2b1d14', cap_col='#ff9800', shirt='#43c463', pants='#3b3b4f',
                   shoes='#e53935', scale=1.2),
    'w2':     dict(skin='#ffc4a0', hair='long', hair_col='#1f1f1f', shirt='#ff6fae', pants='#5a2d82', shoes='#ffffff',
                   scale=1.15),
    'w3':     dict(skin='#8d5a3b', hair='afro', hair_col='#2a1a12', shirt='#ff7043', pants='#26a69a', shoes='#fff176'),
    'w4':     dict(skin='#ffbe98', hair='bald', hair_col='#f4f4f4', shirt='#8d6e63', pants='#5d4037', shoes='#3e2723',
                   scale=1.2),
    'w5':     dict(skin='#f1c27d', hair='spiky', hair_col='#3e7bff', shirt='#ab47bc', pants='#263238', shoes='#ffca28'),
}
for cid, cfg in CHAR_CFG.items():
    build_char(cid, cfg)

def set_visible(cid, v):
    c = CHARS[cid]
    if c['vis'] == v:
        return
    for ob in c['objs']:
        ob.hide_render = not v
    c['vis'] = v

# téléphone de Hugo (dans sa main droite)
PHONE = E('phone')
phone_body = O('phonebody', RBS, mat('phonebody', '#111118', rough=0.25, coat=0.8), scl=(0.045, 0.085, 0.007), parent=PHONE)
phone_scr = mat('phonescreen', '#0b1220', rough=0.2, emit='#9fd0ff', estr=0.0)
phone_screen = O('phonescr', CUBE, phone_scr, loc=(0, 0, 0.0075), scl=(0.04, 0.078, 0.0008), parent=PHONE)
# écran : face -Z du téléphone (côté visage). Textes du message
ph_white = mat('phwhite', '#ffffff', rough=0.4, emit='#ffffff', estr=1.5)
ph_bub = mat('phbubble', '#e9ecf2', rough=0.4, emit='#e9ecf2', estr=1.2)
ph_red = mat('phred', '#ff3b30', rough=0.4, emit='#ff3b30', estr=2.5)
ph_dark = mat('phdark', '#1c1c22', rough=0.4)
PH_TXT_ROT = (0, 0, 0)
PHONE_TXT = []
PHONE_TXT.append(text_obj('phname', 'MOI', (0, 0.058, 0.0095), 0.011, ph_white, rot=PH_TXT_ROT, extrude=0.0, parent=PHONE))
PHONE_TXT.append(O('phhead', CUBE, mat('phhead', '#1f2a44', emit='#1f2a44', estr=1.0), loc=(0, 0.058, 0.0089),
                   scl=(0.04, 0.012, 0.0004), parent=PHONE))
PHONE_TXT.append(O('phbub', RBS, ph_bub, loc=(0.004, 0.012, 0.0092), scl=(0.032, 0.02, 0.0006), parent=PHONE))
PHONE_TXT.append(text_obj('phmsg', 'NE TE\nRETOURNE PAS.', (0.004, 0.012, 0.0102), 0.0085, ph_red, rot=PH_TXT_ROT,
                          extrude=0.0, parent=PHONE))
PHONE_TXT.append(text_obj('phtime', '00:07', (0, 0.074, 0.0095), 0.006, ph_white, rot=PH_TXT_ROT, extrude=0.0, parent=PHONE))
PHONE_GAME = []
for i, c in enumerate(('#ffd23f', '#ff5d8f', '#43c463', '#3b7be0')):
    PHONE_GAME.append(O('phgame', CUBE, mat('phg' + c, c, emit=c, estr=1.6),
                        loc=(-0.02 + (i % 2) * 0.04, -0.03 + (i // 2) * 0.05, 0.009), scl=(0.016, 0.02, 0.0004),
                        parent=PHONE))
PHONE_OBJS = [phone_body, phone_screen] + PHONE_TXT + PHONE_GAME
PHONE_LIGHT = point_light('phonelight', (0, 0, -10), 0.0, (0.62, 0.8, 1.0), 0.05, shadow=False)
PHONE_LIGHT_OB = bpy.data.objects['phonelight']

# ================================================================= fusion des décors statiques
bpy.context.view_layer.update()
for h in HOUSES:
    merge_objects(_descendants(h['root']), 'house_m', h['root'])
for root, _ in TREES:
    merge_objects(_descendants(root), 'tree_m', root)
CLOUD_M = []
for root, _, _ in CLOUDS:
    cm = merge_objects(_descendants(root), 'cloud_m', root)
    cm.visible_shadow = False
    CLOUD_M.append(cm)
statics = [ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
           and ob.name.split('.')[0] in ('bush', 'pole', 'bulb', 'walk', 'hill', 'road', 'pick', 'prail', 'spost',
                                         'sboard', 'sboard2')]
merge_objects(statics, 'static_m')
merge_objects([ob for ob in list(COLL.objects) if ob.parent is None and ob.type == 'MESH'
               and ob.name.split('.')[0] in ('flower', 'dash')], 'static_ns').visible_shadow = False
STARS = merge_objects([ob for ob in list(COLL.objects) if ob.type == 'MESH' and ob.name.startswith('skystar')],
                      'stars_m')
STARS.visible_shadow = False
merge_objects(TOWER_OBJS, 'tower_m')
merge_objects(H_STATIC, 'hugo_house_m')
merge_objects(ROOM, 'room_m')

# volets (après la fusion : objets animés) — 2 fenêtres x 2 battants par maison de rue
shutter_ms = [mat('shut' + c, c, rough=0.5, coat=0.2) for c in SHUT_COLS]
slat_dark = mat('slatdark', '#000000', rough=0.8)
SHUTTERS = []
for h in HOUSES:
    if abs(abs(h['x']) - 8.6) > 0.01:
        continue
    sm = shutter_ms[h['seed'] % len(shutter_ms)]
    d = h['d']
    rnd = random.Random(h['seed'] * 7)
    # instant de fermeture (les maisons filmées pendant S2 ont un horaire précis)
    tc = rnd.uniform(15.6, 18.8)
    if abs(h['x'] + 8.6) < 0.1 and abs(h['y'] - (-17.5)) < 0.1:
        tc = 17.15
    if abs(h['x'] + 8.6) < 0.1 and abs(h['y'] - (-8.0)) < 0.1:
        tc = 17.85
    if abs(h['x'] + 8.6) < 0.1 and abs(h['y'] - (-27.0)) < 0.1:
        tc = 18.4
    for wi, wx in enumerate((-1.45, 1.45)):
        for side in (-1, 1):
            hinge = E('shinge', loc=(wx + side * 0.6, -d / 2 - 0.13, 2.2), parent=h['root'])
            parts = [O('shut', CUBE, sm, loc=(-side * 0.3, 0, 0), scl=(0.29, 0.03, 0.56), parent=hinge, bevel=0.02)]
            for k in range(5):
                parts.append(O('slat', CUBE, slat_dark, loc=(-side * 0.3, -0.032, -0.4 + k * 0.2),
                               scl=(0.24, 0.004, 0.012), parent=hinge, shadow=False))
            bpy.context.view_layer.update()
            merge_objects(parts, 'shutter_m', hinge)
            SHUTTERS.append(dict(hinge=hinge, side=side, tc=tc + wi * 0.12 + (0.05 if side > 0 else 0.0)))
print('OBJETS APRES FUSION :', len(COLL.objects))

# ================================================================= ANIMATION
def night_k(t):
    if t < 19.0:
        return 0.5 * sstep(8.2, 9.4, t) + 0.5 * sstep(11.2, 15.8, t)
    if t < 31.0:
        return 0.0
    if t < MORNING:
        return 1.0
    return 0.0

def heading_to(p, q):
    p, q = Vector(p), Vector(q)
    return math.atan2(q[0] - p[0], -(q[1] - p[1]))

def fwd(h):
    return Vector((math.sin(h), -math.cos(h), 0))

# ----- trajectoires (t, x, y) ; un même instant répété = saut (coupe)
PATHS = {
    'hugo': [(19.0, 4.3, -20.2), (21.9, 4.3, -12.7), (27.95, 4.3, -12.7), (31.0, 5.2, -17.2),
             (31.0001, 9.82, -18.85), (44.05, 9.82, -18.85), (44.5, 10.2, -18.55), (45.1, 10.15, -17.5),
             (47.15, 6.92, -17.4), (55.0, 6.92, -17.4), (56.4, 7.75, -17.35), (57.0, 7.75, -17.4),
             (57.55, 6.98, -17.55), (58.3, 7.25, -17.5),
             (MORNING, 7.25, -17.5), (MORNING + 0.0001, 9.0, -17.92), (76.4, 9.0, -17.92),
             (76.4001, 6.75, -17.8), (79.3, 3.1, -18.15)],
    'double': [(48.3, 3.0, -17.75), (57.2, 3.0, -17.75), (57.2001, 8.15, -17.6), (70.0, 8.15, -17.6),
               (70.0001, 10.42, -18.7), (MORNING, 10.42, -18.7), (MORNING + 0.0001, 9.62, -17.92), (76.4, 9.62, -17.92),
               (76.4001, 7.6, -17.3), (77.2, 6.6, -17.25), (79.9, 3.35, -16.9)],
    'tim': [(19.0, 3.05, -10.35)],
    'mere': [(8.0, -5.75, -8.0), (16.95, -5.75, -8.0), (17.55, -6.55, -8.0)],
    'kid': [(8.0, -5.0, -8.05), (16.6, -5.0, -8.05), (17.25, -6.5, -8.0)],
    'maman': [(MORNING, 10.45, -14.55), (74.35, 10.45, -15.05), (76.4, 10.45, -15.05),
              (76.4001, 6.6, -17.9)],
    'papa': [(76.4, 6.85, -17.1)],
    'w1': [(0.0, 4.0, -31.0), (8.0, 4.0, -27.9), (9.4, 4.1, -27.3), (10.2, 5.95, -27.0),
           (10.2001, -4.1, -5.0), (31.0, -4.1, -25.0)],
    'w2': [(0.0, -4.0, -22.0), (8.0, -4.1, -30.0), (9.3, -4.2, -35.6), (10.05, -5.95, -36.5),
           (10.0501, 4.0, -40.0), (31.0, 4.0, -26.0)],
    'w3': [(0.0, 3.6, -12.0), (8.0, 3.7, -19.5), (9.9, -4.2, -26.4), (10.4, -5.95, -27.0)],
    'w4': [(0.0, -4.2, -38.0), (8.0, -4.1, -32.0), (10.6, -4.1, -27.0)],
    'w5': [(0.0, 0.9, -45.0), (8.0, 1.2, -36.0)],
}
VIS = {
    'hugo': [(19.0, 80.0)],
    'double': [(48.3, 57.2), (63.6, 80.0)],
    'tim': [(19.0, 31.0)],
    'mere': [(8.0, 17.5)],
    'kid': [(8.0, 17.2)],
    'maman': [(MORNING, 80.0)],
    'papa': [(76.4, 80.0)],
    'w1': [(0.0, 10.15), (19.0, 31.0)],
    'w2': [(0.0, 10.0), (19.0, 31.0)],
    'w3': [(0.0, 10.35)],
    'w4': [(0.0, 10.6)],
    'w5': [(0.0, 8.0)],
}

def vis_at(cid, t):
    return any(a <= t < b for a, b in VIS[cid])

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

def in_room(cid, t):
    if cid == 'hugo':
        return 31.0 <= t < 76.4
    if cid == 'double':
        return 57.2 <= t < 76.4
    if cid == 'maman':
        return MORNING <= t < 76.4
    return False

def sitting(cid, t):
    if cid == 'hugo':
        return 31.0 <= t < 44.05 or MORNING <= t < 76.4
    if cid == 'double':
        return MORNING <= t < 76.4
    return False

# ----- expressions
EXP_PARAMS = {
    # yeux, pupille, sourcils(haut), angle sourcils, sourire, bouche O
    'happy':      (1.0, 1.0, 0.00, 0.0, 1.0, 0.0),
    'joy':        (1.1, 1.05, 0.05, 0.1, 1.5, 0.0),
    'laugh':      (0.45, 1.0, 0.05, 0.15, 1.7, 0.55),
    'neutral':    (1.0, 1.0, 0.0, 0.0, 0.25, 0.0),
    'bored':      (0.8, 1.0, -0.01, 0.0, 0.15, 0.0),
    'surprised':  (1.25, 0.75, 0.06, 0.0, 0.0, 1.0),
    'scared':     (1.28, 0.62, 0.05, 0.4, 0.0, 0.8),
    'terrified':  (1.38, 0.5, 0.08, 0.5, 0.0, 1.15),
    'curious':    (1.08, 1.0, 0.03, -0.15, 0.4, 0.0),
    'worried':    (1.05, 0.9, 0.03, 0.35, 0.0, 0.3),
    'serious':    (0.92, 1.0, -0.02, -0.3, 0.0, 0.0),
    'blank':      (1.0, 0.7, 0.0, 0.0, 0.0, 0.0),
    'creepy':     (1.02, 0.4, -0.03, -0.42, 0.0, 0.0),
}
EXPR = {
    'hugo': [(0, 'happy'), (21.9, 'curious'), (22.1, 'laugh'), (24.1, 'neutral'), (25.9, 'surprised'), (26.5, 'happy'),
             (27.8, 'bored'), (31.0, 'happy'), (35.4, 'bored'), (36.55, 'surprised'), (37.0, 'worried'), (37.55, 'scared'),
             (39.4, 'worried'), (47.3, 'curious'), (49.0, 'worried'), (53.0, 'scared'), (54.45, 'terrified'),
             (57.0, 'scared'), (58.6, 'worried'), (59.65, 'scared'), (62.4, 'terrified'), (70.6, 'terrified'),
             (MORNING, 'neutral')],
    'double': [(0, 'blank'), (54.45, 'creepy'), (MORNING, 'neutral'), (78.15, 'creepy')],
    'tim': [(0, 'happy'), (22.4, 'surprised'), (24.1, 'worried'), (27.6, 'serious')],
    'mere': [(0, 'serious'), (12.7, 'worried')],
    'kid': [(0, 'happy'), (12.8, 'worried'), (14.6, 'scared')],
    'maman': [(0, 'neutral'), (MORNING + 0.25, 'surprised'), (74.9, 'scared'), (76.4, 'worried')],
    'papa': [(0, 'worried')],
    '_walker': [(0, 'happy'), (8.0, 'worried'), (19.0, 'happy')],
}
CREEPY_GRIN = {'double': [(54.45, 57.2), (63.6, MORNING), (78.15, 80.0)]}

def expr_at(cid, t):
    tl = EXPR.get(cid) or EXPR['_walker']
    cur, prev, tc = tl[0][1], tl[0][1], 0.0
    for tt, name in tl:
        if t >= tt:
            prev, cur, tc = cur, name, tt
    k = sstep(tc, tc + 0.25, t)
    a, b = EXP_PARAMS[prev], EXP_PARAMS[cur]
    return [lerp(a[i], b[i], k) for i in range(6)]

def grin_amount(cid, t):
    for a, b in CREEPY_GRIN.get(cid, []):
        if a <= t < b:
            return sm5((t - a) / 0.6)
    return 0.0

SPEAKER = {'mere': 'mere', 'hugo': 'hugo', 'tim': 'tim', 'double': 'double'}
TALK_WIN = {}
for lid, t0, t1, text, voice in LINES:
    if voice in SPEAKER:
        TALK_WIN.setdefault(SPEAKER[voice], []).append((t0 + 0.05, t1 - 0.25))

def talk_amount(cid, t):
    for a, b in TALK_WIN.get(cid, []):
        if a <= t < b:
            v = 0.5 + 0.5 * math.sin(t * 23.0 + 1.3 * math.sin(t * 7.1))
            amt = 0.35 + 0.65 * v * v
            return amt * (0.35 if cid == 'double' else 1.0)
    return 0.0

# ----- état d'un personnage (fonction pure du temps, mise en cache)
_STATE = {}
CAM_HINT = [Vector((0, 0, 0))]

def path_pos(cid, t):
    p, _, _ = path_eval(PATHS[cid], t)
    z = FZ if in_room(cid, t) else 0.0
    if sitting(cid, t):
        z += 0.1
    return Vector((p.x, p.y, z))

def head_pos(cid, t):
    return path_pos(cid, t) + Vector((0, 0, 1.28 * CHARS[cid]['scale'] - (0.0 if not sitting(cid, t) else 0.2)))

def phone_on(t):
    return 31.0 <= t < 37.1 or 58.45 <= t < 63.3

def look_target(cid, t, pos):
    if cid == 'hugo':
        if 21.9 <= t < 22.15:
            return SIGN_P + Vector((0, 0, 2.1))
        if 22.15 <= t < 27.95:
            return head_pos('tim', t)
        if 31.0 <= t < 36.55:
            return None   # regarde son téléphone (géré dans set_char)
        if 36.55 <= t < 37.4:
            return CLOCK_POS
        if 39.4 <= t < 44.05:
            return WIN_C + Vector((0.3, 0, 0))
        if 47.3 <= t < 55.0:
            if t < 48.4:
                return WIN_C + Vector((0, -0.5, 0))
            return head_pos('double', t) if t < 57.2 else None
        if 55.0 <= t < 57.0:
            return head_pos('double', 55.0) + Vector((0, 0, 0.5))
        if 57.0 <= t < 58.45:
            return WIN_C + Vector((0, -0.4, 0))
        if 70.15 <= t < MORNING:
            return head_pos('double', t)
        if MORNING <= t < 76.4:
            return head_pos('maman', t)
        return None
    if cid == 'double':
        if t < 57.2:
            if t < 53.6:
                return pos + fwd(math.pi / 2) * 2.0 + Vector((0, 0, -0.6))
            return WIN_C + Vector((0.6, 0, 0.05))
        if t < 70.0:
            return head_pos('hugo', t)
        if t < MORNING:
            return head_pos('hugo', t)
        if t < 76.4:
            return head_pos('maman', t)
        if t >= 78.15:
            return CAM_HINT[0]
        return None
    if cid == 'tim':
        return head_pos('hugo', t)
    if cid == 'mere':
        return head_pos('kid', t)
    if cid == 'kid':
        return head_pos('mere', t)
    if cid == 'maman':
        if t < 76.4:
            return (head_pos('hugo', t) + head_pos('double', t)) / 2
        return head_pos('double', t)
    if cid == 'papa':
        return head_pos('hugo', t)
    return None

def cstate(cid, t):
    key = (cid, round(t, 4))
    if key in _STATE:
        return _STATE[key]
    p = PATHS[cid]
    pos, vel, dist = path_eval(p, t)
    st = dict(pos=path_pos(cid, t), heading=0.0, moving=False, run=False, dist=dist, speed=vel.length, hop=0.0,
              sit=sitting(cid, t), visible=vis_at(cid, t))
    st['moving'] = vel.length > 0.05
    st['run'] = vel.length > 3.3
    if st['moving']:
        acc = Vector((0, 0))
        for dt in (-0.12, -0.06, 0, 0.06, 0.12):
            acc += path_eval(p, t + dt)[1]
        st['heading'] = math.atan2(acc.x, -acc.y) if acc.length > 1e-3 else 0.0
    else:
        hm = last_heading(p, t)
        st['heading'] = hm if hm is not None else 0.0
    # orientations particulières
    if cid == 'hugo':
        if 21.9 <= t < 27.95:
            st['heading'] = alerp(math.pi / 2, heading_to(st['pos'], path_pos('tim', t)), sstep(22.0, 22.4, t))
        if 31.0 <= t < 44.05:
            st['heading'] = math.pi / 2
            st['heading'] = alerp(math.pi / 2, math.pi / 2 + 1.25, sm5((t - 39.6) / 1.9))
        if 47.15 <= t < 57.55 or 57.55 <= t < 70.0:
            st['heading'] = -math.pi / 2
        if 55.0 <= t < 57.0:
            st['heading'] = -math.pi / 2       # recule sans quitter la fenêtre des yeux
        if 70.0 <= t < MORNING:
            st['heading'] = alerp(-math.pi / 2, heading_to(st['pos'], path_pos('double', 70.1)), sm5((t - 70.0) / 0.32))
        if MORNING <= t < 76.4:
            st['heading'] = alerp(math.pi, heading_to(st['pos'], path_pos('maman', t)), 0.6)
    elif cid == 'double':
        if t < 57.2:
            st['heading'] = math.pi / 2
        elif t < 70.0:
            st['heading'] = -math.pi / 2
        elif t < MORNING:
            st['heading'] = heading_to(st['pos'], path_pos('hugo', 70.5))
        elif t < 76.4:
            st['heading'] = alerp(math.pi, heading_to(st['pos'], path_pos('maman', t)), 0.6)
    elif cid == 'tim':
        st['heading'] = heading_to(st['pos'], path_pos('hugo', t)) if t >= 21.0 else heading_to(st['pos'], (4.3, -20))
    elif cid == 'mere':
        if not st['moving']:
            st['heading'] = math.pi / 2
    elif cid == 'kid':
        if not st['moving']:
            st['heading'] = -math.pi / 2
    elif cid == 'maman':
        if t < 76.4 and not st['moving']:
            st['heading'] = 0.0
        if t >= 76.4:
            st['heading'] = -math.pi / 2 + 0.2
    elif cid == 'papa':
        st['heading'] = -math.pi / 2 - 0.2
    st['target'] = look_target(cid, t, st['pos'])
    _STATE[key] = st
    return st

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
    if cid == 'hugo' and 44.05 <= t < 47.2:      # marche lente, furtive
        lean, amp_arm, amp_leg = 0.1, 0.25, 0.4
    if cid == 'hugo' and 55.0 <= t < 56.4:       # recule
        lean = -0.15
    creepy = cid == 'double' and (t < 57.2 or 63.6 <= t < MORNING)
    breathe = 1.0 + (0.0 if creepy else 0.012 * math.sin(t * 2.4 + HSEED(cid) % 7))
    c['root'].location = pos + Vector((0, 0, bob))
    c['root'].rotation_euler = (0, 0, heading)
    c['sroot'].rotation_euler = (lean, 0, 0)
    c['sroot'].scale = (s, s, s * breathe)
    sit = st['sit']
    for i, hp in enumerate(c['legs']):
        sg = 1 if i == 0 else -1
        hp.rotation_euler = (-1.45, 0, 0) if sit else (sg * amp_leg * math.sin(phase), 0, 0)
    es, ps, br, ba, sm, om = expr_at(cid, t)
    for i, sh in enumerate(c['arms']):
        sg = 1 if i == 0 else -1
        rx = -sg * amp_arm * math.sin(phase)
        ry = sg * 0.15
        if run and om > 0.5:
            rx = lerp(rx, -2.4 + 0.3 * math.sin(t * 13 + i * 2), 0.8)
        if cid == 'hugo':
            if i == 0 and phone_on(t):
                k = sstep(58.45, 58.85, t) if t >= 58.45 else 1.0
                k *= (1 - sstep(36.7, 37.1, t)) if t < 40 else (1 - sstep(62.9, 63.3, t))
                rx = lerp(rx, -1.2, k)
                ry = lerp(ry, 0.42, k)
            if i == 1 and 47.2 <= t < 48.5:      # écarte le rideau
                k = sstep(47.2, 47.45, t) * (1 - sstep(48.2, 48.5, t))
                rx = lerp(rx, -1.35, k)
                ry = lerp(ry, 0.35 + 0.25 * sstep(47.4, 48.2, t), k)
            if i == 1 and 57.0 <= t < 57.8:      # referme le rideau
                k = sstep(57.0, 57.15, t) * (1 - sstep(57.55, 57.8, t))
                rx = lerp(rx, -1.4, k)
                ry = lerp(ry, 0.55 - 0.4 * sstep(57.1, 57.5, t), k)
            if 22.1 <= t < 24.0:                 # rit, se tient le ventre
                k = sstep(22.1, 22.35, t) * (1 - sstep(23.7, 24.0, t))
                rx = lerp(rx, -0.55 + 0.08 * math.sin(t * 14), k)
                ry = lerp(ry, -sg * 0.35, k)
            if 28.0 <= t < 29.2:                 # haussement d'épaules
                k = sstep(28.0, 28.3, t) * (1 - sstep(28.9, 29.2, t))
                rx = lerp(rx, -0.5, k)
                ry = lerp(ry, sg * 0.7, k)
            if es > 1.3 and not phone_on(t):     # terrifié : mains vers le visage
                rx = lerp(rx, -2.2, 0.7)
                ry = lerp(ry, -sg * 0.35, 0.7)
        if cid == 'tim' and 24.3 <= t < 27.5 and i == 1:
            rx = lerp(rx, -1.0 + 0.2 * math.sin(t * 5), sstep(24.3, 24.6, t) * (1 - sstep(27.2, 27.5, t)))
        if cid == 'mere' and 12.9 <= t < 16.4 and i == 0:
            rx = lerp(rx, -1.1 + 0.15 * math.sin(t * 4), sstep(12.9, 13.2, t) * (1 - sstep(16.1, 16.4, t)))
            ry = lerp(ry, 0.3, sstep(12.9, 13.2, t))
        if cid == 'maman' and MORNING <= t < 76.4:
            rx, ry = -0.3 - 0.9 * sstep(MORNING + 0.3, MORNING + 0.6, t), sg * 0.1 - sg * 0.2 * sstep(74.4, 74.7, t)
            if i == 0:
                rx = -2.0 * sstep(74.6, 74.9, t) + rx * (1 - sstep(74.6, 74.9, t))
        if sit:
            rx, ry = -0.6, sg * 0.05
            if cid == 'hugo' and i == 0 and phone_on(t):
                rx, ry = -1.2, 0.42
        if creepy:
            rx, ry = 0.0, sg * 0.06
        elif not moving and not sit:
            rx += 0.04 * math.sin(t * 1.7 + i)
        sh.rotation_euler = (rx, ry, 0)
    # tête
    tgt = st['target']
    hy, hp_ = 0.0, 0.0
    if tgt is not None:
        hw = pos + Vector((0, 0, (1.28 if not sit else 1.08) * s))
        d = tgt - hw
        hy = clamp(wrap(math.atan2(d.x, -d.y) - heading), -1.2, 1.2)
        hp_ = clamp(-math.atan2(d.z, math.hypot(d.x, d.y)), -0.75, 0.65)
    if cid == 'hugo' and phone_on(t) and tgt is None:
        hp_, hy = 0.5, 0.1
    if cid == 'hugo' and 37.55 <= t < 39.6:          # se fige, écoute
        hp_ = lerp(0.5, 0.05, sstep(37.55, 37.9, t))
        hy = 0.02 * math.sin(t * 9)
    if cid == 'hugo' and 63.3 <= t < 70.0:           # n'ose pas se retourner, les yeux qui bougent
        hp_, hy = 0.05, 0.25 * math.sin((t - 63.3) * 1.3) * sstep(63.3, 64.0, t)
    if cid == 'double' and t < 53.6:
        hp_ = 0.5
    if cid == 'double' and 53.6 <= t < 54.6:
        hp_ = lerp(0.5, hp_, sm5((t - 53.6) / 1.0))
    if moving:
        hp_ += 0.03 * math.sin(phase * 2)
    if es > 1.3:
        hy += 0.025 * math.sin(t * 31)
    c['neck'].rotation_euler = (hp_, 0, hy)
    # visage
    blink = 1.0
    bp = 3.1 + (HSEED(cid) % 13) * 0.17
    ph = (t + (HSEED(cid) % 17) * 0.23) % bp
    if ph < 0.13 and es < 1.2 and not creepy:
        blink = max(0.08, abs(ph - 0.065) / 0.065)
    if es > 1.25:
        es += 0.02 * math.sin(t * 30)
    for i, ep in enumerate(c['eyes']):
        ep.scale = (es, es, es * blink)
        c['pupils'][i].scale = (0.056 * ps, 0.025, 0.066 * ps) if ps > 0.02 else (0, 0, 0)
        c['pupils'][i].hide_render = ps <= 0.02
        c['hls'][i].hide_render = ps <= 0.02 or creepy
    for i, b in enumerate(c['brows']):
        sg = -1 if i == 0 else 1
        b.location.z = 0.17 + br
        b.rotation_euler = (0, sg * ba, 0)
    talk = talk_amount(cid, t)
    om = max(om, talk)
    if talk > 0.05:
        sm = min(sm, 0.3)
    g = grin_amount(cid, t)
    if g > 0.01:
        c['grin'].scale = (0.15 * g + 0.001, 0.15 * g + 0.001, (0.09 + 0.02 * talk) * g + 0.001)
        c['grin'].hide_render = False
        sm, om = 0.0, 0.0
    else:
        c['grin'].scale = (0.001, 0.001, 0.001)
        c['grin'].hide_render = True
    c['smile'].scale = (0.07, 0.07, 0.07 * clamp(sm, 0.01, 2.0)) if sm > 0.02 else (0, 0, 0)
    c['omouth'].scale = (0.045 * (0.8 + 0.2 * om), 0.02, 0.055 * om) if om > 0.02 else (0, 0, 0)
    c['smile'].hide_render = sm <= 0.02
    c['omouth'].hide_render = om <= 0.02
    st['phase'] = phase
    return st

# ----- environnement
def flicker(t, seed, base=1.0, depth=0.0, rate=1.0):
    n = noise1(t * 3.1 * rate, seed)
    return base * (1 - depth) if n > 0.62 else base

def clock_minutes(t):
    """Heure affichée par l'horloge de la place (minutes depuis minuit, modulo 12 h)."""
    if t < 8.0:
        return 16 * 60 + 40 + t * 2
    if t < 19.0:
        return 23 * 60 + 52 + int((t - 8.0) / 11.0 * 6.0 * 4) / 4.0 * 1.0
    if t < 31.0:
        return 15 * 60 + 10 + t * 0.5
    if t < MORNING:
        return 23 * 60 + 58 + (t - 31.0) / (MIDNIGHT - 31.0) * 2.0 if t < MIDNIGHT else 24 * 60 + (t - MIDNIGHT) / 5.0
    return 7 * 60 + 30 + (t - MORNING) * 0.5

def curtain_open(t, side):
    """0 = fermé, 1 = grand ouvert."""
    if t < 31.0 or t >= MORNING:
        return 1.0
    if side < 0:
        o = 0.55 * sstep(47.3, 48.25, t)
        if t >= 57.05:
            o = 0.55 * (1 - sstep(57.08, 57.45, t))
        return o
    return 0.0

def place_phone():
    """Le téléphone se pose au-dessus de la main droite de Hugo, écran tourné vers ses yeux."""
    bpy.context.view_layer.update()
    c = CHARS['hugo']
    hand = c['arms'][0].matrix_world @ Vector((0, 0, -0.355))
    eye = c['hc'].matrix_world @ Vector((0, -0.3, 0.03))
    n = (eye - hand).normalized()
    pc = hand + n * 0.1 + Vector((0, 0, 0.03))
    n = (eye - pc).normalized()
    up = Vector((0, 0, 1))
    up = (up - n * n.dot(up)).normalized()
    x = up.cross(n)
    pc = pc + x * 0.045 + up * 0.025   # écran dégagé du pouce
    M = Matrix((x, up, n)).transposed().to_4x4()
    M.translation = pc
    PHONE.matrix_world = M
    bpy.context.view_layer.update()

def set_env(t, tag):
    k = night_k(t)
    room_tag = tag.startswith('room')
    lights_on = (31.0 <= t < MIDNIGHT) or (LIGHT_ON <= t < MORNING)
    dark_room = in_room('hugo', t) and not lights_on and t < MORNING
    set_sky(k, (0.35 if dark_room else 0.7) if room_tag and k > 0.5 else 1.0)
    if t >= MORNING:
        sdir, se, scol = SUN_MORNING_DIR, 3.4, (1.0, 0.88, 0.7)
    elif k < 0.5:
        u = k / 0.5
        sdir = SUN_DAY_DIR.lerp(SUN_DUSK_DIR, u).normalized()
        se = lerp(4.2, 2.4, u)
        scol = tuple(lerp(a, b, u) for a, b in zip((1.0, 0.95, 0.86), (1.0, 0.55, 0.32)))
    else:
        u = (k - 0.5) / 0.5
        sdir = SUN_DUSK_DIR.lerp(SUN_NIGHT_DIR, u).normalized()
        se = lerp(2.4, 0.8, u)
        scol = tuple(lerp(a, b, u) for a, b in zip((1.0, 0.55, 0.32), (0.6, 0.7, 1.0)))
    sun.rotation_euler = sdir.to_track_quat('-Z', 'Y').to_euler()
    sun_data.energy = se
    sun_data.color = scol
    fill_d.energy = lerp(1.1, 0.15, k)
    fill_d.color = (1.0, 0.93, 0.85) if k < 0.5 else (0.6, 0.7, 1.0)
    MOON.hide_render = k < 0.6
    STARS.hide_render = k < 0.6
    for cm in CLOUD_M:
        cm.hide_render = k > 0.6
    for r, c, sp in CLOUDS:
        r.location = (c.x + sp * t, c.y, c.z + 0.6 * math.sin(t * 0.2 + c.x))
    for r, sd in TREES:
        r.rotation_euler = (0.02 * math.sin(t * 0.9 + sd), 0.015 * math.sin(t * 0.7 + sd), 0)
    lamp_k = sstep(0.45, 0.8, k)
    for L in STREET_LIGHTS:
        L.energy = 260.0 * lamp_k
    DOUBLE_LAMP.energy = 420.0 * lamp_k * (flicker(t, 5.0, 1.0, 0.75, 1.3) if 48.3 <= t < 57.2 else 1.0)
    setin(principled(bulb_m), 'Emission Strength', lerp(0.6, 9.0, lamp_k))
    setin(principled(hwin_night), 'Emission Strength', 2.6 * sstep(0.3, 0.6, k) if t < 31.0 else 0.0)
    setin(principled(clock_face), 'Emission Strength', 1.6 * sstep(0.4, 0.8, k))
    PORCH_LAMP.energy = 60.0 * lamp_k if t < 31.0 else 0.0
    setin(principled(MATS['porchbulb']), 'Emission Strength', 3.0 * lamp_k if t < 31.0 else 0.0)
    # horloge de la place
    mins = clock_minutes(t)
    CLOCK_HANDS[0].rotation_euler = (0, (mins % 60) / 60 * 2 * math.pi, 0)
    CLOCK_HANDS[1].rotation_euler = (0, (mins % 720) / 720 * 2 * math.pi, 0)
    # volets
    for sh in SHUTTERS:
        if t < 19.0:
            kk = sm5((t - sh['tc']) / 0.42)
            kk = kk + 0.06 * math.sin(clamp((t - sh['tc'] - 0.42) / 0.25) * math.pi) * (t > sh['tc'] + 0.42)
        elif t < 31.0 or t >= MORNING:
            kk = 0.0
        else:
            kk = 1.0
        a_open = -math.pi if sh['side'] < 0 else math.pi
        sh['hinge'].rotation_euler = (0, 0, lerp(a_open, 0.0, kk) * (1 if sh['side'] < 0 else 1))
    # chambre : lumières
    ROOM_LIGHT.energy = 75.0 if lights_on else 0.0
    ROOM_FILL.energy = 30.0 if lights_on else 0.0
    setin(principled(ceil_lamp_m), 'Emission Strength', 6.0 if lights_on else 0.0)
    NS_LIGHT.energy = 18.0 if lights_on else 0.0
    setin(principled(nslamp_m), 'Emission Strength', 2.5 if lights_on else 0.0)
    night_in = in_room('hugo', t) and t < MORNING and k > 0.5
    MOON_SPOT.energy = 2600.0 if night_in else 0.0
    NIGHT_FILL.energy = (14.0 if dark_room else 4.0) if night_in else 0.0
    if 53.0 <= t < 57.2:
        NIGHT_FILL.energy *= 0.85
    MORNING_SPOT.energy = 2200.0 if t >= MORNING else 0.0
    setin(principled(curtain_m), 'Emission Strength', 0.35 if night_in else 0.0)
    HALL_LIGHT.energy = 40.0 if (t >= MORNING and t < 76.4) else 0.0
    setin(principled(hall_m), 'Emission Strength', 1.2 if t >= MORNING else 0.0)
    setin(principled(indoor), 'Emission Strength', 0.6 if t >= 76.0 else 0.0)
    setin(principled(MATS['screen']), 'Emission Strength', 0.0)
    # réveil
    if t < MIDNIGHT:
        CLOCK_TXT.data.body = '23:59'
    elif t < MORNING:
        mm = int((t - MIDNIGHT) / 5.0)
        CLOCK_TXT.data.body = '00:%02d' % mm
    else:
        CLOCK_TXT.data.body = '07:30'
    blink = 1.0
    if MIDNIGHT <= t < MIDNIGHT + 1.2:
        blink = 1.0 if int((t - MIDNIGHT) * 6) % 2 == 0 else 0.15
    setin(principled(clock_txt_m), 'Emission Strength', 7.0 * blink)
    CLOCK_LIGHT.energy = (2.5 if in_room('hugo', t) else 0.0) * blink
    # rideaux : ouverture + secousses aux coups
    jolt = 0.0
    for kt in KNOCKS:
        if kt <= t < kt + 0.35:
            jolt = max(jolt, math.exp(-(t - kt) * 12) * math.sin((t - kt) * 40))
    for i, side in enumerate((-1, 1)):
        o = curtain_open(t, side)
        hng = CURTAINS[i]
        sy = 1.0 - 0.72 * o
        hng.scale = (1, sy * (-1 if side > 0 else 1), 1)
        hng.location.x = CUR_X + 0.03 * jolt + 0.008 * math.sin(t * 1.3 + i)
    # portes
    FRONT_DOOR.rotation_euler = (0, 0, 1.5 * sm5((t - 76.05) / 0.5) if t >= 76.0 else 0.0)
    if t >= MORNING:
        ROOM_DOOR.rotation_euler = (0, 0, -1.35 * (0.55 + 0.45 * sm5((t - MORNING) / 0.5)))
    else:
        ROOM_DOOR.rotation_euler = (0, 0, 0.0)
    # téléphone
    on = phone_on(t)
    for ob in PHONE_OBJS:
        ob.hide_render = not on
    msg = t >= 59.65
    for ob in PHONE_TXT:
        ob.hide_render = not (on and msg)
    for ob in PHONE_GAME:
        ob.hide_render = not (on and not msg)
    if on:
        setin(principled(phone_scr), 'Emission Strength', 1.4)
        place_phone()
        mw = PHONE.matrix_world
        PHONE_LIGHT_OB.location = mw @ Vector((0, 0, 0.18))
        PHONE_LIGHT.energy = 6.0 if not lights_on else 2.0
        if 59.65 <= t < 59.9:
            PHONE_LIGHT.energy *= 2.0
        if 59.2 <= t < 62.4:   # insert écran : pas de lumière parasite devant l'objectif
            PHONE_LIGHT.energy = 0.0
            setin(principled(phone_scr), 'Emission Strength', 0.9)
    else:
        PHONE_LIGHT.energy = 0.0

# ================================================================= CAMÉRA
cam_data = bpy.data.cameras.new('Cam')
cam_data.sensor_fit = 'VERTICAL'
cam_data.sensor_height = 36.0
cam_data.clip_start = 0.02
cam_data.clip_end = 2000
cam = bpy.data.objects.new('Cam', cam_data)
COLL.objects.link(cam)
SC.camera = cam

def head_of(cid, t, dz=0.0):
    return head_pos(cid, t) + Vector((0, 0, dz))

def front_of(cid, t, dist, side=0.0, dz=0.0):
    st = cstate(cid, t)
    h = st['heading']
    f = fwd(h)
    r = Vector((math.cos(h), math.sin(h), 0))
    return head_of(cid, t) + f * dist + r * side + Vector((0, 0, dz))

def behind_of(cid, t, dist, side=0.0, dz=0.0):
    return front_of(cid, t, -dist, side, dz)

def phone_frame(t):
    """Position, normale de l'écran et axe « haut » du téléphone (repère monde)."""
    place_phone()
    mw = PHONE.matrix_world
    c = mw @ Vector((0, 0, 0))
    nrm = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
    up = (mw.to_3x3() @ Vector((0, 1, 0))).normalized()
    return c, nrm, up

def shot(t):
    """(position, cible, focale, tremblement, f-stop DOF ou None, ambiance[, vecteur haut])"""
    # ---------------- S1 : la ville, plongée vers la maison
    if t < 4.4:
        u = sm5(t / 4.4)
        loc = vlerp((-14, -110, 52), (0.8, -30.0, 4.2), u)
        tgt = vlerp((0, 10, 2), (5.5, -18.0, 3.2), u)
        return loc, tgt, lerp(22, 26, u), 0.0, None, 'out'
    if t < 6.1:
        u = sm5((t - 4.4) / 1.7)
        loc = vlerp((-1.6, -38.0, 1.5), (-1.3, -35.5, 1.55), u)
        tgt = vlerp((1.5, -24.0, 1.3), (1.2, -20.0, 1.4), u)
        return loc, tgt, 24, 0.0, None, 'out'
    if t < 8.0:
        u = sm5((t - 6.1) / 1.9)
        loc = vlerp((-0.6, -21.2, 1.5), (0.9, -19.0, 2.3), u)
        return loc, WIN_C + Vector((0, 0, -0.3)), lerp(30, 40, u), 0.0, None, 'out'
    # ---------------- S2 : la règle, la nuit tombe
    if t < 10.6:
        u = sm5((t - 8.0) / 2.6)
        loc = vlerp((0.4, -45.0, 2.6), (0.3, -43.0, 2.4), u)
        tgt = vlerp((0.0, -28.0, 1.6), (0.0, -26.0, 1.6), u)
        return loc, tgt, 26, 0.0, None, 'out'
    if t < 12.75:
        u = sm5((t - 10.6) / 2.15)
        loc = vlerp((2.6, 33.0, 1.4), (2.2, 35.5, 1.5), u)
        return loc, CLOCK_C + Vector((0, 0, -0.3)), lerp(30, 40, u), 0.0, None, 'out'
    if t < 14.6:
        loc = front_of('mere', t, 2.0, 1.4, 0.55)
        return loc, head_of('mere', t, -0.15), 30, 0.0, 2.8, 'out'
    if t < 16.75:
        u = (t - 14.6) / 2.15
        m = head_of('mere', t)
        kd = head_of('kid', t)
        loc = Vector((lerp(-2.0, -2.4, u), lerp(-10.6, -10.3, u), 2.5))
        return loc, (m + kd) / 2 + Vector((0, 0, -0.25)), 28, 0.0, 2.6, 'out'
    if t < 19.0:
        u = sm5((t - 16.75) / 2.25)
        loc = Vector((-0.9, lerp(-21.0, -19.6, u), 2.0))
        tgt = Vector((-6.1, lerp(-17.9, -17.3, u), 2.2))
        return loc, tgt, 26, 0.0, None, 'out'
    # ---------------- S3 : le nouveau
    if t < 21.9:
        loc = front_of('hugo', t, 2.8, -0.5, -0.45)
        return loc, head_of('hugo', t, -0.15), 28, 0.0, None, 'out'
    if t < 22.9:
        u = sm5((t - 21.9) / 1.0)
        loc = SIGN_P + Vector((-3.6 + 0.35 * u, -0.35, 1.95))
        return loc, SIGN_P + Vector((0, 0, 2.05)), 28, 0.0, None, 'out'
    if t < 24.15:
        loc = front_of('hugo', t, 1.3, 0.25, 0.0)
        return loc, head_of('hugo', t, -0.05), 36, 0.0, 2.8, 'out'
    if t < 27.7:
        u = (t - 24.15) / 3.55
        loc = front_of('tim', t, lerp(1.6, 1.3, u), -0.3, 0.02)
        return loc, head_of('tim', t, -0.05), 36, 0.0, 2.8, 'out'
    if t < 31.0:
        u = sm5((t - 27.7) / 3.3)
        loc = vlerp((1.2, -9.6, 1.6), (1.6, -11.0, 1.8), u)
        tgt = head_of('hugo', t).lerp(WIN_C, 0.25 * u)
        return loc, tgt, 26, 0.0, None, 'out'
    # ---------------- S4 : minuit
    if t < 33.0:
        u = sm5((t - 31.0) / 2.0)
        loc = vlerp((-2.2, -21.5, 1.3), (-1.6, -20.6, 1.4), u)
        tgt = vlerp((6.0, -17.5, 4.0), (6.0, -17.5, 4.3), u)
        return loc, tgt, 26, 0.0, None, 'out'
    if t < 35.4:
        u = (t - 33.0) / 2.4
        hd = head_of('hugo', t)
        loc = hd + Vector((lerp(1.0, 0.92, u), lerp(0.55, 0.5, u), -0.05))
        return loc, hd + Vector((0, 0, -0.2)), 22, 0.0, 2.8, 'room'
    if t < 36.95:
        u = sm5((t - 35.4) / 1.55)
        loc = CLOCK_POS + Vector((0.05, lerp(0.75, 0.55, u), 0.12))
        return loc, CLOCK_POS + Vector((0, 0, 0.01)), 40, 0.0, 2.0, 'room'
    if t < 39.6:
        u = (t - 36.95) / 2.65
        hd = head_of('hugo', t)
        loc = Vector((lerp(10.72, 10.62, u), -15.4, FZ + 1.6))
        return loc, Vector((8.4, -18.0, FZ + 0.95)), 20, 0.0, None, 'room'
    if t < 42.2:
        u = (t - 39.6) / 2.6
        hd = head_of('hugo', t)
        loc = hd + Vector((lerp(-1.45, -1.3, u), 0.55, 0.08))
        return loc, hd + Vector((0, 0, -0.06)), 32, 0.0, 2.2, 'room'
    if t < 44.05:
        u = sm5((t - 42.2) / 1.85)
        loc = vlerp((10.0, -18.2, FZ + 1.15), (9.3, -17.9, FZ + 1.2), u)
        return loc, WIN_C + Vector((0, 0, -0.05)), lerp(26, 34, u), 0.0, None, 'room'
    # ---------------- S5 : la découverte
    if t < 47.2:
        u = sm5((t - 44.05) / 3.15)
        loc = vlerp((10.7, -15.6, FZ + 1.7), (10.5, -15.75, FZ + 1.65), u)
        return loc, head_of('hugo', t).lerp(WIN_C, 0.55) + Vector((0, 0, -0.2)), 22, 0.0, None, 'room'
    if t < 48.6:
        u = sm5((t - 47.2) / 1.4)
        loc = Vector((7.65, -18.95, FZ + 1.45))
        return loc, Vector((6.45, -17.6, FZ + 1.2)), 26, 0.0, None, 'room'
    if t < 50.9:
        u = (t - 48.6) / 2.3
        hd = head_of('hugo', t)
        loc = Vector((5.85, -17.45, 4.55))
        tgt = head_of('double', t, -0.1)
        return loc, tgt, lerp(28, 45, u), 0.0, None, 'room'
    if t < 53.0:
        u = (t - 50.9) / 2.1
        loc = Vector((lerp(-1.6, -1.2, u), -15.3, lerp(0.95, 1.05, u)))
        return loc, WIN_C + Vector((0.0, -0.15, -1.2)), lerp(26, 30, u), 0.0, None, 'out'
    if t < 55.2:
        u = sm5((t - 53.0) / 2.2)
        dh = head_of('double', t)
        loc = dh + Vector((lerp(2.4, 1.7, u), -0.3, lerp(0.25, 0.1, u)))
        return loc, dh + Vector((0, 0, -0.08)), 40, 0.0, 2.4, 'out'
    if t < 57.0:
        hd = head_of('hugo', t)
        loc = Vector((4.9, -18.15, hd.z + 0.05))
        return loc, hd + Vector((0, 0, -0.05)), 32, 0.03, None, 'out'
    # ---------------- S6 : le danger
    if t < 58.45:
        loc = Vector((8.5, -16.2, FZ + 1.6))
        return loc, Vector((6.5, -17.75, FZ + 1.15)), 22, 0.05, None, 'room'
    if t < 59.2:
        hd = head_of('hugo', t)
        loc = Vector((7.55, -16.15, FZ + 1.55))
        return loc, hd + Vector((-0.2, 0, -0.3)), 30, 0.0, 2.4, 'room'
    if t < 62.4:
        c, nrm, up = phone_frame(t)
        u = sm5((t - 59.2) / 3.2)
        loc = c + nrm * lerp(0.2, 0.16, u)
        return loc, c, 22, 0.0, 1.8, 'room', up
    if t < 67.1:
        u = sm5((t - 62.4) / 4.7)
        hd = head_of('hugo', t)
        loc = hd + Vector((lerp(-0.85, -0.72, u), lerp(1.3, 1.15, u), 0.1))
        return loc, hd + Vector((0, 0, -0.06)), lerp(28, 32, u), 0.0, 2.2, 'room'
    if t < 70.0:
        u = sm5((t - 67.1) / 2.9)
        loc = Vector((lerp(9.5, 9.3, u), -16.7, FZ + 1.55))
        return loc, head_of('hugo', t, -0.15), 26, 0.0, None, 'room'
    # ---------------- S7 : le cliffhanger
    if t < LIGHT_ON:
        hd = head_of('hugo', t)
        loc = hd + Vector((0.85, -0.45, 0.03))
        return loc, hd + Vector((0, 0, -0.05)), 22, 0.12, None, 'room'
    if t < 71.75:
        u = sm5((t - LIGHT_ON) / 1.15)
        hd = head_of('hugo', t)
        loc = hd + Vector((-0.6, 0.85, 0.45))
        return loc, head_of('double', t, -0.2), lerp(24, 28, u), 0.06, None, 'room'
    if t < 72.55:
        u = sm5((t - 71.75) / 0.8)
        hd = head_of('hugo', t)
        d = (head_of('double', t) - hd).normalized()
        loc = hd + d * lerp(1.4, 0.75, u) + Vector((0, 0, 0.02))
        return loc, hd + Vector((0, 0, -0.04)), 36, 0.04, 2.0, 'room'
    if t < MORNING:
        u = sm5((t - 72.55) / 0.9)
        dh = head_of('double', t)
        d = (head_of('hugo', t) - dh).normalized()
        loc = dh + d * lerp(1.4, 0.62, u) + Vector((0, 0, 0.02))
        return loc, dh + Vector((0, 0, -0.04)), 36, 0.04, 2.0, 'room'
    # ---------------- le lendemain matin
    if t < 76.4:
        if t < 75.0:
            u = sm5((t - MORNING) / 1.25)
            loc = Vector((10.05, -18.9, FZ + 1.6))
            return loc, head_of('maman', t, -0.1), lerp(28, 32, u), 0.0, None, 'room_morning'
        u = sm5((t - 75.0) / 1.4)
        loc = Vector((9.3, lerp(-15.85, -16.0, u), FZ + 1.45))
        mid = (head_of('hugo', t) + head_of('double', t)) / 2
        return loc, mid + Vector((0, 0, -0.1)), 26, 0.0, None, 'room_morning'
    if t < 78.15:
        u = sm5((t - 76.4) / 1.75)
        loc = vlerp((0.4, -17.1, 1.35), (0.7, -17.2, 1.35), u)
        return loc, Vector((5.2, -17.5, 1.25)), 26, 0.0, None, 'out'
    u = sm5((t - 78.15) / 1.6)
    dh = head_of('double', t)
    loc = vlerp(Vector((0.7, -17.2, 1.35)), dh + Vector((-1.0, 0.1, 0.02)), u)
    return loc, dh.lerp(Vector((5.2, -17.5, 1.25)), 0.4 * (1 - u)) + Vector((0, 0, -0.05)), lerp(26, 34, u), 0.0, \
        (2.4 if u > 0.5 else None), 'out'

EXPOSURE = {'out': None, 'room': None, 'room_morning': 0.45}

def set_cam(t):
    r = shot(t)
    loc, tgt, lens, shk, fstop, tag = r[:6]
    up = r[6] if len(r) > 6 else None
    loc, tgt = Vector(loc), Vector(tgt)
    if shk > 0:
        loc = loc + Vector((noise1(t * 1.7, 1) * 0.25, noise1(t * 1.5, 2) * 0.2, noise1(t * 1.9, 3) * 0.2)) * shk
        tgt = tgt + Vector((noise1(t * 1.3, 4), noise1(t * 1.1, 5), noise1(t * 1.6, 6))) * shk * 0.6
    if up is None:
        loc = loc + Vector((math.sin(t * 0.9) * 0.015, 0, math.sin(t * 1.3) * 0.015))
    d = tgt - loc
    cam.location = loc
    if up is None:
        cam.rotation_euler = d.normalized().to_track_quat('-Z', 'Y').to_euler()
    else:
        f = d.normalized()
        rgt = f.cross(Vector(up)).normalized()
        u2 = rgt.cross(f)
        M = Matrix((rgt, u2, -f)).transposed()
        cam.rotation_euler = M.to_euler()
    cam_data.lens = lens
    if fstop:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_distance = d.length
        cam_data.dof.aperture_fstop = fstop
    else:
        cam_data.dof.use_dof = False
    # exposition selon l'ambiance
    k = night_k(t)
    if tag == 'out':
        ex = lerp(0.35, 0.75, k)
    elif tag == 'room' and up is not None:
        ex = -0.4
    elif tag == 'room':
        lights_on = (31.0 <= t < MIDNIGHT) or (LIGHT_ON <= t < MORNING)
        ex = 0.35 if lights_on else 1.1
    else:
        ex = EXPOSURE[tag]
    SC.view_settings.exposure = ex
    return loc, tag

def update(t):
    _STATE.clear()
    r = shot(t)
    CAM_HINT[0] = Vector(r[0])
    for cid in CHARS:
        set_char(cid, t)
    set_env(t, r[5])
    info = {cid: cstate(cid, t) for cid in CHARS}
    for cid in CHARS:
        info[cid]['phase'] = info[cid].get('phase', 0.0)
    camloc, tag = set_cam(t)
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
        _STATE.clear()
        camloc = Vector(shot(t)[0])
        data['cam'].append([round(camloc.x, 2), round(camloc.y, 2), round(camloc.z, 2)])
        for cid in CHARS:
            inf = cstate(cid, t)
            if not inf['visible']:
                prev.pop(cid, None)
                continue
            stride = 1.5 if inf['run'] else 0.85
            ph = inf['dist'] / stride * 2 * math.pi
            if cid in prev and inf['moving']:
                if math.floor(ph / math.pi) != math.floor(prev[cid] / math.pi):
                    dcam = (inf['pos'] - camloc).length
                    data['steps'].append([round(t, 3), cid, round(dcam, 2), bool(inf['run']),
                                          bool(in_room(cid, t))])
            prev[cid] = ph
    with open(out, 'w') as fh:
        json.dump(data, fh)
    print('DUMP OK', len(data['steps']))
elif MODE == 'probe':
    exec(open(argv[1]).read())
elif MODE == 'save':
    update(float(argv[2]) if len(argv) > 2 else 20.0)
    bpy.ops.wm.save_as_mainfile(filepath=argv[1])
