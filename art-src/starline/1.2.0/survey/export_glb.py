"""Export an opened Starline survey .blend using Blender background mode."""

import sys
from pathlib import Path

import bpy


def export(target: Path) -> None:
    if not bpy.app.background or target.suffix.lower() != ".glb":
        raise ValueError("Use Blender background mode and a .glb output path.")
    objects = bpy.context.scene.objects
    groups = ["env", "rail_insert", "instrument_lamp", "distant_fittings"]
    groups.extend(device.name for device in objects["devices"].children)
    # Join only siblings. Moving parts and interactive anchors keep their origins.
    for name in groups:
        meshes = [child for child in objects[name].children if child.type == "MESH"]
        if len(meshes) < 2:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        for mesh in meshes:
            mesh.select_set(True)
        bpy.context.view_layer.objects.active = meshes[0]
        bpy.ops.object.join()
    bpy.ops.export_scene.gltf(
        filepath=str(target), export_format="GLB", export_yup=True
    )


if __name__ == "__main__":
    (destination,) = sys.argv[sys.argv.index("--") + 1 :]
    export(Path(destination).resolve())
