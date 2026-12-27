extends SceneTree
## Opt in with: Godot --path <private-game> --script <absolute-path>/play_stage.gd
## No game files, roster entries, persistent menu settings or controls are overwritten.
var arena

func _initialize() -> void:
    call_deferred("_launch")

func _launch() -> void:
    var scene = load("res://scenes/main.tscn")
    if not scene is PackedScene:
        push_error("Missing Legends match scene"); quit(1); return
    arena = scene.instantiate()
    root.add_child(arena)
    current_scene = arena
    var index: int = arena.SetupScript.LEVEL_IDS.find("weaver")
    if index < 0:
        push_error("No Hermes Weaver level in this project"); quit(1); return
    arena.setup.level.select(index)
    if not _match("bot"):
        push_error("Could not start Teknium versus Doge Man on Hermes Weaver"); quit(1); return
    print("STAGE_PLAYER Weaver | P1 Teknium human | P2 Doge Man normal CPU")
    _after_launch()

func _match(opponent_kind: String) -> bool:
    var slots = arena.Config.default_slots()
    slots[0].merge({"kind":"human", "character":"teknium", "costume":"01", "device":-1}, true)
    slots[1].merge({"kind":opponent_kind, "character":"doge_man", "costume":"01", "difficulty":"normal"}, true)
    slots[2].kind = "empty"; slots[3].kind = "empty"
    return (arena.start_match(slots, false) and arena.active_level == "weaver" and arena.fighters.size() == 2
        and arena.stage_theme.get_script().resource_path == "res://scripts/weaver_match_stage.gd"
        and arena.player_one.character_id == "teknium" and arena.player_one.control_type == "human"
        and arena.player_two.character_id == "doge_man" and arena.player_two.control_type == opponent_kind)

func _after_launch() -> void:
    pass # Player keeps the normal match countdown, AI, pause, results and controls.
