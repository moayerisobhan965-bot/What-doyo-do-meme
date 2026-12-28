extends Control
## Chat mit Freunden (nur mit Freunden, ein oder mehrere auswählbar)

var _friends_box: VBoxContainer
var _chat_scroll: ScrollContainer
var _chat_log: VBoxContainer
var _input: LineEdit
var _send_button: Button
var _status: Label
var _checks: Dictionary = {}          # friend_id (int) -> CheckBox
var _selected_ids: Array = []
var _messages: Array = []
var _poll_timer := 0.0
var _fetching := false
var _fetch_pending := false
var _fetch_gen := 0
var _sending := false
var _has_selection := false

func _ready() -> void:
	if not Global.is_logged_in() or Global.is_guest():
		get_tree().change_scene_to_file("res://scenes/menu.tscn" if Global.is_logged_in() else "res://scenes/main_menu.tscn")
		return
	_build_ui()
	Global.http(HTTPClient.METHOD_GET, "/api/friends", null, _on_friends_result)

func _process(delta: float) -> void:
	if _selected_ids.is_empty():
		return
	_poll_timer += delta
	if _poll_timer >= 2.0:
		_poll_timer = 0.0
		_request_fetch()

func _build_ui() -> void:
	add_child(UI.background())

	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 12)
	outer.custom_minimum_size = Vector2(680, 0)
	center.add_child(outer)

	outer.add_child(UI.title("💬 Chat mit Freunden", 42))
	var filter_hint := UI.label("Frische Sprüche sind ok – Beleidigungen werden automatisch zu ####.", 17, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	filter_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	outer.add_child(filter_hint)

	var friends_panel := UI.panel()
	outer.add_child(friends_panel)
	var fp_box := VBoxContainer.new()
	fp_box.add_theme_constant_override("separation", 8)
	friends_panel.add_child(fp_box)
	fp_box.add_child(UI.label("Freunde auswählen (einer oder mehrere):", 22, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	var fscroll := ScrollContainer.new()
	fscroll.custom_minimum_size = Vector2(0, 130)
	fp_box.add_child(fscroll)
	_friends_box = VBoxContainer.new()
	_friends_box.add_theme_constant_override("separation", 4)
	_friends_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	fscroll.add_child(_friends_box)

	var chat_panel := UI.panel()
	outer.add_child(chat_panel)
	var cbox := VBoxContainer.new()
	cbox.add_theme_constant_override("separation", 8)
	chat_panel.add_child(cbox)
	_chat_scroll = ScrollContainer.new()
	_chat_scroll.custom_minimum_size = Vector2(0, 280)
	_chat_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	cbox.add_child(_chat_scroll)
	_chat_log = VBoxContainer.new()
	_chat_log.add_theme_constant_override("separation", 8)
	_chat_log.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_chat_scroll.add_child(_chat_log)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	cbox.add_child(row)
	_input = UI.line_edit("Nachricht schreiben...", false, 22)
	_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_input.max_length = 1000
	row.add_child(_input)
	_send_button = UI.button("Senden", 22)
	_send_button.custom_minimum_size = Vector2(150, 64)
	_send_button.pressed.connect(_on_send_pressed)
	row.add_child(_send_button)

	_status = UI.label("Wähle mindestens einen Freund aus.", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(0, 44)
	outer.add_child(_status)

	var back := UI.button_secondary("← Zurück zum Menü", 24)
	back.pressed.connect(_go_menu)
	outer.add_child(back)

func _on_friends_result(_result: int, code: int, text: String) -> void:
	if code != 200:
		_set_status(_error_text(code, text), UI.RED)
		return
	var data = JSON.parse_string(text)
	if not (data is Dictionary):
		return
	for c in _friends_box.get_children():
		_friends_box.remove_child(c)
		c.queue_free()
	_checks.clear()
	var friends: Array = data.get("friends", [])
	if friends.is_empty():
		_friends_box.add_child(UI.label("Noch keine Freunde. Füge zuerst Freunde hinzu!", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
		return
	for f in friends:
		var fid := int(f.get("id", 0))
		var cb := CheckBox.new()
		cb.text = str(f.get("username", "?"))
		cb.add_theme_font_size_override("font_size", 22)
		cb.toggled.connect(_on_friend_toggled.bind(fid))
		_friends_box.add_child(cb)
		_checks[fid] = cb

func _on_friend_toggled(pressed: bool, fid: int) -> void:
	if pressed:
		if not _selected_ids.has(fid):
			_selected_ids.append(fid)
	else:
		_selected_ids.erase(fid)
	_selected_ids.sort()
	_messages.clear()
	_render_messages()
	if _selected_ids.is_empty():
		_has_selection = false
		_set_status("Wähle mindestens einen Freund aus.", UI.MUTED)
	else:
		_has_selection = true
		_set_status("%d Freund(e) ausgewählt." % _selected_ids.size(), UI.GREEN)
		_poll_timer = 0.0
		_request_fetch()
	if _selected_ids.is_empty():
		_fetch_gen += 1
		_fetch_pending = false
		_messages.clear()
		_render_messages()

func _ids_param(ids: Array) -> String:
	var parts := PackedStringArray()
	for fid in ids:
		parts.append(str(int(fid)))
	return ",".join(parts)

func _request_fetch() -> void:
	if _selected_ids.is_empty():
		_fetch_pending = false
		return
	_fetch_gen += 1
	_fetch_pending = true
	if not _fetching:
		_start_fetch()

func _start_fetch() -> void:
	if _selected_ids.is_empty():
		_fetching = false
		_fetch_pending = false
		return
	_fetching = true
	_fetch_pending = false
	var gen := _fetch_gen
	var ids: Array = _selected_ids.duplicate()
	Global.http(HTTPClient.METHOD_GET, "/api/chat/friends?friend_ids=" + _ids_param(ids),
		null, _on_fetch_result.bind(gen))

func _on_fetch_result(_result: int, code: int, text: String, gen: int) -> void:
	_fetching = false
	if gen != _fetch_gen:
		# Auswahl hat sich während der Anfrage geändert → alte Antwort verwerfen
		if not _selected_ids.is_empty():
			_start_fetch()
		return
	if code != 200:
		if _has_selection:
			_set_status(_error_text(code, text), UI.RED)
	else:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.get("messages") is Array:
			_messages = data["messages"]
			_render_messages()
	if _fetch_pending and not _selected_ids.is_empty():
		_fetch_pending = false
		_fetch_gen += 1
		_start_fetch()

func _on_send_pressed() -> void:
	if _sending:
		return
	if _selected_ids.is_empty():
		_set_status("Bitte zuerst mindestens einen Freund auswählen.", UI.RED)
		return
	var msg := _input.text.strip_edges()
	if msg == "":
		return
	_sending = true
	_send_button.disabled = true
	Global.http(HTTPClient.METHOD_POST, "/api/chat/friends",
		{"friend_ids": _selected_ids, "text": msg}, _on_send_result)

func _on_send_result(_result: int, code: int, text: String) -> void:
	_sending = false
	_send_button.disabled = false
	if code == 200:
		_input.text = ""
		_request_fetch()
	else:
		_set_status(_error_text(code, text), UI.RED)

func _render_messages() -> void:
	for c in _chat_log.get_children():
		_chat_log.remove_child(c)
		c.queue_free()
	if _messages.is_empty():
		var hint := "Noch keine Nachrichten." if _has_selection else "Wähle Freunde aus, um zu chatten."
		_chat_log.add_child(UI.label(hint, 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
		return
	for msg in _messages:
		var sender_id := int(msg.get("sender_id", 0))
		var mine := sender_id == int(Global.user.get("id", -1))
		var line := "%s: %s" % [str(msg.get("sender_name", "?")), str(msg.get("text", ""))]
		var color := UI.GREEN if mine else UI.TEXT
		var lbl := UI.label(line, 21, color, HORIZONTAL_ALIGNMENT_LEFT)
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_chat_log.add_child(lbl)
	call_deferred("_scroll_to_bottom")

func _scroll_to_bottom() -> void:
	if _chat_scroll != null and is_instance_valid(_chat_scroll):
		_chat_scroll.scroll_vertical = int(_chat_scroll.get_v_scroll_bar().max_value)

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
