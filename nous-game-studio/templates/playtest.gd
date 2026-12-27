extends SceneTree

func _initialize() -> void:
	call_deferred("play")

func ticks(n: int) -> void:
	for i in n:
		await physics_frame

func key(code: Key, down: bool) -> void:
	var e := InputEventKey.new()
	e.keycode = code
	e.physical_keycode = code
	e.pressed = down
	Input.parse_input_event(e)
	Input.flush_buffered_events()

func fail(message: String) -> void:
	push_error(message)
	quit(1)

func play() -> void:
	change_scene_to_file(ProjectSettings.get_setting("application/run/main_scene"))
	await scene_changed
	await ticks(15)
	var level := current_scene
	var pilot: CharacterBody3D = level.get_node("Player")
	var result := {"spawn_x": pilot.position.x, "input": "Godot InputEventKey; fixed 60 Hz"}
	if not pilot.is_on_floor() or level.won:
		fail("Must start on the uncompleted west pier")
		return
	key(KEY_A, true)
	await ticks(7)
	key(KEY_A, false)
	result.left_x = pilot.position.x
	if result.left_x >= result.spawn_x - .3:
		fail("A did not move west")
		return
	key(KEY_RIGHT, true)
	for i in 100:
		if pilot.position.x > -1.15:
			break
		await ticks(1)
	result.takeoff_x = pilot.position.x
	if absf(pilot.position.x + 1.1) > .12 or not pilot.is_on_floor():
		fail("Right arrow did not reach takeoff point on deck")
		return
	var start_y := pilot.position.y
	var peak := start_y
	key(KEY_SPACE, true)
	await ticks(2)
	key(KEY_SPACE, false)
	for i in 180:
		peak = maxf(peak, pilot.position.y)
		if level.won:
			break
		await ticks(1)
	key(KEY_RIGHT, false)
	result.apex_rise = peak - start_y
	result.won = level.won
	result.goal_x = pilot.position.x
	if result.apex_rise < .5 or not level.won or pilot.position.x < 5.5:
		fail("Jump and east movement must reach the beacon: " + str(result))
		return
	key(KEY_R, true)
	await ticks(2)
	key(KEY_R, false)
	await ticks(10)
	result.restart_x = pilot.position.x
	result.won_after_restart = level.won
	if not is_equal_approx(result.spawn_x, result.restart_x) or level.won or not pilot.is_on_floor():
		fail("R did not restore playable starting state")
		return
	print("TIDE_RELAY_PASS ", JSON.stringify(result))
	quit()
