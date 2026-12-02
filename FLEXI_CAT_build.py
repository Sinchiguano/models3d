"""Build a print-in-place articulated ("flexi") cat, from GATO.png.

Usage: blender -b --python FLEXI_CAT_build.py -- [NAME [LENGTH]]
Default: GATO_ARTICULADO, about 200 mm long. Env CLEAR = horizontal joint clearance (default 0.7 mm).

How it moves
- Head, neck, 3 body segments, 5 tail segments, tail tip and 4 legs: 15 separate parts printed
  already linked, lying on their bellies. No supports, no assembly.
- Every joint is a vertical double-cone pin (bicone) on a short bar. The pin sits in a matching cavity
  inside the part in front of it (or inside the body for the legs). Cones are 45°, so both the pin and the
  cavity print without supports; the cavity's narrow top holds the pin in, so it can't pull out.
- Joints swing left/right ±THETA. The part behind a joint has a concave front (cup) around the pin
  axis and a V-shaped cut, so it never hits the part in front while turning.
- Clearance: CLEAR horizontally (0.7 mm, = 0.5 mm normal gap on the 45° cones), 0.6 mm vertically.
"""
import bpy, bmesh, sys, os, math
from mathutils import Vector
from mathutils.bvhtree import BVHTree

OUT = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
NAME = argv[0].upper() if argv else "GATO_ARTICULADO"
LENGTH = float(argv[1]) if len(argv) >= 2 else 200.0
C = float(os.environ.get("CLEAR", 0.7))   # horizontal clearance
CV = 0.6                                   # vertical clearance above bars / pins
GAP = 0.8                                  # gap between neighbouring parts
THETA, THETA_LEG = math.radians(22), math.radians(25)
SEG = 48

# Spine profile: (distance behind the head pivot, width, height) in mm
PROFILE = [(-15, 22, 21), (0, 23, 21), (14, 26, 23), (30, 30, 25), (60, 31, 25), (85, 29, 24),
           (100, 22, 19), (120, 17, 15), (150, 13, 12), (190, 12, 11)]
# part name, wanted length (pivot to pivot), legs?
PARTS = [("neck", 18, False), ("chest", 23, True), ("belly", 19, False), ("hip", 23, True),
         ("tail1", 14, False), ("tail2", 13, False), ("tail3", 12, False), ("tail4", 12, False),
         ("tail5", 11, False)]
HEAD_FRONT = 30.5      # head front ahead of the first pivot (incl. nose)
TIP_LEN = 15.0         # tail tip behind the last pivot
LEG_PITCH = 24.0       # min length of the parts that carry legs (room for 3 sockets)


def clean():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = 'METRIC'
    s.unit_settings.scale_length = 0.001
    s.unit_settings.length_unit = 'MILLIMETERS'


def prof(s):
    """Width and height of the spine at distance s behind the head pivot."""
    if s <= PROFILE[0][0]:
        return PROFILE[0][1:]
    for (s0, w0, h0), (s1, w1, h1) in zip(PROFILE, PROFILE[1:]):
        if s <= s1:
            t = (s - s0) / (s1 - s0); t = t * t * (3 - 2 * t)
            return w0 + (w1 - w0) * t, h0 + (h1 - h0) * t
    return PROFILE[-1][1:]


def mesh_obj(name, bm):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob


def loft(name, rings):
    bm = bmesh.new()
    vr = [[bm.verts.new(p) for p in ring] for ring in rings]
    n = len(rings[0])
    for a, b in zip(vr, vr[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(vr[0])))
    bm.faces.new(vr[-1])
    return mesh_obj(name, bm)


def circle(cx, cy, r, z, n=SEG):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


def prism(name, pts2d, z0, z1):
    return loft(name, [[(x, y, z0) for x, y in pts2d], [(x, y, z1) for x, y in pts2d]])


def cyl(name, cx, cy, r, z0=-5, z1=80):
    return loft(name, [circle(cx, cy, r, z0, 64), circle(cx, cy, r, z1, 64)])


def revolve(name, cx, cy, profile):
    """Solid of revolution around a vertical axis; profile = [(r, z), ...] bottom to top."""
    return loft(name, [circle(cx, cy, r, z) for r, z in profile])


