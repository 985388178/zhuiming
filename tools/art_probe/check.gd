extends SceneTree

func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 2 or args[0].to_int() <= 0 or args[1].to_int() <= 0:
		push_error("Expected positive icon size and count")
		quit(1)
		return
	var size := args[0].to_int()
	var count := args[1].to_int()
	for index in range(count):
		var path := "res://icons/%d.png" % index
		if call("check_icon", path, size) != true:
			push_error("Invalid icon: %s" % path)
			quit(1)
			return
	print("ART_IMPORT_OK count=%d size=%d" % [count, size])
	quit(0)

func check_icon(path: String, size: int) -> bool:
	var texture := ResourceLoader.load(path) as CompressedTexture2D
	if texture == null:
		push_error("Expected CompressedTexture2D")
		return false
	if texture.get_width() != size or texture.get_height() != size:
		push_error("Expected %dx%d, got %dx%d" % [size, size, texture.get_width(), texture.get_height()])
		return false
	var pixels := texture.get_image()
	var source := Image.load_from_file(ProjectSettings.globalize_path(path))
	if pixels == null or source == null or source.get_format() != Image.FORMAT_RGBA8:
		push_error("Expected readable RGBA8 PNG and imported pixels")
		return false
	if pixels.get_size() != Vector2i(size, size) or source.get_size() != pixels.get_size():
		push_error("Source or imported pixel dimensions differ")
		return false
	pixels.convert(Image.FORMAT_RGBA8)
	var original := source.get_data()
	var imported := pixels.get_data()
	var visible := false
	var transparent := false
	for offset in range(3, original.size(), 4):
		var alpha := imported[offset]
		if alpha != original[offset]:
			push_error("Imported alpha differs at pixel %d" % (offset >> 2))
			return false
		visible = visible or alpha > 0
		transparent = transparent or alpha < 255
	if not visible or not transparent:
		push_error("Icon is fully transparent or fully opaque")
		return false
	return true
