# -*- coding: utf-8 -*-
"""DANS CETTE VILLE, ON VIT DANS UN SAPIN DE NOËL ! - scène 3D procédurale, animation et rendu (Blender 4.0, EEVEE).

Usage :
  blender -b --factory-startup -P scene_sapin.py -- render START END OUTDIR [scale] [step] [samples]
  blender -b --factory-startup -P scene_sapin.py -- frames F1,F2,... OUTDIR [scale] [samples]
  blender -b --factory-startup -P scene_sapin.py -- dump OUT.json
  blender -b --factory-startup -P scene_sapin.py -- save OUT.blend [t]

Tout est généré par code : ville enneigée de sapins-maisons, intérieur de la maison-sapin de Léo,
sapin central (escalier, étages secrets, salle du sommet), personnages, lumières, neige, caméra.
Chaque image est une fonction pure du temps (rendu parallèle possible).
"""
import bpy, bmesh, math, random, sys, json, os
from mathutils import Vector, Matrix, Euler, Quaternion

FPS = 30
TOTAL_FRAMES = 2400
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['render', '0', '1', '/tmp/r']
MODE = argv[0]
PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_PATH = os.path.join(PROJ, 'assets', 'fonts', 'LuckiestGuy.ttf')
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

def m_tube(seg=48, rings=12):
    """Tube ouvert (rayon 1, z de 0 à 1), découpé en anneaux pour pouvoir y percer des ouvertures."""
    k = 'tube%d_%d' % (seg, rings)
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    rs = []
    for j in range(rings + 1):
        z = j / rings
        rs.append([bm.verts.new((math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg), z))
                   for i in range(seg)])
    for j in range(rings):
        for i in range(seg):
            bm.faces.new((rs[j][i], rs[j][(i + 1) % seg], rs[j + 1][(i + 1) % seg], rs[j + 1][i]))
    return _finish(bm, k)

def m_disc(rings=10, seg=48):
    """Disque rayon 1 en anneaux concentriques (z = 0), pour y percer des trous."""
    k = 'disc%d_%d' % (rings, seg)
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    c = bm.verts.new((0, 0, 0))
    rs = []
    for j in range(1, rings + 1):
        r = j / rings
        rs.append([bm.verts.new((r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), 0))
                   for i in range(seg)])
    for i in range(seg):
        bm.faces.new((c, rs[0][i], rs[0][(i + 1) % seg]))
    for j in range(rings - 1):
        for i in range(seg):
            bm.faces.new((rs[j][i], rs[j + 1][i], rs[j + 1][(i + 1) % seg], rs[j][(i + 1) % seg]))
    for f in bm.faces:
        f.normal_update()
        if f.normal.z < 0:
            f.normal_flip()
    return _finish(bm, k, smooth=False)

TUBE = m_tube()
TUBE_LO = m_tube(16, 1)
DISC = m_disc()
RING = m_arc2('ring', 0, 360, 0.12, 18, 6)
RING_FAT = m_arc2('ringfat', 0, 360, 0.3, 28, 10)

# ----------------------------------------------------------------- volumes de découpe (repère local)
def in_vols(p, vols):
    for v in vols:
        k = v[0]
        if k == 'cyl':
            _, r, za, zb = v[:4]
            cx, cy = (v[4] if len(v) > 4 else (0.0, 0.0))
            if math.hypot(p.x - cx, p.y - cy) < r and za <= p.z <= zb:
                return True
        elif k == 'tube':
            _, o, ax, rad = v
            d = p - o
            s = d.dot(ax)
            if s > 0 and (d - ax * s).length < rad:
                return True
        elif k == 'box':
            _, c, hs = v
            if all(abs(p[i] - c[i]) <= hs[i] for i in range(3)):
                return True
    return False

def bm_carve(bm, vols, keep=None):
    kill = []
    for f in bm.faces:
        c = f.calc_center_median()
        if (keep is not None and not keep(c)) or (vols and in_vols(c, vols)):
            kill.append(f)
    if kill:
        bmesh.ops.delete(bm, geom=kill, context='FACES')

def MX(loc=(0, 0, 0), rot=(0, 0, 0), scl=(1, 1, 1)):
    if isinstance(scl, (int, float)):
        scl = (scl, scl, scl)
    q = rot if isinstance(rot, Quaternion) else Euler(rot).to_quaternion()
    return Matrix.LocRotScale(Vector(loc), q, Vector(scl))

class MB:
    """Constructeur de maillage fusionné (un seul objet, plusieurs matériaux)."""
    def __init__(self):
        self.bm = bmesh.new()
        self.mats = []
        self.dirty = False
    def mi(self, m):
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)
    def add(self, me, M, m, smooth=True):
        idx = self.mi(m)
        if not self.dirty:
            n0 = len(self.bm.verts)
            nf0 = len(self.bm.faces)
            self.bm.from_mesh(me)
            self.bm.verts.ensure_lookup_table()
            self.bm.faces.ensure_lookup_table()
            bmesh.ops.transform(self.bm, matrix=M, verts=self.bm.verts[n0:])
            for f in self.bm.faces[nf0:]:
                f.material_index = idx
                f.smooth = smooth
            return
        # après une découpe, l'ordre des éléments n'est plus garanti : on marque les anciens
        for v in self.bm.verts:
            v.tag = True
        for f in self.bm.faces:
            f.tag = True
        self.bm.from_mesh(me)
        nv = [v for v in self.bm.verts if not v.tag]
        bmesh.ops.transform(self.bm, matrix=M, verts=nv)
        for f in self.bm.faces:
            if not f.tag:
                f.material_index = idx
                f.smooth = smooth
    def carve(self, vols, keep=None):
        bm_carve(self.bm, vols, keep)
        self.dirty = True
    def build(self, name, parent=None, loc=(0, 0, 0), rot=(0, 0, 0), shadow=True):
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        for m in self.mats:
            me.materials.append(m)
        me.use_auto_smooth = True
        me.auto_smooth_angle = 0.75
        ob = bpy.data.objects.new(name, me)
        COLL.objects.link(ob)
        if parent is not None:
            ob.parent = parent
        ob.location = loc
        ob.rotation_euler = rot
        if not shadow:
            ob.visible_shadow = False
        return ob

def align_q(axis, n):
    return Vector(axis).rotation_difference(Vector(n).normalized())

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
SKY_DAY = ['#e2f1ff', '#9fd0ff', '#3f8fe4']
SKY_DUSK = ['#ffb37a', '#d9789a', '#3a3c8c']
SKY_NIGHT = ['#243262', '#111a42', '#040817']
AMB = ['#d2e6ff', '#c98aa8', '#4a62aa']
AMB_STR = [0.95, 0.6, 0.42]

def _mix3(cols, k):
    if k < 0.5:
        a, b, u = cols[0], cols[1], k / 0.5
    else:
        a, b, u = cols[1], cols[2], (k - 0.5) / 0.5
    if isinstance(a, str):
        a, b = hexlin(a), hexlin(b)
        return tuple(lerp(a[i], b[i], u) for i in range(3))
    return lerp(a, b, u)

def set_sky(k, amb_scale=1.0):
    els = sorted(cr.elements, key=lambda e: e.position)
    for i, el in enumerate(els):
        el.color = (*_mix3([SKY_DAY[i], SKY_DUSK[i], SKY_NIGHT[i]], k), 1)
    w_bg_amb.inputs['Color'].default_value = (*_mix3(AMB, k), 1)
    w_bg_amb.inputs['Strength'].default_value = _mix3(AMB_STR, k) * amb_scale
    w_bg_sky.inputs['Strength'].default_value = lerp(1.0, 0.9, k)

set_sky(0.0)

sun_data = bpy.data.lights.new('Sun', 'SUN')
sun_data.energy = 4.0
sun_data.angle = math.radians(2.5)
sun_data.color = (1.0, 0.96, 0.9)
sun_data.use_contact_shadow = True
sun_data.shadow_cascade_max_distance = 220
sun_data.shadow_cascade_count = 4
sun = bpy.data.objects.new('Sun', sun_data)
COLL.objects.link(sun)
SUN_DAY_DIR = Vector((-0.5, 0.45, -0.74)).normalized()
SUN_DUSK_DIR = Vector((-0.85, 0.35, -0.2)).normalized()
SUN_NIGHT_DIR = Vector((0.45, -0.55, -0.7)).normalized()
fill_d = bpy.data.lights.new('Fill', 'SUN')
fill_d.energy = 1.0
fill_d.color = (0.9, 0.95, 1.0)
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
ee.gtao_factor = 1.1
ee.use_bloom = True
ee.bloom_threshold = 0.85
ee.bloom_intensity = 0.09
ee.bloom_radius = 5.5
ee.use_soft_shadows = True
ee.shadow_cascade_size = '4096'
ee.shadow_cube_size = '1024'
ee.light_threshold = 0.02
try:
    SC.view_settings.view_transform = 'AgX'
    SC.view_settings.look = 'AgX - Punchy'
except Exception:
    pass
SC.view_settings.exposure = 0.0

# ================================================================= MATÉRIAUX DU DÉCOR
snow_m = mat_noise('snow', '#e4eefa', '#ffffff', scale=0.12, rough=0.5, spec=0.55, bump=0.12)
path_m = mat_noise('path', '#c6d3e4', '#dbe5f2', scale=0.35, rough=0.6, spec=0.4)
plaza_m = mat_noise('plaza', '#d3dced', '#eaf0f9', scale=0.5, rough=0.55, spec=0.45)
needle_m = mat_noise('needles', '#16703a', '#2a9a4c', scale=0.9, rough=0.62, spec=0.35, bump=0.35)
needle_far = mat('needlefar', '#1f7c40', rough=0.7, spec=0.3)
bark_m = mat_noise('bark', '#5d3720', '#86522f', scale=1.6, rough=0.82, bump=0.45)
snowcap_m = mat('snowcap', '#f3f7ff', rough=0.45, spec=0.55, coat=0.3)
BULB_COLS = [('r', '#ff2e3a'), ('o', '#ffc22e'), ('b', '#2e9bff'), ('g', '#3dff6e')]
BULBS = [mat('bulb_' + n, c, rough=0.2, emit=c, estr=3.0) for n, c in BULB_COLS]
BALLS = [mat('ball_%d' % i, c, rough=0.18, spec=0.8, metal=0.55, coat=1.0)
         for i, c in enumerate(['#d81b2c', '#f4b400', '#1f6fe0', '#9c27b0', '#e8e8f0', '#e65100'])]
star_m = mat('star', '#ffd54f', rough=0.25, metal=0.4, emit='#ffc61a', estr=2.5)
star_c = mat('starc', '#ffd54f', rough=0.25, metal=0.4, emit='#ffc61a', estr=2.5)
win_m = mat('winglow', '#cfe8ff', rough=0.25, emit='#d6ecff', estr=1.0)
core_m = mat('core', '#ffcf6b', rough=0.5, emit='#ffb020', estr=0.0)
frame_m = mat('frame', '#f6e7c8', rough=0.5, spec=0.4)
gold_m = mat('gold', '#e0b030', rough=0.25, metal=0.8, coat=0.5)
wreath_m = mat('wreath', '#1d6b35', rough=0.7)
bow_m = mat('bow', '#e0182c', rough=0.35, coat=0.5)
knob_m = mat('knob', '#f2c94c', rough=0.2, metal=0.9)
DOOR_COLS = ['#c62828', '#2e7d32', '#1565c0', '#6a1b9a', '#ef6c00', '#00838f']
door_mats = [mat('door_%d' % i, c, rough=0.5, spec=0.4, coat=0.2) for i, c in enumerate(DOOR_COLS)]
GIFT_COLS = ['#e53935', '#43a047', '#1e88e5', '#fdd835', '#8e24aa', '#ff7043', '#ffffff']
gift_mats = [mat('gift_%d' % i, c, rough=0.4, coat=0.4) for i, c in enumerate(GIFT_COLS)]
ribbon_m = mat('ribbon', '#ffd23f', rough=0.3, coat=0.6)
ribbon2_m = mat('ribbon2', '#e0182c', rough=0.3, coat=0.6)
cane_r = mat('caner', '#e0182c', rough=0.3, coat=0.8)
cane_w = mat('canew', '#ffffff', rough=0.3, coat=0.8)
lamp_m = mat('lampglow', '#fff3c4', rough=0.2, emit='#ffcf6b', estr=1.5)
dark_m = mat('darkint', '#0c1510', rough=0.9)
eye_black_m = mat('coal', '#14161c', rough=0.3, coat=0.8)

# ================================================================= SAPINS-MAISONS
HOUSE_TIERS = [(3.0, 10.5, 6.6), (7.0, 13.5, 5.2), (10.5, 16.0, 3.8), (13.6, 18.0, 2.3)]
HOUSE_DRUM = (4.2, 3.3)
HOUSE_STAR = (18.55, 1.0)
CENTRAL_TIERS = [(6.0, 34.0, 22.0), (22.0, 47.0, 18.0), (36.0, 58.0, 13.0), (49.0, 66.0, 7.5)]
CENTRAL_DRUM = (9.0, 7.0)
CENTRAL_STAR = (67.9, 3.6)

def tier_r(tier, z):
    z0, z1, r = tier
    if z < z0 or z > z1:
        return 0.0
    return r * (1 - (z - z0) / (z1 - z0))

def canopy_r(tiers, z):
    return max([tier_r(tt, z) for tt in tiers] + [0.0])

def tier_mesh(key, tier, half=None, vols=(), seg=24, rings=5, drop=0.45, inner=0.8):
    k = 'tier_%s_%s' % (key, half)
    if k in MESH:
        return MESH[k]
    z0, z1, r = tier
    h = z1 - z0
    n = seg * 2
    bm = bmesh.new()
    apex = bm.verts.new((0, 0, z1))
    rv = []
    dr = drop * (r / 6.6) ** 0.5
    for j in range(1, rings + 1):
        f = j / rings
        z = z1 - h * f
        ring = []
        for i in range(n):
            a = 2 * math.pi * i / n
            rr = r * f
            zz = z
            if j == rings:
                if i % 2 == 0:
                    zz -= dr
                    rr *= 1.02
                else:
                    rr *= inner
            else:
                rr *= 1.0 + 0.045 * math.cos(a * seg) * f
                zz -= 0.08 * h * f * (0.5 + 0.5 * math.cos(a * seg)) * (j / rings)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), zz)))
        rv.append(ring)
    for i in range(n):
        bm.faces.new((apex, rv[0][i], rv[0][(i + 1) % n]))
    for a_, b_ in zip(rv[:-1], rv[1:]):
        for i in range(n):
            bm.faces.new((a_[i], b_[i], b_[(i + 1) % n], a_[(i + 1) % n]))
    # dessous concave en anneaux (pour que les découpes restent propres)
    last = rv[-1]
    prevr = last
    for j in range(1, 5):
        f = 1 - j / 5
        ring = [bm.verts.new((r * f * 0.85 * math.cos(2 * math.pi * i / n), r * f * 0.85 * math.sin(2 * math.pi * i / n),
                              z0 + h * 0.14 * (1 - f))) for i in range(n)]
        for i in range(n):
            bm.faces.new((prevr[(i + 1) % n], prevr[i], ring[i], ring[(i + 1) % n]))
        prevr = ring
    under = bm.verts.new((0, 0, z0 + h * 0.14))
    for i in range(n):
        bm.faces.new((prevr[(i + 1) % n], prevr[i], under))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    keep = None
    if half == 'L':
        keep = lambda c: c.x <= 0
    elif half == 'R':
        keep = lambda c: c.x > 0
    bm_carve(bm, vols, keep)
    return _finish(bm, k)

