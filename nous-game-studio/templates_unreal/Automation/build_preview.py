"""Run inside Unreal Editor only, against this new isolated project."""
import json
import itertools
import math
from pathlib import Path
import traceback

import unreal

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
LEVEL = '/Game/Studio/Maps/StudioPreview'
DEST = '/Game/Studio/Imported'


def mesh_rows(actors):
    rows = []
    for actor in actors.get_all_level_actors():
        for component in actor.get_components_by_class(unreal.StaticMeshComponent):
            mesh = component.get_editor_property('static_mesh')
            if mesh and mesh.get_path_name().startswith(DEST + '/'):
                p = component.get_world_location()
                rows.append((actor.get_actor_label(), mesh.get_path_name(), [p.x, p.y, p.z]))
    return sorted(rows)


def build():
    assets = unreal.EditorAssetLibrary
    if (ROOT/'Content/Studio').exists() or not (ROOT/'StudioPreview.uproject').is_file():
        raise RuntimeError('Use a fresh staged StudioPreview project; refusing to replace content.')
    levels = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if not levels.new_level(LEVEL):
        raise RuntimeError('Cannot create preview map')
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    source = manager.create_source_data(str(ROOT/'SourceArt/Studio.glb'))
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.import_level = levels.get_current_level()
    if not manager.import_scene(DEST, source, params):
        raise RuntimeError('Interchange GLB scene import failed')
    rows = mesh_rows(actors)
    if not rows:
        raise RuntimeError('No imported static mesh instances in the level')
    bounds = []
    for actor in actors.get_all_level_actors():
        if any(c.static_mesh and c.static_mesh.get_path_name().startswith(DEST + '/')
               for c in actor.get_components_by_class(unreal.StaticMeshComponent)):
            bounds.append(actor.get_actor_bounds(False))
    lo = [min(getattr(c, k)-getattr(e, k) for c, e in bounds) for k in 'xyz']
    hi = [max(getattr(c, k)+getattr(e, k) for c, e in bounds) for k in 'xyz']
    target = unreal.Vector(*[(a+b)/2 for a,b in zip(lo,hi)])
    # Fit the actual actor boxes to a 16:9 camera, not the scene's diagonal sphere.
    # Looking from +Y keeps the studio docks in front of the basalt backdrop.
    x, y, z = (-0.22, -1.0, -0.47)
    length = math.sqrt(x*x+y*y+z*z); horizontal = math.hypot(x,y)
    forward = unreal.Vector(x/length, y/length, z/length)
    right = unreal.Vector(-y/horizontal, x/horizontal, 0)
    up = unreal.Vector(-x*z/(length*horizontal), -y*z/(length*horizontal), horizontal/length)
    tan_x = math.tan(math.radians(35)); tan_y = tan_x * 9/16
    distance = 30.0
    for center, extent in bounds:
        for sx,sy,sz in itertools.product((-1,1), repeat=3):
            p = center + unreal.Vector(sx*extent.x, sy*extent.y, sz*extent.z) - target
            depth = p.dot(forward)
            distance = max(distance, 1.13*abs(p.dot(right))/tan_x-depth,
                           1.13*abs(p.dot(up))/tan_y-depth, 20.0-depth)
    eye = target - forward * distance
    rotation = unreal.MathLibrary.find_look_at_rotation(eye, target)
    camera = actors.spawn_actor_from_class(unreal.CameraActor, eye, rotation)
    camera.set_actor_label('Studio Overview')
    camera.camera_component.set_field_of_view(70.0)
    camera.set_editor_property('auto_activate_for_player', unreal.AutoReceiveInput.PLAYER0)
    for label, pitch, yaw, intensity in [('Studio Key', -55, -35, 6.0), ('Studio Fill', -25, 145, 2.0)]:
        light = actors.spawn_actor_from_class(unreal.DirectionalLight, target, unreal.Rotator(pitch=pitch, yaw=yaw))
        light.set_actor_label(label)
        light.light_component.set_mobility(unreal.ComponentMobility.MOVABLE)
        light.light_component.set_intensity(intensity)
    actors.spawn_actor_from_class(unreal.PlayerStart, eye, rotation)
    if not assets.save_directory(DEST, only_if_is_dirty=False) or not levels.save_current_level():
        raise RuntimeError('Cannot save imported packages and preview map')
    # Force another world to load before reopening: verify serialized actors, not transient ones.
    if not levels.load_level('/Engine/Maps/Entry') or not levels.load_level(LEVEL):
        raise RuntimeError('Cannot reload saved map')
    reloaded = mesh_rows(actors)
    if rows != reloaded or not any(a.get_actor_label() == 'Studio Overview' for a in actors.get_all_level_actors()):
        raise RuntimeError('Reloaded map lost mesh instances, placements or overview camera')
    return {'status': 'verified', 'engine_version': unreal.SystemLibrary.get_engine_version(),
            'map': LEVEL, 'map_reloaded': True, 'mesh_instances': reloaded,
            'asset_paths': list(assets.list_assets(DEST, recursive=True, include_folder=False))}


if Path(__file__).resolve() != ROOT/'Automation/build_preview.py':
    raise RuntimeError('This script must belong to the currently open staged project')
try:
    result = build()
except Exception:
    (ROOT/'editor-result.json').write_text(json.dumps({'status':'failed','error': traceback.format_exc()}, indent=2), encoding='utf-8')
    raise
(ROOT/'editor-result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
unreal.log('STUDIO_PREVIEW_RELOADED: ' + result['map'])
