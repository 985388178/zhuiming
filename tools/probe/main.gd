extends Node

func _ready() -> void:
	print("PROBE_READY " + ("release" if OS.has_feature("release") else "editor"))
	if DisplayServer.get_name() != "headless" or OS.has_feature("release"):
		get_tree().quit(0)