TREES = []          # infos des sapins (position, cap, demi-canopées)
CORE_OBJS = []
NIGHT_WINS = []

def tree_point(tr, lx, ly, lz=0.0):
    """Point local d'un sapin -> monde."""
    h, s = tr['heading'], tr['scale']
    c, sn = math.cos(h), math.sin(h)
    return Vector((tr['x'] + s * (lx * c - ly * sn), tr['y'] + s * (lx * sn + ly * c), s * lz))

def deco_tier(mbL, mbR, tier, rnd, off, bulb_r, ball_r, n_ball, turns, spacing, snow_s, seg=24):
    """Guirlandes, boules et neige sur un étage de sapin (réparties dans les deux moitiés)."""
    z0, z1, r = tier
    h = z1 - z0
    def put(mbx, me, p, sc, m):
        (mbL if p.x <= 0 else mbR).add(me, MX(p - off[0 if p.x <= 0 else 1], scl=sc), m)
    # guirlande en spirale
    za, zb = z0 + 0.12 * h, z0 + 0.8 * h
    a0 = rnd.uniform(0, 6.28)
    L = 0.0
    prev = None
    k = 0
    steps = 400
    for i in range(steps + 1):
        u = i / steps
        z = lerp(za, zb, u)
        a = a0 + 2 * math.pi * turns * u
        rr = tier_r(tier, z) * 1.03 + bulb_r * 0.6
        p = Vector((rr * math.cos(a), rr * math.sin(a), z - 0.06 * h * (0.5 + 0.5 * math.cos(a * seg))))
        if prev is not None:
            L += (p - prev).length
        prev = p
        if L >= spacing or i == 0:
            L = 0.0
            put(None, SPH_TINY, p, bulb_r, BULBS[k % 4])
            k += 1
    # boules
    for i in range(n_ball):
        a = rnd.uniform(0, 6.28)
        z = z0 + h * rnd.uniform(0.12, 0.55)
        rr = tier_r(tier, z) * 1.03 + ball_r * 0.5
        p = Vector((rr * math.cos(a), rr * math.sin(a), z - 0.05 * h))
        put(None, SPH_DECO, p, ball_r, BALLS[rnd.randrange(len(BALLS))])
    # neige sur les pointes des branches
    dr = 0.45 * (r / 6.6) ** 0.5
    for i in range(0, seg * 2, 2):
        a = 2 * math.pi * i / (seg * 2)
        p = Vector((0.9 * r * math.cos(a), 0.9 * r * math.sin(a), z0 - dr * 0.35 + 0.1 * snow_s))
        sc = Vector((0.5, 0.5, 0.21)) * snow_s
        (mbL if p.x <= 0 else mbR).add(SPH_LO, MX(p - off[0 if p.x <= 0 else 1], rot=(0, 0, a), scl=sc), snowcap_m)

def make_tree(name, x, y, heading, kind='house', seed=0, scale=1.0, door_i=0, hero=None, far=False):
    rnd = random.Random(seed)
    tiers = HOUSE_TIERS if kind == 'house' else CENTRAL_TIERS
    drum_r, drum_h = HOUSE_DRUM if kind == 'house' else CENTRAL_DRUM
    star_z, star_s = HOUSE_STAR if kind == 'house' else CENTRAL_STAR
    k = 1.0 if kind == 'house' else 1.8
    root = E(name, loc=(x, y, 0), rot=(0, 0, heading))
    root.scale = (scale, scale, scale)
    tr = dict(name=name, x=x, y=y, heading=heading, scale=scale, kind=kind, root=root, hero=hero)
    vols = []
    if hero == 'leo':
        vols = LEO_CANOPY_VOLS
    elif hero == 'central':
        vols = CENTRAL_CANOPY_VOLS
    # ---- canopée en deux moitiés (pour l'ouverture finale)
    z_h = tiers[0][0]
    hinge_off = [Vector((-tiers[0][2] * 0.95, 0, z_h)), Vector((tiers[0][2] * 0.95, 0, z_h))]
    hL = E(name + '_hL', loc=hinge_off[0], parent=root)
    hR = E(name + '_hR', loc=hinge_off[1], parent=root)
    mbL, mbR = MB(), MB()
    key = (hero or kind) + ('_far' if far else '')
    seg = 16 if far else 24
    for i, tt in enumerate(tiers):
        for half, mb_, o in (('L', mbL, hinge_off[0]), ('R', mbR, hinge_off[1])):
            mb_.add(tier_mesh('%s%d' % (key, i), tt, half, vols, seg=seg, rings=4 if far else 5),
                    MX(-o), needle_far if far else needle_m)
        if not far:
            deco_tier(mbL, mbR, tt, rnd, hinge_off, 0.12 * k, 0.22 * k, 4 if kind == 'house' else 9,
                      1.6 if kind == 'house' else 2.2, 0.55 * k, (tt[2] / 6.6) ** 0.5 * (0.95 if kind == 'house' else 1.25),
                      seg=seg)
    # neige au sommet + étoile (moitié droite)
    zt = tiers[-1][1]
    capb = tier_r(tiers[-1], zt - 1.7 * k)
    mbR.add(CONE, MX(Vector((0, 0, zt - 0.85 * k)) - hinge_off[1], scl=(capb * 1.05 + 0.04, capb * 1.05 + 0.04, 0.85 * k)),
            snowcap_m)
    smat = star_c if kind == 'central' else star_m
    mbR.add(MESH['star'], MX(Vector((0, 0, star_z)) - hinge_off[1], scl=star_s), smat, smooth=False)
    mbR.add(MESH['star'], MX(Vector((0, 0, star_z)) - hinge_off[1], rot=(0, 0, math.pi / 2), scl=star_s), smat, smooth=False)
    # fenêtres rondes sur la canopée
    if not far:
        for j, az in enumerate((-0.55, 0.6) if kind == 'house' else (-0.7, 0.75, 2.4)):
            tt = tiers[1 if kind == 'house' else 0]
            z = tt[0] + (tt[1] - tt[0]) * 0.38
            rr = tier_r(tt, z) * 0.98
            n = Vector((math.sin(az), -math.cos(az), 0))
            slope = math.atan2(tt[2], tt[1] - tt[0])
            nn = (n * math.cos(math.pi / 2 - slope) + Vector((0, 0, math.sin(math.pi / 2 - slope)))).normalized()
            p = n * rr + Vector((0, 0, z))
            mb_, o = (mbL, hinge_off[0]) if p.x <= 0 else (mbR, hinge_off[1])
            wr = 0.42 * k
            mb_.add(RING_FAT, MX(p - o, align_q((0, 1, 0), nn), wr), frame_m)
            mb_.add(CYL, MX(p - o - nn * 0.03, align_q((0, 0, 1), nn), (wr * 0.93, wr * 0.93, 0.05)), win_m)
    oL = mbL.build(name + '_L', parent=hL)
    oR = mbR.build(name + '_R', parent=hR)
    tr['hL'], tr['hR'] = hL, hR
    # ---- partie fixe : tronc, porte, fenêtres, cadeaux, neige
    st = MB()
    if hero is None:
        st.add(CYL, MX((0, 0, drum_h / 2), scl=(drum_r, drum_r, drum_h / 2)), bark_m)
    else:
        mbw = MB()
        mbw.add(TUBE, MX(scl=(drum_r, drum_r, drum_h)), bark_m)
        mbw.carve(DRUM_HOLES[hero])
        mbw.build(name + '_drum', parent=root)
    dw, dh = 1.3 * k, 2.3 * k
    yfront = -drum_r - 0.02
    for sx in (-1, 1):
        st.add(RBS, MX((sx * (dw / 2 + 0.1 * k), yfront, dh / 2), scl=(0.12 * k, 0.12 * k, dh / 2 + 0.05)), frame_m)
    st.add(RBS, MX((0, yfront, dh + 0.08 * k), scl=(dw / 2 + 0.22 * k, 0.13 * k, 0.12 * k)), frame_m)
    st.add(RBS, MX((0, yfront - 0.02, dh + 0.3 * k), scl=(dw / 2 + 0.3 * k, 0.16 * k, 0.07 * k)), snowcap_m)
    dmat = door_mats[door_i % len(door_mats)]
    door_hinge = None
    if hero is None:
        st.add(RBD, MX((0, yfront + 0.04, dh / 2), scl=(dw / 2, 0.05, dh / 2)), dmat)
        st.add(SPH_LO, MX((dw * 0.32, yfront - 0.04, dh * 0.47), scl=0.06 * k), knob_m)
        st.add(RING_FAT, MX((0, yfront - 0.06, dh * 0.72), scl=0.26 * k), wreath_m)
        st.add(SPH_LO, MX((0, yfront - 0.12, dh * 0.62), scl=(0.09 * k, 0.04, 0.06 * k)), bow_m)
    else:
        door_hinge = E(name + '_door', loc=(-dw / 2, yfront + 0.02, 0), parent=root)
        db = MB()
        db.add(RBD, MX((dw / 2, 0, dh / 2), scl=(dw / 2, 0.06 * k, dh / 2)), dmat)
        db.add(SPH_LO, MX((dw * 0.82, -0.08, dh * 0.47), scl=0.06 * k), knob_m)
        db.add(SPH_LO, MX((dw * 0.82, 0.08, dh * 0.47), scl=0.06 * k), knob_m)
        db.add(RING_FAT, MX((dw / 2, -0.1, dh * 0.72), scl=0.26 * k), wreath_m)
        db.add(SPH_LO, MX((dw / 2, -0.16, dh * 0.62), scl=(0.09 * k, 0.04, 0.06 * k)), bow_m)
        db.build(name + '_doorm', parent=door_hinge)
    tr['door'] = door_hinge
    # fenêtres du tronc
    for az in (-0.95, 0.95):
        n = Vector((math.sin(az), -math.cos(az), 0))
        p = n * (drum_r + 0.02) + Vector((0, 0, 1.75 * k))
        wr = 0.45 * k
        st.add(RING_FAT, MX(p, align_q((0, 1, 0), n), wr), frame_m)
        st.add(CYL, MX(p - n * 0.04, align_q((0, 0, 1), n), (wr * 0.93, wr * 0.93, 0.06)), win_m)
    # neige au pied, cadeaux
    for i in range(10):
        a = 2 * math.pi * i / 10 + rnd.uniform(-0.15, 0.15)
        if abs(wrap(a + math.pi / 2)) < 0.45:
            continue
        rr = drum_r + 0.5 * k
        st.add(SPH_LO, MX((rr * math.cos(a), rr * math.sin(a), 0.0),
                          scl=(1.1 * k, 0.9 * k, 0.38 * k)), snowcap_m)
    if kind == 'house' and not far:
        for i in range(rnd.randint(2, 4)):
            gx = rnd.choice((-1, 1)) * rnd.uniform(1.4, 2.6)
            gy = yfront - rnd.uniform(0.5, 1.5)
            s_ = rnd.uniform(0.28, 0.5)
            gm = gift_mats[rnd.randrange(len(gift_mats))]
            rot = (0, 0, rnd.uniform(-0.5, 0.5))
            st.add(RBS, MX((gx, gy, s_), rot, s_), gm)
            st.add(CUBE, MX((gx, gy, s_), rot, (s_ * 1.02, 0.07, s_ * 1.02)), ribbon_m)
            st.add(CUBE, MX((gx, gy, s_), rot, (0.07, s_ * 1.02, s_ * 1.02)), ribbon_m)
            st.add(SPH_LO, MX((gx, gy, 2 * s_ + 0.06), rot, (0.14, 0.08, 0.08)), ribbon_m)
    # cœur lumineux (révélé quand le sapin s'ouvre)
    if kind == 'house' and not far:
        zc0 = 6.8 if hero == 'leo' else 3.4
        st.add(CONE, MX((0, 0, (zc0 + 16.5) / 2), scl=(3.0, 3.0, (16.5 - zc0) / 2)), core_m)
    st.build(name + '_st', parent=root)
    TREES.append(tr)
    return tr

# ---- volumes de découpe des sapins « héros » (repère local du sapin)
# maison de Léo : chambre à l'étage + fenêtre vers le sapin central
LEO_POS, LEO_HEAD = (12.5, -18.0), -math.pi / 2
C = Vector((0.0, 52.0))
def _leo_local_dir_to(px, py, pz, wz):
    h = LEO_HEAD
    dx, dy = px - LEO_POS[0], py - LEO_POS[1]
    c, s = math.cos(-h), math.sin(-h)
    lx, ly = dx * c - dy * s, dx * s + dy * c
    d = Vector((lx, ly, 0)).normalized()
    return d
BED_R, BED_Z0, BED_Z1 = 3.5, 3.32, 6.3
_wd = _leo_local_dir_to(C.x, C.y, 0, 0)
LEO_WIN_AX = (Vector((_wd.x, _wd.y, 0)) * math.cos(0.42) + Vector((0, 0, math.sin(0.42)))).normalized()
LEO_WIN_O = Vector((_wd.x * (BED_R - 0.3), _wd.y * (BED_R - 0.3), 4.85))
LEO_WIN_R = 0.95
LEO_CANOPY_VOLS = [('cyl', BED_R + 0.12, 2.9, BED_Z1 + 0.2), ('tube', LEO_WIN_O, LEO_WIN_AX, LEO_WIN_R)]
# sapin central : puits intérieur + salle du sommet + fenêtre vers la rue
SH_R, SUM_Z0, SUM_Z1, SUM_R = 7.0, 36.0, 43.5, 6.6
SUM_WIN_Z, SUM_WIN_R = 37.75, 1.25
SUM_WIN_O = Vector((0, -SUM_R + 0.3, SUM_WIN_Z))
SUM_WIN_AX = Vector((0, -1, 0))
CENTRAL_CANOPY_VOLS = [('cyl', SH_R + 0.4, -1, SUM_Z0), ('cyl', SUM_R + 0.45, SUM_Z0 - 0.1, 46.8),
                       ('tube', SUM_WIN_O, SUM_WIN_AX, SUM_WIN_R)]
DRUM_HOLES = {
    'leo': [('box', Vector((0, -4.2, 1.15)), Vector((0.66, 0.6, 1.17)))] +
           [('box', Vector((4.2 * math.sin(az), -4.2 * math.cos(az), 1.75)), Vector((0.42, 0.42, 0.42)))
            for az in (-0.95, 0.95)],
    'central': [('box', Vector((0, -9.0, 2.07)), Vector((1.18, 1.0, 2.09)))],
}

m_star()
SPH_SNOW = m_sphere(10, 6)

def m_cone_open(seg=48):
    k = 'coneopen%d' % seg
    if k in MESH: return MESH[k]
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=False, segments=seg, radius1=1, radius2=0, depth=2)
    return _finish(bm, k)

def text_obj(name, body, loc, size, m, rot=(math.pi / 2, 0, 0), extrude=0.02, parent=None):
    cu = bpy.data.curves.new(name, 'FONT')
    cu.body = body
    cu.size = size
    cu.align_x = 'CENTER'
    cu.align_y = 'CENTER'
    cu.extrude = extrude
    try:
        cu.font = bpy.data.fonts.load(FONT_PATH, check_existing=True)
    except Exception:
        pass
    ob = bpy.data.objects.new(name, cu)
    COLL.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(m)
    return ob

