"""Explicit, read-only capture of ONE selected placed static mesh. UE editor only."""
import hashlib
import json
from pathlib import Path
import uuid

import unreal


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def xyz(value):
    return [value.x, value.y, value.z]


def capture():
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_selected_level_actors()
    if len(actors) != 1 or not isinstance(actors[0], unreal.StaticMeshActor):
        raise ValueError('Select one placed StaticMeshActor in the level, not a Content Browser asset.')
    actor = actors[0]
    component = actor.static_mesh_component
    mesh = component.static_mesh
    if mesh is None:
        raise ValueError('Selected actor has no mesh binding; resolve the missing binding before comparing.')
    subsystem = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    body = mesh.get_editor_property('body_setup')
    if not body:
        raise ValueError('No accessible BodySetup; collision was not inspected.')
    shapes = body.get_editor_property('agg_geom').export_text()
    transform = component.get_world_transform()
    box = mesh.get_bounding_box()
    slots = []
    for i, slot in enumerate(mesh.get_editor_property('static_materials')):
        material = component.get_material(i)
        slots.append(digest(json.dumps([str(slot.material_slot_name), material.get_path_name() if material else None])))
    return dict(schema='studio.ue.placed-mesh/1', engine=unreal.SystemLibrary.get_engine_version().split('-')[0],
                actor_id=digest(actor.get_path_name()), mesh_id=digest(mesh.get_path_name()),
                placement=xyz(transform.translation)+xyz(transform.rotation)+[transform.rotation.w]+xyz(transform.scale3d),
                collision=dict(simple=subsystem.get_simple_collision_count(mesh), convex=subsystem.get_convex_collision_count(mesh),
                               shape_hash=digest(shapes), responses=digest(json.dumps([component.get_collision_object_type().name,
                                    [(name, component.get_collision_response_to_channel(getattr(unreal.CollisionChannel,name)).name)
                                     for name in sorted(dir(unreal.CollisionChannel)) if name.startswith('ECC_') and name != 'ECC_MAX']])),
                               trace=body.get_editor_property('collision_trace_flag').name,
                               profile=str(component.get_collision_profile_name()), enabled=component.get_collision_enabled().name),
                slots=slots, bounds=xyz(box.min)+xyz(box.max), triangles=mesh.get_num_triangles(0))


def write_snapshot(snapshot, directory):
    data = json.dumps(snapshot, indent=2, allow_nan=False)
    path = directory / ('ue-snapshot-' + uuid.uuid4().hex + '.json')
    with path.open('x', encoding='utf-8') as file:
        file.write(data)
    return path


def main():
    folder = Path(__file__).resolve().parent
    project = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
    if folder.is_relative_to(project) or folder.as_posix().startswith('//'):
        raise ValueError('Keep this script in a private local folder outside the project.')
    path = write_snapshot(capture(), folder)
    unreal.log('Local snapshot (no import or save): ' + str(path))


if __name__ == '__main__':
    main()
