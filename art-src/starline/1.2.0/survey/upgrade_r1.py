"""Rebuild the editable R1 scenes from the preserved v001 originals.

Run with Blender 4.3 in background mode and -- role (a or b).
The export step is separate and batches a disposable copy of each scene.
"""

import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent


def pbr(name, color, roughness, metalness, emission=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metalness
    if emission:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = emission
    return mat


def place(obj, name, material, parent):
    obj.name = name
    obj.data.materials.append(material)
    matrix = obj.matrix_world.copy()
    obj.parent = parent
    obj.matrix_world = matrix
    return obj


def block(name, where, size, material, parent, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=where)
    obj = bpy.context.object
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        edge = obj.modifiers.new("Soft machined edges", "BEVEL")
        edge.width, edge.segments = bevel, 1
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
        for modifier in list(obj.modifiers):
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    return place(obj, name, material, parent)


def pipe(name, start, end, radius, material, parent, vertices=8):
    start, end = Vector(start), Vector(end)
    vector = end - start
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=radius,
        depth=vector.length,
        location=(start + end) / 2,
    )
    obj = bpy.context.object
    obj.rotation_euler = vector.to_track_quat("Z", "Y").to_euler()
    return place(obj, name, material, parent)


def patina(role):
    """Pack a small original paint albedo. Preserve the v001 image on disk."""
    src = bpy.data.images.get("steel_painted_basecolor_256.png")
    if src is None:
        src = next(img for img in bpy.data.images if "steel_painted" in img.name)
    width, height = src.size
    rng = random.Random(17362 + ord(role))
    pixels = list(src.pixels[:])
    for y in range(height):
        streak = 0.985 + 0.022 * math.sin(y / height * math.tau)
        for x in range(width):
            i = (y * width + x) * 4
            flake = 0.06 if rng.random() < 0.018 else 0
            worn = (1 - abs(2 * (x / width) - 1)) * 0.042
            scale = streak + rng.uniform(-0.026, 0.014) + flake + worn
            tint = (0.99, 0.91, 0.78) if role == "a" else (0.74, 0.88, 0.94)
            for c in range(3):
                pixels[i + c] = min(max(pixels[i + c] * scale * tint[c], 0), 1)
    filename = "steel_painted_r1_basecolor_256.png"
    image = bpy.data.images.new(filename, width=width, height=height, alpha=False)
    image.pixels.foreach_set(pixels)
    image.filepath_raw = str(ROOT / role / filename)
    image.file_format = "PNG"
    image.save()
    image.pack()
    image.filepath = "//" + filename
    for mat in bpy.data.materials:
        if mat.use_nodes:
            for node in mat.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image == src:
                    node.image = image


def tune_materials():
    for name, roughness, metalness in (
        ("steel_painted", 0.58, 0.48),
        ("brass_salt", 0.31, 0.71),
        ("rail_iron", 0.27, 0.79),
        ("platform_slate", 0.48, 0.19),
        ("graphite", 0.82, 0.19),
        ("glass_frost", 0.29, 0.22),
        ("phosphor", 0.46, 0.08),
        ("sodium_lens", 0.37, 0.10),
    ):
        material = bpy.data.materials.get(name)
        if material is None:
            continue
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Roughness"].default_value = roughness
        shader.inputs["Metallic"].default_value = metalness
        if name in ("graphite", "platform_slate"):
            base = shader.inputs["Base Color"]
            if not base.is_linked:
                base.default_value = (
                    *(value * 0.63 for value in base.default_value[:3]),
                    1,
                )