# ================================================================= LA VILLE
O('ground', m_plane(), snow_m, scl=(1200, 1200, 1))
O('street', CUBE, path_m, loc=(0, -27, 0.012), scl=(3.4, 56, 0.012))
O('plaza', DISC, plaza_m, loc=(C.x, C.y, 0.018), scl=(25, 25, 1))
banks = MB()
rnd0 = random.Random(5)
for sx in (-1, 1):
    y = -82.0
    while y < 27:
        banks.add(SPH_SNOW, MX((sx * 4.0 + rnd0.uniform(-0.2, 0.2), y, 0.0), (0, 0, rnd0.uniform(-0.2, 0.2)),
                               (0.9, rnd0.uniform(1.6, 2.6), rnd0.uniform(0.3, 0.45))), snowcap_m)
        y += rnd0.uniform(2.6, 3.6)
banks.build('snowbanks')

STREET_TREES = []
for i, y in enumerate([-62, -48, -34, -20, -6, 8]):
    STREET_TREES.append(make_tree('tL%d' % i, -12.5, y, math.pi / 2, seed=10 + i, scale=1.0 + 0.06 * ((i * 7) % 3 - 1),
                                  door_i=i))
for i, y in enumerate([-60, -46, -32, None, 'snowman', 10]):
    if y == 'snowman':
        continue
    if y is None:
        LEO_TREE = make_tree('leo_tree', LEO_POS[0], LEO_POS[1], LEO_HEAD, seed=99, door_i=0, hero='leo')
        continue
    STREET_TREES.append(make_tree('tR%d' % i, 12.5, y, -math.pi / 2, seed=30 + i, scale=1.0 + 0.06 * ((i * 5) % 3 - 1),
                                  door_i=i + 2))
for i, y in enumerate([-55, -40, -25, -10, 5, 20]):
    for sx in (-1, 1):
        STREET_TREES.append(make_tree('tB%d%d' % (i, sx), sx * 29.0, y + (4 if sx > 0 else 0), -sx * math.pi / 2,
                                      seed=60 + i * 2 + (sx > 0), scale=1.05 + 0.08 * ((i * 3) % 3 - 1), door_i=i + 4))
for j, ph in enumerate((-140, -95, -50, 50, 95, 140)):
    a = math.radians(ph)
    px, py = C.x + 34 * math.sin(a), C.y + 34 * math.cos(a)
    if ph in (-140, 140):
        py += 2
    STREET_TREES.append(make_tree('tP%d' % j, px, py, math.atan2(C.x - px, -(C.y - py)), seed=80 + j,
                                  scale=1.05, door_i=j + 1))
snowman = MB()
SNOWMAN = Vector((11.6, -4.0, 0))
for z, r in ((0.75, 0.85), (1.85, 0.6), (2.65, 0.42)):
    snowman.add(SPH_LO, MX(SNOWMAN + Vector((0, 0, z)), scl=r), snowcap_m)
snowman.add(CONE, MX(SNOWMAN + Vector((-0.55, 0, 2.62)), (0, -math.pi / 2, 0), (0.07, 0.07, 0.24)), mat('carrot', '#ff7a1a', rough=0.5))
for dy in (-0.15, 0.15):
    snowman.add(SPH_LO, MX(SNOWMAN + Vector((-0.38, dy, 2.78)), scl=0.05), eye_black_m)
for z in (1.65, 1.9, 2.15):
    snowman.add(SPH_LO, MX(SNOWMAN + Vector((-0.58, 0, z)), scl=0.06), eye_black_m)
snowman.add(CYL, MX(SNOWMAN + Vector((0, 0, 3.05)), scl=(0.36, 0.36, 0.03)), eye_black_m)
snowman.add(CYL, MX(SNOWMAN + Vector((0, 0, 3.3)), scl=(0.25, 0.25, 0.25)), eye_black_m)
snowman.add(CYL, MX(SNOWMAN + Vector((0, 0, 3.12)), scl=(0.26, 0.26, 0.05)), bow_m)
snowman.add(RING_FAT, MX(SNOWMAN + Vector((0, 0, 2.3)), (math.pi / 2, 0, 0), (0.48, 0.48, 0.6)), cane_r)
snowman.add(CYL, MX(SNOWMAN + Vector((0, 0.7, 2.1)), (0.9, 0, 0), (0.035, 0.035, 0.55)), bark_m)
snowman.add(CYL, MX(SNOWMAN + Vector((0, -0.7, 2.1)), (-0.9, 0, 0), (0.035, 0.035, 0.55)), bark_m)
for i in range(4):
    a = i * 1.6
    snowman.add(RBS, MX(SNOWMAN + Vector((0.9 * math.cos(a), 1.2 + 0.4 * math.sin(a), 0.25)), (0, 0, a), 0.25 + 0.05 * i),
                gift_mats[i])
snowman.build('snowman')
CENTRAL = make_tree('central', C.x, C.y, 0.0, kind='central', seed=7, door_i=0, hero='central')

# ---- forêt et collines au loin
far = MB()
rnd1 = random.Random(21)
for i in range(110):
    a = rnd1.uniform(0, 2 * math.pi)
    d = rnd1.uniform(70, 160)
    px, py = C.x + d * math.sin(a), C.y - 30 + d * math.cos(a) * 1.3
    if abs(px) < 40 and -100 < py < 100:
        continue
    s_ = rnd1.uniform(1.2, 2.3)
    for k_, (z0, z1, r) in enumerate([(1.0, 6.0, 2.6), (3.5, 8.0, 2.0), (6.0, 10.0, 1.3)]):
        far.add(CONE, MX((px, py, s_ * (z0 + z1) / 2), scl=(r * s_, r * s_, s_ * (z1 - z0) / 2)), needle_far)
        far.add(CONE, MX((px, py, s_ * (z1 - (z1 - z0) * 0.22)), scl=(r * s_ * 0.36, r * s_ * 0.36, s_ * (z1 - z0) * 0.23)),
                snowcap_m)
for i in range(14):
    a = math.radians(-180 + i * 27 + rnd1.uniform(-8, 8))
    d = rnd1.uniform(210, 290)
    far.add(SPH_LO, MX((C.x + d * math.sin(a), C.y - 40 + d * math.cos(a), -30),
                       scl=(rnd1.uniform(70, 110), rnd1.uniform(60, 90), rnd1.uniform(45, 75))), snow_m)
far.build('far_forest', shadow=False)

# ---- lampadaires sucre d'orge
LAMP_LIGHTS = []
lamps = MB()
hook = m_arc2('hook', 0, 180, 0.09, 16, 8)
for sx in (-1, 1):
    for y in range(-70, 27, 12):
        x0 = sx * 4.7
        for k_ in range(10):
            lamps.add(CYL, MX((x0, y, 0.18 + 0.36 * k_), scl=(0.09, 0.09, 0.18)), cane_r if k_ % 2 else cane_w)
        lamps.add(hook, MX((x0 - sx * 0.35, y, 3.62), scl=0.35), cane_r)
        lamps.add(RBS, MX((x0 - sx * 0.7, y, 3.3), scl=(0.16, 0.16, 0.22)), lamp_m)
        lamps.add(CONE, MX((x0 - sx * 0.7, y, 3.58), scl=(0.22, 0.22, 0.1)), cane_r)
        lamps.add(RING_FAT, MX((x0 - sx * 0.1, y, 2.2), rot=(0, 0, math.pi / 2), scl=0.26), wreath_m)
        lamps.add(SPH_LO, MX((x0 - sx * 0.17, y, 2.1), scl=(0.04, 0.1, 0.07)), bow_m)
        if y in (-22, -10, 14, 26):
            LAMP_LIGHTS.append(point_light('lamp_%d_%d' % (sx, y), (x0 - sx * 0.7, y, 3.1), 0.0, (1.0, 0.78, 0.45),
                                           0.3, shadow=False))
lamps.build('lamps')

# ---- clôture autour du sapin central + pancarte
fence = MB()
FENCE_R = 23.0
prevp = None
for i in range(64):
    a = 2 * math.pi * i / 64
    if abs(wrap(a - (-math.pi / 2))) < 0.09:
        prevp = None
        continue
    p = Vector((C.x + FENCE_R * math.cos(a), C.y + FENCE_R * math.sin(a), 0))
    for k_ in range(3):
        fence.add(CYL, MX(p + Vector((0, 0, 0.2 + 0.4 * k_)), scl=(0.12, 0.12, 0.2)), cane_r if k_ % 2 else cane_w)
    fence.add(SPH_SNOW, MX(p + Vector((0, 0, 1.24)), scl=(0.17, 0.17, 0.1)), snowcap_m)
    if prevp is not None:
        for u in (0.17, 0.34, 0.5, 0.66, 0.83):
            q = prevp.lerp(p, u) + Vector((0, 0, 1.0 - 0.25 * math.sin(math.pi * u)))
            fence.add(SPH_TINY, MX(q, scl=0.075), BULBS[int(u * 6) % 4])
    prevp = p
SIGN_P = Vector((C.x + 2.6, C.y - FENCE_R - 0.4, 0))
for sx in (-1, 1):
    fence.add(CYL, MX(SIGN_P + Vector((sx * 1.3, 0, 1.05)), scl=(0.08, 0.08, 1.05)), mat('signpost', '#6d4c41', rough=0.6))
sign_red = mat('signred', '#d0202e', rough=0.4, coat=0.3)
sign_white = mat('signwhite', '#ffffff', rough=0.4, emit='#ffffff', estr=0.15)
fence.add(RBD, MX(SIGN_P + Vector((0, 0, 1.85)), scl=(1.62, 0.07, 0.62)), sign_white)
fence.add(RBD, MX(SIGN_P + Vector((0, -0.02, 1.85)), scl=(1.52, 0.07, 0.53)), sign_red)
fence.add(SPH_SNOW, MX(SIGN_P + Vector((0, 0, 2.5)), scl=(1.6, 0.2, 0.12)), snowcap_m)
fence.build('fence')
text_obj('sign1', 'INTERDICTION', SIGN_P + Vector((0, -0.12, 2.06)), 0.42, sign_white)
text_obj('sign2', 'DE MONTER !', SIGN_P + Vector((0, -0.12, 1.6)), 0.42, sign_white)

# ---- ciel de nuit : lune et étoiles
moon_m = mat('moonm', '#fdf6d8', emit='#fff3c0', estr=0.0)
MOON = O('moon', SPH, moon_m, loc=(-110, 300, 170), scl=13, shadow=False)
skystars = MB()
rnd2 = random.Random(3)
for i in range(260):
    a = rnd2.uniform(-1.4, 1.4) + math.pi / 2
    e = rnd2.uniform(0.12, 1.1)
    d = 420
    p = Vector((d * math.cos(e) * math.cos(a), C.y + d * math.cos(e) * math.sin(a), d * math.sin(e)))
    skystars.add(SPH_TINY, MX(p, scl=rnd2.uniform(0.5, 1.2)), moon_m)
STARS_OB = skystars.build('skystars', shadow=False)

# ---- neige qui tombe : un bloc de flocons répété autour de la caméra
flake_m = mat('flake', '#ffffff', rough=0.4, emit='#eef4ff', estr=0.35)
FLAKE_T = 12.0
fl = MB()
rnd3 = random.Random(8)
for i in range(240):
    fl.add(SPH_TINY, MX((rnd3.uniform(0, FLAKE_T), rnd3.uniform(0, FLAKE_T), rnd3.uniform(0, FLAKE_T)),
                        scl=rnd3.uniform(0.028, 0.05)), flake_m)
FLAKE_ME = None
FLAKES = []
_fo = fl.build('flakes0', shadow=False)
FLAKE_ME = _fo.data
FLAKES.append(_fo)
for i in range(26):
    ob = bpy.data.objects.new('flakes%d' % (i + 1), FLAKE_ME)
    COLL.objects.link(ob)
    ob.visible_shadow = False
    FLAKES.append(ob)

# ================================================================= INTÉRIEUR : MAISON-SAPIN DE LÉO
wood_m = mat_noise('woodfloor', '#a86b3c', '#c98a52', scale=2.2, rough=0.55, spec=0.4)
wall_m = mat_noise('wallpaper', '#f3dfb8', '#fbecd0', scale=3.0, rough=0.7)
bedwall_m = mat_noise('bedwall', '#3949ab', '#4a5cc4', scale=3.0, rough=0.7)
stone_m = mat_noise('stone', '#8d8d94', '#b6b6bd', scale=3.5, rough=0.8, bump=0.3)
fire_m = mat('fire', '#ff9a2e', rough=0.5, emit='#ff7a1a', estr=8.0)
sofa_m = mat('sofa', '#c62828', rough=0.6, coat=0.1)
white_m = mat('whiteplate', '#fbfbfb', rough=0.25, coat=0.5)
pancake_m = mat('pancake', '#d99a4e', rough=0.6)
syrup_m = mat('syrup', '#8a3c10', rough=0.15, coat=1.0)
juice_m = mat('juice', '#ffa21f', rough=0.15, coat=0.8)
blue_door = mat('bathdoor', '#4fc3f7', rough=0.5, coat=0.2)
blanket_m = mat('blanket', '#e53935', rough=0.65)
rug_m = mat('rug', '#2e7d32', rough=0.8)
LT = LEO_TREE
STAIR_C = Vector((1.5, 1.4))
STAIR_A0 = math.radians(-75)
STAIR_DA = math.radians(24)
STAIR_RISE = 0.22

def leo_stair(k):
    """Position (locale) du centre de la marche k (0..14)."""
    a = STAIR_A0 + k * STAIR_DA
    return Vector((STAIR_C.x + 0.78 * math.cos(a), STAIR_C.y + 0.78 * math.sin(a), STAIR_RISE * (k + 1)))

li = MB()
li.add(DISC, MX((0, 0, 0.02), scl=(4.05, 4.05, 1)), wood_m)
wl = MB()
wl.add(TUBE, MX(scl=(4.0, 4.0, 3.3)), wall_m)
wl.carve([('box', Vector((0, -4.0, 1.15)), Vector((0.66, 0.5, 1.17)))] +
         [('box', Vector((4.0 * math.sin(az), -4.0 * math.cos(az), 1.75)), Vector((0.42, 0.42, 0.42)))
          for az in (-0.95, 0.95)])
wl.build('leo_wall', parent=LT['root'])
ce = MB()
ce.add(DISC, MX((0, 0, 3.3), scl=(4.25, 4.25, 1)), wood_m)
ce.carve([('cyl', 1.45, 3.0, 3.6, (STAIR_C.x, STAIR_C.y))])
ce.build('leo_ceiling', parent=LT['root'])
# escalier en colimaçon autour d'un tronc
li.add(CYL, MX((STAIR_C.x, STAIR_C.y, 3.15), scl=(0.26, 0.26, 3.15)), bark_m)
for k_ in range(15):
    a = STAIR_A0 + k_ * STAIR_DA
    p = leo_stair(k_)
    li.add(RBD, MX((p.x, p.y, p.z - 0.04), (0, 0, a), (0.55, 0.2, 0.045)), wood_m)
    q = Vector((STAIR_C.x + 1.28 * math.cos(a), STAIR_C.y + 1.28 * math.sin(a), p.z + 0.45))
    li.add(CYL8, MX(q, scl=(0.022, 0.022, 0.45)), cane_w)
    li.add(SPH_TINY, MX(q + Vector((0, 0, 0.47)), scl=0.07), BULBS[k_ % 4])
