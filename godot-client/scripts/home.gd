extends Control
## Spielen: Raum erstellen, Code beitreten, Random Match, Freunde-Einladungen

var _stats: Label
var _guest_hint: Label
var _status: Label
var _code_input: LineEdit
var _join_button: Button
var _create_button: Button
var _random_button: Button
var _invites_button: Button
var _invites_panel: VBoxContainer
var _invites_box: VBoxContainer
var _players_value: Label
var _rounds_option: OptionButton
var _joining := false
var _busy := false
var _player_count := 4
var _rounds_limit := 0

func _ready() -> void:
	if not Global.is_logged_in():
		get_tree().change_scene_to_file("res://scenes/main_menu.tscn")
		return
	_build_ui()
	Global.ws_message.connect(_on_ws_message)
	Global.ws_open.connect(_on_ws_open)
	Global.ws_closed.connect(_on_ws_closed)
	Global.ws_error.connect(_on_ws_error)
	_load_stats()

func _exit_tree() -> void:
	if Global.ws_message.is_connected(_on_ws_message):
		Global.ws_message.disconnect(_on_ws_message)
	if Global.ws_open.is_connected(_on_ws_open):
		Global.ws_open.disconnect(_on_ws_open)
	if Global.ws_closed.is_connected(_on_ws_closed):
		Global.ws_closed.disconnect(_on_ws_closed)
	if Global.ws_error.is_connected(_on_ws_error):
		Global.ws_error.disconnect(_on_ws_error)