def platform(env, distant, trim, brass, steel):
    amber = pbr("sodium_wash", (0.47, 0.19, 0.052), 0.42, 0.17, 0.7)
    stone = pbr("wet_grout", (0.041, 0.064, 0.082), 0.40, 0.15)
    seat = pbr("oiled_ash", (0.19, 0.077, 0.033), 0.62, 0.13)
    bpy.data.objects["bench.001"].data.materials[0] = seat
    for i in range(8):
        y = -0.6 + i * 2.6
        # Recessed seams, low rail glints and small fasteners share the distant batch.
        block(
            "Platform expansion seam",
            (-2.7, y, 0.085),
            (2.7, 0.018, 0.013),
            stone,
            distant,
        )
        for x in (-0.74, 0.74):
            for delta in (-0.12, 0.12):
                block(
                    "Fishplate clip",
                    (x + delta, y, 0.125),
                    (0.14, 0.26, 0.04),
                    trim,
                    distant,
                )
        if i < 6:
            block(
                "Reflected canopy strip",
                (-1.27, y + 0.7, 0.098),
                (0.045, 0.9, 0.008),
                amber,
                distant,
            )
            pipe(
                "Riveted canopy tension brace",
                (-3.95, y, 2.35),
                (-2.72, y, 3.43),
                0.042,
                steel,
                distant,
            )
    block(
        "Maintenance crate", (-3.66, -0.62, 0.28), (0.5, 0.52, 0.55), seat, env, 0.036
    )
    for y in (-0.82, -0.42):
        block("Crate bands", (-3.66, y, 0.57), (0.51, 0.045, 0.026), steel, env)
    gate = bpy.data.objects["echo_gate"]
    x, y, z = gate.matrix_world.translation
    for side in (-1, 1):
        pipe(
            "Gate spindle collar",
            (x, y + side * 0.108, z),
            (x, y + side * 0.155, z),
            0.139,
            brass,
            gate,
            16,
        )
    switch = bpy.data.objects["platform"]
    x, y, z = switch.matrix_world.translation
    for dx in (-0.17, 0.17):
        pipe(
            "Switch linkage",
            (x + dx, y - 0.23, z - 0.03),
            (x + dx, y + 0.24, z - 0.03),
            0.022,
            steel,
            switch,
        )


def cab(env, distant, trim, brass, steel):
    cyan = pbr("cab_cyan_lens", (0.045, 0.32, 0.34), 0.37, 0.25, 1.5)
    amber = pbr("cab_warning_lens", (0.6, 0.25, 0.035), 0.34, 0.18, 1.2)
    panel = bpy.data.objects["power_panel"]
    for side in (-1, 1):
        x = side * 1.64
        block("Beveled cab sill", (x, 0.37, 1.44), (0.12, 2, 0.10), trim, env, 0.021)
        pipe(
            "Curved cab grab rail upper run",
            (x, -0.59, 1.61),
            (x, 0.12, 1.94),
            0.032,
            steel,
            env,
            12,
        )
        pipe("Cab grab return", (x, 0.12, 1.94), (x, 0.35, 1.94), 0.031, steel, env, 12)
        pipe(
            "Cab grab lower socket",
            (x, -0.59, 1.61),
            (x, -0.52, 1.51),
            0.042,
            brass,
            env,
            12,
        )
        block(
            "Night light reflection",
            (side * 1.18, 0.36, 2.76),
            (0.07, 1.9, 0.025),
            cyan,
            env,
        )
        for y in (3.9, 8.4, 13.2, 17.3):
            block(
                "Tunnel signal lens",
                (side * 1.81, y, 1.86),
                (0.068, 0.16, 0.20),
                amber,
                distant,
                0.014,
            )
    for side in (-1, 1):
        x = side * 0.79
        for i in range(4):
            block(
                "Knurled switch housing",
                (x + (i - 1.5) * 0.102, -0.80, 1.60),
                (0.078, 0.14, 0.075),
                trim,
                panel,
                0.015,
            )
            pipe(
                "Raised switch button",
                (x + (i - 1.5) * 0.102, -0.8, 1.635),
                (x + (i - 1.5) * 0.102, -0.8, 1.66),
                0.025,
                amber if i == 0 else steel,
                panel,
                10,
            )
    # Recessed black control brow and corner screws give the screen a physical surround.
    block(
        "Instrument sun visor",
        (0.14, -0.22, 1.87),
        (0.99, 0.49, 0.065),
        trim,
        panel,
        0.022,
    )
    for x in (-0.33, 0.61):
        for z in (1.38, 1.79):
            pipe(
                "Bezel captive screw",
                (x, -0.74, z),
                (x, -0.77, z),
                0.019,
                brass,
                panel,
                10,
            )


def rebuild(role):
    bpy.ops.wm.open_mainfile(
        filepath=str(ROOT / role / f"starline_survey_{role}_v001.blend")
    )
    bpy.context.preferences.filepaths.save_version = 0
    tune_materials()
    patina(role)
    objects = bpy.data.objects
    environment = objects["env"]
    graphite = bpy.data.materials["graphite"]
    brass = bpy.data.materials["brass_salt"]
    steel = bpy.data.materials["rail_iron"]
    details = objects["distant_fittings"]
    if role == "a":
        platform(environment, details, graphite, brass, steel)
    else:
        cab(environment, details, graphite, brass, steel)
    bpy.ops.wm.save_as_mainfile(
        filepath=str(ROOT / role / f"starline_survey_{role}_v002.blend")
    )


if __name__ == "__main__":
    (role,) = sys.argv[sys.argv.index("--") + 1 :]
    if role not in ("a", "b"):
        raise ValueError("Role must be a or b.")
    rebuild(role)
