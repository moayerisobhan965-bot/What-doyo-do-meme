extends Control
## Profil einrichten: Username + Profilbild (Standard: brauner Mann)

const DEFAULT_AVATAR_ID := "brown_man"
const AVATAR_LIST_FALLBACK := [
	{"id": "brown_man", "name": "Klassischer Mann", "url": "/avatars/brown_man.png"},
	{"id": "light_man", "name": "Mann hell", "url": "/avatars/light_man.png"},
	{"id": "dark_man", "name": "Mann dunkel", "url": "/avatars/dark_man.png"},
	{"id": "brown_woman", "name": "Frau braun", "url": "/avatars/brown_woman.png"},
	{"id": "light_woman", "name": "Frau hell", "url": "/avatars/light_woman.png"},
	{"id": "robot", "name": "Roboter", "url": "/avatars/robot.png"},
	{"id": "cat", "name": "Katze", "url": "/avatars/cat.png"},
	{"id": "ninja", "name": "Ninja", "url": "/avatars/ninja.png"},
]

var _username: LineEdit
var _status: Label
var _preview: TextureRect
var _save_button: Button
var _avatar_buttons: Dictionary = {}
var _avatars: Array = AVATAR_LIST_FALLBACK
var _selected_avatar_url := "/avatars/brown_man.png"
var _busy := false

func _ready() -> void:
	if not Global.is_logged_in():
		get_tree().change_scene_to_file("res://scenes/main_menu.tscn")
		return
	_build_ui()
	_select_avatar(_selected_avatar_url)
	Global.http(HTTPClient.METHOD_GET, "/api/avatars", null, _on_avatars_result)