func _build_ui() -> void:
	add_child(UI.background())

	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(scroll)
	var center := CenterContainer.new()
	center.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 16)
	outer.custom_minimum_size = Vector2(660, 0)
	center.add_child(outer)

	var top_row := HBoxContainer.new()
	top_row.add_theme_constant_override("separation", 10)
	outer.add_child(top_row)
	var menu_btn := UI.button_secondary("← Menü", 22)
	menu_btn.custom_minimum_size = Vector2(150, 60)
	menu_btn.pressed.connect(_on_menu_pressed)
	top_row.add_child(menu_btn)
	var title_lbl := UI.label("🎮 Spielen", 42, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_row.add_child(title_lbl)

	_stats = UI.label("Spiele: - | Siege: -", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	outer.add_child(_stats)

	_guest_hint = UI.label("🎮 Gast-Modus: Dein Fortschritt bleibt erhalten, solange du eingeloggt bist.", 18, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
	_guest_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_guest_hint.visible = Global.is_guest()
	outer.add_child(_guest_hint)

	var panel := UI.panel()
	outer.add_child(panel)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 12)
	panel.add_child(box)

	box.add_child(UI.label("Neues Spiel erstellen:", 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))

	var players_row := HBoxContainer.new()
	players_row.add_theme_constant_override("separation", 12)
	box.add_child(players_row)
	var players_title := UI.label("Spieler:", 24, UI.TEXT)
	players_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	players_row.add_child(players_title)
	var minus_btn := UI.button_secondary("−", 28)
	minus_btn.custom_minimum_size = Vector2(70, 66)
	minus_btn.pressed.connect(_on_players_minus)
	players_row.add_child(minus_btn)
	_players_value = UI.label(str(_player_count), 30, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
	_players_value.custom_minimum_size = Vector2(80, 0)
	players_row.add_child(_players_value)
	var plus_btn := UI.button_secondary("+", 28)
	plus_btn.custom_minimum_size = Vector2(70, 66)
	plus_btn.pressed.connect(_on_players_plus)
	players_row.add_child(plus_btn)

	var rounds_row := HBoxContainer.new()
	rounds_row.add_theme_constant_override("separation", 12)
	box.add_child(rounds_row)
	var rounds_title := UI.label("Runden:", 24, UI.TEXT)
	rounds_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	rounds_row.add_child(rounds_title)
	_rounds_option = OptionButton.new()
	_rounds_option.add_theme_font_size_override("font_size", 22)
	_rounds_option.custom_minimum_size = Vector2(300, 62)
	_rounds_option.focus_mode = Control.FOCUS_NONE
	_rounds_option.add_item("5 Runden", 0)
	_rounds_option.add_item("10 Runden", 1)
	_rounds_option.add_item("20 Runden", 2)
	_rounds_option.add_item("Unbegrenzt (bis 5 Punkte)", 3)
	_rounds_option.select(3)
	rounds_row.add_child(_rounds_option)

	_create_button = UI.button("🆕 Raum erstellen", 28)
	_create_button.pressed.connect(_on_create_pressed)
	box.add_child(_create_button)

	box.add_child(HSeparator.new())
	box.add_child(UI.label("Oder Raumcode eingeben:", 22, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 12)
	box.add_child(row)
	_code_input = UI.line_edit("4-stelliger Code", false, 24)
	_code_input.virtual_keyboard_type = LineEdit.KEYBOARD_TYPE_PHONE
	_code_input.max_length = 4
	_code_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(_code_input)
	_join_button = UI.button_secondary("Beitreten", 24)
	_join_button.custom_minimum_size = Vector2(180, 66)
	_join_button.pressed.connect(_on_join_pressed)
	row.add_child(_join_button)

	# Zwei neue Buttons: Random Match + Freunde beitreten (Einladungen)
	var extra_row := HBoxContainer.new()
	extra_row.add_theme_constant_override("separation", 12)
	box.add_child(extra_row)
	_random_button = UI.button("🎲 Random Match", 24, UI.PANEL_LIGHT)
	_random_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_random_button.pressed.connect(_on_random_pressed)
	extra_row.add_child(_random_button)
	_invites_button = UI.button("👥 Freunde beitreten", 24, UI.PANEL_LIGHT)
	_invites_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_invites_button.pressed.connect(_on_invites_pressed)
	_invites_button.visible = not Global.is_guest()
	extra_row.add_child(_invites_button)

	var random_hint := UI.label("🎲 Random Match: Wartende mit gleicher Spielerzahl und gleichen Runden werden automatisch zusammengebracht.", 17, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	random_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	box.add_child(random_hint)

	_invites_panel = VBoxContainer.new()
	_invites_panel.add_theme_constant_override("separation", 8)
	_invites_panel.visible = false
	box.add_child(_invites_panel)
	_invites_panel.add_child(UI.label("📨 Freundschafts-Einladungen", 22, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_invites_box = VBoxContainer.new()
	_invites_box.add_theme_constant_override("separation", 6)
	_invites_panel.add_child(_invites_box)

	_status = UI.label("", 21, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(0, 52)
	outer.add_child(_status)

func _load_stats() -> void:
	Global.http(HTTPClient.METHOD_GET, "/api/users/me/stats", null, _on_stats_result)

func _on_stats_result(_result: int, code: int, text: String) -> void:
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary:
			Global.stats = data
			_stats.text = "Spiele: %d  |  Siege: %d  |  Siegquote: %s%%" % [
				int(data.get("total_games", 0)),
				int(data.get("total_wins", 0)),
				str(data.get("win_rate", 0)),
			]

func _on_players_minus() -> void:
	_player_count = maxi(2, _player_count - 1)
	_players_value.text = str(_player_count)

func _on_players_plus() -> void:
	_player_count = mini(10, _player_count + 1)
	_players_value.text = str(_player_count)

func _on_create_pressed() -> void:
	if _busy or _joining:
		return
	_rounds_limit = _selected_rounds_limit()
	_set_status("Raum wird erstellt...")
	_busy = true
	_create_button.disabled = true
	Global.http(HTTPClient.METHOD_POST, "/api/rooms",
		{"max_players": _player_count, "rounds_limit": _rounds_limit},
		_on_create_result)

func _selected_rounds_limit() -> int:
	var limits := [5, 10, 20, 0]
	var idx := _rounds_option.selected
	if idx < 0 or idx >= limits.size():
		return 0
	return int(limits[idx])

func _is_four_digits(code: String) -> bool:
	if code.length() != 4:
		return false
	for i in code.length():
		var ch := code[i]
		if ch < "0" or ch > "9":
			return false
	return true

func _reset_connect_ui() -> void:
	_joining = false
	_join_button.disabled = false
	_busy = false
	_create_button.disabled = false
	_random_button.disabled = false

func _on_create_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_create_button.disabled = false
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("code"):
			Global.room = data
			_set_status("Verbinde mit Raum %s..." % str(data["code"]))
			_enter_room(str(data["code"]))
		else:
			_set_status("Unerwartete Server-Antwort.", UI.RED)
	else:
		_set_status(_error_text(code, text), UI.RED)

func _on_join_pressed() -> void:
	if _joining or _busy:
		return
	var code := _code_input.text.strip_edges()
	if not _is_four_digits(code):
		_set_status("Bitte den 4-stelligen Code eingeben.", UI.RED)
		return
	_set_status("Verbinde mit Raum %s..." % code)
	_join_button.disabled = true
	Global.room = {}
	_enter_room(code)

func _on_random_pressed() -> void:
	if _busy or _joining:
		return
	_busy = true
	_rounds_limit = _selected_rounds_limit()
	_random_button.disabled = true
	var rounds_text := "unbegrenzt" if _rounds_limit == 0 else ("%d Runden" % _rounds_limit)
	_set_status("🎲 Suche Random Match: %d Spieler, %s..." % [_player_count, rounds_text], UI.GOLD)
	Global.http(HTTPClient.METHOD_POST, "/api/rooms/random",
		{"max_players": _player_count, "rounds_limit": _rounds_limit}, _on_random_result)

func _on_random_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_random_button.disabled = false
	if code != 200:
		_set_status(_error_text(code, text), UI.RED)
		return
	var data = JSON.parse_string(text)
	if not (data is Dictionary) or not data.has("code"):
		_set_status("Unerwartete Server-Antwort.", UI.RED)
		return
	var room_code := str(data["code"])
	if data.get("room") is Dictionary:
		Global.room = data["room"]
	else:
		Global.room = {}
	_set_status("Verbinde mit Random Match %s..." % room_code)
	_enter_room(room_code)

func _on_invites_pressed() -> void:
	if _joining:
		return
	_invites_panel.visible = not _invites_panel.visible
	if _invites_panel.visible:
		_load_invites()

func _load_invites() -> void:
	_set_status("Einladungen werden geladen...")
	Global.http(HTTPClient.METHOD_GET, "/api/invites", null, _on_invites_result)

func _on_invites_result(_result: int, code: int, text: String) -> void:
	if code != 200:
		_set_status(_error_text(code, text), UI.RED)
		return
	var data = JSON.parse_string(text)
	if not (data is Dictionary):
		return
	for c in _invites_box.get_children():
		_invites_box.remove_child(c)
		c.queue_free()
	var invites: Array = data.get("invites", [])
	if invites.is_empty():
		_invites_box.add_child(UI.label("Keine offenen Einladungen.", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
		_set_status("Keine Einladungen gefunden.", UI.MUTED)
		return
	_set_status("%d Einladung(en) gefunden." % invites.size(), UI.GREEN)
	for inv in invites:
		var from_u: Dictionary = inv.get("from_user", {})
		var inv_id := int(inv.get("id", 0))
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		_invites_box.add_child(row)
		var lbl := UI.label("%s (Raum %s)" % [str(from_u.get("username", "?")), str(inv.get("room_code", "----"))], 21, UI.TEXT)
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(lbl)
		var join_btn := UI.button("Beitreten", 19)
		join_btn.pressed.connect(_on_invite_respond.bind(inv_id, true))
		row.add_child(join_btn)
		var no_btn := UI.button_danger("Ablehnen", 19)
		no_btn.pressed.connect(_on_invite_respond.bind(inv_id, false))
		row.add_child(no_btn)

func _on_invite_respond(invite_id: int, accept: bool) -> void:
	if _joining:
		return
	_set_status("Einladung wird bearbeitet...")
	Global.http(HTTPClient.METHOD_POST, "/api/invites/%d/respond" % invite_id,
		{"accept": accept}, _on_invite_respond_result.bind(accept))

func _on_invite_respond_result(_result: int, code: int, text: String, accept: bool) -> void:
	if code != 200:
		_set_status(_error_text(code, text), UI.RED)
		_load_invites()
		return
	var data = JSON.parse_string(text)
	if accept:
		if data is Dictionary and data.has("room_code"):
			_invites_panel.visible = false
			Global.room = {}
			_enter_room(str(data["room_code"]))
		else:
			_set_status("Unerwartete Server-Antwort.", UI.RED)
	else:
		_set_status("Einladung abgelehnt.", UI.MUTED)
		_load_invites()

func _enter_room(code: String) -> void:
	_joining = true
	_join_button.disabled = true
	Global.room_code = code
	Global.connect_ws(code)

func _on_ws_open() -> void:
	Global.send_ws({"event": "join_room"})

func _on_ws_message(msg: Dictionary) -> void:
	var event := str(msg.get("event", ""))
	if event == "room_joined" or event == "room_state":
		if msg.has("room") and msg["room"] is Dictionary:
			Global.room = msg["room"]
			_joining = false
			var state := str(Global.room.get("state", "lobby"))
			if state == "game_over":
				get_tree().change_scene_to_file("res://scenes/game_over.tscn")
			elif state == "playing" or state == "voting" or state == "result":
				get_tree().change_scene_to_file("res://scenes/game.tscn")
			else:
				get_tree().change_scene_to_file("res://scenes/lobby.tscn")
	elif event == "error":
		_reset_connect_ui()
		Global.close_ws()
		Global.room = {}
		Global.room_code = ""
		_set_status("❌ " + str(msg.get("message", "Fehler")), UI.RED)

func _on_ws_closed() -> void:
	if _joining:
		_reset_connect_ui()
		_set_status("❌ Verbindung geschlossen. Raum nicht gefunden?", UI.RED)

func _on_ws_error(message: String) -> void:
	_reset_connect_ui()
	_set_status("❌ " + message, UI.RED)

func _on_menu_pressed() -> void:
	Global.close_ws()
	Global.room = {}
	Global.room_code = ""
	get_tree().change_scene_to_file("res://scenes/menu.tscn")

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
		_on_menu_pressed()
