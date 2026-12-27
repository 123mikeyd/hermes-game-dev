# Runs ONLY in Blender's factory-startup background process, with autoexec off.
import bpy
import sys
from pathlib import Path

name, target = sys.argv[sys.argv.index('--')+1:]
obj = bpy.context.view_layer.objects.get(name)
if obj is None or obj.type != 'MESH':
    candidates=', '.join(x.name for x in list(bpy.context.view_layer.objects)[:80] if x.type=='MESH')
    raise ValueError(f'No mesh {name!r} in the active view layer. Meshes include: {candidates}')
if obj.find_armature() or obj.data.shape_keys or obj.animation_data:
    raise ValueError('Static props only. Use a dedicated rig/animation export for this mesh.')
if bpy.data.libraries: raise ValueError('Pack/localize linked libraries in an artist-owned copy first.')
bpy.ops.object.select_all(action='DESELECT'); obj.hide_set(False); obj.hide_select=False
obj.select_set(True); bpy.context.view_layer.objects.active=obj
if list(bpy.context.selected_objects)!=[obj]: raise ValueError('Mesh cannot be selected alone in this view layer.')
status=bpy.ops.export_scene.gltf(filepath=target,export_format='GLB',use_selection=True,export_apply=True,export_animations=False)
if 'FINISHED' not in status or not Path(target).is_file(): raise RuntimeError('Blender did not write the GLB.')
