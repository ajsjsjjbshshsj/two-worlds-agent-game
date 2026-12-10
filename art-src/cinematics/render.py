"""Generate the four original, silent TwoWorlds cinematic scenes in Blender 4.3.2."""

import argparse
import math
from pathlib import Path
import random
import sys

import bpy
from mathutils import Vector

SHOTS = {
    "rail_join": (7, 119),
    "homecoming": (9, 206),
    "signal_lock": (7, 137),
    "guide_ship": (9, 158),
}


def material(name, color, roughness=0.5, metal=0.0, emission=0.0, detail=0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    if emission:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = emission
    if detail:
        links = mat.node_tree.links
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = detail
        noise.inputs["Detail"].default_value = 3.0
        coordinates = nodes.new("ShaderNodeTexCoord")
        links.new(coordinates.outputs["Object"], noise.inputs["Vector"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.27
        bump.inputs["Distance"].default_value = 0.13
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (*(c * 0.36 for c in color), 1)
        ramp.color_ramp.elements[1].color = (*(min(c * 1.6, 1) for c in color), 1)
        links.new(noise.outputs["Fac"], ramp.inputs[0])
        links.new(ramp.outputs[0], shader.inputs["Base Color"])
    return mat


def mesh(name, vertices, faces, mat):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    return obj


def box(name, position, size, mat, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=position)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel:
        edge = obj.modifiers.new("Machined edges", "BEVEL")
        edge.width = bevel
        edge.segments = 2
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def cylinder(name, position, top, bottom, height, mat, vertices=32):
    bpy.ops.mesh.primitive_cone_add(
        vertices=vertices, radius1=bottom, radius2=top, depth=height, location=position
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    for face in obj.data.polygons:
        face.use_smooth = len(face.vertices) == 4
    return obj


def tube(name, points, radius, mat):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.bevel_depth = radius
    curve.bevel_resolution = 1
    line = curve.splines.new("POLY")
    line.points.add(len(points) - 1)
    for point, coordinate in zip(line.points, points):
        point.co = (*coordinate, 1)
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    curve.materials.append(mat)
    return obj


def lamp(name, kind, position, color, watts, target=None, size=1):
    data = bpy.data.lights.new(name, kind)
    data.color, data.energy = color, watts
    if kind == "AREA":
        data.shape, data.size = "DISK", size
    elif kind == "SPOT":
        data.spot_size, data.spot_blend = size, 0.48
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = position
    if target:
        obj.rotation_euler = (
            (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
    return obj


def animate(obj, poses):
    for frame, position in poses:
        obj.location = position
        obj.keyframe_insert(data_path="location", frame=frame)


def camera(poses, focal_length):
    data = bpy.data.cameras.new("Cinema lens")
    obj = bpy.data.objects.new("Cinematography", data)
    bpy.context.collection.objects.link(obj)
    bpy.context.scene.camera = obj
    data.lens = focal_length
    data.clip_end = 280
    for frame, position, target in poses:
        obj.location = position
        obj.rotation_euler = (
            (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
        )
        obj.keyframe_insert(data_path="location", frame=frame)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    return obj


def atmosphere(position, dimensions, density, color):
    mat = bpy.data.materials.new("Sea haze" if dimensions[1] > 100 else "Night mist")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    nodes.remove(nodes.get("Principled BSDF"))
    vapor = nodes.new("ShaderNodeVolumePrincipled")
    vapor.inputs["Density"].default_value = density
    vapor.inputs["Color"].default_value = (*color, 1)
    vapor.inputs["Anisotropy"].default_value = 0.23
    mat.node_tree.links.new(
        vapor.outputs["Volume"], nodes.get("Material Output").inputs["Volume"]
    )
    box("Atmospheric volume", position, dimensions, mat)


def setup(seconds):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_end = seconds * 24
    scene.render.engine = "CYCLES" if ARGS.cpu else "BLENDER_EEVEE_NEXT"
    if ARGS.cpu:
        scene.cycles.samples = 6
        scene.cycles.use_denoising = True
    else:
        scene.eevee.taa_render_samples = 8
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.render.resolution_percentage = 100
    scene.render.fps = 24
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    world = bpy.data.worlds.new("Blue hour")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.07, 0.16, 0.36, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.30
    scene.world = world
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.use_nodes = True
    compositor = scene.node_tree
    glare = compositor.nodes.new("CompositorNodeGlare")
    glare.glare_type = "FOG_GLOW"
    glare.quality = "MEDIUM"
    compositor.links.new(
        compositor.nodes.get("Render Layers").outputs["Image"], glare.inputs["Image"]
    )
    compositor.links.new(
        glare.outputs["Image"], compositor.nodes.get("Composite").inputs["Image"]
    )
    return scene


def rail_station(join):
    rng = random.Random(142)
    wet = material("Rain-darkened ballast", (0.055, 0.09, 0.15), 0.27, 0.15, detail=7)
    tile = material("Honed platform slate", (0.096, 0.13, 0.18), 0.23, detail=3)
    iron = material("Oxidized steel", (0.12, 0.19, 0.29), 0.34, 0.68, detail=9)
    rail = material("Polished rail", (0.29, 0.36, 0.45), 0.18, 0.8)
    timber = material("Creosote sleeper", (0.12, 0.073, 0.05), 0.62, detail=6)
    copper = material("Warm enamel", (0.45, 0.19, 0.057), 0.43, 0.43)
    glow = material("Station tungsten", (1.0, 0.46, 0.14), emission=5)
    seam_glow = material("Rail splice lamp", (0.05, 0.45, 0.34), emission=0.04)
    rain_ink = material("Rain rim", (0.17, 0.30, 0.43), 0.52, emission=0.08)
    box("Rail cutting", (0, 28, -0.18), (120, 155, 0.36), wet)
    box("Platform bed", (4.8, 17, 0.36), (6.2, 78, 0.73), tile, 0.1)
    box("Opposite platform", (-6, 15, 0.30), (5.6, 70, 0.63), tile, 0.1)
    for y in range(-18, 57, 2):
        box("Platform coping", (1.81, y, 0.74), (0.27, 1.985, 0.06), copper, 0.01)
        box("Slate seam", (4.68, y, 0.735), (5.55, 0.023, 0.017), iron)
    for i in range(-23, 105):
        y = i * 0.66
        if join and abs(y) < 1.25:
            continue
        box("Cross tie", (0, y, 0.07), (2.35, 0.24, 0.14), timber)
        if -12 < y < 21:
            for side in (-1, 1):
                box("Base plate", (side * 0.74, y, 0.165), (0.28, 0.27, 0.05), iron)
    for x in (-0.74, 0.74):
        spans = [(-27, -1.36), (1.36, 90)] if join else [(-27, 90)]
        for start, end in spans:
            y = (start + end) / 2
            for z, width, height in (
                (0.18, 0.27, 0.07),
                (0.28, 0.095, 0.17),
                (0.39, 0.16, 0.06),
            ):
                box(
                    "Rail section", (x, y, z), (width, end - start, height), rail, 0.014
                )
        if join:
            splice = box("Powered splice", (x, 0, 0.92), (0.19, 2.7, 0.21), rail, 0.026)
            animate(
                splice, [(1, (x, 0, 0.92)), (57, (x, 0, 0.92)), (108, (x, 0, 0.286))]
            )
            for y in (-1.11, 1.11):
                box("Actuator foundation", (x, y, 0.15), (0.43, 0.38, 0.26), iron, 0.05)
                piston = cylinder(
                    "Flanged cylinder", (x, y, 0.44), 0.11, 0.16, 0.48, copper
                )
                piston.rotation_euler.y = 0.45 if x > 0 else -0.45
            box(
                "Verified splice indicator",
                (x * 1.58, -0.28, 0.3),
                (0.15, 0.40, 0.13),
                seam_glow,
                0.027,
            )
    if join:
        socket = seam_glow.node_tree.nodes.get("Principled BSDF").inputs[
            "Emission Strength"
        ]
        socket.keyframe_insert(data_path="default_value", frame=108)
        socket.default_value = 5
        socket.keyframe_insert(data_path="default_value", frame=116)
        lamp(
            "Warm engine shed",
            "AREA",
            (-3, -1, 4),
            (0.95, 0.48, 0.20),
            430,
            (0, 0, 0),
            2.2,
        )
    for y in (-12, -4, 4, 12, 20, 28, 36, 44, 52):
        box("Station post", (3.3, y, 2.85), (0.25, 0.27, 4.35), iron, 0.035)
        brace = box("Riveted canopy brace", (3.82, y, 4.19), (0.13, 0.14, 1.55), iron)
        brace.rotation_euler.y = -0.74
        box("Eave strut", (4.26, y, 4.93), (5.0, 0.24, 0.15), iron)
        box("Pendant strip", (3.05, y, 4.76), (0.44, 1.13, 0.10), glow, 0.02)
        if -5 <= y <= 29:
            lamp(
                "Platform tungsten pool",
                "AREA",
                (3.05, y, 4.6),
                (1, 0.52, 0.25),
                340,
                (1.2, y, 0),
                2.6,
            )
    for x in [2.15 + i * 0.36 for i in range(15)]:
        box("Standing-seam roof", (x, 18, 5.05), (0.40, 75, 0.10), iron)
    for i in range(32):
        x = rng.uniform(-35, 35)
        y = rng.uniform(33, 102)
        if abs(x) < 8:
            continue
        h = rng.uniform(2.7, 13)
        box(
            "Distant industrial facade",
            (x, y, h / 2),
            (rng.uniform(2, 6), rng.uniform(2, 9), h),
            iron,
        )
    rain_vertices, rain_faces = [], []
    for _ in range(1250):
        x, y, z = rng.uniform(-10, 10), rng.uniform(-24, 37), rng.uniform(0.1, 9)
        i = len(rain_vertices)
        rain_vertices.extend(
            [
                (x, y, z),
                (x + 0.012, y, z),
                (x + 0.071, y + 0.018, z + rng.uniform(0.15, 0.39)),
            ]
        )
        rain_faces.append((i, i + 1, i + 2))
    strips = mesh("Fine wind-driven rain", rain_vertices, rain_faces, rain_ink)
    animate(strips, [(1, (-0.7, 0, 2)), (216, (0.7, 0, -2))])
    lamp("Late moon", "AREA", (-9, 4, 10), (0.30, 0.64, 1.0), 3100, (0, 7, 0), 16)
    atmosphere((0, 30, 7), (66, 92, 15), 0.022, (0.24, 0.39, 0.6))
    if join:
        camera(
            [
                (1, (1.35, -8.3, 1.08), (0, 6, 0.83)),
                (54, (0.98, -4.3, 0.88), (0, 0.3, 0.42)),
                (110, (0.96, -3.8, 1.01), (0, 1.0, 0.5)),
                (168, (1.5, -7.1, 2.15), (0.1, 11, 1.25)),
            ],
            31,
        )
    else:
        train_scene(iron, copper, glow)
        camera(
            [
                (1, (2.76, -10, 2.51), (-0.15, 26, 1.55)),
                (126, (2.68, -7.7, 2.36), (0.0, 14, 1.75)),
                (216, (2.55, -4.95, 2.26), (0.55, 8, 1.8)),
            ],
            34,
        )


def train_scene(iron, copper, glow):
    enamel = material(
        "Midnight passenger enamel", (0.025, 0.13, 0.18), 0.26, 0.56, detail=5
    )
    headlamp = material("White locomotive headlamp", (1, 0.79, 0.42), emission=16)
    trim = material("Passenger carriage trim", (0.32, 0.39, 0.41), 0.27, 0.65)
    train = bpy.data.objects.new("Homeward train", None)
    bpy.context.collection.objects.link(train)
    for number in range(3):
        y = 3.8 + number * 7.2
        parts = [
            box("Rounded carriage", (0, y, 1.68), (2.83, 6.86, 2.32), enamel, 0.25),
            box("Crowned roof", (0, y, 2.89), (2.74, 6.82, 0.36), iron, 0.16),
            box("Chassis", (0, y, 0.65), (2.7, 6.76, 0.25), iron, 0.08),
        ]
        for side in (-1, 1):
            x = side * 1.407
            parts.append(
                box(
                    "Brass waist rail", (x, y, 1.55), (0.045, 6.58, 0.08), copper, 0.015
                )
            )
            for offset in (-2.52, -1.49, -0.46, 0.57, 1.6, 2.63):
                parts.append(
                    box(
                        "Recessed window gasket",
                        (x, y + offset, 2.2),
                        (0.095, 0.85, 0.76),
                        iron,
                        0.045,
                    )
                )
                parts.append(
                    box(
                        "Amber window",
                        (x * 1.028, y + offset, 2.2),
                        (0.047, 0.72, 0.63),
                        glow,
                        0.038,
                    )
                )
            for offset in (-2.2, -1.62, 1.62, 2.2):
                wheel = cylinder(
                    "Bogey wheel",
                    (side * 0.9, y + offset, 0.55),
                    0.34,
                    0.34,
                    0.19,
                    iron,
                    24,
                )
                wheel.rotation_euler.y = math.pi / 2
                parts.append(wheel)
        for part in parts:
            part.parent = train
    for x in (-0.62, 0.62):
        box(
            "Cab glazing", (x, 0.33, 2.28), (1.0, 0.17, 0.68), trim, 0.07
        ).parent = train
        cylinder(
            "Marker lamp housing", (x, 0.29, 1.28), 0.21, 0.21, 0.13, iron
        ).parent = train
        light = cylinder(
            "Working headlight", (x, 0.20, 1.28), 0.12, 0.12, 0.08, headlamp
        )
        light.rotation_euler.x = math.pi / 2
        light.parent = train
        lamp(
            "Headlamp cone",
            "SPOT",
            (x, 0.15, 1.25),
            (1, 0.82, 0.56),
            720,
            (x, -10, 0.2),
            0.52,
        ).parent = train
    lamp(
        "Carriage spill", "AREA", (1.5, 5.0, 1.68), (1, 0.46, 0.19), 420, (5, 4, 0), 3.0
    ).parent = train
    animate(
        train,
        [(1, (0, 61, 0)), (75, (0, 32, 0)), (165, (0, 4.5, 0)), (216, (0, 4.2, 0))],
    )


def coastal_scene(guide):
    rng = random.Random(75)
    water = material("North sea", (0.028, 0.09, 0.16), 0.19, 0.28, detail=1.4)
    rock = material("Wet coastal basalt", (0.074, 0.093, 0.13), 0.47, detail=6)
    stone = material("Salt-worn lime mortar", (0.34, 0.24, 0.16), 0.58, detail=7)
    band = material("Rust-red metal", (0.19, 0.051, 0.031), 0.42, 0.35, detail=9)
    brass = material("Old blued bronze", (0.26, 0.17, 0.082), 0.34, 0.73, detail=9)
    amber = material("Warm Fresnel lens", (1, 0.55, 0.20), emission=11)
    foam = material("Foam and wake", (0.18, 0.33, 0.39), 0.45, emission=0.13)
    vertices, faces, grid = [], [], 116
    for j in range(grid):
        for i in range(grid):
            x, y = (i - grid / 2) * 1.9, (j - grid / 2) * 1.9
            z = (
                math.sin(y * 0.66 + x * 0.11) * 0.16
                + math.sin(y * 1.08 - x * 0.29) * 0.08
            )
            vertices.append((x, y, z))
            if i and j:
                p = j * grid + i
                faces.append((p - grid - 1, p - grid, p, p - 1))
    ocean = mesh("Open water", vertices, faces, water)
    for face in ocean.data.polygons:
        face.use_smooth = True
    ocean.shape_key_add(name="Midnight swell")
    tide = ocean.shape_key_add(name="Incoming swells")
    for vertex in tide.data:
        x, y, _ = vertex.co
        vertex.co.z = (
            math.sin(y * 0.66 + x * 0.11 - 1.3) * 0.16
            + math.sin(y * 1.08 - x * 0.29) * 0.08
        )
    for frame, phase in [(1, 0.0), (73, 1.0), (145, 0.0), (216, 1.0)]:
        tide.value = phase
        tide.keyframe_insert(data_path="value", frame=frame)
    for i in range(55):
        x, y = rng.gauss(-9, 5.6), rng.gauss(16, 4.1)
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=2, radius=1, location=(x, y, -0.28)
        )
        obj = bpy.context.object
        obj.name = "Coastal rock shelf"
        obj.scale = (rng.uniform(1.15, 4), rng.uniform(1.3, 3.8), rng.uniform(0.9, 2.7))
        obj.rotation_euler.z = rng.random() * math.tau
        obj.data.materials.append(rock)
    for i in range(23):
        y = 6 + i * 1.02
        x = -1.4 + 1.4 * math.sin(i / 3)
        tube(
            "Broken wave crest",
            [(x + d * 0.27, y + math.sin(d * 0.52) * 0.23, 0.18) for d in range(7)],
            0.021,
            foam,
        )
    tower_x, tower_y = -9.0, 16.0
    cylinder("Octagonal pier", (tower_x, tower_y, 1.5), 1.95, 2.3, 1.0, rock, 12)
    cylinder("Masonry tower", (tower_x, tower_y, 6.12), 0.87, 1.35, 8.9, stone)
    for idx in range(12):
        z = 2.2 + idx * 0.74
        r = 1.35 - idx * 0.039
        cylinder(
            "Mortar course", (tower_x, tower_y, z), r + 0.014, r + 0.016, 0.045, rock
        )
    for z in (4.25, 6.15, 8.05):
        box(
            "Inset lantern window",
            (tower_x + 0.18, tower_y - (1.24 - (z - 3) * 0.06), z),
            (0.22, 0.08, 0.49),
            amber,
            0.04,
        )
    cylinder("Observation gallery", (tower_x, tower_y, 10.67), 1.46, 1.19, 0.38, band)
    for i in range(16):
        phi = i * math.tau / 16
        x, y = tower_x + 1.37 * math.cos(phi), tower_y + 1.37 * math.sin(phi)
        cylinder("Gallery railing post", (x, y, 11.0), 0.024, 0.024, 0.61, brass, 8)
    tube(
        "Gallery handrail",
        [
            (
                tower_x + 1.37 * math.cos(i * math.tau / 48),
                tower_y + 1.37 * math.sin(i * math.tau / 48),
                11.28,
            )
            for i in range(49)
        ],
        0.025,
        brass,
    )
    cylinder("Lantern glass", (tower_x, tower_y, 11.54), 0.79, 0.8, 1.13, amber, 16)
    for i in range(12):
        phi = i * math.tau / 12
        cylinder(
            "Lantern mullion",
            (tower_x + 0.81 * math.cos(phi), tower_y + 0.81 * math.sin(phi), 11.54),
            0.033,
            0.033,
            1.25,
            brass,
            8,
        )
    cylinder("Lantern roof", (tower_x, tower_y, 12.36), 0.06, 1.10, 0.75, band)
    lamp(
        "Moon on the swells", "AREA", (7, 2, 21), (0.29, 0.60, 1), 14000, (0, 21, 0), 28
    )
    lamp("Coast fill", "AREA", (-15, -8, 11), (0.35, 0.52, 0.78), 2300, (-9, 14, 4), 18)
    beam = lamp(
        "Fresnel signal cone",
        "SPOT",
        (tower_x, tower_y, 11.56),
        (1, 0.68, 0.32),
        11500,
        (14, -10, 0),
        0.27,
    )
    beam.data.shadow_soft_size = 0.23
    beam.location = (tower_x + 0.92, tower_y - 0.45, 11.55)
    # The beam starts outside the lantern glass, so the opaque housing cannot occlude it.
    for frame, target in [
        (1, (36, 26, 3)),
        (63, (27, 5, 1)),
        (118, (20, -19, 0)),
        (216, (20, -19, 0)),
    ]:
        beam.rotation_euler = (
            (Vector(target) - beam.location).to_track_quat("-Z", "Y").to_euler()
        )
        beam.keyframe_insert(data_path="rotation_euler", frame=frame)
    atmosphere((0, 19, 10), (130, 146, 20), 0.025, (0.38, 0.50, 0.65))
    if guide:
        guide_vessel(brass, band, amber, foam)
        camera(
            [
                (1, (15, -26, 6.1), (-3, 12, 3.7)),
                (118, (10, -20, 5.6), (-1, 13, 4.2)),
                (216, (8, -17, 8.0), (0, 18, 4.4)),
            ],
            34,
        )
    else:
        box("Observatory ledge", (9.9, -20.4, 2.0), (2.0, 3.5, 0.30), rock, 0.10)
        for z, r, length in ((2.2, 0.53, 0.17), (2.47, 0.31, 0.46), (2.97, 0.18, 0.56)):
            cylinder("Brass instrument column", (9.2, -19, z), r, r, length, brass)
        for length, radius, x in [
            (1.3, 0.33, 9.16),
            (0.40, 0.46, 8.42),
            (0.28, 0.41, 9.84),
        ]:
            barrel = cylinder(
                "Observation telescope", (x, -19, 3.42), radius, radius, length, brass
            )
            barrel.rotation_euler.y = math.pi / 2
        camera(
            [
                (1, (11.1, -25.5, 4.35), (2, -0.8, 5.3)),
                (80, (9.6, -24.2, 4.35), (-3, 4, 6)),
                (168, (7.6, -21.5, 5.2), (-6, 11, 5.8)),
            ],
            33,
        )


def guide_vessel(brass, band, amber, foam):
    boat = bpy.data.objects.new("Guided coastal vessel", None)
    bpy.context.collection.objects.link(boat)
    shape = [
        (-1.29, -1.9),
        (1.29, -1.9),
        (1.47, 0.6),
        (1.27, 1.67),
        (0, 3.7),
        (-1.27, 1.67),
        (-1.47, 0.6),
    ]
    lower = [(x * 0.81, y, -0.42) for x, y in shape]
    top = [(x, y, 0.86) for x, y in shape]
    n = len(shape)
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, n * 2))]
    faces.extend((i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n))
    hull = mesh("Tapered workboat hull", lower + top, faces, band)
    hull.parent = boat
    bevel = hull.modifiers.new("Welded hull seams", "BEVEL")
    bevel.width, bevel.segments = 0.10, 3
    for obj in (
        box("Wheelhouse", (0, -0.38, 1.47), (2.22, 1.91, 1.36), brass, 0.13),
        box("Wheelhouse roof", (0, -0.42, 2.23), (2.46, 2.19, 0.15), band, 0.07),
        box(
            "Forward wheelhouse windows",
            (0, 0.60, 1.68),
            (1.82, 0.09, 0.47),
            amber,
            0.05,
        ),
        cylinder("Radio mast", (0, -0.6, 2.94), 0.035, 0.05, 1.7, brass, 12),
        lamp(
            "Wheelhouse practical",
            "AREA",
            (0.5, 0.5, 2.4),
            (1, 0.59, 0.28),
            145,
            (1, 2, 0),
            1.05,
        ),
    ):
        obj.parent = boat
    for side in (-1, 1):
        box(
            "Side window", (side * 1.13, -0.24, 1.67), (0.07, 1.41, 0.45), amber, 0.03
        ).parent = boat
        for crest in range(4):
            tube(
                "Feathered stern wake",
                [
                    (
                        side * (0.54 + crest * 0.08 + d * 0.29),
                        -1.6 - d * 0.64 - crest * 0.37,
                        0.12 + math.sin(d * 0.6 + crest) * 0.067,
                    )
                    for d in range(16)
                ],
                0.016,
                foam,
            ).parent = boat
    start = Vector((2.8, -12.2, 0.0))
    end = Vector((3.35, 11.5, 0.10))
    boat.rotation_euler.z = -0.025
    animate(boat, [(1, start), (216, end)])


parser = argparse.ArgumentParser()
parser.add_argument("shot", choices=SHOTS)
parser.add_argument("out", type=Path)
parser.add_argument("--preview", action="store_true")
parser.add_argument("--cpu", action="store_true")
ARGS = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
seconds, poster_frame = SHOTS[ARGS.shot]
scene = setup(seconds)
if ARGS.shot in ("rail_join", "homecoming"):
    rail_station(ARGS.shot == "rail_join")
else:
    coastal_scene(ARGS.shot == "guide_ship")
root = ARGS.out.resolve() / ARGS.shot
root.mkdir(exist_ok=True, parents=True)
scene.frame_set(poster_frame)
if ARGS.preview:
    scene.render.resolution_percentage = 48
    scene.render.filepath = str(root / "preview.png")
    bpy.ops.render.render(write_still=True)
else:
    scene.render.filepath = "//frames/"
    bpy.ops.wm.save_as_mainfile(
        filepath=str(root / f"{ARGS.shot}.blend"), compress=True
    )
    scene.render.filepath = str(root / "frames") + "/"
    bpy.ops.render.render(animation=True)
