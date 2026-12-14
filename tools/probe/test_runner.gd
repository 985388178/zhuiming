extends SceneTree

func _initialize() -> void:
	var ok: bool = call("check_main") == true
	print("PROBE_TEST_PASS" if ok else "PROBE_TEST_FAIL")
	quit(0 if ok else 1)

func check_main() -> bool:
	var scene_path: String = ProjectSettings.get_setting("application/run/main_scene", "")
	var scene := load(scene_path) as PackedScene
	if scene == null:
		return false
	var node := scene.instantiate()
	var expected: String = "BrokenName" if "--negative" in OS.get_cmdline_user_args() else "ToolchainProbe"
	var ok: bool = node.name == expected and node.has_method("_ready") and node.get_script() != null
	node.free()
	return ok
