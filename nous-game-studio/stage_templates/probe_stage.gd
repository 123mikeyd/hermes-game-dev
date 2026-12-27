extends "play_stage.gd"
## Godot --windowed --fixed-fps 60 --path <game> --script <absolute>/probe_stage.gd -- <width> <output-dir>
## <output-dir> must already exist. Checks the player launcher, then starts a second two-human match
## for repeatable drops under native physics. The 4.30m stance is a test of the 5.10m revision.
var report := {}
var failures: Array = []
var outdir: String
var want: float

func check(value: bool, message: String) -> void:
    if not value: failures.append(message); print("STAGE_CHECK_FAIL ", message)

func ticks(n: int) -> void:
    for i in n: await physics_frame

func key(code: int, down: bool) -> void:
    var e := InputEventKey.new(); e.keycode=code; e.physical_keycode=code; e.pressed=down
    Input.parse_input_event(e); Input.flush_buffered_events()

func xyz(v: Vector3) -> Array: return [v.x,v.y,v.z]

func capture(file: String) -> void:
    await RenderingServer.frame_post_draw
    var im := root.get_texture().get_image()
    check(im != null and im.save_png(outdir.path_join(file)) == OK, "viewport " + file)

func ray(body, x: float) -> bool:
    var top: float = body.get_meta("top_y")
    var q = PhysicsRayQueryParameters3D.create(Vector3(x,top+0.4,1),Vector3(x,top-0.4,1),2)
    return body.get_world_3d().direct_space_state.intersect_ray(q).get("collider") == body

func geometry(stage, i: int) -> Dictionary:
    var body = stage.side_decks[i]; var art = stage.art.movers[i]; var cam: Camera3D = stage.art.camera
    var center: Vector3 = body.global_position
    var half: float = body.get_meta("half_width"); var top: float = body.get_meta("top_y")
    var box = body.get_child(0).shape; var rows := []; var marble := 0
    var wanted: float = want if i == 0 else 3.1
    check(absf(box.size.x-wanted)<0.001 and absf(half*2-wanted)<0.001, "physics/metadata side %s"%i)
    check(absf(center.x-(-12.1 if i==0 else 12.1))<0.001 and absf(top-2.85)<0.001 and absf(center.z-1)<0.001 and absf(center.y+box.size.y/2-top)<0.001, "side center/top")
    check(body.is_in_group("pass_through_platforms") and body.collision_layer==2 and body.get_meta("thickness")==0.2 and absf(box.size.z-2.2)<0.001, "side platform behavior")
    var pixel_left := cam.unproject_position(Vector3(center.x-half,top,center.z)).x
    var pixel_right := cam.unproject_position(Vector3(center.x+half,top,center.z)).x
    for child in art.find_children("*","MeshInstance3D",true,false):
        if not child.is_visible_in_tree(): continue
        var mesh: Mesh=child.mesh
        for s in mesh.get_surface_count():
            var mat = child.get_active_material(s); var vertices = mesh.surface_get_arrays(s)[Mesh.ARRAY_VERTEX]
            var xmin := INF; var xmax := -INF; var pxmin := INF; var pxmax := -INF
            for v in vertices:
                var point: Vector3 = child.global_transform*v; var px := cam.unproject_position(point).x
                xmin=minf(xmin,point.x); xmax=maxf(xmax,point.x); pxmin=minf(pxmin,px); pxmax=maxf(pxmax,px)
            var row={"world_x":[xmin,xmax],"viewport_x":[pxmin,pxmax],"material":mat.get_class()}
            if mat is ShaderMaterial:
                row.seed=mat.get_shader_parameter("seed");row.shader_sha256=mat.shader.code.sha256_text(); marble+=1
                check(absf(row.seed-3.1)<0.001 and mat.shader.code.contains("uniform vec3 ivory"), "marble material and original seed")
                check(absf(pxmin-pixel_left)<0.08 and absf(pxmax-pixel_right)<0.08, "rendered marble edges match physics")
            elif mat is StandardMaterial3D: row.color=mat.albedo_color.to_html();row.metallic=mat.metallic;row.roughness=mat.roughness
            rows.append(row)
    check(marble==1 and rows.size()==5,"expected marble, trim and three face pieces")
    var hits=[]
    for edge in [-1,1]:
        hits.append(ray(body,center.x+edge*(half-0.04)));hits.append(ray(body,center.x+edge*(half+0.04)))
    check(hits==[true,false,true,false],"edge rays hit inside and miss outside both edges")
    return {"center":xyz(center),"top":top,"box":xyz(box.size),"half_width":half,"projected_edges":[pixel_left,pixel_right],"ray_inside_outside":hits,"mesh_surfaces":rows}

func dropping(stage, spacing: float) -> void:
    for i in 2:
        var f=arena.fighters[i]; var x: float=stage.side_decks[0].global_position.x+(-spacing if i==0 else spacing)
        f.global_position=Vector3(x,stage.side_decks[0].get_meta("top_y")+1.6,0); f.velocity=Vector3(0,-1,0)

func landings(stage, n: int) -> Array:
    var rows=[{"contact_ticks":0,"floor_ticks":0},{"contact_ticks":0,"floor_ticks":0}]
    # A newly teleported grounded CharacterBody still exposes its previous slide collisions
    # until its first move_and_slide. Require a confirmed airborne falling tick before counting.
    await ticks(3)
    for f in arena.fighters:
        check(not f.is_on_floor() and f.velocity.y<0 and f.global_position.y>stage.side_decks[0].get_meta("top_y")+0.8, "genuine falling approach")
    for tick in n-3:
        await physics_frame
        for i in 2:
            var f=arena.fighters[i]; var contact=false
            for c in f.get_slide_collision_count():
                var sc=f.get_slide_collision(c)
                if sc.get_collider()==stage.side_decks[0] and sc.get_normal().y>0.8: contact=true
            if contact: rows[i].contact_ticks+=1
            if f.is_on_floor(): rows[i].floor_ticks+=1
            rows[i].end=xyz(f.global_position); rows[i].grounded=f.is_on_floor();rows[i].stock=f.stocks
    return rows

