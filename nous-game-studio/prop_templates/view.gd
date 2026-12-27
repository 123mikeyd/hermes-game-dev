extends Node3D

func _ready() -> void:
    var packed = load("res://prop.glb") as PackedScene
    if not packed:
        push_error("Studio: missing imported prop")
        get_tree().quit(1)
        return
    var model = packed.instantiate()
    add_child(model)
    var bounds := AABB()
    var count := 0
    for node in model.find_children("*", "MeshInstance3D", true, false) + [model]:
        if node is MeshInstance3D and node.mesh:
            var box: AABB = node.global_transform * node.get_aabb()
            bounds = bounds.merge(box) if count else box
            count += 1
    if count < 1 or bounds.size.length() <= 0.0:
        push_error("Studio: imported scene contains no visible extent")
        get_tree().quit(1)
        return
    var center := bounds.get_center()
    var radius := maxf(bounds.size.length() * 0.5, 0.001)
    var camera := Camera3D.new()
    add_child(camera)
    camera.near = maxf(radius * 0.001, 0.0001)
    camera.far = maxf(radius * 16, 1.0)
    camera.position = center + Vector3(1, 0.7, 1.8).normalized() * radius * 2.8
    camera.look_at(center)
    var key := DirectionalLight3D.new()
    add_child(key)
    key.rotation_degrees = Vector3(-52, -28, 0)
    var fill := DirectionalLight3D.new()
    add_child(fill)
    fill.rotation_degrees = Vector3(26, 146, 0)
    fill.light_energy = 0.55
    print("STUDIO_MESH_INSTANCES=", count)
