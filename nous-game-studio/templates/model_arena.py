"""Blender background script: original Tide Relay geometry. No external assets."""
import math
from pathlib import Path
import sys
import bpy

out = Path(sys.argv[sys.argv.index('--') + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)


def paint(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    if not mat.node_tree:
        mat.use_nodes = True
    shader = next(node for node in mat.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = .84
    return mat


hull = paint('Deep tide enamel', (.025, .13, .17))
rim = paint('Sea glass', (.10, .56, .51))
signal = paint('Signal amber', (1, .33, .045))
bone = paint('Salt white', (.72, .82, .75))
distant = paint('Distant tide rock', (.044, .19, .24))


def cube(name, location, size, mat, bevel=0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new('Cast chamfer', 'BEVEL')
        mod.width = bevel
        mod.segments = 1
    return obj


for side, x in [('West', -4.2), ('East', 4.2)]:
    # These named, editable deck meshes also define the Godot collision boxes.
    cube(side+'Pier', (x, 0, -.25), (7.0, 2.7, .5), rim, .07)
    cube(side+'Hull', (x, 0, -.76), (6.75, 2.45, .6), hull, .18)
    for i in range(7):
        cube(side+'DepthMark', (x-2.7+i*.9, -1.245, -.70), (.46, .048, .10), bone)
    for dx in (-2.3, 2.3):
        cube(side+'Pile', (x+dx, .1, -2.15), (.55, 1.4, 2.7), hull, .08)

# Octagonal survey beacon embedded in the destination pier, behind the player.
cube('RelayFoot', (6.2, .8, .16), (1, .76, .32), hull, .08)
cube('RelayStem', (6.2, .8, 1.06), (.25, .25, 1.7), bone, .04)
bpy.ops.mesh.primitive_torus_add(major_segments=8, minor_segments=4, location=(6.2,.78,2.05), rotation=(math.pi/2,0,0), major_radius=.58, minor_radius=.10)
bpy.context.object.name = 'BeaconCrown'
bpy.context.object.data.materials.append(signal)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=.32, location=(6.2,.78,2.05))
bpy.context.object.name = 'SignalLens'
bpy.context.object.data.materials.append(signal)

# Distant basalt skyline, intentionally off the gameplay plane.
for i, height in enumerate([2, 3.1, 2.5, 4.2, 3.4, 2, 1, 2.8, 3.7, 3.1, 5.1, 3.8, 2.6]):
    bpy.ops.mesh.primitive_cone_add(vertices=5, radius1=1.7, radius2=.42, depth=height, location=(-13+i*2.1, 7+(i%3), -2.4+height/2))
    bpy.context.object.name = 'Basalt'
    bpy.context.object.data.materials.append(distant)

bpy.ops.object.select_all(action='DESELECT')
bpy.ops.wm.save_as_mainfile(filepath=str(out/'source'/'Tide Relay.blend'), compress=False)
bpy.ops.export_scene.gltf(filepath=str(out/'game'/'arena.glb'), export_format='GLB', export_apply=True)