# cheminée
FIRE_L = Vector((-3.35, 1.2, 0.42))
li.add(RBD, MX((-3.68, 1.2, 0.8), scl=(0.36, 0.95, 0.8)), stone_m)
li.add(RBD, MX((-3.36, 1.2, 0.5), scl=(0.06, 0.55, 0.42)), dark_m)
li.add(RBD, MX((-3.25, 1.2, 1.62), scl=(0.4, 1.08, 0.07)), wood_m)
li.add(RBD, MX((-3.75, 1.2, 2.45), scl=(0.28, 0.62, 0.85)), stone_m)
for dy, s_ in ((-0.12, 0.17), (0.1, 0.14), (0.0, 0.22)):
    li.add(CONE, MX(FIRE_L + Vector((0.05, dy, s_ * 0.6)), scl=(s_ * 0.5, s_ * 0.5, s_)), fire_m)
li.add(CYL, MX(FIRE_L + Vector((0.1, 0, -0.05)), (math.pi / 2, 0, 0), (0.07, 0.07, 0.35)), bark_m)
for dy in (-0.7, -0.25, 0.25, 0.7):
    li.add(RBS, MX((-3.12, 1.2 + dy, 1.35), scl=(0.05, 0.09, 0.2)), sofa_m if dy < 0 else mat('sock2', '#2e7d32', rough=0.6))
    li.add(RBS, MX((-3.12, 1.2 + dy + 0.06, 1.17), scl=(0.05, 0.12, 0.06)), sofa_m if dy < 0 else mat('sock2', '#2e7d32', rough=0.6))
for i in range(9):
    li.add(SPH_TINY, MX((-3.1, 1.2 - 0.9 + i * 0.225, 1.7 - 0.06 * math.sin(math.pi * (i % 3) / 2)), scl=0.05), BULBS[i % 4])
# canapé
for part in [((-1.85, 1.35, 0.32), (0.42, 0.95, 0.2)), ((-1.45, 1.35, 0.62), (0.13, 0.95, 0.42)),
             ((-1.85, 0.35, 0.5), (0.42, 0.12, 0.3)), ((-1.85, 2.35, 0.5), (0.42, 0.12, 0.3))]:
    li.add(RBD, MX(part[0], scl=part[1]), sofa_m)
li.add(CYL, MX((-2.55, 1.3, 0.03), scl=(1.25, 1.0, 0.012)), rug_m)
# petit sapin d'intérieur + cadeaux
for k_, (z0, z1, r) in enumerate([(0.3, 1.3, 0.55), (0.8, 1.7, 0.42), (1.3, 2.05, 0.28)]):
    li.add(CONE, MX((-1.6, 3.15, (z0 + z1) / 2), scl=(r, r, (z1 - z0) / 2)), needle_m)
for i in range(14):
    a = i * 1.3
    z = 0.4 + i * 0.11
    r = 0.55 * (1 - (z - 0.3) / 1.8) + 0.03
    li.add(SPH_TINY, MX((-1.6 + r * math.cos(a), 3.15 + r * math.sin(a), z), scl=0.045), BULBS[i % 4])
li.add(MESH['star'], MX((-1.6, 3.15, 2.15), scl=0.15), star_m, smooth=False)
for (gx, gy, s_, gi) in ((-1.0, 2.7, 0.18, 0), (-2.2, 2.6, 0.22, 2), (-1.3, 2.35, 0.14, 3), (-2.0, 3.5, 0.16, 4)):
    li.add(RBS, MX((gx, gy, s_), scl=s_), gift_mats[gi])
    li.add(CUBE, MX((gx, gy, s_), scl=(s_ * 1.03, 0.03, s_ * 1.03)), ribbon_m)
    li.add(CUBE, MX((gx, gy, s_), scl=(0.03, s_ * 1.03, s_ * 1.03)), ribbon_m)
# table du petit-déjeuner
TABLE_L = Vector((-0.5, -1.3))
li.add(CYL, MX((TABLE_L.x, TABLE_L.y, 0.74), scl=(0.78, 0.78, 0.035)), wood_m)
li.add(CYL, MX((TABLE_L.x, TABLE_L.y, 0.37), scl=(0.09, 0.09, 0.37)), wood_m)
li.add(CYL, MX((TABLE_L.x, TABLE_L.y, 0.79), scl=(0.62, 0.62, 0.008)), mat('tablecloth', '#e53935', rough=0.7))
SEATS_L = {'papa': 180, 'maman': 90, 'lou': 0, 'leo': 270}
for who, ang in SEATS_L.items():
    a = math.radians(ang)
    d = Vector((math.cos(a), math.sin(a)))
    sp = TABLE_L + d * 1.02
    li.add(RBD, MX((sp.x, sp.y, 0.44), scl=(0.24, 0.24, 0.04)), wood_m)
    bp = TABLE_L + d * 1.26
    li.add(RBD, MX((bp.x, bp.y, 0.78), (0, 0, a), (0.04, 0.24, 0.3)), wood_m)
    for lx, ly in ((-0.18, -0.18), (0.18, -0.18), (-0.18, 0.18), (0.18, 0.18)):
        li.add(CYL8, MX((sp.x + lx, sp.y + ly, 0.21), scl=(0.025, 0.025, 0.21)), wood_m)
    pp = TABLE_L + d * 0.48
    li.add(CYL, MX((pp.x, pp.y, 0.81), scl=(0.17, 0.17, 0.012)), white_m)
    for k_ in range(3):
        li.add(CYL, MX((pp.x, pp.y, 0.835 + 0.028 * k_), scl=(0.11, 0.11, 0.013)), pancake_m)
    li.add(SPH_LO, MX((pp.x, pp.y, 0.9), scl=(0.07, 0.07, 0.02)), syrup_m)
    mp = TABLE_L + d * 0.45 + Vector((-d.y, d.x)) * 0.25
    li.add(CYL, MX((mp.x, mp.y, 0.87), scl=(0.045, 0.045, 0.07)), juice_m if who in ('lou', 'leo') else white_m)
# cuisine
for (cx, cy, rz, hs, m_) in ((2.85, -2.35, -0.95, (0.32, 0.85, 0.46), mat('kitchen', '#fafafa', rough=0.4)),
                             (3.45, -0.75, -1.4, (0.34, 0.36, 0.95), mat('fridge', '#e0f2f1', rough=0.3, coat=0.5))):
    li.add(RBD, MX((cx, cy, hs[2]), (0, 0, rz), hs), m_)
li.add(RBD, MX((2.85, -2.35, 0.95), (0, 0, -0.95), (0.36, 0.9, 0.035)), wood_m)
# porte de la salle de bain
bath_a = 1.95
bp_ = Vector((3.97 * math.sin(bath_a), -3.97 * math.cos(bath_a), 1.05))
li.add(RBD, MX(bp_, (0, 0, bath_a), (0.5, 0.05, 1.05)), blue_door)
li.add(SPH_LO, MX(bp_ + Vector((-math.cos(bath_a) * 0.35, -math.sin(bath_a) * 0.35, 0)) -
                  Vector((math.sin(bath_a), -math.cos(bath_a), 0)) * 0.07, scl=0.05), knob_m)
li.build('leo_interior', parent=LT['root'])
bath_txt = text_obj('bathsign', 'BAIN', (0, 0, 0), 0.22, mat('bathtxt', '#ffffff', rough=0.5), parent=LT['root'])
bath_txt.location = bp_ + Vector((0, 0, 0.55)) - Vector((math.sin(bath_a), -math.cos(bath_a), 0)) * 0.07
bath_txt.rotation_euler = (math.pi / 2, 0, bath_a + math.pi)
# chambre (étage)
bw = MB()
bw.add(TUBE, MX((0, 0, BED_Z0), scl=(BED_R, BED_R, BED_Z1 - BED_Z0)), bedwall_m)
bw.carve([('tube', LEO_WIN_O - LEO_WIN_AX * 0.6, LEO_WIN_AX, LEO_WIN_R)])
bw.add(DISC, MX((0, 0, BED_Z1), scl=(BED_R + 0.05, BED_R + 0.05, 1)), wood_m)
bw.add(RING_FAT, MX(LEO_WIN_O - LEO_WIN_AX * 0.2, align_q((0, 1, 0), LEO_WIN_AX), LEO_WIN_R + 0.05), frame_m)
# sortie de la fenêtre sur la canopée
_s = 0.2
while _s < 6:
    pp = LEO_WIN_O + LEO_WIN_AX * _s
    if math.hypot(pp.x, pp.y) > canopy_r(HOUSE_TIERS, pp.z) + 0.1:
        break
    _s += 0.05
LEO_WIN_OUT = LEO_WIN_O + LEO_WIN_AX * _s
bw.add(TUBE_LO, MX(LEO_WIN_O - LEO_WIN_AX * 0.25, align_q((0, 0, 1), LEO_WIN_AX), (LEO_WIN_R, LEO_WIN_R, _s + 0.3)), needle_m)
bw.add(RING_FAT, MX(LEO_WIN_OUT, align_q((0, 1, 0), LEO_WIN_AX), LEO_WIN_R + 0.12), frame_m)
bw.add(SPH_SNOW, MX(LEO_WIN_OUT + Vector((0, 0, -LEO_WIN_R - 0.08)), scl=(0.9, 0.9, 0.18)), snowcap_m)
_bd = Vector((-_wd.x, -_wd.y, 0))
bed_c = _bd * 2.1 + Vector((0, 0, BED_Z0))
bed_rot = (0, 0, math.atan2(_bd.y, _bd.x))
bw.add(RBD, MX(bed_c + Vector((0, 0, 0.25)), bed_rot, (1.0, 0.55, 0.22)), wood_m)
bw.add(RBD, MX(bed_c + Vector((0, 0, 0.5)), bed_rot, (0.95, 0.5, 0.1)), white_m)
bw.add(RBD, MX(bed_c + Vector((0, 0, 0.58)) - _bd * 0.2, bed_rot, (0.72, 0.52, 0.08)), blanket_m)
bw.add(RBD, MX(bed_c + Vector((0, 0, 0.66)) + _bd * 0.7, bed_rot, (0.18, 0.36, 0.08)), white_m)
for i in range(16):
    a = 2 * math.pi * i / 16
    bw.add(SPH_TINY, MX((3.38 * math.cos(a), 3.38 * math.sin(a), BED_Z1 - 0.25 - 0.08 * (i % 2)), scl=0.05), BULBS[i % 4])
bw.build('leo_bedroom', parent=LT['root'])
LEO_LIGHT = point_light('leo_light', tree_point(LT, -0.3, -0.6, 2.3), 0.0, (1.0, 0.82, 0.6), 0.6, shadow=True)
FIRE_LIGHT = point_light('fire_light', tree_point(LT, -2.9, 1.2, 0.7), 0.0, (1.0, 0.55, 0.2), 0.3, shadow=True)
BED_LIGHT = point_light('bed_light', tree_point(LT, *(bed_c + _bd * -0.3 + Vector((0, 0, 1.6)))), 0.0, (1.0, 0.7, 0.45), 0.3,
                        shadow=True)

# ================================================================= INTÉRIEUR : SAPIN CENTRAL
CT = CENTRAL
CSTEP_N = 180
CSTEP_RISE = 0.2
CSTEP_DA = math.radians(12)
CSTEP_A0 = math.radians(57)

def cstair(k, r=2.95):
    a = CSTEP_A0 + k * CSTEP_DA
    return Vector((r * math.cos(a), r * math.sin(a), CSTEP_RISE * (k + 1)))

shaft_wall = mat_noise('shaftwall', '#6b3f22', '#8a5530', scale=1.3, rough=0.75, bump=0.3)
plank_m = mat_noise('planks', '#8d5a32', '#a86d3e', scale=2.5, rough=0.6, spec=0.35)
magic_m = mat('magic', '#9fe8ff', rough=0.3, emit='#7fdcff', estr=1.5)
door_glow = mat('doorglow', '#ffe08a', emit='#ffc94a', estr=6.0)
CDOOR_ZS = [(44, '#7b1fa2'), (89, '#00897b'), (134, '#c62828')]
ci = MB()
ci.add(DISC, MX((0, 0, 0.03), scl=(7.05, 7.05, 1)), plank_m)
sw = MB()
sw.add(m_tube(48, 60), MX(scl=(SH_R, SH_R, SUM_Z0)), shaft_wall)
sw.carve([('box', Vector((0, -7.0, 2.07)), Vector((1.18, 0.6, 2.12)))])
sw.build('shaft_wall', parent=CT['root'])
for sx in (-1, 1):
    ci.add(RBD, MX((sx * 1.3, -8.0, 2.1), scl=(0.12, 1.05, 2.1)), shaft_wall)