def ellipsoid(name, c, r, u=48, v=24):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=1.0)
    for vt in bm.verts:
        vt.co = Vector((c[0] + vt.co.x * r[0], c[1] + vt.co.y * r[1], c[2] + vt.co.z * r[2]))
    return mesh_obj(name, bm)


def box(name, x0, x1, y0, y1, z0, z1):
    return prism(name, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)


def rot_box(name, cx, cy, ang, u0, u1, v0, v1, z0, z1):
    """Box in a frame rotated by ang around (cx, cy): u along the angle, v across."""
    ca, sa = math.cos(ang), math.sin(ang)
    pts = [(cx + u * ca - v * sa, cy + u * sa + v * ca) for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]
    return prism(name, pts, z0, z1)


def hull(pts):
    pts = sorted(set(pts))
    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(reversed(pts))


def boolean(target, tool, op, keep=False):
    m = target.modifiers.new("b", 'BOOLEAN'); m.operation = op; m.object = tool
    m.solver = 'MANIFOLD' if 'MANIFOLD' in m.bl_rna.properties['solver'].enum_items.keys() else 'EXACT'
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=m.name)
    if not keep:
        bpy.data.objects.remove(tool)


def tube(name, x_front, x_rear, p0x):
    """Spine body between two x positions: flat-bottomed ellipse cross-section that follows PROFILE."""
    rings, n = [], max(2, int(abs(x_front - x_rear)) + 1)
    for i in range(n + 1):
        x = x_front + (x_rear - x_front) * i / n
        w, h = prof(p0x - x)
        a, b = w / 2, h / 1.6
        zc = 0.6 * b
        rings.append([(x, a * math.cos(t), max(0.0, zc + b * math.sin(t)))
                      for t in (2 * math.pi * k / SEG for k in range(SEG))])
    return loft(name, rings)


# ---------------------------------------------------------------- joints
class Joint:
    """Pivot (px, py); `out` = unit vector from the pivot towards the moving part (the one with the pin)."""

    def __init__(self, px, py, out, w, theta, k0=None):
        self.px, self.py, self.out, self.theta = px, py, out, theta
        self.wb = max(2.8, 0.14 * w)                  # bar width
        self.zb = max(2.8, 0.14 * w)                  # bar height (from the bed)
        self.r0 = self.wb / 2                         # pin waist radius
        self.R = max(self.r0 + 1.3, 0.16 * w)         # pin max radius (bicone)
        self.z2 = self.zb + (self.R - self.r0)
        self.z3 = self.z2 + (self.R - self.r0)
        self.rc = self.R + C                          # cavity max radius
        self.rho = max(0.37 * w, self.rc + 1.6)       # radius of the nose around the pivot (spine)
        self.k0 = GAP if k0 is None else k0
        self.ang = math.atan2(out[1], out[0])

    def pin(self, bar_len):
        p = revolve("pin", self.px, self.py, [(self.r0, 0), (self.r0, self.zb), (self.R, self.z2), (self.r0, self.z3)])
        bar = rot_box("bar", self.px, self.py, self.ang, 0, bar_len, -self.wb / 2, self.wb / 2, 0, self.zb)
        boolean(p, bar, 'UNION')
        return p

    def cavity(self):
        c = revolve("cav", self.px, self.py, [(self.r0 + C, -1), (self.r0 + C, self.zb), (self.R + C, self.z2),
                                              (self.r0 + C, self.z3), (self.r0 + C, self.z3 + CV)])
        pts = []
        steps = 8
        for i in range(-steps, steps + 1):
            a = self.ang + self.theta * i / steps
            ca, sa = math.cos(a), math.sin(a)
            for u, v in ((-self.r0 - C, -self.wb / 2 - C), (-self.r0 - C, self.wb / 2 + C),
                         (self.rho + 40, -self.wb / 2 - C), (self.rho + 40, self.wb / 2 + C)):
                pts.append((round(self.px + u * ca - v * sa, 4), round(self.py + u * sa + v * ca, 4)))
        fan = prism("fan", hull(pts), -1, self.zb + CV)
        boolean(c, fan, 'UNION')
        return c

    def v_cut(self, part):
        """Remove from the moving part everything that could hit the fixed part while it turns."""
        for s in (-1, 1):
            b = rot_box("vcut", self.px, self.py, self.ang + s * self.theta, -300, self.k0, -300, 300, -10, 100)
            boolean(part, b, 'DIFFERENCE')


