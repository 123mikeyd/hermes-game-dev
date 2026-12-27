extends Node3D
# Trusted proxy scene. The only input is normalized numeric extents and colors.
var values: Dictionary
var version := "before"
var visual: MeshInstance3D
var lines := MeshInstance3D.new()
var pilot := CharacterBody3D.new()
var caption := Label.new()
var origin: Vector3
var unit: float
var cam := Camera3D.new()
var spawn: Vector3
var falls := 0

func vec(a: Array) -> Vector3:
    return Vector3(a[0],a[1],a[2])

func box_for(key: String) -> AABB:
    var a := (vec(values[key][0])-origin)/unit
    var b := (vec(values[key][1])-origin)/unit
    return AABB(a, b-a)

func paint(c: Color) -> StandardMaterial3D:
    var m := StandardMaterial3D.new()
    m.albedo_color=c
    return m

func block(c: Color) -> MeshInstance3D:
    var m := MeshInstance3D.new()
    m.mesh=BoxMesh.new()
    m.material_override=paint(c)
    return m

func _ready() -> void:
    values=JSON.parse_string(FileAccess.get_file_as_string("res://measurements.json"))
    var b := AABB(vec(values.before[0]),vec(values.before[1])-vec(values.before[0]))
    for key in ["after","collider"]:
        var start := vec(values[key][0])
        b=b.merge(AABB(start, vec(values[key][1])-start))
    origin=b.get_center(); unit=maxf(b.size[b.get_longest_axis_index()]/7.0,.0001)
    var floor_box := box_for("collider")
    var body := StaticBody3D.new(); add_child(body)
    var shape := CollisionShape3D.new(); shape.shape=BoxShape3D.new(); shape.shape.size=floor_box.size
    body.add_child(shape); shape.position=floor_box.get_center()
    var wire := ImmediateMesh.new(); var ink := paint(Color("ffef9e"))
    ink.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED; ink.no_depth_test=true
    wire.surface_begin(Mesh.PRIMITIVE_LINES,ink)
    for i in 8:
        for bit in [1,2,4]:
            if i & bit: continue
            for corner in [i,i|bit]:
                wire.surface_add_vertex(floor_box.position+Vector3(1 if corner&1 else 0,1 if corner&2 else 0,1 if corner&4 else 0)*floor_box.size)
    wire.surface_end(); lines.mesh=wire; add_child(lines)
    visual=block(Color.WHITE); add_child(visual)
    add_child(pilot); var feet := CollisionShape3D.new(); feet.shape=BoxShape3D.new(); feet.shape.size=Vector3(.26,.6,.26); pilot.add_child(feet)
    var avatar := block(Color("f2ecce")); pilot.add_child(avatar); avatar.mesh.size=feet.shape.size
    var keylight := DirectionalLight3D.new(); add_child(keylight); keylight.rotation_degrees=Vector3(-48,-26,0); keylight.light_energy=1.8
    var fill := DirectionalLight3D.new(); add_child(fill); fill.rotation_degrees=Vector3(-25,145,0); fill.light_energy=.7
    add_child(cam); cam.position=Vector3(3,4.6,11); cam.look_at(Vector3.ZERO); cam.projection=Camera3D.PROJECTION_ORTHOGONAL; cam.size=7
    var layer := CanvasLayer.new(); add_child(layer); layer.add_child(caption); caption.position=Vector2(20,16)
    change("before")

func change(key: String) -> void:
    version=key; var b := box_for(key); visual.position=b.get_center(); visual.mesh.size=b.size.max(Vector3.ONE*.001)
    var col: Array=values[key+"_rgba"]; visual.material_override=paint(Color(col[0],col[1],col[2]).linear_to_srgb())
    falls=0; reset_drop(false)

func reset_drop(edge: bool) -> void:
    var b := box_for(version); spawn=b.get_center(); spawn.y=b.end.y+1
    if edge: spawn.x=b.end.x-minf(.24,b.size.x*.1)
    pilot.position=spawn; pilot.velocity=Vector3.ZERO

func _unhandled_key_input(e: InputEvent) -> void:
    if not e is InputEventKey or not e.pressed or e.echo: return
    match e.keycode:
        KEY_1: change("before")
        KEY_2: change("after")
        KEY_C: lines.visible=not lines.visible
        KEY_R: reset_drop(false)
        KEY_E: reset_drop(true)
        KEY_SPACE:
            if pilot.is_on_floor(): pilot.velocity.y=5

func _physics_process(dt: float) -> void:
    var right:=Input.is_key_pressed(KEY_D) or Input.is_key_pressed(KEY_RIGHT)
    var left:=Input.is_key_pressed(KEY_A) or Input.is_key_pressed(KEY_LEFT)
    pilot.velocity.x=(int(right)-int(left))*3.0; pilot.velocity.y-=14*dt
    pilot.move_and_slide()
    if pilot.position.y < -6: falls+=1; reset_drop(false)
    caption.text="QUAYSIDE    /    %s    ·    bounds proxy, not the source game\n1 Before   2 After   C Collision   A/D Move   Space Jump   E Drop at visual edge   R Center\n%s   ·   Falls %d" % [version.to_upper(), "Standing" if pilot.is_on_floor() else "Airborne",falls]
