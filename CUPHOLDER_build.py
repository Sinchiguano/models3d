"""Build a press-fit double cup holder insert for a car centre console.

Usage: blender -b --python CUPHOLDER_build.py -- [NAME [LENGTH WIDTH HEIGHT [CUP_D]]]
Default: VITARA_CUPHOLDER, 200 x 90 x 50 mm, two Ø76 mm cups (from
"Propuesta de portavasos Suzuki Vitara.png", Suzuki Vitara 2010 console).

- Rounded-rectangle block, R12 corners, 2 mm chamfer on the top edge, 1.5 mm lead-in chamfer at the bottom.
- Two cup pockets, FLOOR mm floor, 2 mm chamfer on the rim, small chamfer at the bottom.
- Raised diamond texture (anti-slip) on each pocket floor, 0.6 mm high.
- Vertical crush ribs on the sides (stand out RIB mm): they squash when pressed in, so the fit is tight
  even if the console opening is a bit off. Set RIB=0 to leave them out.
"""
import bpy, bmesh, sys, os, math

OUT = os.path.dirname(os.path.abspath(__file__))
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
NAME = argv[0].upper() if argv else "VITARA_CUPHOLDER"
L, W, H = (float(v) for v in argv[1:4]) if len(argv) >= 4 else (200.0, 90.0, 50.0)
CUP_D = float(argv[4]) if len(argv) >= 5 else 76.0
CORNER_R, TOP_CH, BOT_CH = 12.0, 2.0, 1.5
FLOOR, RIM_CH, POCKET_BOT_CH = 5.0, 2.0, 1.5
TEX_H, TEX_PITCH, TEX_SIZE = 0.6, 4.0, 2.4   # diamond bumps on the floor
RIB = float(os.environ.get("RIB", 0.5)); RIB_D = 3.0
SEG = 128


def clean():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = 'METRIC'
    s.unit_settings.scale_length = 0.001
    s.unit_settings.length_unit = 'MILLIMETERS'


def rrect(inset, z, n=16):
    """Points of the rounded rectangle outline, shrunk by inset, at height z."""
    hx, hy, r = L / 2 - CORNER_R, W / 2 - CORNER_R, CORNER_R - inset
    pts = []
    for cx, cy, a0 in [(hx, hy, 0), (-hx, hy, 90), (-hx, -hy, 180), (hx, -hy, 270)]:
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a), z))
    return pts


def loft(name, rings):
    """Closed solid through a list of rings with the same point count (bottom to top)."""
    bm = bmesh.new()
    vr = [[bm.verts.new(p) for p in ring] for ring in rings]
    n = len(rings[0])
    for a, b in zip(vr, vr[1:]):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(list(reversed(vr[0])))
    bm.faces.new(vr[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    return ob


def circle(cx, cy, r, z, n=SEG):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


def boolean(target, tool, op):
    m = target.modifiers.new("b", 'BOOLEAN'); m.operation = op; m.object = tool
    m.solver = 'MANIFOLD' if 'MANIFOLD' in m.bl_rna.properties['solver'].enum_items.keys() else 'EXACT'
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.data.objects.remove(tool)


clean()
body = loft("Body", [rrect(BOT_CH, 0), rrect(0, BOT_CH), rrect(0, H - TOP_CH), rrect(TOP_CH, H)])

# crush ribs: half-round vertical ribs on the straight parts of the sides
if RIB > 0:
    zr0, zr1 = BOT_CH + 4, H - TOP_CH - 4
    spots = [(x, s * (W / 2 + RIB - RIB_D / 2)) for x in (-0.35 * L, -0.12 * L, 0.12 * L, 0.35 * L) for s in (1, -1)]
    spots += [(s * (L / 2 + RIB - RIB_D / 2), 0) for s in (1, -1)]
    for x, y in spots:
        r = RIB_D / 2
        # bottom end tapered so the rib slides in
        rib = loft("Rib", [circle(x, y, 0.3, zr0, 24), circle(x, y, r, zr0 + 4, 24), circle(x, y, r, zr1, 24)])
        boolean(body, rib, 'UNION')

# cup pockets
r = CUP_D / 2
cups = [(-(L / 4 + 1), 0), (L / 4 + 1, 0)]
gap = cups[1][0] - cups[0][0] - CUP_D
assert gap >= 8 and W - CUP_D - 2 * RIM_CH >= 5, "walls too thin"
for cx, cy in cups:
    pocket = loft("Pocket", [circle(cx, cy, r - POCKET_BOT_CH, FLOOR), circle(cx, cy, r, FLOOR + POCKET_BOT_CH),
                             circle(cx, cy, r, H - RIM_CH), circle(cx, cy, r + RIM_CH, H),
                             circle(cx, cy, r + RIM_CH + 1, H + 1)])
    boolean(body, pocket, 'DIFFERENCE')

# anti-slip diamond texture on each floor: separate frustum bumps (they don't touch, so the mesh stays clean)
bm = bmesh.new()
s0, s1 = TEX_SIZE / 2, TEX_SIZE / 2 - TEX_H * 0.6       # 45° sides print without support
lim = r - POCKET_BOT_CH - 2.5
for cx, cy in cups:
    k = int(lim / TEX_PITCH) + 1
    for i in range(-k, k + 1):
        for j in range(-k, k + 1):
            x, y = i * TEX_PITCH, j * TEX_PITCH + (TEX_PITCH / 2 if i % 2 else 0)
            if math.hypot(x, y) + s0 > lim:
                continue
            rings = []
            for z, s in [(FLOOR - 0.2, s0), (FLOOR + TEX_H, s1)]:
                rings.append([bm.verts.new((cx + x + s * dx, cy + y + s * dy, z)) for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1))])
            a, b = rings
            for q in range(4):
                bm.faces.new((a[q], a[(q + 1) % 4], b[(q + 1) % 4], b[q]))
            bm.faces.new(list(reversed(a))); bm.faces.new(b)
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
me = bpy.data.meshes.new("Texture"); bm.to_mesh(me); bm.free()
tex = bpy.data.objects.new("Texture", me); bpy.context.collection.objects.link(tex)
boolean(body, tex, 'UNION')

body.name = NAME
mat = bpy.data.materials.new("Black"); mat.use_nodes = True
bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
bsdf.inputs[0].default_value = (0.05, 0.05, 0.055, 1); bsdf.inputs["Roughness"].default_value = 0.6
body.data.materials.clear()   # booleans leave an empty slot that the faces would use
body.data.materials.append(mat)
for p in body.data.polygons:
    p.material_index = 0

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, NAME + ".blend"))
bpy.ops.object.select_all(action='DESELECT'); body.select_set(True)
stl = os.path.join(OUT, NAME + ".stl")
if hasattr(bpy.ops.wm, "stl_export"):
    bpy.ops.wm.stl_export(filepath=stl, export_selected_objects=True)
else:
    bpy.ops.export_mesh.stl(filepath=stl, use_selection=True)
d = body.dimensions
print(f"BUILT {NAME}: {d.x:.1f} x {d.y:.1f} x {d.z:.1f} mm, {len(body.data.polygons)} faces, cup gap {gap:.1f} mm")
