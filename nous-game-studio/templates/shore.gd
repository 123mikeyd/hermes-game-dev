extends Node3D

const SPAWN := Vector3(-6, .52, 0)
const JUMP_SCALE := @JUMP_SCALE@
const TASK := "01   /   Reach the amber beacon"
@onready var player: CharacterBody3D = $Player
@onready var status: Label = $HUD/Header/Status
var won := false
var goal_x: float

func _ready() -> void:
	bind_keys("west", [KEY_A, KEY_LEFT])
	bind_keys("east", [KEY_D, KEY_RIGHT])
	bind_keys("leap", [KEY_SPACE])
	bind_keys("restart", [KEY_R])
	for pier in ["WestPier", "EastPier"]:
		var deck := $Arena.find_child(pier, true, false) as MeshInstance3D
		var bounds := deck.get_aabb()
		var body := StaticBody3D.new()
		deck.add_child(body)
		var collider := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = bounds.size
		collider.shape = box
		collider.position = bounds.get_center()
		body.add_child(collider)
	var lens := $Arena.find_child("SignalLens", true, false) as Node3D
	goal_x = lens.global_position.x

func bind_keys(action: StringName, keys: Array) -> void:
	if InputMap.has_action(action):
		return
	InputMap.add_action(action)
	for code in keys:
		var key := InputEventKey.new()
		key.physical_keycode = code
		InputMap.action_add_event(action, key)

func _physics_process(delta: float) -> void:
	if Input.is_action_just_pressed("restart") or player.position.y < -4:
		player.position = SPAWN
		player.velocity = Vector3.ZERO
		won = false
		status.text = TASK
		return
	if won:
		return
	var axis := Input.get_axis("west", "east")
	player.velocity.x = 5.4 * axis
	player.velocity.y -= 18.0 * delta
	if player.is_on_floor() and Input.is_action_just_pressed("leap"):
		player.velocity.y = 7.0 * JUMP_SCALE
	player.move_and_slide()
	$Player/Suit.rotation.z = lerp_angle($Player/Suit.rotation.z, -axis * 0.13, 0.20)
	if absf(player.position.x - goal_x) < .5 and player.is_on_floor():
		won = true
		status.text = "SIGNAL RESTORED     /     R to run again"
		print("TIDE_RELAY_GOAL")