def rear_clip(part, j):
    """Fixed part behind its pivot: keep only the round nose (radius rho) around the pivot."""
    t = box("clip", j.px - 300, j.px, -300, 300, -10, 100)
    boolean(t, cyl("nose", j.px, j.py, j.rho, -20, 120), 'DIFFERENCE')
    boolean(part, t, 'DIFFERENCE')


def front_cut(part, j):
    boolean(part, cyl("cup", j.px, j.py, j.rho + GAP), 'DIFFERENCE')
    j.v_cut(part)


def cut_bottom(part):
    boolean(part, box("bot", -400, 400, -400, 400, -50, 0), 'DIFFERENCE')


def surface_hit(ob, origin, direction):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    tree = BVHTree.FromBMesh(bm); bm.free()
    hit = tree.ray_cast(Vector(origin), Vector(direction))
    return hit[0]


def engrave(ob, pts, axis, depth=0.7, width=0.9):
    """Cut a groove along a polyline on the surface. axis 'x': pts are (y, z), seen from the front (+X);
    axis 'z': pts are (x, y), seen from above."""
    def hit(p):
        if axis == 'x':
            h = surface_hit(ob, (500, p[0], p[1]), (-1, 0, 0)); return h and h.x
        h = surface_hit(ob, (p[0], p[1], 500), (0, 0, -1)); return h and h.z
    hs = [hit(p) for p in pts]
    for (p, hp), (q, hq) in zip(zip(pts, hs), zip(pts[1:], hs[1:])):
        if hp is None or hq is None:
            continue
        du, dv = q[0] - p[0], q[1] - p[1]
        L = math.hypot(du, dv); a = math.atan2(dv, du)
        lo = min(hp, hq) - depth
        if axis == 'z':
            t = rot_box("grv", p[0], p[1], a, -width / 2, L + width / 2, -width / 2, width / 2, lo, lo + 30)
        else:  # groove on a front face: build in (y, z) then map to x
            ca, sa = math.cos(a), math.sin(a)
            quad = [(p[0] + u * ca - v * sa, p[1] + u * sa + v * ca)
                    for u, v in ((-width / 2, -width / 2), (L + width / 2, -width / 2),
                                 (L + width / 2, width / 2), (-width / 2, width / 2))]
            t = loft("grv", [[(lo, y, z) for y, z in quad], [(lo + 30, y, z) for y, z in quad]])
        boolean(ob, t, 'DIFFERENCE')


# ---------------------------------------------------------------- layout
clean()
def layout(scale):
    """Pivot distances behind the head pivot. Each part must hold its rear socket behind its front cup:
    pitch >= nose radius of the front joint + gap + cavity radius + 1.6 mm wall."""
    ss = [0.0]
    for _, p, legs in PARTS:
        jf = Joint(0, 0, (-1, 0), prof(ss[-1])[0], THETA)
        s = ss[-1] + max(p * scale, LEG_PITCH if legs else 0)
        for _ in range(5):   # the rear joint size depends on where it ends up
            jr = Joint(0, 0, (-1, 0), prof(s)[0], THETA)
            s = max(s, ss[-1] + jf.rho + GAP + jr.rc + 1.6)
        ss.append(s)
    return ss


scale = 1.0
for _ in range(20):          # fit the total length
    pivots_s = layout(scale)
    scale *= (LENGTH - HEAD_FRONT - TIP_LEN) / pivots_s[-1]
pivots_s = layout(scale)
x_head_front = LENGTH / 2
P0X = x_head_front - HEAD_FRONT
px = [P0X - s for s in pivots_s]                  # pivot x positions, head first
joints = [Joint(x, 0, (-1, 0), prof(P0X - x)[0], THETA) for x in px]

parts = []