ci.add(RBD, MX((0, -8.0, 4.28), scl=(1.42, 1.05, 0.14)), shaft_wall)
ci.add(CYL, MX((0, 0, SUM_Z0 / 2), scl=(1.3, 1.3, SUM_Z0 / 2)), bark_m)
for k_ in range(CSTEP_N):
    a = CSTEP_A0 + k_ * CSTEP_DA
    p = cstair(k_)
    ci.add(RBD, MX((p.x, p.y, p.z - 0.06), (0, 0, a), (1.68, 0.36, 0.06)), plank_m)
    if k_ % 3 == 0:
        q = Vector((4.6 * math.cos(a), 4.6 * math.sin(a), p.z + 0.5))
        ci.add(CYL8, MX(q, scl=(0.03, 0.03, 0.5)), cane_w)
        ci.add(SPH_TINY, MX(q + Vector((0, 0, 0.52)), scl=0.09), BULBS[(k_ // 3) % 4])
CDOOR_POS = []
for (kd, col) in CDOOR_ZS:
    a = CSTEP_A0 + kd * CSTEP_DA
    p = cstair(kd)
    n = Vector((math.cos(a), math.sin(a), 0))
    t_ = Vector((-n.y, n.x, 0))
    ci.add(RBD, MX(n * 5.8 + Vector((0, 0, p.z - 0.06)), (0, 0, a), (1.25, 1.2, 0.07)), plank_m)
    dc = n * 6.93 + Vector((0, 0, p.z + 1.15))
    rz = a + math.pi / 2
    ci.add(RBD, MX(dc + n * 0.02, (0, 0, rz), (0.72, 0.06, 1.22)), door_glow)
    ci.add(RBD, MX(dc - n * 0.03, (0, 0, rz), (0.62, 0.06, 1.12)), mat('cdoor_' + col, col, rough=0.5, coat=0.3))
    ci.add(SPH_LO, MX(dc - n * 0.1 + t_ * 0.42, scl=0.07), knob_m)
    ci.add(CYL, MX(dc - n * 0.08 + Vector((0, 0, 0.55)), align_q((0, 0, 1), n), (0.18, 0.18, 0.03)), door_glow)
    ci.add(MESH['star'], MX(dc - n * 0.12 + Vector((0, 0, 1.45)), Quaternion((0, 0, 1), rz), 0.18), star_m, smooth=False)
    for sx in (-1, 1):
        ci.add(SPH_LO, MX(n * 6.8 + t_ * sx * 1.0 + Vector((0, 0, p.z + 2.0)), scl=0.12), lamp_m)
    CDOOR_POS.append((kd, a, p.z))
for i in range(520):
    u = i / 520
    a = u * 2 * math.pi * 9 + 0.3
    z = 1.0 + u * 34.0
    ci.add(SPH_TINY, MX((6.85 * math.cos(a), 6.85 * math.sin(a), z - 0.2 * math.sin(u * 2 * math.pi * 90) ** 2),
                        scl=0.08), BULBS[i % 4])
ci.build('central_interior', parent=CT['root'])
SHAFT_LIGHTS = [point_light('sh%d' % i, (C.x + 4.5 * math.cos(i * 2.1), C.y + 4.5 * math.sin(i * 2.1), z), 0.0,
                            (1.0, 0.75, 0.45), 1.0, shadow=False) for i, z in enumerate((3.5, 12.0, 20.5, 29.0, 34.5))]
CDOOR_LIGHTS = [point_light('cdl%d' % i, tuple(Vector((C.x, C.y, 0)) + Vector((5.6 * math.cos(a), 5.6 * math.sin(a), z + 1.2))),
                            0.0, (1.0, 0.75, 0.35), 0.5) for i, (kd, a, z) in enumerate(CDOOR_POS)]
# ---- salle du sommet
SUM_HOLE = [('cyl', 1.55, SUM_Z0 - 0.3, SUM_Z0 + 0.3,
             (2.95 * math.cos(CSTEP_A0 + k_ * CSTEP_DA), 2.95 * math.sin(CSTEP_A0 + k_ * CSTEP_DA)))
            for k_ in (CSTEP_N - 1, CSTEP_N - 4, CSTEP_N - 7, CSTEP_N - 10)]
sf = MB()
sf.add(DISC, MX((0, 0, SUM_Z0), scl=(7.1, 7.1, 1)), plank_m)
sf.carve(SUM_HOLE)
sf.build('summit_floor', parent=CT['root'])
sw2 = MB()
sw2.add(m_tube(48, 16), MX((0, 0, SUM_Z0), scl=(SUM_R, SUM_R, SUM_Z1 - SUM_Z0)), shaft_wall)
sw2.carve([('tube', SUM_WIN_O + Vector((0, 0.8, 0)), SUM_WIN_AX, SUM_WIN_R)])
sw2.add(m_cone_open(), MX((0, 0, SUM_Z1 + 1.6), scl=(SUM_R, SUM_R, 1.6)), shaft_wall)
sw2.build('summit_wall', parent=CT['root'])
su = MB()
SUM_WIN_IN = Vector((0, -SUM_R + 0.05, SUM_WIN_Z))
su.add(RING_FAT, MX(SUM_WIN_IN, scl=SUM_WIN_R + 0.08), gold_m)
_s = 0.3
while _s < 12:
    pp = SUM_WIN_O + SUM_WIN_AX * _s
    if math.hypot(pp.x, pp.y) > canopy_r(CENTRAL_TIERS, pp.z) + 0.2:
        break
    _s += 0.05
SUM_WIN_OUT = SUM_WIN_O + SUM_WIN_AX * _s
su.add(TUBE_LO, MX(SUM_WIN_IN, (math.pi / 2, 0, 0), (SUM_WIN_R, SUM_WIN_R, (SUM_WIN_OUT - SUM_WIN_IN).length)), needle_m)
su.add(RING_FAT, MX(SUM_WIN_OUT, scl=SUM_WIN_R + 0.15), gold_m)
su.add(SPH_SNOW, MX(SUM_WIN_OUT + Vector((0, 0, -SUM_WIN_R - 0.1)), scl=(1.6, 1.0, 0.25)), snowcap_m)
# table au village miniature
TABLE_C = Vector((0.0, -2.3, SUM_Z0))
TABLE_R = 1.95
su.add(CYL, MX(TABLE_C + Vector((0, 0, 0.92)), scl=(TABLE_R, TABLE_R, 0.05)), plank_m)
su.add(CYL, MX(TABLE_C + Vector((0, 0, 0.45)), scl=(0.35, 0.35, 0.45)), bark_m)
su.add(m_arc2('tring', 0, 360, 0.04, 48, 6), MX(TABLE_C + Vector((0, 0, 0.96)), (math.pi / 2, 0, 0), TABLE_R), gold_m)
su.add(CYL, MX(TABLE_C + Vector((0, 0, 0.975)), scl=(TABLE_R - 0.08, TABLE_R - 0.08, 0.008)), snowcap_m)
# étagères aux petits sapins en pot
pot_m = mat('pot', '#c1662f', rough=0.6)
mini_glow = mat('miniglow', '#fff1b0', emit='#ffd34a', estr=4.0)
for i in range(18):
    a = math.radians(-90 + 20 + i * 18.5)
    if abs(wrap(a - math.pi / 4)) < 0.4:
        continue
    for lev, zz in enumerate((37.2, 38.9)):
        n = Vector((math.cos(a), math.sin(a), 0))
        p = n * 6.15 + Vector((0, 0, zz))
        su.add(RBD, MX(p, (0, 0, a), (0.36, 0.32, 0.03)), plank_m)
        su.add(CYL, MX(p + Vector((0, 0, 0.14)), scl=(0.13, 0.13, 0.12)), pot_m)
        for z0, z1, r in ((0.26, 0.62, 0.2), (0.45, 0.8, 0.15), (0.62, 0.92, 0.1)):
            su.add(CONE, MX(p + Vector((0, 0, (z0 + z1) / 2)), scl=(r, r, (z1 - z0) / 2)), needle_m)
        su.add(SPH_TINY, MX(p + Vector((0, 0, 0.96)), scl=0.04), mini_glow)
su.build('summit', parent=CT['root'])
SUM_LIGHT = point_light('sum_light', (C.x + TABLE_C.x, C.y + TABLE_C.y, SUM_Z0 + 3.2), 0.0, (0.75, 0.85, 1.0), 1.5, shadow=True)
SUM_FILL = point_light('sum_fill', (C.x - 3.0, C.y + 3.0, SUM_Z0 + 2.4), 0.0, (1.0, 0.7, 0.4), 1.0, shadow=False)
TOP_LIGHT = point_light('top_light', (C.x, C.y - 6, 60.0), 0.0, (0.6, 1.0, 0.7), 2.0, shadow=False)

# ---- village miniature (mêmes positions que la vraie ville)
mini = MB()
_all = [(tr['x'], tr['y'], tr['heading']) for tr in TREES if tr['kind'] == 'house']
_md = max(math.hypot(x - C.x, y - C.y) for x, y, _ in _all)
MINI_S = (TABLE_R - 0.18) / _md
for (x, y, h) in _all:
    p = TABLE_C + Vector(((x - C.x) * MINI_S, (y - C.y) * MINI_S, 0.98))
    s_ = MINI_S * 1.0
    for (z0, z1, r) in HOUSE_TIERS:
        mini.add(CONE, MX(p + Vector((0, 0, s_ * (z0 + z1) / 2)), scl=(s_ * r, s_ * r, s_ * (z1 - z0) / 2)), needle_m)
    mini.add(CYL, MX(p + Vector((0, 0, s_ * 1.6)), scl=(s_ * 4.2, s_ * 4.2, s_ * 1.6)), bark_m)
    mini.add(SPH_TINY, MX(p + Vector((0, 0, s_ * 18.6)), scl=0.02), mini_glow)
    for k_ in range(3):
        a = k_ * 2.1 + x
        mini.add(SPH_TINY, MX(p + Vector((s_ * 4.6 * math.cos(a), s_ * 4.6 * math.sin(a), s_ * (5 + 3 * k_))), scl=0.011),
                 BULBS[k_ % 4])
s_ = MINI_S * 0.5
p = TABLE_C + Vector((0, 0, 0.98))
for (z0, z1, r) in CENTRAL_TIERS:
    mini.add(CONE, MX(p + Vector((0, 0, s_ * (z0 + z1) / 2)), scl=(s_ * r, s_ * r, s_ * (z1 - z0) / 2)), needle_m)
mini.add(MESH['star'], MX(p + Vector((0, 0, s_ * 68)), scl=0.06), mini_glow, smooth=False)
mini.add(CUBE, MX(TABLE_C + Vector((0, (-27 - C.y) * MINI_S, 0.985)), scl=(3.4 * MINI_S, 56 * MINI_S, 0.004)), path_m)
mini.build('mini_village', parent=CT['root'])

# ================================================================= PERSONNAGES (style bloc arrondi)
def skin_mat(c):
    return mat('skin_' + c, c, rough=0.45, spec=0.45, coat=0.25)

def cloth_mat(c):
    return mat('cloth_' + c, c, rough=0.6, spec=0.35, coat=0.1)

eye_white = mat('eyewhite', '#ffffff', rough=0.15, spec=0.6, coat=0.6)
eye_black = mat('eyeblack', '#14161c', rough=0.1, coat=1.0)
eye_hl = mat('eyehl', '#ffffff', rough=0.1, emit='#ffffff', estr=2.0)
mouth_m = mat('mouth', '#5a1b23', rough=0.4)
blush_m = mat('blush', '#ff8aa0', rough=0.5)
fur_m = mat('fur', '#fbfbff', rough=0.85, spec=0.3)
SCARF_RING = m_arc2('scarf', 0, 360, 0.3, 24, 10)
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
    if cfg.get('coat'):
        A('trim', RB, fur_m, loc=(0, 0, 0.5), scl=(0.255, 0.18, 0.045), parent=sroot)
        A('ftrim', RBS, fur_m, loc=(0, -0.168, 0.7), scl=(0.035, 0.012, 0.2), parent=sroot)
        for bz in (0.62, 0.74, 0.84):
            A('btn', SPH_LO, mat('btn', '#2b1a10', rough=0.3, coat=0.8), loc=(0.07, -0.175, bz), scl=0.025, parent=sroot)
    if cfg.get('stripe'):
        A('stripe', RB, cloth_mat(cfg['stripe']), loc=(0, 0, 0.75), scl=(0.247, 0.17, 0.04), parent=sroot)
        for bx in (-0.14, -0.05, 0.05, 0.14):
            A('flake', SPH_LO, cloth_mat(cfg['stripe']), loc=(bx, -0.168, 0.65), scl=(0.022, 0.01, 0.022), parent=sroot)
    if cfg.get('scarf'):
        sm_ = cloth_mat(cfg['scarf'])
        A('scarf', SCARF_RING, sm_, loc=(0, 0, 0.92), rot=(math.pi / 2, 0, 0), scl=(0.2, 0.17, 0.2), parent=sroot)
        A('scarft', RBS, sm_, loc=(0.09, -0.19, 0.78), rot=(0, 0.15, 0), scl=(0.055, 0.025, 0.13), parent=sroot)
        A('scarft2', RBS, cloth_mat('#ffffff'), loc=(0.1, -0.192, 0.67), rot=(0, 0.15, 0), scl=(0.056, 0.026, 0.02), parent=sroot)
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
    hs = cfg['hair']
    if hs in ('long', 'pigtails', 'short', 'spiky'):
        A('hcap', RB, hairm, loc=(0, 0.06, 0.19), scl=(0.385, 0.33, 0.19), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.0), scl=(0.375, 0.17, 0.28), parent=hc)
        for bx in (-0.2, 0.0, 0.2):
            A('bang', RBS, hairm, loc=(bx, -0.31, 0.27), scl=(0.11, 0.06, 0.07), parent=hc)
    if hs == 'curly':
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
    elif hs == 'bald':
        for sx in (-1, 1):
            A('tuftw', RB, hairm, loc=(sx * 0.35, 0.1, 0.02), scl=(0.06, 0.18, 0.14), parent=hc)
        gl = RING
        for sx in (-1, 1):
            A('glass', gl, eye_black, loc=(sx * 0.14, -0.37, 0.03), scl=0.1, parent=hc)
    elif hs == 'slick':
        A('hcap', RB, hairm, loc=(0, 0.05, 0.22), scl=(0.37, 0.35, 0.14), parent=hc)
        A('hback', RB, hairm, loc=(0, 0.2, 0.02), scl=(0.36, 0.15, 0.24), parent=hc)
    if cfg.get('stache'):
        A('stache', RB, hairm, loc=(0, -0.345, -0.1), scl=(0.12, 0.03, 0.035), parent=hc)
    if cfg.get('beanie'):
        bm_ = cloth_mat(cfg['beanie'])
        A('beanie', RB, bm_, loc=(0, 0.02, 0.27), scl=(0.39, 0.36, 0.17), parent=hc)
        A('bband', RB, fur_m, loc=(0, 0.02, 0.16), scl=(0.4, 0.37, 0.05), parent=hc)
        A('bpom', SPH_LO, fur_m, loc=(0, 0.02, 0.47), scl=0.085, parent=hc)
    arms = []
    for sx in (-1, 1):
        sh = E('shoulder', loc=(sx * 0.27, 0, 0.86), parent=sroot)
        A('arm', m_capsule(0.065, 0.33), shirt, parent=sh)
        A('hand', SPH_LO, cloth_mat(cfg['mitt']) if cfg.get('mitt') else skin, loc=(0, 0, -0.355), scl=0.072, parent=sh)
        if cfg.get('coat'):
            A('cuff', SPH_LO, fur_m, loc=(0, 0, -0.29), scl=(0.075, 0.075, 0.035), parent=sh)
        arms.append(sh)
    legs = []
    for sx in (-1, 1):
        hp = E('hip', loc=(sx * 0.11, 0, 0.42), parent=sroot)
        A('leg', m_capsule(0.075, 0.32), pants, parent=hp)
        A('shoe', RBS, shoes, loc=(0, -0.04, -0.345), scl=(0.085, 0.13, 0.06), parent=hp)
        legs.append(hp)
    if cfg.get('cane'):
        cane = E('cane', loc=(0, 0, -0.36), parent=arms[1])
        A('canes', CYL8, cane_r, loc=(0, -0.04, -0.3), scl=(0.02, 0.02, 0.34), parent=cane)
    CHARS[cid] = dict(root=root, sroot=sroot, neck=neck, hc=hc, eyes=eyes, pupils=pupils, hls=hls, brows=brows,
                      smile=smile, omouth=omouth, arms=arms, legs=legs, scale=s, cfg=cfg, objs=objs, vis=True)

CHAR_CFG = {
    # Léo : cheveux bruns bouclés, manteau rouge, écharpe verte
    'leo':   dict(skin='#ffc49a', hair='curly', hair_col='#5a3420', shirt='#d7262e', coat=True, scarf='#2e9d4a',
                  pants='#2c4fa3', shoes='#6d4026', mitt='#2e9d4a'),
    'papa':  dict(skin='#f1c27d', hair='slick', hair_col='#3e2723', shirt='#c62828', stripe='#ffffff', stache=True,
                  pants='#37474f', shoes='#4e342e', scale=1.16),
    'maman': dict(skin='#ffc9a6', hair='short', hair_col='#b5532b', shirt='#2e7d32', stripe='#ffffff', pants='#4e342e',
                  shoes='#8d6e63', scale=1.1),
    'lou':   dict(skin='#ffc9a6', hair='pigtails', hair_col='#ffcc33', shirt='#ec407a', coat=True, scarf='#ffffff',
                  pants='#7e57c2', shoes='#ffffff', scale=0.84),
    'papy':  dict(skin='#ffbe98', hair='bald', hair_col='#f4f4f4', stache=True, beanie='#d32f2f', shirt='#6d4c41',
                  scarf='#fbc02d', pants='#3e2723', shoes='#212121', scale=1.12, cane=True),
    'w1':    dict(skin='#8d5a3b', hair='short', hair_col='#1d1510', beanie='#1e88e5', shirt='#ffb300', scarf='#e53935',
                  pants='#263238', shoes='#4e342e', scale=1.12),
    'w2':    dict(skin='#ffc4a0', hair='long', hair_col='#8e4fe0', shirt='#26a69a', coat=True, pants='#ffffff',
                  shoes='#ec407a', scale=1.05),
    'w3':    dict(skin='#f1c27d', hair='spiky', hair_col='#ff7043', shirt='#5e35b1', scarf='#fdd835', pants='#37474f',
                  shoes='#fdd835', scale=0.9),
    'w4':    dict(skin='#c98b5e', hair='short', hair_col='#2b1d14', beanie='#43a047', shirt='#e53935', scarf='#ffffff',
                  pants='#455a64', shoes='#212121', scale=0.88),
    'w5':    dict(skin='#ffc9a6', hair='pigtails', hair_col='#3e2723', shirt='#29b6f6', coat=True, scarf='#e53935',
                  pants='#ffffff', shoes='#ef5350', scale=0.86),
    'w6':    dict(skin='#ffbe98', hair='slick', hair_col='#9e9e9e', beanie='#6a1b9a', shirt='#795548', scarf='#43a047',
                  pants='#263238', shoes='#212121', scale=1.1),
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

# ----------------------------------------------------------------- LE GARDIEN (silhouette du sommet)
G = {}
g_robe = mat('g_robe', '#10231a', rough=0.75, spec=0.3)
g_void = mat('g_void', '#020403', rough=1.0, spec=0.0)
g_eye = mat('g_eye', '#fff3b0', emit='#ffc21a', estr=0.0)
g_hand = skin_mat('#9fb59a')
groot = E('gardien')
gs = E('gs', parent=groot)
G['root'], G['sroot'] = groot, gs
G['objs'] = []
def GA(*a, **k):
    ob = O(*a, **k)
    G['objs'].append(ob)
    return ob
GA('grobe', CONE, g_robe, loc=(0, 0, 0.9), scl=(0.62, 0.58, 0.95), parent=gs)
GA('ghem', RING_FAT, gold_m, loc=(0, 0, 0.05), rot=(math.pi / 2, 0, 0), scl=(0.6, 0.56, 0.6), parent=gs)
GA('gtorso', RB, g_robe, loc=(0, 0, 1.45), scl=(0.36, 0.25, 0.32), parent=gs)
GA('gclasp', MESH['star'], gold_m, loc=(0, -0.26, 1.65), scl=0.07, parent=gs)
for sx in (-1, 1):
    GA('gtrim', RBS, gold_m, loc=(sx * 0.12, -0.24, 1.3), rot=(0, sx * 0.2, 0), scl=(0.025, 0.01, 0.3), parent=gs)
G['arms'] = []
for sx in (-1, 1):
    sh = E('gsh', loc=(sx * 0.38, 0, 1.68), parent=gs)
    GA('gsleeve', m_capsule(0.11, 0.7), g_robe, parent=sh)
    GA('gcuff', SPH_LO, gold_m, loc=(0, 0, -0.62), scl=(0.12, 0.12, 0.04), parent=sh)
    hand = E('ghand', loc=(0, 0, -0.72), parent=sh)
    GA('gpalm', SPH_LO, g_hand, loc=(0, 0, -0.02), scl=(0.07, 0.05, 0.08), parent=hand)
    for fx in (-0.04, -0.013, 0.013, 0.04):
        GA('gfing', m_capsule(0.013, 0.16), g_hand, loc=(fx, 0, -0.07), parent=hand)
    G['arms'].append(sh)
gneck = E('gneck', loc=(0, 0, 1.75), parent=gs)
G['neck'] = gneck
GA('ghood', RB, g_robe, loc=(0, 0.03, 0.32), scl=(0.36, 0.36, 0.42), parent=gneck)
GA('ghoodtip', CONE, g_robe, loc=(0, 0.18, 0.78), rot=(-0.5, 0, 0), scl=(0.18, 0.18, 0.22), parent=gneck)
GA('gface', SPH, g_void, loc=(0, -0.2, 0.28), scl=(0.27, 0.16, 0.3), parent=gneck)
GA('grim', RING_FAT, gold_m, loc=(0, -0.3, 0.28), rot=(0, 0, 0), scl=(0.29, 0.29, 0.32), parent=gneck)
G['eyes'] = []
for sx in (-1, 1):
    G['eyes'].append(GA('geye', SPH_LO, g_eye, loc=(sx * 0.095, -0.335, 0.31), scl=(0.055, 0.02, 0.032), parent=gneck,
                        shadow=False))
G_LIGHT = point_light('g_light', (0, 0, -50), 0.0, (1.0, 0.75, 0.25), 0.2, shadow=False)

# ================================================================= ANIMATION
DUSK0, DUSK1 = 31.0, 33.2
BLACK_T = 74.0
OPEN_T = 76.6

def night_k(t):
    return sstep(DUSK0, DUSK1, t)

def heading_to(p, q):
    p, q = Vector(p), Vector(q)
    return math.atan2(q[0] - p[0], -(q[1] - p[1]))

def fwd(h):
    return Vector((math.sin(h), -math.cos(h), 0))

def LW(lx, ly, lz=0.0):
    return tree_point(LT, lx, ly, lz)

def CW(lx, ly, lz=0.0):
    return Vector((C.x + lx, C.y + ly, lz))

def V3(p):
    return (p[0], p[1], p[2] if len(p) > 2 else 0.0)

# ----- trajectoires (t, x, y, z) ; un même instant répété = saut (coupe)
def P(t, p):
    p = V3(p)
    return (t, p[0], p[1], p[2])

def helix_seg(t0, t1, k0, k1, r=3.0, n=40):
    out = []
    for i in range(n + 1):
        u = i / n
        k = lerp(k0, k1, u)
        a = CSTEP_A0 + k * CSTEP_DA
        out.append(P(lerp(t0, t1, u), CW(r * math.cos(a), r * math.sin(a), CSTEP_RISE * (k + 1))))
    return out

def leo_stair_seg(t0, t1, k0, k1, n=24):
    out = []
    for i in range(n + 1):
        u = i / n
        k = lerp(k0, k1, u)
        a = STAIR_A0 + k * STAIR_DA
        lp = Vector((STAIR_C.x + 0.8 * math.cos(a), STAIR_C.y + 0.8 * math.sin(a), STAIR_RISE * (k + 1)))
        out.append(P(lerp(t0, t1, u), LW(lp.x, lp.y, lp.z)))
    return out

_bedpos = Vector((_wd.x, _wd.y, 0)) * (BED_R - 0.55)
LEO_BED_SPOT = LW(_bedpos.x, _bedpos.y, BED_Z0)
LEO_SEAT_STAND = LW(TABLE_L.x + 0.05, TABLE_L.y - 1.25)
PATHS = {
    'leo': ([P(0, LW(1.0, 1.0, BED_Z0)), P(12.4, LW(2.0, 0.55, BED_Z0))] +
            leo_stair_seg(12.6, 14.9, 14.3, -0.6) +
            [P(15.35, LW(1.0, -0.6)), P(16.4, LEO_SEAT_STAND), P(18.0, LEO_SEAT_STAND),
             P(18.0001, LW(0.0, -3.2)), P(18.6, LW(0.0, -4.6)), P(19.4, (5.6, -19.6)), P(20.0, (4.2, -18.6)),
             P(20.0001, (2.4, 10.0)), P(24.2, (0.9, 25.8)), P(31.0, (0.9, 25.8)),
             P(31.0001, LEO_BED_SPOT), P(44.0, LEO_BED_SPOT),
             P(44.0001, LW(0.0, -3.1)), P(44.9, LW(0.0, -4.5)), P(45.7, (6.4, -18.3)), P(46.8, (4.5, -16.3)),
             P(46.8001, (1.2, 20.0)), P(50.3, (0.25, 41.3)), P(51.8, (0.25, 41.3))] +
            [(51.8001,) + tuple(helix_seg(51.8, 54.2, 2, 20)[0][1:])] + helix_seg(51.8, 54.2, 2, 20)[1:] +
            [(54.2001,) + tuple(helix_seg(54.2, 57.0, 118, 140)[0][1:])] + helix_seg(54.2, 57.0, 118, 140)[1:] +
            [(57.0001,) + tuple(helix_seg(57.0, 58.4, 168, 179)[0][1:])] + helix_seg(57.0, 58.4, 168, 179)[1:] +
            [P(59.5, CW(0.25, 0.45, SUM_Z0)), P(73.8, CW(0.25, 0.45, SUM_Z0)),
             P(73.8001, CW(0.0, -5.75, SUM_Z0))]),
    'lou': [P(0, (0.6, -12.6)), P(6.9, (0.8, -13.0)), P(7.7, (4.6, -15.6)), P(8.5, (7.6, -17.6)), P(8.95, (9.1, -18.0)),
            P(9.0, LW(0.0, -3.7)), P(9.0001, LW(0.0, -3.7)), P(10.4, LW(TABLE_L.x + 1.05, TABLE_L.y))],
    'papa': [P(0, LW(TABLE_L.x - 1.05, TABLE_L.y))],
    'maman': [P(0, LW(TABLE_L.x, TABLE_L.y + 1.05))],
    'papy': [P(0, (-7.4, 20.6)), P(20.0, (-7.4, 20.6)), P(23.9, (-1.5, 26.1))],
    'w1': [P(0, (-2.4, -58.0)), P(31.0, (-2.4, -22.0))],
    'w2': [P(0, (2.2, -28.0)), P(31.0, (2.2, -62.0))],
    'w3': [P(0, (-0.8, -44.0)), P(9.0, (1.6, -32.0)), P(31.0, (-6.0, 30.0))],
    'w4': [P(0, (1.6, -50.0)), P(31.0, (2.0, 8.0))],
    'w5': [P(0, (-9.0, 22.0)), P(31.0, (9.0, 29.0))],
    'w6': [P(0, (8.0, 31.0)), P(31.0, (-9.0, 24.0))],
}

def path_eval(p, t):
    if t <= p[0][0]:
        return Vector(p[0][1:4]), Vector((0, 0, 0)), 0.0
    dist = 0.0
    for i in range(len(p) - 1):
        t0, x0, y0, z0 = p[i]
        t1, x1, y1, z1 = p[i + 1]
        if t1 - t0 < 0.01:
            continue
        seg = math.sqrt((x1 - x0) ** 2 + (y1 - y0) ** 2 + (z1 - z0) ** 2)
        if t < t1:
            u = (t - t0) / (t1 - t0)
            return (Vector((lerp(x0, x1, u), lerp(y0, y1, u), lerp(z0, z1, u))),
                    Vector(((x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0), (z1 - z0) / (t1 - t0))), dist + seg * u)
        dist += seg
    return Vector(p[-1][1:4]), Vector((0, 0, 0)), dist

def last_heading(p, t):
    h = None
    for i in range(len(p) - 1):
        t0, x0, y0, _ = p[i]
        t1, x1, y1, _ = p[i + 1]
        if t0 > t:
            break
        if t1 - t0 >= 0.01 and math.hypot(x1 - x0, y1 - y0) > 1e-3:
            h = math.atan2(x1 - x0, -(y1 - y0))
    return h

# ----- expressions
EXP_PARAMS = {
    # yeux, pupille, sourcils(haut), angle sourcils, sourire, bouche O
    'happy':      (1.0, 1.0, 0.00, 0.0, 1.0, 0.0),
    'joy':        (1.1, 1.05, 0.05, 0.1, 1.5, 0.0),
    'neutral':    (1.0, 1.0, 0.0, 0.0, 0.25, 0.0),
    'surprised':  (1.25, 0.75, 0.06, 0.0, 0.0, 1.0),
    'amazed':     (1.3, 0.8, 0.07, 0.05, 0.6, 0.7),
    'scared':     (1.28, 0.62, 0.05, 0.4, 0.0, 0.8),
    'terrified':  (1.38, 0.5, 0.08, 0.5, 0.0, 1.15),
    'curious':    (1.08, 1.0, 0.03, -0.15, 0.4, 0.0),
    'worried':    (1.05, 0.9, 0.03, 0.35, 0.0, 0.3),
    'serious':    (0.92, 1.0, -0.02, -0.3, 0.0, 0.0),
    'determined': (0.95, 1.0, -0.02, -0.35, 0.25, 0.0),
}
EXPR = {
    'leo': [(0, 'happy'), (15.4, 'joy'), (18.0, 'joy'), (20.0, 'happy'), (21.6, 'amazed'), (24.3, 'surprised'),
            (25.2, 'worried'), (28.0, 'curious'), (31.0, 'curious'), (36.1, 'surprised'), (40.7, 'scared'),
            (42.4, 'determined'), (51.8, 'determined'), (54.2, 'worried'), (57.3, 'amazed'), (60.6, 'joy'),
            (63.8, 'terrified'), (66.0, 'scared'), (67.9, 'terrified'), (70.3, 'scared'), (73.8, 'surprised'),
            (74.05, 'terrified')],
    'papy': [(0, 'neutral'), (23.9, 'serious'), (27.2, 'worried')],
    'lou': [(0, 'joy')],
    'papa': [(0, 'happy'), (15.4, 'joy')],
    'maman': [(0, 'happy'), (15.4, 'joy')],
    '_w': [(0, 'joy')],
}

def expr_at(cid, t):
    tl = EXPR.get(cid) or EXPR['_w']
    cur, prev, tc = tl[0][1], tl[0][1], 0.0
    for tt, name in tl:
        if t >= tt:
            prev, cur, tc = cur, name, tt
    k = sstep(tc, tc + 0.25, t)
    a, b = EXP_PARAMS[prev], EXP_PARAMS[cur]
    return [lerp(a[i], b[i], k) for i in range(6)]

# ----- état d'un personnage (fonction pure du temps, mise en cache)
_STATE = {}
CENTRAL_TOP = Vector((C.x, C.y, 62.0))

def gardien_pos(t):
    u = sm5((t - 62.4) / 1.3)
    return CW(lerp(-2.7, -1.55, u), lerp(4.0, 2.55, u), SUM_Z0)

def look_target(cid, t, pos):
    leo = path_eval(PATHS['leo'], t)[0] + Vector((0, 0, 1.25))
    if cid == 'leo':
        if 15.4 <= t < 18.0:
            return LW(TABLE_L.x, TABLE_L.y + 0.4, 1.0) if t > 16.2 else None
        if 20.0 <= t < 24.25:
            return CENTRAL_TOP if t > 21.6 else None
        if 24.25 <= t < 27.3:
            return path_eval(PATHS['papy'], t)[0] + Vector((0, 0, 1.4))
        if 27.3 <= t < 31.0:
            return CENTRAL_TOP
        if 31.0 <= t < 44.0:
            return Vector((C.x, C.y, 58.0))
        if 51.8 <= t < 57.0:
            return pos + Vector((0, 0, 4.0))
        if 58.4 <= t < 63.8:
            return CW(TABLE_C.x, TABLE_C.y, SUM_Z0 + 1.0)
        if 63.8 <= t < 73.8:
            return gardien_pos(t) + Vector((0, 0, 2.05))
        if t >= 73.8:
            return CW(0, -40, 10)
        return None
    if cid == 'papy':
        if t >= 23.5:
            return leo
        return None
    if cid in ('papa', 'maman', 'lou'):
        if 12.4 <= t < 15.4:
            return path_eval(PATHS['leo'], t)[0] + Vector((0, 0, 1.2))
        if t >= 15.4:
            return leo
        return LW(TABLE_L.x, TABLE_L.y, 1.2)
    return None

def cstate(cid, t):
    key = (cid, round(t, 4))
    if key in _STATE:
        return _STATE[key]
    st = dict(pos=Vector((0, 0, 0)), heading=0.0, moving=False, run=False, dist=0.0, speed=0.0, hop=0.0, sit=False,
              visible=True, climb=False)
    p = PATHS[cid]
    pos, vel, dist = path_eval(p, t)
    hv = Vector((vel.x, vel.y))
    st['pos'] = pos
    st['speed'] = vel.length
    st['dist'] = dist
    st['moving'] = vel.length > 0.05
    st['run'] = hv.length > 3.3 or (cid == 'leo' and 51.8 <= t < 58.4)
    st['climb'] = abs(vel.z) > 0.1
    if st['moving'] and hv.length > 0.02:
        acc = Vector((0, 0))
        for dt in (-0.12, -0.06, 0, 0.06, 0.12):
            pe = path_eval(p, t + dt)
            acc += Vector((pe[1].x, pe[1].y))
        st['heading'] = math.atan2(acc.x, -acc.y) if acc.length > 1e-3 else 0.0
    else:
        hm = last_heading(p, t)
        st['heading'] = hm if hm is not None else 0.0
    if cid == 'leo':
        st['visible'] = t >= 12.4
        if 16.4 <= t < 18.0:
            st['heading'] = heading_to(pos, LW(TABLE_L.x, TABLE_L.y))
        if 24.2 <= t < 31.0:
            st['heading'] = alerp(heading_to(pos, C), heading_to(pos, path_eval(PATHS['papy'], t)[0]),
                                  sstep(24.3, 24.7, t) * (1 - sstep(27.2, 27.7, t)))
        if 31.0 <= t < 44.0:
            st['heading'] = heading_to(pos, C)
        if 50.3 <= t < 51.8:
            st['heading'] = 0.0 + math.pi
        if 59.5 <= t < 73.8:
            st['heading'] = alerp(heading_to(pos, CW(TABLE_C.x, TABLE_C.y)), heading_to(pos, gardien_pos(t)),
                                  sstep(63.9, 64.35, t))
        if t >= 73.8:
            st['heading'] = heading_to(pos, CW(0, -20))
    elif cid == 'lou':
        st['visible'] = 6.9 <= t < 18.0
        if t >= 10.4:
            st['sit'] = True
            st['heading'] = heading_to(pos, LW(TABLE_L.x, TABLE_L.y))
    elif cid in ('papa', 'maman'):
        st['visible'] = 9.0 <= t < 18.0
        st['sit'] = True
        st['heading'] = heading_to(pos, LW(TABLE_L.x, TABLE_L.y))
    elif cid == 'papy':
        st['visible'] = 20.0 <= t < 31.0
        st['run'] = False
        if t >= 23.9:
            st['heading'] = alerp(st['heading'], heading_to(pos, path_eval(PATHS['leo'], t)[0]), sstep(23.9, 24.3, t))
    else:
        st['visible'] = t < 31.0
    if st['sit']:
        st['pos'] = pos + Vector((0, 0, 0.06))
    tgt = look_target(cid, t, st['pos'])
    st['target'] = tgt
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
    if st['climb']:
        stride = 0.7
    phase = st['dist'] / stride * 2 * math.pi
    amp_leg = (0.95 if run else 0.55) if moving else 0.0
    amp_arm = (1.1 if run else 0.5) if moving else 0.0
    bob = (0.07 if run else 0.03) * abs(math.sin(phase)) if moving else 0.0
    lean = 0.25 if run else (0.05 if moving else 0.0)
    if cid == 'leo' and 44.0 <= t < 47.0 and moving:
        lean, amp_arm = 0.14, 0.35
    if cid == 'papy' and moving:
        amp_leg, amp_arm = 0.35, 0.25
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
        elif st['climb']:
            hp.rotation_euler = (-0.35 + sg * 0.6 * math.sin(phase), 0, 0)
        else:
            hp.rotation_euler = (sg * amp_leg * math.sin(phase), 0, 0)
    es, ps, br, ba, sm, om = expr_at(cid, t)
    for i, sh in enumerate(c['arms']):
        sg = 1 if i == 0 else -1
        rx = -sg * amp_arm * math.sin(phase)
        ry = sg * 0.15
        if run and om > 0.5:
            rx = lerp(rx, -2.4 + 0.3 * math.sin(t * 13 + i * 2), 0.8)
        if cid == 'papy' and i == 1:
            rx, ry = -0.35, 0.1
        if cid == 'papy' and 24.3 <= t < 27.2 and i == 0:     # doigt levé : avertissement
            k = sstep(24.3, 24.6, t) * (1 - sstep(26.9, 27.2, t))
            rx = lerp(rx, -2.3 + 0.15 * math.sin(t * 9), k)
            ry = lerp(ry, 0.2, k)
        if cid == 'leo':
            if 50.4 <= t < 51.8:                              # pousse la porte du sapin central
                k = sstep(50.4, 50.7, t)
                rx = lerp(rx, -1.45, k)
                ry = lerp(ry, sg * 0.05, k)
            if 44.0 <= t < 44.9 and i == 0:
                rx = lerp(rx, -1.3, sstep(44.0, 44.3, t))
            if 31.0 <= t < 40.6 and i == 0:                   # main sur le rebord de la fenêtre
                rx, ry = -1.25, 0.1
            if 59.5 <= t < 63.8 and i == 1:                   # montre le village miniature
                k = sstep(60.6, 61.0, t) * (1 - sstep(63.4, 63.8, t))
                rx = lerp(rx, -1.3, k)
            if es > 1.3:
                rx = lerp(rx, -2.2, 0.7)
                ry = lerp(ry, -sg * 0.35, 0.7)
        if cid == 'lou' and 6.9 <= t < 9.0 and i == 0:
            rx = lerp(rx, -2.4, 0.5)
        if sit:
            rx, ry = -0.9 + 0.25 * math.sin(t * 3.1 + i * 1.7 + HSEED(cid)) * (1 if (cid == 'papa' or i == 0) else 0), sg * 0.05
        if not moving and not sit:
            rx += 0.04 * math.sin(t * 1.7 + i)
        sh.rotation_euler = (rx, ry, 0)
    tgt = st['target']
    hy, hp_ = 0.0, 0.0
    if tgt is not None:
        hw = pos + Vector((0, 0, 1.3 * s))
        d = tgt - hw
        hy = clamp(wrap(math.atan2(d.x, -d.y) - heading), -1.2, 1.2)
        hp_ = clamp(-math.atan2(d.z, math.hypot(d.x, d.y)), -0.75, 0.6)
        if sit:
            hp_ = clamp(hp_, -0.3, 0.3)
    if moving:
        hp_ += 0.03 * math.sin(phase * 2)
    if es > 1.3:
        hy += 0.025 * math.sin(t * 31)
    if cid == 'lou' and sit:
        hy += 0.1 * math.sin(t * 5.0)
    c['neck'].rotation_euler = (hp_, 0, hy)
    blink = 1.0
    bp = 3.1 + (HSEED(cid) % 13) * 0.17
    ph = (t + (HSEED(cid) % 17) * 0.23) % bp
    if ph < 0.13 and es < 1.2:
        blink = max(0.08, abs(ph - 0.065) / 0.065)
    if es > 1.25:
        es += 0.02 * math.sin(t * 30)
    for i, ep in enumerate(c['eyes']):
        ep.scale = (es, es, es * blink)
        c['pupils'][i].scale = (0.056 * ps, 0.025, 0.066 * ps)
    for i, b in enumerate(c['brows']):
        sg = -1 if i == 0 else 1
        b.location.z = 0.17 + br
        b.rotation_euler = (0, sg * ba, 0)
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

TALK_WIN = {'papy': [(24.3, 27.1)], 'gardien': [(64.4, 67.6), (70.3, 73.65)]}

def talk_amount(cid, t):
    for a, b in TALK_WIN.get(cid, []):
        if a <= t < b:
            v = 0.5 + 0.5 * math.sin(t * 23.0 + 1.3 * math.sin(t * 7.1))
            return 0.35 + 0.65 * v * v
    return 0.0

# ----- gardien
def set_gardien(t):
    vis = 62.4 <= t
    for ob in G['objs']:
        ob.hide_render = not vis
    if not vis:
        G['root'].location = (0, 0, -90)
        G_LIGHT.energy = 0.0
        return
    pos = gardien_pos(t)
    leo = cstate('leo', t)['pos']
    G['root'].location = pos + Vector((0, 0, 0.03 * math.sin(t * 1.6)))
    G['root'].rotation_euler = (0, 0, heading_to(pos, leo))
    G['sroot'].scale = (1.1, 1.1, 1.1 * (1.0 + 0.01 * math.sin(t * 2.0)))
    lh = leo + Vector((0, 0, 1.25))
    d = lh - (pos + Vector((0, 0, 2.0)))
    G['neck'].rotation_euler = (clamp(-math.atan2(d.z, math.hypot(d.x, d.y)), -0.6, 0.6) + 0.05 * talk_amount('gardien', t), 0, 0)
    ig = sstep(62.7, 63.3, t)
    talk = talk_amount('gardien', t)
    g_eye.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = ig * (9.0 + 8.0 * talk)
    G_LIGHT.energy = ig * (8 + 10 * talk)
    G_LIGHT.color = (1.0, 0.75, 0.25)
    bpy.data.objects['g_light'].location = pos + Vector((0, 0, 2.15)) + fwd(heading_to(pos, leo)) * 0.6
    for i, sh in enumerate(G['arms']):
        sg = 1 if i == 0 else -1
        rx, ry = 0.05 * math.sin(t * 1.3 + i), sg * 0.12
        if i == 0 and 70.6 <= t:                       # montre la fenêtre
            k = sstep(70.6, 71.2, t)
            rx = lerp(rx, -1.75, k)
            ry = lerp(ry, -0.55, k)
        if i == 1 and 64.4 <= t < 67.6:
            k = sstep(64.4, 64.8, t) * (1 - sstep(67.2, 67.6, t))
            rx = lerp(rx, -1.1, k)
        sh.rotation_euler = (rx, ry, 0)
    return

# ----- environnement : jour / nuit, portes, lumières
def door_angle(t, opens):
    a = 0.0
    for t0, t1, t2, amp in opens:
        a = max(a, amp * sm5((t - t0) / (t1 - t0)) * (1 - sm5((t - t2) / 0.5)))
    return a

LEO_DOOR_OPENS = [(7.6, 8.2, 9.2, 1.6), (18.05, 18.4, 19.4, 1.7), (44.4, 44.8, 46.2, 1.5)]
CENTRAL_DOOR_OPENS = [(50.5, 51.6, 99, 1.45)]

def setE(m, v):
    m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = v

def setEC(m, col):
    m.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (*col, 1)

def set_env(t, tag):
    nk = night_k(t)
    if tag in ('leo_in',):
        nk = 0.0
    set_sky(nk)
    black = sstep(BLACK_T, BLACK_T + 0.12, t)
    # soleil / lune
    if nk < 0.5:
        d = SUN_DAY_DIR.lerp(SUN_DUSK_DIR, nk / 0.5)
        sun_data.color = tuple(lerp(a, b, nk / 0.5) for a, b in zip((1.0, 0.96, 0.9), (1.0, 0.6, 0.35)))
        sun_data.energy = lerp(3.6, 2.0, nk / 0.5)
    else:
        u = (nk - 0.5) / 0.5
        d = SUN_DUSK_DIR.lerp(SUN_NIGHT_DIR, u).normalized()
        sun_data.color = tuple(lerp(a, b, u) for a, b in zip((1.0, 0.6, 0.35), (0.6, 0.72, 1.0)))
        sun_data.energy = lerp(2.0, 0.9, u) * (1 - 0.45 * black)
    sun.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
    fill_d.energy = lerp(0.9, 0.25, nk)
    setE(moon_m, 2.5 * nk)
    STARS_OB.hide_render = nk < 0.4
    MOON.hide_render = nk < 0.4
    # guirlandes : chenillard
    for i, m in enumerate(BULBS):
        s = 0.5 + 0.5 * math.sin(2 * math.pi * (0.85 * t + i / 4.0))
        base = lerp(1.6, 4.0, nk)
        setE(m, base * (0.35 + 0.65 * s * s) * (1 - black))
    win_day, win_night = hexlin('#d6ecff'), hexlin('#ffae42')
    setEC(win_m, tuple(lerp(win_day[i], win_night[i], nk) for i in range(3)))
    setE(win_m, lerp(0.9, 5.0, nk) * (1 - black))
    setE(lamp_m, lerp(0.4, 5.0, nk) * (1 - black))
    for L in LAMP_LIGHTS:
        L.energy = 120.0 * nk * (1 - black)
    # étoiles des sapins : clignotent ensemble après la panne
    if t < BLACK_T:
        setE(star_m, lerp(2.0, 5.0, nk))
    else:
        pul = 0.5 + 0.5 * math.sin(2 * math.pi * 1.7 * (t - BLACK_T) - math.pi / 2)
        setE(star_m, 14.0 * pul ** 2 * sstep(BLACK_T + 0.5, BLACK_T + 1.0, t))
    # étoile du sapin central : clignote toute seule (S4), lumière étrange
    cs = lerp(2.5, 6.0, nk)
    if 34.4 <= t < 44.0:
        n = noise1(t * 0.9, 3.0)
        cs = 8.0 if n > 0.05 else 0.6
        cs *= 1.0 + 0.5 * math.sin(t * 20)
    if t >= BLACK_T:
        pul = 0.5 + 0.5 * math.sin(2 * math.pi * 1.7 * (t - BLACK_T) - math.pi / 2)
        cs = 18.0 * pul ** 2 * sstep(BLACK_T + 0.5, BLACK_T + 1.0, t)
    setE(star_c, cs)
    if 35.5 <= t < 44.5:
        a = t * 1.3
        TOP_LIGHT.energy = 2500.0 * (0.6 + 0.4 * math.sin(t * 7.3)) * sstep(35.5, 36.3, t)
        TOP_LIGHT.color = (0.55, 1.0, 0.6) if math.sin(t * 2.1) > 0 else (1.0, 0.85, 0.4)
        TOP_LIGHT.id_data
        bpy.data.objects['top_light'].location = (C.x + 5 * math.cos(a), C.y - 4 + 3 * math.sin(a), 57 + 2 * math.sin(t * 0.7))
    else:
        TOP_LIGHT.energy = 0.0
    # cœurs lumineux + ouverture des sapins
    setE(core_m, 16.0 * sstep(OPEN_T - 0.4, OPEN_T + 1.6, t))
    shake = 0.012 * math.sin(t * 37.0) * sstep(BLACK_T + 1.6, BLACK_T + 2.2, t)
    for tr in TREES:
        if tr['kind'] != 'house':
            continue
        ph = (HSEED(tr['name']) % 10) * 0.05
        ang = 0.3 * sm5((t - OPEN_T - ph) / 2.6) + shake * (1 + (HSEED(tr['name']) % 3) * 0.3)
        tr['hL'].rotation_euler = (0, -ang, 0)
        tr['hR'].rotation_euler = (0, ang, 0)
    # portes
    LT['door'].rotation_euler = (0, 0, -door_angle(t, LEO_DOOR_OPENS))
    CT['door'].rotation_euler = (0, 0, -door_angle(t, CENTRAL_DOOR_OPENS))
    # lumières intérieures
    LEO_LIGHT.energy = 130.0 if tag == 'leo_in' else 0.0
    FIRE_LIGHT.energy = (55.0 + 20.0 * noise1(t * 2.0, 1.0)) if tag == 'leo_in' else 0.0
    setE(fire_m, 7.0 + 3.0 * noise1(t * 2.5, 2.0))
    BED_LIGHT.energy = (45.0 * (1 - black)) if tag in ('leo_bed', 'out') and 31.0 <= t < 44.0 else 0.0
    inside_c = tag in ('central_in',) or (tag == 'out' and 50.4 <= t < 52.0)
    for L in SHAFT_LIGHTS:
        L.energy = 900.0 if inside_c else 0.0
    for L in CDOOR_LIGHTS:
        L.energy = 60.0 if inside_c else 0.0
    sm_on = tag == 'summit'
    pul = 0.5 + 0.5 * math.sin(2 * math.pi * 1.7 * (t - BLACK_T) - math.pi / 2)
    SUM_LIGHT.energy = (480.0 * (1 - black) + 160.0 * black * pul ** 2) if (sm_on or t >= BLACK_T) else 0.0
    SUM_LIGHT.color = (0.75, 0.85, 1.0) if t < BLACK_T else (1.0, 0.75, 0.3)
    bpy.data.objects['sum_light'].location = (C.x + TABLE_C.x, C.y + TABLE_C.y, SUM_Z0 + 3.2) if t < BLACK_T else \
        (C.x, C.y - 4.5, SUM_Z0 + 2.2)
    SUM_FILL.energy = 140.0 * (1 - black) if sm_on else 0.0
    setE(mini_glow, (6.0 + 2.0 * math.sin(t * 3.0)) * (1 - black) + 6.0 * black * (0.5 + 0.5 * math.sin(t * 10.7)))
    setE(magic_m, 2.0)
    setE(door_glow, 5.0 + 2.5 * math.sin(t * 4.3))
    # neige
    for ob in FLAKES:
        ob.hide_render = tag != 'out'
    # exposition
    SC.view_settings.exposure = {'out': lerp(-0.5, 0.35, nk), 'leo_in': 0.3, 'leo_bed': 0.5,
                                 'central_in': 0.45, 'summit': 0.55}[tag] - 0.35 * black * (tag == 'out')

def place_flakes(t, camloc):
    T = FLAKE_T
    fall = (t * 1.25) % T
    drift = Vector((0.8 * math.sin(t * 0.35), 0.5 * math.cos(t * 0.27), 0))
    base = Vector((math.floor(camloc.x / T) * T, math.floor(camloc.y / T) * T, math.floor(camloc.z / T) * T))
    i = 0
    for gx in (-1, 0, 1):
        for gy in (-1, 0, 1):
            for gz in (-1, 0, 1):
                FLAKES[i].location = base + Vector((gx * T, gy * T, gz * T - fall)) + drift
                i += 1

# ================================================================= CAMÉRA
cam_data = bpy.data.cameras.new('Cam')
cam_data.sensor_fit = 'VERTICAL'
cam_data.sensor_height = 36.0
cam_data.clip_start = 0.05
cam_data.clip_end = 3000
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

LEO_WIN_AX_W = Vector((LEO_WIN_AX.x * math.cos(LEO_HEAD) - LEO_WIN_AX.y * math.sin(LEO_HEAD),
                       LEO_WIN_AX.x * math.sin(LEO_HEAD) + LEO_WIN_AX.y * math.cos(LEO_HEAD), LEO_WIN_AX.z))
LEO_WIN_OUT_W = LW(LEO_WIN_OUT.x, LEO_WIN_OUT.y, LEO_WIN_OUT.z)

def shot(t):
    """(position, cible, focale, tremblement, f-stop DOF ou None, ambiance)"""
    # ---------------- S1 : plongée sur la ville des sapins
    if t < 4.6:
        u = sm5(t / 4.6)
        loc = vlerp((-26, -150, 95), (-3.0, -44, 7.5), u)
        tgt = vlerp((0, 20, 12), (1.5, -24, 6.0), u)
        return loc, tgt, lerp(22, 26, u), 0.0, None, 'out'
    if t < 6.9:
        u = sm5((t - 4.6) / 2.3)
        loc = vlerp((-1.2, -47.5, 1.5), (-0.6, -39.0, 1.9), u)
        tgt = vlerp((1.5, -24.0, 4.5), (2.2, -18.0, 5.5), u)
        return loc, tgt, 22, 0.0, None, 'out'
    if t < 9.0:
        u = sm5((t - 6.9) / 2.1)
        loc = vlerp((2.4, -21.6, 1.15), (3.6, -20.8, 1.3), u)
        tgt = vlerp((5.6, -16.4, 1.6), (8.0, -17.8, 1.8), u)
        return loc, tgt, 24, 0.0, None, 'out'
    # ---------------- S2 : l'intérieur du sapin
    if t < 12.4:
        u = sm5((t - 9.0) / 3.4)
        loc = LW(lerp(2.45, 2.2, u), lerp(-0.25, -0.55, u), lerp(2.3, 2.1, u))
        tgt = LW(lerp(-1.4, -1.2, u), lerp(-0.7, -1.2, u), 0.75)
        return loc, tgt, 17, 0.0, None, 'leo_in'
    if t < 15.4:
        u = sm5((t - 12.4) / 3.0)
        loc = LW(lerp(0.45, 0.35, u), lerp(-0.55, -0.75, u), lerp(2.75, 2.55, u))
        tgt = head_of('leo', t, -0.25)
        tgt = Vector((tgt.x, tgt.y, min(tgt.z, LW(0, 0, 2.2).z)))   # ne pas viser sous le plancher de la chambre
        return loc, tgt, 18, 0.0, None, 'leo_in'
    if t < 18.0:
        u = sm5((t - 15.4) / 2.6)
        loc = LW(lerp(-1.45, -1.5, u), lerp(1.3, 1.1, u), 2.35)
        tgt = LW(-0.5, lerp(-2.35, -2.2, u), 1.05)
        return loc, tgt, lerp(20, 24, u), 0.0, None, 'leo_in'
    if t < 20.0:
        u = sm5((t - 18.0) / 2.0)
        loc = vlerp((4.0, -22.2, 1.0), (3.2, -21.4, 1.1), u)
        tgt = head_of('leo', t).lerp(Vector((8.0, -18.0, 1.4)), 0.35 * (1 - u))
        return loc, tgt, 24, 0.0, None, 'out'
    # ---------------- S3 : le sapin interdit
    if t < 24.2:
        u = sm5((t - 20.0) / 4.2)
        loc = behind_of('leo', t, 3.4, 0.5, lerp(-0.35, -0.55, u))
        tgt = head_of('leo', t) + Vector((0, 5, 1.5)).lerp(Vector((0, 22, 24)), sm5((t - 20.6) / 3.0))
        return loc, tgt, lerp(22, 19, u), 0.0, None, 'out'
    if t < 27.4:
        u = sm5((t - 24.2) / 3.2)
        loc = vlerp((-0.9, 22.2, 1.2), (-0.7, 22.8, 1.25), u)
        tgt = vlerp((-0.1, 26.1, 1.3), (-0.3, 26.1, 1.35), u)
        return loc, tgt, 26, 0.0, None, 'out'
    if t < 31.0:
        u = sm5((t - 27.4) / 3.6)
        loc = vlerp((2.0, 21.4, 0.45), (1.6, 22.2, 0.55), u)
        tgt = vlerp((0.4, 45.0, 16.0), (0.0, 52.0, 58.0), u)
        return loc, tgt, lerp(20, 18, u), 0.0, None, 'out'
    # ---------------- S4 : la nuit, le mystère
    if t < 34.4:
        u = sm5((t - 31.0) / 3.4)
        loc = LEO_WIN_OUT_W + LEO_WIN_AX_W * lerp(17.0, 6.5, u) + Vector((0, 0, lerp(-3.0, -1.0, u)))
        tgt = LEO_WIN_OUT_W + Vector((0, 0, lerp(-1.5, 0.0, u)))
        return loc, tgt, lerp(26, 30, u), 0.0, None, 'out'
    if t < 37.2:
        u = sm5((t - 34.4) / 2.8)
        hd = head_of('leo', t)
        ah = Vector((LEO_WIN_AX_W.x, LEO_WIN_AX_W.y, 0)).normalized()
        sd = Vector((-ah.y, ah.x, 0))
        loc = hd - ah * lerp(1.25, 1.1, u) + sd * lerp(0.75, 0.65, u) + Vector((0, 0, 0.1))
        tgt = hd + ah * 0.6 + Vector((0, 0, 0.25))
        return loc, tgt, 20, 0.0, None, 'leo_bed'
    if t < 40.6:
        u = sm5((t - 37.2) / 3.4)
        loc = LEO_WIN_OUT_W + LEO_WIN_AX_W * 0.8
        tgt = vlerp((C.x, C.y - 6, 52.0), (C.x, C.y - 6, 50.0), u)
        return loc, tgt, lerp(72, 92, u), 0.0, None, 'out'
    if t < 44.0:
        u = sm5((t - 40.6) / 3.4)
        hd = head_of('leo', t)
        loc = LEO_WIN_OUT_W + LEO_WIN_AX_W * lerp(0.9, 0.3, u)
        return loc, hd, lerp(26, 34, u), 0.0, None, 'out'
    # ---------------- S5 : l'ascension
    if t < 46.8:
        u = sm5((t - 44.0) / 2.8)
        loc = vlerp((5.6, -21.4, 0.6), (5.2, -20.8, 0.7), u)
        tgt = head_of('leo', t, -0.2)
        return loc, tgt, 22, 0.0, None, 'out'
    if t < 50.3:
        u = sm5((t - 46.8) / 3.5)
        loc = behind_of('leo', t, lerp(3.2, 3.8, u), 0.4, lerp(-0.4, -0.6, u))
        tgt = head_of('leo', t) + Vector((0, 6, lerp(2.0, 8.0, u)))
        return loc, tgt, 21, 0.25, None, 'out'
    if t < 51.8:
        u = sm5((t - 50.3) / 1.5)
        loc = vlerp((2.9, 39.0, 1.1), (2.6, 39.4, 1.2), u)
        tgt = vlerp((-0.1, 42.3, 1.5), (-0.2, 42.8, 1.6), u)
        return loc, tgt, 22, 0.0, None, 'out'
    if t < 54.2:
        u = sm5((t - 51.8) / 2.4)
        loc = CW(lerp(-4.4, -4.2, u), lerp(-3.4, -3.0, u), lerp(1.0, 1.4, u))
        tgt = CW(0.6, 0.6, lerp(7.0, 12.0, u)).lerp(head_of('leo', t), 0.6)
        return loc, tgt, 16, 0.0, None, 'central_in'
    if t < 57.0:
        u = sm5((t - 54.2) / 2.8)
        st = cstate('leo', t)
        a = math.atan2(st['pos'].y - C.y, st['pos'].x - C.x) - 0.95
        loc = CW(5.7 * math.cos(a), 5.7 * math.sin(a), st['pos'].z + 1.6)
        return loc, head_of('leo', t, -0.15), 19, 0.0, None, 'central_in'
    # ---------------- S6 : la révélation
    if t < 60.6:
        u = sm5((t - 57.0) / 3.6)
        loc = CW(lerp(-3.2, -3.6, u), lerp(-4.2, -4.6, u), lerp(37.9, 38.3, u))
        tgt = CW(lerp(1.6, 0.6, u), lerp(1.8, 0.8, u), lerp(36.8, 37.2, u))
        return loc, tgt, 17, 0.0, None, 'summit'
    if t < 63.9:
        u = sm5((t - 60.6) / 3.3)
        loc = CW(lerp(0.5, 0.2, u), lerp(-3.9, -3.3, u), lerp(37.35, 37.45, u))
        tgt = CW(lerp(0.0, -0.5, u), lerp(1.0, 1.6, u), lerp(37.1, 37.6, u))
        return loc, tgt, 19, 0.0, None, 'summit'
    if t < 67.8:
        u = sm5((t - 63.9) / 3.9)
        hd = head_of('leo', t)
        gh = gardien_pos(t) + Vector((0, 0, 2.15))
        dvec = (gh - hd)
        dvec.z = 0
        dvec.normalize()
        side = Vector((dvec.y, -dvec.x, 0))
        loc = hd - dvec * lerp(1.5, 1.3, u) + side * 0.9 + Vector((0, 0, 0.05))
        return loc, gh + Vector((0, 0, -0.45)), lerp(20, 23, u), 0.0, None, 'summit'
    if t < 70.0:
        u = sm5((t - 67.8) / 0.5)
        hd = head_of('leo', t)
        f = fwd(cstate('leo', t)['heading'])
        loc = hd + f * 1.3 + Vector((0, 0, 0.05))
        return loc, hd + Vector((0, 0, -0.05)), lerp(24, 52, u), 0.0, None, 'summit'
    # ---------------- S7 : le rebondissement
    if t < 73.8:
        u = sm5((t - 70.0) / 3.8)
        loc = CW(lerp(-3.7, -3.45, u), lerp(-1.7, -1.4, u), 37.5)
        return loc, CW(-0.65, 1.5, 37.45), lerp(21, 24, u), 0.0, None, 'summit'
    if t < 76.4:
        u = sm5((t - 73.8) / 2.6)
        loc = CW(lerp(0.2, 0.5, u), lerp(-6.6 - 6.2, -6.6 - 9.5, u), lerp(37.6, 38.3, u))
        tgt = head_of('leo', t)
        return loc, tgt, lerp(46, 36, u), 0.0, None, 'out'
    u = sm5((t - 76.4) / 3.6)
    loc = CW(lerp(0.0, 0.0, u), lerp(-19.0, -28.0, u), lerp(42.0, 58.0, u))
    tgt = vlerp((0.0, -20.0, 8.0), (0.0, -24.0, 0.0), u)
    return loc, tgt, lerp(24, 22, u), sstep(BLACK_T + 2.0, BLACK_T + 2.5, t) * 0.25, None, 'out'

def set_cam(t):
    loc, tgt, lens, shk, fstop, tag = shot(t)
    loc, tgt = Vector(loc), Vector(tgt)
    if shk > 0:
        loc = loc + Vector((noise1(t * 1.7, 1) * 0.25, noise1(t * 1.5, 2) * 0.2, noise1(t * 1.9, 3) * 0.2)) * shk
        tgt = tgt + Vector((noise1(t * 1.3, 4), noise1(t * 1.1, 5), noise1(t * 1.6, 6))) * shk * 0.6
    loc = loc + Vector((math.sin(t * 0.9) * 0.015, 0, math.sin(t * 1.3) * 0.015))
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
    return loc, tag

def update(t):
    _STATE.clear()
    camloc, tag = set_cam(t)
    set_env(t, tag)
    place_flakes(t, camloc)
    set_gardien(t)
    info = {}
    for cid in CHARS:
        info[cid] = set_char(cid, t)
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
                    data['steps'].append([round(t, 3), cid, round(dcam, 2), bool(inf['run']), bool(inf.get('climb'))])
            prev[cid] = ph
    with open(out, 'w') as fh:
        json.dump(data, fh)
    print('DUMP OK', len(data['steps']))
elif MODE == 'save':
    update(float(argv[2]) if len(argv) > 2 else 20.0)
    bpy.ops.wm.save_as_mainfile(filepath=argv[1])
elif MODE == 'probe':
    t = float(argv[1])
    update(t)
    bpy.context.view_layer.update()
    cl = cam.matrix_world.translation
    for ob in bpy.data.objects:
        if ob.type not in ('MESH', 'FONT') or ob.hide_render:
            continue
        bb = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
        ctr = sum(bb, Vector()) / 8
        size = max((bb[i] - bb[0]).length for i in range(8))
        mats = [s.material.name for s in ob.material_slots if s.material]
        if size > 3 and any(m in ('woodfloor', 'bark', 'planks', 'shaftwall', 'wallpaper') for m in mats):
            print('OBJ', ob.name, tuple(round(v, 1) for v in ctr), round(size, 1), mats[:4])