func _after_launch() -> void:
    var args=OS.get_cmdline_user_args()
    if args.size()!=2 or not DirAccess.dir_exists_absolute(args[1]):
        push_error("Pass -- <3.1 or 5.1> <existing-output-directory>"); quit(2); return
    want=float(args[0]); outdir=args[1]
    if not (is_equal_approx(want,3.1) or is_equal_approx(want,5.1)):
        push_error("This spacing acceptance is calibrated for widths 3.1 and 5.1"); quit(2);return
    await ticks(92)
    var p1=arena.player_one; var bot=arena.player_two
    check(arena.match_active() and arena.ready_remaining==0 and p1.controls_enabled and bot.controls_enabled,"GO and real players actionable")
    var spawn=p1.global_position; var cpu_start=bot.global_position
    key(KEY_D,true); await ticks(7);key(KEY_D,false); await ticks(2)
    var walked: float=p1.global_position.x-spawn.x; var ground: float=p1.global_position.y
    key(KEY_SPACE,true);await ticks(10);key(KEY_SPACE,false)
    var jumped: float=p1.global_position.y-ground
    report.player={"roles":[p1.control_type,bot.control_type],"ids":[p1.character_id,bot.character_id],"scripts":[p1.get_script().resource_path,bot.get_script().resource_path],"D_dx":walked,"space_dy":jumped,"bot_delta":xyz(bot.global_position-cpu_start)}
    check(walked>0.15 and jumped>0.25,"real P1 D and Space")
    await capture("player.png") # Unmodified match camera, P1 playing against the real CPU.
    if not _match("human"): push_error("controlled match failed");quit(1);return
    await ticks(126)
    var stage=arena.stage_theme
    check(arena.match_active() and arena.player_one.controls_enabled and arena.player_two.controls_enabled,"two-human acceptance match active")
    # Lock ONLY the framing to Weaver's own full-stage camera for matched material/edge comparison.
    stage.set_process(false); stage.art.camera.position=stage.CAM_HOME;stage.art.camera.look_at(stage.CAM_LOOK);stage.art.camera.size=stage.CAM_FULL
    report.camera={"position":xyz(stage.art.camera.position),"size":stage.art.camera.size,"viewport":str(root.get_visible_rect())}
    report.sides=[geometry(stage,0),geometry(stage,1)]
    # Positive control: the same two fighters must first land next to each other on the stock-width deck.
    dropping(stage,0.82);report.narrow_control=await landings(stage,46)
    for row in report.narrow_control: check(row.contact_ticks>=4 and row.grounded,"stock stance landing")
    await capture("comparison.png")
    dropping(stage,2.15);report.wide_stance=await landings(stage,42)
    var both := true
    for row in report.wide_stance: both = both and row.contact_ticks>=4 and row.grounded
    report.both_supported=both
    if want<4:
        for row in report.wide_stance: check(row.contact_ticks==0 and not row.grounded,"baseline must miss the wider stance")
    else: check(both,"new left platform must sustain both wider landings")
    await capture("wide-stance.png")
    if both:
        var y1: float=arena.player_one.global_position.y; var y2: float=arena.player_two.global_position.y
        key(KEY_SPACE,true);key(KEY_ENTER,true); await ticks(9);key(KEY_SPACE,false);key(KEY_ENTER,false)
        report.post_landing_jump_dy=[arena.player_one.global_position.y-y1,arena.player_two.global_position.y-y2]
        check(report.post_landing_jump_dy.min()>0.4,"both players actionable after wider landings")
    # Sample the stock-loss release motion without playing four complete KOs. Use the stage's
    # real progression and syncing code. No fighter or stage script is altered for this sample.
    stage.active_loss=4; stage.gesture_time=1.69
    await ticks(28)
    var left=stage.side_decks[0]; var right=stage.side_decks[1]
    report.release_sample={"left_top":left.get_meta("top_y"),"right_top":right.get_meta("top_y"),"left_layer":left.collision_layer,"right_layer":right.collision_layer,"left_art":xyz(stage.art.movers[0].position),"left_disabled":left.get_child(0).disabled}
    check(left.get_meta("top_y")<2.7 and left.get_child(0).disabled and left.collision_layer==0 and right.collision_layer==2 and absf(right.get_meta("top_y")-2.85)<0.001,"left-only release retained")
    report.failures=failures;report.game=ProjectSettings.globalize_path("res://"); report.expected_width=want
    var f=FileAccess.open(outdir.path_join("probe.json"),FileAccess.WRITE)
    if not f: push_error("Could not save receipt");quit(1);return
    f.store_string(JSON.stringify(report,"  ")); f.close()
    print("STAGE_ACCEPTANCE_COMPLETE width=",want," both_supported=",both," failures=",failures.size())
    # Let the audio thread drain before terminating this isolated fixed-step process.
    var music=root.get_node_or_null("MusicDirector")
    if music:
        music.set_process(false)
        for player in music.players: player.stop(); player.stream=null
    arena.show_setup()
    await ticks(40)
    quit(0 if failures.is_empty() else 1)