# head: spine stub + head shapes, socket for joint 0
j0 = joints[0]
cx = P0X + 11
head = tube("head", P0X + 12, P0X - j0.rho - 1, P0X)
skull = ellipsoid("skull", (cx, 0, 16), (19, 23, 17)); boolean(head, skull, 'UNION')
for s in (1, -1):
    boolean(head, ellipsoid("cheek", (cx + 12.5, s * 5.0, 10.5), (7, 7.5, 6.2)), 'UNION')
    # ear: rounded triangle base -> tip, tilted outwards
    rings = []
    for t, (rx, ry) in zip((0, 0.55, 1.0), ((5.0, 8.0), (3.2, 4.8), (0.6, 0.6))):
        z = 24 + 21 * t
        ex, ey = cx - 3 - 1.5 * t, s * (12 + 5 * t)
        rings.append([(ex + rx * math.cos(a) * (1 - 0.25 * math.sin(a)), ey + ry * math.sin(a), z)
                      for a in (2 * math.pi * k / 32 for k in range(32))])
    ear = loft("ear", rings)
    inner = []
    for t, (rx, ry) in zip((0.35, 0.6, 0.9), ((2.6, 4.6), (1.9, 3.0), (0.6, 0.8))):
        z = 24 + 21 * t
        ex, ey = cx - 3 - 1.5 * t + 2.6, s * (12 + 5 * t)
        inner.append([(ex + rx * math.cos(a), ey + ry * math.sin(a), z) for a in (2 * math.pi * k / 32 for k in range(32))])
    boolean(ear, loft("inner", inner), 'DIFFERENCE')
    boolean(head, ear, 'UNION')
# nose
boolean(head, ellipsoid("nose", (cx + 19.6, 0, 14.2), (2.2, 3.0, 2.0)), 'UNION')
# eyes: domes with a pupil dimple
for s in (1, -1):
    ey, ez = s * 9.5, 19.5
    sx = cx + 19 * math.sqrt(max(0.0, 1 - (ey / 23) ** 2 - ((ez - 16) / 17) ** 2))
    ecx = sx - 3.2
    boolean(head, ellipsoid("eye", (ecx, ey, ez), (5.5, 5.5, 6.0)), 'UNION')
    boolean(head, ellipsoid("pupil", (ecx + 5.5 + 1.6, ey, ez - 0.5), (2.4, 2.8, 3.4)), 'DIFFERENCE')
# mouth, whiskers (grooves on the face), forehead stripes
engrave(head, [(0, 12.4), (0, 10.4)], 'x')
engrave(head, [(-4.2, 11.0), (-2.2, 9.6), (0, 10.4), (2.2, 9.6), (4.2, 11.0)], 'x')
for s in (1, -1):
    engrave(head, [(s * 8.5, 12.4), (s * 15.0, 13.6)], 'x')
    engrave(head, [(s * 8.8, 10.4), (s * 15.5, 9.9)], 'x')
    engrave(head, [(s * 8.5, 8.4), (s * 14.5, 6.6)], 'x')
for y in (-5.5, 0, 5.5):
    engrave(head, [(cx + 2, y), (cx - 6, y * 1.15)], 'z', depth=0.8, width=1.4)
rear_clip(head, j0)
boolean(head, j0.cavity(), 'DIFFERENCE')
cut_bottom(head)
parts.append(head)

# spine parts
leg_joints = []
for i, (pname, _, legs) in enumerate(PARTS):
    jf, jr = joints[i], joints[i + 1]
    part = tube(pname, jf.px, jr.px - jr.rho - 1, P0X)
    rear_clip(part, jr)
    front_cut(part, jf)
    boolean(part, jf.pin(jf.rho + GAP + 3.0), 'UNION')
    boolean(part, jr.cavity(), 'DIFFERENCE')
    if legs:
        maxw = max(w for _, w, _ in PROFILE)
        def margin(x):   # room left around the leg socket (cavity radius + 1.2 mm wall)
            yl = prof(P0X - x)[0] / 2 - 6.5
            rc = Joint(x, yl, (0, 1), 21, THETA_LEG).rc + 1.2
            return min(math.hypot(x - jr.px, yl) - jr.rc - rc, math.hypot(jf.px - x, yl) - jf.rho - GAP - rc)
        lx = max((jr.px + (jf.px - jr.px) * k / 100 for k in range(101)), key=margin)
        assert margin(lx) >= 0, f"{pname}: no room for the leg socket ({margin(lx):.1f} mm)"
        w, _ = prof(P0X - lx)
        yl = w / 2 - 6.5
        for s in (1, -1):
            lj = Joint(lx, s * yl, (0, s), 21, THETA_LEG, k0=maxw / 2 - yl + GAP)
            boolean(part, lj.cavity(), 'DIFFERENCE')
            leg_joints.append((pname, s, lj))
    # top stripes (tabby marks)
    if not pname.startswith("tail") or pname in ("tail1", "tail3", "tail5"):
        xm = (jf.px - jf.rho + jr.px) / 2
        w, _ = prof(P0X - xm)
        ys = [w * 0.28 * (k / 3 - 1) for k in range(7)]
        engrave(part, [(xm + 1.2 * abs(y) / (w * 0.28) - 0.6, y) for y in ys], 'z', depth=0.8, width=1.4)
    cut_bottom(part)
    parts.append(part)