func _build_ui() -> void:
	add_child(UI.background())

	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(scroll)

	var center := CenterContainer.new()
	center.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 18)
	outer.custom_minimum_size = Vector2(660, 0)
	center.add_child(outer)

	outer.add_child(UI.title("👤 Profil einrichten", 46))
	outer.add_child(UI.label("Wähle deinen Username und dein Profilbild.", 22, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

	var panel := UI.panel()
	outer.add_child(panel)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 14)
	panel.add_child(box)

	var preview_center := CenterContainer.new()
	box.add_child(preview_center)
	_preview = TextureRect.new()
	_preview.custom_minimum_size = Vector2(150, 150)
	_preview.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_preview.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	preview_center.add_child(_preview)

	_username = UI.line_edit("Username (min. 3 Zeichen)", false)
	_username.max_length = 50
	var current_name := str(Global.user.get("username", ""))
	if not bool(Global.user.get("profile_completed", false)) and current_name.begins_with("spieler"):
		_username.text = ""
	else:
		_username.text = current_name
	box.add_child(_username)

	box.add_child(UI.label("Profilbild auswählen:", 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	var grid := GridContainer.new()
	grid.columns = 4
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 10)
	grid.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	box.add_child(grid)
	_build_avatar_grid(grid)

	_status = UI.label("", 21, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(0, 52)
	outer.add_child(_status)

	_save_button = UI.button("✅ Weiter", 28)
	_save_button.pressed.connect(_on_save_pressed)
	outer.add_child(_save_button)

	var logout_button := UI.button_secondary("Abmelden", 22)
	logout_button.pressed.connect(_on_logout_pressed)
	outer.add_child(logout_button)

	var default_url := str(Global.user.get("avatar_url", "/avatars/brown_man.png"))
	if default_url == "":
		default_url = "/avatars/brown_man.png"
	_selected_avatar_url = default_url

func _build_avatar_grid(grid: GridContainer) -> void:
	for child in grid.get_children():
		grid.remove_child(child)
		child.queue_free()
	_avatar_buttons.clear()
	for a in _avatars:
		var url := str(a.get("url", ""))
		var btn := UI.button("", 18, UI.PANEL)
		btn.custom_minimum_size = Vector2(140, 140)
		btn.pressed.connect(_select_avatar.bind(url))
		grid.add_child(btn)
		var tex := TextureRect.new()
		tex.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		tex.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		tex.mouse_filter = Control.MOUSE_FILTER_IGNORE
		btn.add_child(tex)
		tex.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		tex.offset_left = 10
		tex.offset_top = 10
		tex.offset_right = -10
		tex.offset_bottom = -10
		Global.fetch_texture(url, _set_texture.bind(tex))
		_avatar_buttons[url] = btn

func _on_avatars_result(_result: int, code: int, text: String) -> void:
	if code != 200:
		return
	var data = JSON.parse_string(text)
	if data is Dictionary and data.get("avatars") is Array and not data["avatars"].is_empty():
		_avatars = data["avatars"]
		var default_id := str(data.get("default", DEFAULT_AVATAR_ID))
		for grid in _find_grids(self):
			_build_avatar_grid(grid)
			break
		if _selected_avatar_url == "":
			_selected_avatar_url = "/avatars/%s.png" % default_id
		_select_avatar(_selected_avatar_url)

func _find_grids(node: Node) -> Array:
	var out := []
	if node is GridContainer:
		out.append(node)
	for c in node.get_children():
		out.append_array(_find_grids(c))
	return out

func _set_texture(texture: ImageTexture, tex: TextureRect) -> void:
	if tex != null and is_instance_valid(tex) and texture != null:
		tex.texture = texture

func _select_avatar(url: String) -> void:
	_selected_avatar_url = url
	Global.fetch_texture(url, _on_preview_texture)
	for u in _avatar_buttons:
		var btn: Button = _avatar_buttons[u]
		var sb: StyleBoxFlat = UI._sb(UI.GREEN if u == url else UI.PANEL)
		if u == url:
			sb.border_color = UI.GOLD
			sb.set_border_width_all(4)
		btn.add_theme_stylebox_override("normal", sb)

func _valid_username(name: String) -> bool:
	if name == "":
		return false
	for i in name.length():
		var c := name[i]
		if c == "_":
			continue
		if c >= "a" and c <= "z":
			continue
		if c >= "A" and c <= "Z":
			continue
		if c >= "0" and c <= "9":
			continue
		return false
	return true

func _on_preview_texture(tex: ImageTexture) -> void:
	if _preview != null and is_instance_valid(_preview) and tex != null:
		_preview.texture = tex

func _on_save_pressed() -> void:
	if _busy:
		return
	var username := _username.text.strip_edges()
	if username.length() < 3:
		_set_status("Username muss mind. 3 Zeichen haben.", UI.RED)
		return
	if not _valid_username(username):
		_set_status("Nur Buchstaben, Zahlen und Unterstriche erlaubt.", UI.RED)
		return
	_busy = true
	_save_button.disabled = true
	_set_status("Profil wird gespeichert...")
	Global.http(HTTPClient.METHOD_PUT, "/api/users/me/profile",
		{"username": username, "avatar_url": _selected_avatar_url}, _on_save_result)

func _on_save_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_save_button.disabled = false
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("id"):
			Global.update_user(data)
			_set_status("✅ Profil gespeichert!", UI.GREEN)
			get_tree().change_scene_to_file("res://scenes/menu.tscn")
		else:
			_set_status("Unerwartete Server-Antwort.", UI.RED)
	else:
		_set_status(_error_text(code, text), UI.RED)

func _on_logout_pressed() -> void:
	Global.logout()
	get_tree().change_scene_to_file("res://scenes/main_menu.tscn")

func _set_status(text: String, color: Color = UI.MUTED) -> void:
	_status.text = text
	_status.add_theme_color_override("font_color", color)

func _error_text(code: int, text: String) -> String:
	var data = JSON.parse_string(text)
	if data is Dictionary and data.has("detail"):
		if data["detail"] is String:
			return "❌ " + str(data["detail"])
		return "❌ Ungültige Eingabe"
	return "❌ Fehler " + str(code)

func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		# Nicht abmelden: erstes Profil -> App beenden, sonst zurück zum Menü
		if bool(Global.user.get("profile_completed", false)):
			get_tree().change_scene_to_file("res://scenes/menu.tscn")
		else:
			get_tree().quit()
