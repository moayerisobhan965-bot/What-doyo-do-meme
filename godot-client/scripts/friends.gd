extends Control
## Freunde: Freundschaftsanfragen ansehen/annehmen/ablehnen + Anfrage per Username senden

var _status: Label
var _requests_button: Button
var _send_button: Button
var _requests_panel: VBoxContainer
var _send_panel: PanelContainer
var _incoming_box: VBoxContainer
var _outgoing_box: VBoxContainer
var _friends_box: VBoxContainer
var _username_input: LineEdit
var _send_request_button: Button
var _busy := false
var _data: Dictionary = {}

func _ready() -> void:
	if not Global.is_logged_in() or Global.is_guest():
		get_tree().change_scene_to_file("res://scenes/menu.tscn" if Global.is_logged_in() else "res://scenes/main_menu.tscn")
		return
	_build_ui()
	_load_friends()

func _build_ui() -> void:
	add_child(UI.background())

	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(scroll)

	var center := CenterContainer.new()
	center.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 14)
	outer.custom_minimum_size = Vector2(680, 0)
	center.add_child(outer)

	outer.add_child(UI.title("👥 Freunde", 48))

	var button_row := HBoxContainer.new()
	button_row.add_theme_constant_override("separation", 12)
	outer.add_child(button_row)
	_requests_button = UI.button("📥 Freundschaftsanfragen", 22)
	_requests_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_requests_button.pressed.connect(_show_requests)
	button_row.add_child(_requests_button)
	_send_button = UI.button_secondary("➕ Freundschaftsanfrage senden", 22)
	_send_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_send_button.pressed.connect(_show_send)
	button_row.add_child(_send_button)

	_status = UI.label("", 21, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(0, 48)
	outer.add_child(_status)

	# Anfragen-Ansicht
	_requests_panel = VBoxContainer.new()
	_requests_panel.add_theme_constant_override("separation", 12)
	outer.add_child(_requests_panel)

	var inc_panel := UI.panel()
	_requests_panel.add_child(inc_panel)
	var inc_box := VBoxContainer.new()
	inc_box.add_theme_constant_override("separation", 8)
	inc_panel.add_child(inc_box)
	inc_box.add_child(UI.label("📥 Eingehende Anfragen", 26, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_incoming_box = VBoxContainer.new()
	_incoming_box.add_theme_constant_override("separation", 8)
	inc_box.add_child(_incoming_box)

	var out_panel := UI.panel()
	_requests_panel.add_child(out_panel)
	var out_box := VBoxContainer.new()
	out_box.add_theme_constant_override("separation", 8)
	out_panel.add_child(out_box)
	out_box.add_child(UI.label("📤 Gesendete Anfragen", 26, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_outgoing_box = VBoxContainer.new()
	_outgoing_box.add_theme_constant_override("separation", 8)
	out_box.add_child(_outgoing_box)

	var friends_panel := UI.panel()
	_requests_panel.add_child(friends_panel)
	var friends_box := VBoxContainer.new()
	friends_box.add_theme_constant_override("separation", 8)
	friends_panel.add_child(friends_box)
	friends_box.add_child(UI.label("✅ Meine Freunde", 26, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_friends_box = VBoxContainer.new()
	_friends_box.add_theme_constant_override("separation", 8)
	friends_box.add_child(_friends_box)

	# Anfrage senden-Ansicht
	_send_panel = UI.panel()
	_send_panel.visible = false
	outer.add_child(_send_panel)
	var send_box := VBoxContainer.new()
	send_box.add_theme_constant_override("separation", 14)
	_send_panel.add_child(send_box)
	send_box.add_child(UI.label("Freundschaftsanfrage senden", 26, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_username_input = UI.line_edit("Username eingeben", false)
	send_box.add_child(_username_input)
	_send_request_button = UI.button("Anfrage senden", 26)
	_send_request_button.pressed.connect(_on_send_request_pressed)
	send_box.add_child(_send_request_button)

	var back := UI.button_secondary("← Zurück zum Menü", 24)
	back.pressed.connect(_go_menu)
	outer.add_child(back)

func _show_requests() -> void:
	_requests_panel.visible = true
	_send_panel.visible = false
	_load_friends()

func _show_send() -> void:
	_requests_panel.visible = false
	_send_panel.visible = true
	_set_status("")

func _load_friends() -> void:
	Global.http(HTTPClient.METHOD_GET, "/api/friends", null, _on_friends_result)

func _on_friends_result(_result: int, code: int, text: String) -> void:
	if code != 200:
		_set_status(_error_text(code, text), UI.RED)
		return
	var data = JSON.parse_string(text)
	if not (data is Dictionary):
		return
	_data = data
	_render_lists()

func _render_lists() -> void:
	_clear(_incoming_box)
	_clear(_outgoing_box)
	_clear(_friends_box)

	var incoming: Array = _data.get("incoming", [])
	if incoming.is_empty():
		_incoming_box.add_child(UI.label("Keine eingehenden Anfragen.", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	else:
		for req in incoming:
			var u: Dictionary = req.get("from_user", {})
			var row := HBoxContainer.new()
			row.add_theme_constant_override("separation", 8)
			_incoming_box.add_child(row)
			var lbl := UI.label(str(u.get("username", "?")), 24, UI.TEXT)
			lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			row.add_child(lbl)
			var accept_btn := UI.button("Annehmen", 20)
			accept_btn.pressed.connect(_on_respond.bind(int(req.get("id", 0)), true))
			row.add_child(accept_btn)
			var decline_btn := UI.button_danger("Ablehnen", 20)
			decline_btn.pressed.connect(_on_respond.bind(int(req.get("id", 0)), false))
			row.add_child(decline_btn)

	var outgoing: Array = _data.get("outgoing", [])
	if outgoing.is_empty():
		_outgoing_box.add_child(UI.label("Keine gesendeten Anfragen.", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	else:
		for req in outgoing:
			var u: Dictionary = req.get("to_user", {})
			_outgoing_box.add_child(UI.label("Wartet auf %s ..." % str(u.get("username", "?")), 22, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER))

	var friends: Array = _data.get("friends", [])
	if friends.is_empty():
		_friends_box.add_child(UI.label("Noch keine Freunde.", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	else:
		for f in friends:
			_friends_box.add_child(UI.label("👤 " + str(f.get("username", "?")), 24, UI.GREEN, HORIZONTAL_ALIGNMENT_CENTER))

func _clear(box: Node) -> void:
	for c in box.get_children():
		box.remove_child(c)
		c.queue_free()

func _on_respond(request_id: int, accept: bool) -> void:
	if _busy:
		return
	_busy = true
	_set_status("Anfrage wird bearbeitet...")
	Global.http(HTTPClient.METHOD_POST, "/api/friends/respond",
		{"request_id": request_id, "accept": accept}, _on_respond_result)

func _on_respond_result(_result: int, code: int, text: String) -> void:
	_busy = false
	if code == 200:
		var data = JSON.parse_string(text)
		_set_status("✅ " + str(data.get("message", "Erledigt.")) if data is Dictionary else "✅ Erledigt.", UI.GREEN)
		_load_friends()
	else:
		_set_status(_error_text(code, text), UI.RED)

func _on_send_request_pressed() -> void:
	if _busy:
		return
	var username := _username_input.text.strip_edges()
	if username == "":
		_set_status("Bitte Username eingeben.", UI.RED)
		return
	_busy = true
	_send_request_button.disabled = true
	_set_status("Anfrage wird gesendet...")
	Global.http(HTTPClient.METHOD_POST, "/api/friends/request",
		{"username": username}, _on_send_request_result)

func _on_send_request_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_send_request_button.disabled = false
	if code == 200:
		var data = JSON.parse_string(text)
		_set_status("✅ " + str(data.get("message", "Gesendet.")) if data is Dictionary else "✅ Gesendet.", UI.GREEN)
		_username_input.text = ""
		_load_friends()
	else:
		_set_status(_error_text(code, text), UI.RED)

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

func _go_menu() -> void:
	get_tree().change_scene_to_file("res://scenes/menu.tscn")

func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		_go_menu()