# tail tip
jl = joints[-1]
w, h = prof(P0X - jl.px)
tip = tube("tail_tip", jl.px, jl.px - TIP_LEN + 6, P0X)
boolean(tip, ellipsoid("tipball", (jl.px - TIP_LEN + 6.5, 0, h * 0.42), (7.0, w / 2 + 0.3, h * 0.55)), 'UNION')
front_cut(tip, jl)
boolean(tip, jl.pin(jl.rho + GAP + 3.0), 'UNION')
cut_bottom(tip)
parts.append(tip)

# legs: thigh + paw with toes, pin into the body flank
for pname, s, lj in leg_joints:
    front = pname == "chest"
    base = lj.py + s * lj.k0
    leg = ellipsoid("thigh", (lj.px, base + s * 8.5, 6.0), (6.8, 10.5, 7.2))
    paw_x = lj.px + (6.0 if front else 4.0)
    paw_y = base + s * 18.5
    boolean(leg, ellipsoid("paw", (paw_x, paw_y, 3.8), (10.0, 7.6, 6.0)), 'UNION')
    for o in (-4.2, 0, 4.2):
        boolean(leg, ellipsoid("toe", (paw_x + 8.3, paw_y + o, 3.6), (2.9, 2.5, 3.2)), 'UNION')
    lj.v_cut(leg)
    boolean(leg, lj.pin(lj.k0 + 4.0), 'UNION')
    cut_bottom(leg)
    leg.name = f"leg_{'front' if front else 'rear'}_{'L' if s > 0 else 'R'}"
    parts.append(leg)

# ---------------------------------------------------------------- checks, material, export
def tree(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data); t = BVHTree.FromBMesh(bm); bm.free(); return t

trees = [tree(p) for p in parts]
clashes = [(a.name, b.name) for i, a in enumerate(parts) for k, b in enumerate(parts) if k > i
           and trees[i].overlap(trees[k])]
min_gap = 99.0
for i, a in enumerate(parts):           # closest distance between different parts (vertex sampling)
    for k, b in enumerate(parts):
        if k == i:
            continue
        for v in list(a.data.vertices)[::3]:
            loc, _, _, d = trees[k].find_nearest(v.co, 3.0)
            if loc is not None and d < min_gap:
                min_gap = d

mat = bpy.data.materials.new("Purple"); mat.use_nodes = True
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
bsdf.inputs[0].default_value = (0.32, 0.08, 0.55, 1); bsdf.inputs["Roughness"].default_value = 0.5
for p in parts:
    p.data.materials.clear(); p.data.materials.append(mat)
    for f in p.data.polygons:
        f.material_index = 0

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, NAME + ".blend"))
bpy.ops.object.select_all(action='DESELECT')
for p in parts:
    p.select_set(True)
stl = os.path.join(OUT, NAME + ".stl")
if hasattr(bpy.ops.wm, "stl_export"):
    bpy.ops.wm.stl_export(filepath=stl, export_selected_objects=True)
else:
    bpy.ops.export_mesh.stl(filepath=stl, use_selection=True)
pts = [p.matrix_world @ v.co for p in parts for v in p.data.vertices]
lo = Vector((min(q.x for q in pts), min(q.y for q in pts), min(q.z for q in pts)))
hi = Vector((max(q.x for q in pts), max(q.y for q in pts), max(q.z for q in pts)))
d = hi - lo
print(f"BUILT {NAME}: {d.x:.1f} x {d.y:.1f} x {d.z:.1f} mm, {len(parts)} parts, "
      f"pitch scale {scale:.2f}, min gap between parts {min_gap:.2f} mm, clashes: {clashes or 'none'}")
for j in joints[:2] + joints[-1:]:
    print(f"  joint at x={j.px:.1f}: pin R{j.R:.1f}/r{j.r0:.1f}, bar {j.wb:.1f}x{j.zb:.1f}, top z{j.z3:.1f}, nose r{j.rho:.1f}")
