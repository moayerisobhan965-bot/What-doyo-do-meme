extends Control
## Spiel - Alle Spieler reichen ein Meme ein und stimmen ab.
## Runden mit Caption, Meme-Auswahl, Voting, Ergebnissen und Match-Chat.

var _round_label: Label
var _caption_label: Label
var _score_label: Label
var _scoreboard: VBoxContainer
var _scoreboard_flow: FlowContainer
var _body: Control          # aktueller Body (wird ersetzt)
var _status: Label
var _back_panel: Control    # bei Verbindungsverlust

var _built_signature := ""
var _scoreboard_sig := ""
var _toast_gen := 0
var _rendered_round := -1
var _rendered_state := ""
var _selected_meme_id := -1
var _submit_pending := false
var _voted_target := ""
var _meme_buttons: Dictionary = {}   # meme_id -> Button
var _vote_buttons: Array[Button] = []
var _submit_button: Button
var _pending_label: Label
var _chat_button: Button
var _chat_panel: PanelContainer
var _chat_log: VBoxContainer
var _chat_scroll: ScrollContainer
var _chat_input: LineEdit
var _chat_unread := 0
var _chat_rendered_count := 0
var _chat_empty_label: Label
var _sounded_result_round := -1

func _ready() -> void:
	_build_ui()
	Global.ws_message.connect(_on_ws_message)
	Global.ws_open.connect(_on_ws_open)
	Global.ws_closed.connect(_on_ws_closed)
	Global.ws_error.connect(_on_ws_error)
	_render()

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

	# Obere Leiste: Runde | Meine Punkte
	var top := PanelContainer.new()
	var top_sb := StyleBoxFlat.new()
	top_sb.bg_color = UI.PANEL
	top.add_theme_stylebox_override("panel", top_sb)
	top.set_anchors_and_offsets_preset(Control.PRESET_TOP_WIDE)
	top.custom_minimum_size = Vector2(0, 60)
	add_child(top)

	var top_row := HBoxContainer.new()
	top_row.add_theme_constant_override("separation", 18)
	top.add_child(top_row)

	_round_label = UI.label("Runde 1", 24, UI.GOLD, HORIZONTAL_ALIGNMENT_LEFT)
	_round_label.custom_minimum_size = Vector2(220, 0)
	top_row.add_child(_round_label)

	_score_label = UI.label("Punkte: 0", 24, UI.GREEN, HORIZONTAL_ALIGNMENT_RIGHT)
	_score_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_row.add_child(_score_label)

	_chat_button = UI.button_secondary("💬 Chat", 20)
	_chat_button.custom_minimum_size = Vector2(130, 50)
	_chat_button.pressed.connect(_on_chat_toggle)
	top_row.add_child(_chat_button)

	# Caption-Zeile
	var caption_panel := PanelContainer.new()
	var cap_sb := StyleBoxFlat.new()
	cap_sb.bg_color = Color("16213e")
	cap_sb.content_margin_left = 14.0
	cap_sb.content_margin_right = 14.0
	cap_sb.content_margin_top = 6.0
	cap_sb.content_margin_bottom = 6.0
	caption_panel.add_theme_stylebox_override("panel", cap_sb)
	caption_panel.set_anchors_and_offsets_preset(Control.PRESET_TOP_WIDE)
	caption_panel.offset_top = 64
	caption_panel.offset_bottom = 64 + 78
	add_child(caption_panel)
	_caption_label = UI.label("", 22, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
	_caption_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_caption_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_caption_label.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	caption_panel.add_child(_caption_label)

	# Scoreboard (Streifen unter der Caption, immer sichtbar)
	var sb_panel := PanelContainer.new()
	var sb_style := StyleBoxFlat.new()
	sb_style.bg_color = Color("0d1b2a")
	sb_style.set_corner_radius_all(10)
	sb_style.content_margin_left = 12.0
	sb_style.content_margin_right = 12.0
	sb_style.content_margin_top = 8.0
	sb_style.content_margin_bottom = 8.0
	sb_panel.add_theme_stylebox_override("panel", sb_style)
	sb_panel.set_anchors_and_offsets_preset(Control.PRESET_TOP_WIDE)
	sb_panel.offset_top = 146
	sb_panel.offset_bottom = 250
	add_child(sb_panel)
	_scoreboard = VBoxContainer.new()
	_scoreboard.add_theme_constant_override("separation", 2)
	sb_panel.add_child(_scoreboard)
	var sb_flow := FlowContainer.new()
	sb_flow.add_theme_constant_override("h_separation", 12)
	sb_flow.add_theme_constant_override("v_separation", 2)
	sb_flow.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scoreboard.add_child(sb_flow)
	_scoreboard_flow = sb_flow

	# Body-Bereich
	var body_area := MarginContainer.new()
	# Container fängt sonst Klicks über der oberen Leiste ab (Chat-Button!).
	body_area.mouse_filter = Control.MOUSE_FILTER_IGNORE
	body_area.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	body_area.add_theme_constant_override("margin_top", 258)
	body_area.add_theme_constant_override("margin_bottom", 84)
	body_area.add_theme_constant_override("margin_left", 10)
	body_area.add_theme_constant_override("margin_right", 10)
	add_child(body_area)
	_body = Control.new()
	_body.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	body_area.add_child(_body)

	# Statuszeile unten
	_status = UI.label("", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_WIDE)
	_status.offset_top = -72
	_status.offset_bottom = -8
	_status.custom_minimum_size = Vector2(0, 64)
	add_child(_status)

	# Match-Chat (Overlay, über Button oben rechts ein-/ausblendbar)
	_chat_panel = PanelContainer.new()
	var chat_sb := StyleBoxFlat.new()
	chat_sb.bg_color = Color("0d1b2a")
	chat_sb.border_color = Color("415a77")
	chat_sb.set_border_width_all(2)
	chat_sb.set_corner_radius_all(12)
	chat_sb.content_margin_left = 10.0
	chat_sb.content_margin_right = 10.0
	chat_sb.content_margin_top = 8.0
	chat_sb.content_margin_bottom = 8.0
	_chat_panel.add_theme_stylebox_override("panel", chat_sb)
	_chat_panel.set_anchors_and_offsets_preset(Control.PRESET_BOTTOM_WIDE)
	_chat_panel.offset_left = 8
	_chat_panel.offset_right = -8
	_chat_panel.offset_top = -410
	_chat_panel.offset_bottom = -78
	_chat_panel.visible = false
	_chat_panel.z_index = 10
	add_child(_chat_panel)
	var chat_box := VBoxContainer.new()
	chat_box.add_theme_constant_override("separation", 6)
	_chat_panel.add_child(chat_box)
	var chat_title := UI.label("💬 Match-Chat", 20, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
	chat_box.add_child(chat_title)
	var chat_hint := UI.label("Frische Sprüche ok · Beleidigungen werden automatisch zu ####", 14, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	chat_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	chat_box.add_child(chat_hint)
	_chat_scroll = ScrollContainer.new()
	_chat_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_chat_scroll.custom_minimum_size = Vector2(0, 170)
	chat_box.add_child(_chat_scroll)
	_chat_log = VBoxContainer.new()
	_chat_log.add_theme_constant_override("separation", 4)
	_chat_log.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_chat_scroll.add_child(_chat_log)
	_chat_empty_label = UI.label("Noch keine Nachrichten.", 18, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_chat_log.add_child(_chat_empty_label)
	var chat_row := HBoxContainer.new()
	chat_row.add_theme_constant_override("separation", 6)
	chat_box.add_child(chat_row)
	_chat_input = UI.line_edit("Nachricht...", false, 20)
	_chat_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_chat_input.max_length = 500
	_chat_input.text_submitted.connect(_on_chat_text_submitted)
	_chat_input.gui_input.connect(_on_chat_input_gui_input)
	chat_row.add_child(_chat_input)
	var chat_send := UI.button("Senden", 19)
	chat_send.custom_minimum_size = Vector2(110, 56)
	chat_send.pressed.connect(_on_chat_send_pressed)
	chat_row.add_child(chat_send)

	# Verbindungsverlust-Panel (versteckt)
	_back_panel = UI.panel()
	_back_panel.set_anchors_preset(Control.PRESET_CENTER)
	_back_panel.grow_horizontal = Control.GROW_DIRECTION_BOTH
	_back_panel.grow_vertical = Control.GROW_DIRECTION_BOTH
	_back_panel.visible = false
	add_child(_back_panel)
	var back_box := VBoxContainer.new()
	back_box.add_theme_constant_override("separation", 14)
	_back_panel.add_child(back_box)
	back_box.add_child(UI.label("❌ Verbindung verloren", 30, UI.RED, HORIZONTAL_ALIGNMENT_CENTER))
	var back_btn := UI.button("Zurück zur Startseite", 26)
	back_btn.pressed.connect(_on_back_home_pressed)
	back_box.add_child(back_btn)

# ───────────────────────── Events ─────────────────────────
func _on_ws_open() -> void:
	Global.send_ws({"event": "join_room"})

func _on_ws_message(msg: Dictionary) -> void:
	if msg.has("room") and msg["room"] is Dictionary:
		Global.room = msg["room"]
	var event := str(msg.get("event", ""))
	if event == "chat":
		if Global.room.is_empty():
			Global.room = {}
		var arr: Array = Global.room.get("messages", [])
		if not (arr is Array):
			arr = []
		arr.append(msg)
		Global.room["messages"] = arr
		_sync_chat_log()
		if _chat_panel.visible:
			call_deferred("_scroll_chat_bottom")
		else:
			_chat_unread += 1
			_update_chat_button()
		return
	match event:
		"game_over":
			get_tree().change_scene_to_file("res://scenes/game_over.tscn")
			return
		"error":
			_submit_pending = false
			_voted_target = ""
			_built_signature = ""
			_toast(str(msg.get("message", "Fehler")), UI.RED)
			_render()
			return
	_render()

func _on_ws_closed() -> void:
	_back_panel.visible = true

func _on_ws_error(message: String) -> void:
	_toast(message, UI.RED)

func _on_back_home_pressed() -> void:
	_leave_to_home()

func _leave_to_home() -> void:
	Global.send_ws({"event": "leave_room"})
	Global.close_ws()
	Global.room = {}
	Global.room_code = ""
	get_tree().change_scene_to_file("res://scenes/home.tscn")

# ───────────────────────── Rendering ─────────────────────────
func _render() -> void:
	var room := Global.room
	if room.is_empty():
		return
	var state := str(room.get("state", "lobby"))
	if state == "game_over":
		get_tree().change_scene_to_file("res://scenes/game_over.tscn")
		return
	if state == "lobby":
		get_tree().change_scene_to_file("res://scenes/lobby.tscn")
		return

	var round := int(room.get("current_round", 0))
	if round != _rendered_round or state != _rendered_state:
		_rendered_round = round
		_rendered_state = state
		_selected_meme_id = -1
		_submit_pending = false
		_voted_target = ""
	if state == "result" and round != _sounded_result_round:
		_sounded_result_round = round
		Global.play_random_sound(0.45)
	_sync_chat_log()

	var submissions: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
	var votes: Dictionary = room.get("votes", {}) if room.get("votes") is Dictionary else {}
	if state == "playing" and submissions.has(Global.player_id):
		_submit_pending = false
	if state == "voting" and votes.has(Global.player_id):
		_voted_target = ""

	_update_dynamic(room, round)

	var signature := _structure_signature(room, state, round)
	if signature == _built_signature:
		_update_pending(room)
		return
	_built_signature = signature
	_clear_body()
	match state:
		"playing":
			_show_playing(room)
		"voting":
			_show_voting(room)
		"result":
			_show_result(room)
	_update_pending(room)

func _structure_signature(room: Dictionary, state: String, round: int) -> String:
	match state:
		"playing":
			var subs: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
			var submitted := subs.has(Global.player_id)
			var pending := _submit_pending and not submitted
			return "playing|%d|%s|%s" % [round, str(submitted), str(pending)]
		"voting":
			var votes: Dictionary = room.get("votes", {}) if room.get("votes") is Dictionary else {}
			var submissions: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
			var ids: Array = submissions.keys()
			ids.sort_custom(func(a, b): return str(a) < str(b))
			var id_parts := PackedStringArray()
			for pid in ids:
				id_parts.append(str(pid))
			var voters: Array = room.get("round_voters", [])
			return "voting|%d|%s|%s|%s|%d" % [
				round, ",".join(id_parts), str(votes.has(Global.player_id)),
				_voted_target, voters.size(),
			]
		"result":
			var last: Dictionary = room.get("last_result", {}) if room.get("last_result") is Dictionary else {}
			var win_parts := PackedStringArray()
			var winners: Array = last.get("winners", [])
			for w in winners:
				if w is Dictionary:
					win_parts.append("%s:%s:%d" % [
						str(w.get("id", "")), str(w.get("meme_url", "")), int(w.get("votes", 0)),
					])
			var scores: Dictionary = last.get("scores", {}) if last.get("scores") is Dictionary else {}
			var score_parts := PackedStringArray()
			for p in room.get("players", []):
				var pid := str(p.get("id", ""))
				score_parts.append("%s:%d" % [pid, int(scores.get(pid, 0))])
			return "result|%d|%s|%s|%d|%s|%s|%s|%s" % [
				round, str(last.get("winner_id", "")), ",".join(win_parts),
				int(last.get("top_votes", 0)), str(last.get("is_tie", false)),
				str(last.get("is_full_tie", false)), str(last.get("is_final", false)),
				";".join(score_parts),
			]
	return state

func _update_dynamic(room: Dictionary, round: int) -> void:
	var rounds_limit := int(room.get("rounds_limit", 0))
	var round_text := "Runde %d/%d" % [round, rounds_limit] if rounds_limit > 0 else "Runde %d" % round
	if _round_label.text != round_text:
		_round_label.text = round_text
	var caption_text := "🃏 %s" % str(room.get("drawn_caption", ""))
	if _caption_label.text != caption_text:
		_caption_label.text = caption_text

	var scores: Dictionary = room.get("scores", {}) if room.get("scores") is Dictionary else {}
	var my_score := 0
	if scores.has(Global.player_id):
		my_score = int(scores[Global.player_id])
	var score_text := "Punkte: %d" % my_score
	if _score_label.text != score_text:
		_score_label.text = score_text

	# Scoreboard nur neu aufbauen, wenn sich Spieler/Punkte wirklich ändern
	var sb_parts := PackedStringArray()
	for p in room.get("players", []):
		var spid := str(p.get("id", ""))
		sb_parts.append("%s:%d:%s" % [spid, int(scores.get(spid, 0)), str(p.get("name", "?"))])
	var sb_sig := "|".join(sb_parts)
	if sb_sig != _scoreboard_sig:
		_scoreboard_sig = sb_sig
		_update_scoreboard(room, scores)

func _update_pending(room: Dictionary) -> void:
	if _pending_label == null or not is_instance_valid(_pending_label):
		return
	var state := str(room.get("state", ""))
	if state == "playing":
		var subs: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
		var submitters: Array = room.get("round_submitters", [])
		var total: int = int(submitters.size()) if not submitters.is_empty() else int(room.get("players", []).size())
		_pending_label.text = "%d / %d abgegeben" % [subs.size(), total]
	elif state == "voting":
		var votes: Dictionary = room.get("votes", {}) if room.get("votes") is Dictionary else {}
		var voters: Array = room.get("round_voters", [])
		_pending_label.text = "%d / %d Stimmen abgegeben" % [votes.size(), voters.size()]

func _clear_body() -> void:
	for child in _body.get_children():
		_body.remove_child(child)
		child.queue_free()
	_meme_buttons.clear()
	_vote_buttons.clear()
	_submit_button = null
	_pending_label = null

func _update_scoreboard(room: Dictionary, scores: Dictionary) -> void:
	for child in _scoreboard_flow.get_children():
		_scoreboard_flow.remove_child(child)
		child.queue_free()
	for p in room.get("players", []):
		var pid := str(p.get("id", ""))
		var s := int(scores.get(pid, 0))
		var nm := _short_name(str(p.get("name", "?")), 14)
		if pid == Global.player_id:
			nm += " (Du)"
		var lbl := UI.label("%s: %d" % [nm, s], 20, UI.TEXT, HORIZONTAL_ALIGNMENT_LEFT)
		if pid == Global.player_id:
			lbl.add_theme_color_override("font_color", UI.GREEN)
		_scoreboard_flow.add_child(lbl)

func _short_name(name: String, max_len: int) -> String:
	if name.length() <= max_len:
		return name
	return name.substr(0, max_len - 1) + "…"

func _player_name(pid: String) -> String:
	for p in Global.room.get("players", []):
		if str(p.get("id", "")) == pid:
			return str(p.get("name", "?"))
	return "?"

# ───────────────────────── UI-Bausteine ─────────────────────────
func _make_grid_box() -> Array:
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 10)
	grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(grid)
	return [scroll, grid]

func _populate_meme_cell(cell: Button, url: String, title: String, subtitle: String = "") -> void:
	var inner := VBoxContainer.new()
	inner.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	inner.offset_left = 6
	inner.offset_top = 6
	inner.offset_right = -6
	inner.offset_bottom = -6
	inner.add_theme_constant_override("separation", 2)
	inner.alignment = BoxContainer.ALIGNMENT_CENTER
	inner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	cell.add_child(inner)

	var rect := TextureRect.new()
	rect.custom_minimum_size = Vector2(0, 110)
	rect.size_flags_vertical = Control.SIZE_EXPAND_FILL
	rect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	inner.add_child(rect)
	Global.fetch_texture(url, _set_rect_texture.bind(rect))

	if title != "":
		var lbl := UI.label(_short_name(title, 22), 19, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
		lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
		lbl.custom_minimum_size = Vector2(0, 26)
		inner.add_child(lbl)
	if subtitle != "":
		var sub := UI.label(subtitle, 17, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
		sub.mouse_filter = Control.MOUSE_FILTER_IGNORE
		inner.add_child(sub)

func _style_meme_cell(btn: Button, selected: bool) -> void:
	var sb := UI._sb(UI.GREEN if selected else UI.PANEL)
	if selected:
		sb.border_color = UI.GOLD
		sb.set_border_width_all(4)
	btn.add_theme_stylebox_override("normal", sb)
	btn.add_theme_stylebox_override("hover", sb if selected else UI._sb(UI.PANEL_LIGHT))
	btn.add_theme_stylebox_override("pressed", sb)
	btn.add_theme_stylebox_override("focus", sb)

# ───────────────────────── PLAYING ─────────────────────────
func _show_playing(room: Dictionary) -> void:
	var submitters: Array = room.get("round_submitters", [])
	if submitters.is_empty():
		submitters = []
		for p in room.get("players", []):
			submitters.append(str(p.get("id", "")))
	var submissions: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
	var total := submitters.size()
	var done := submissions.size()
	var submitted := submissions.has(Global.player_id)

	if submitted or _submit_pending:
		_show_playing_pending(room, submitted, done, total)
		return

	if not submitters.has(Global.player_id):
		var wait_box := VBoxContainer.new()
		wait_box.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		wait_box.alignment = BoxContainer.ALIGNMENT_CENTER
		wait_box.add_theme_constant_override("separation", 14)
		_body.add_child(wait_box)
		wait_box.add_child(UI.label("⏳ Warte auf die nächste Runde...", 30, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
		wait_box.add_child(UI.label("Gleich geht es weiter.", 24, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
		return

	# Meme-Auswahl (scrollbar für kleine Displays)
	var v := VBoxContainer.new()
	v.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	v.add_theme_constant_override("separation", 10)
	_body.add_child(v)

	v.add_child(UI.label("Wähle das beste Meme zur Caption!", 26, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))

	var grid_box := _make_grid_box()
	var scroll: ScrollContainer = grid_box[0]
	var grid: GridContainer = grid_box[1]
	v.add_child(scroll)

	var memes: Array = room.get("round_memes", []) if room.get("round_memes") is Array else []
	var valid_ids: Array = []
	for meme in memes:
		if not (meme is Dictionary):
			continue
		var mid := int(meme.get("id", 0))
		if mid <= 0:
			continue
		valid_ids.append(mid)
		var mname := str(meme.get("name", ""))
		var cell := UI.button("", 20, UI.PANEL)
		cell.custom_minimum_size = Vector2(0, 226)
		cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		cell.pressed.connect(_on_meme_selected.bind(mid))
		_meme_buttons[mid] = cell
		grid.add_child(cell)
		_populate_meme_cell(cell, str(meme.get("url", "")), mname)
		_style_meme_cell(cell, mid == _selected_meme_id)

	if not valid_ids.has(_selected_meme_id):
		_selected_meme_id = -1

	var submit := UI.button("📤 Einreichen", 28)
	submit.disabled = _selected_meme_id <= 0
	submit.pressed.connect(_on_submit_pressed)
	v.add_child(submit)
	_submit_button = submit

func _show_playing_pending(room: Dictionary, submitted: bool, done: int, total: int) -> void:
	var v := VBoxContainer.new()
	v.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	v.alignment = BoxContainer.ALIGNMENT_CENTER
	v.add_theme_constant_override("separation", 14)
	_body.add_child(v)
	var title_text := "✅ Einsendung gesendet!" if submitted else "📤 Einsendung wird gesendet..."
	var title_color := UI.GREEN if submitted else UI.GOLD
	v.add_child(UI.label(title_text, 34, title_color, HORIZONTAL_ALIGNMENT_CENTER))
	v.add_child(UI.label("Warte auf die anderen Spieler...", 26, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	_pending_label = UI.label("%d / %d abgegeben" % [done, total], 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
	v.add_child(_pending_label)

func _on_meme_selected(meme_id: int) -> void:
	if _submit_pending:
		return
	_selected_meme_id = meme_id
	for mid in _meme_buttons:
		var btn = _meme_buttons[mid]
		if btn is Button and is_instance_valid(btn):
			_style_meme_cell(btn, int(mid) == meme_id)
	if _submit_button != null and is_instance_valid(_submit_button):
		_submit_button.disabled = _selected_meme_id <= 0

func _on_submit_pressed() -> void:
	if _selected_meme_id <= 0 or _submit_pending:
		return
	var submissions: Dictionary = Global.room.get("submissions", {}) if Global.room.get("submissions") is Dictionary else {}
	if submissions.has(Global.player_id):
		return
	_submit_pending = true
	Global.send_ws({"event": "submit_meme", "meme_id": _selected_meme_id})
	_toast("Einsendung wird gesendet...", UI.GOLD)
	_built_signature = ""
	_render()

# ───────────────────────── VOTING ─────────────────────────
func _show_voting(room: Dictionary) -> void:
	var submissions: Dictionary = room.get("submissions", {}) if room.get("submissions") is Dictionary else {}
	var votes: Dictionary = room.get("votes", {}) if room.get("votes") is Dictionary else {}
	var voters: Array = room.get("round_voters", [])
	var am_voter := voters.has(Global.player_id)
	var own_voted := votes.has(Global.player_id) or _voted_target != ""

	if not am_voter:
		_show_voting_pending(room)
		return
	if own_voted:
		_show_voting_pending(room)
		return

	var ids: Array = submissions.keys()
	ids.sort_custom(func(a, b):
		var pa := str(a)
		var pb := str(b)
		if pa == Global.player_id:
			return false
		if pb == Global.player_id:
			return true
		return _player_name(pa).to_lower() < _player_name(pb).to_lower()
	)
	var votable := 0
	for pid in ids:
		if str(pid) != Global.player_id:
			votable += 1
	if votable == 0:
		_show_voting_pending(room)
		return

	var v := VBoxContainer.new()
	v.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	v.add_theme_constant_override("separation", 10)
	_body.add_child(v)

	v.add_child(UI.label("🗳️ Stimme für das beste Meme!", 28, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER))
	v.add_child(UI.label("Für die eigene Einsendung kann nicht gestimmt werden.", 19, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

	var grid_box := _make_grid_box()
	var scroll: ScrollContainer = grid_box[0]
	var grid: GridContainer = grid_box[1]
	v.add_child(scroll)

	for pid in ids:
		var pid_str := str(pid)
		var raw_meme = submissions.get(pid, {})
		var meme: Dictionary = raw_meme if raw_meme is Dictionary else {}
		var own := pid_str == Global.player_id
		var cell := UI.button("", 22, UI.PANEL if own else UI.PANEL_LIGHT)
		cell.custom_minimum_size = Vector2(0, 226)
		cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		cell.disabled = own
		if not own:
			cell.pressed.connect(_on_vote_pressed.bind(pid_str))
			_vote_buttons.append(cell)
		grid.add_child(cell)
		var title := _player_name(pid_str)
		if own:
			title += " (Du)"
		_populate_meme_cell(cell, str(meme.get("url", "")), title,
			"Deine Einsendung" if own else "Antippen zum Wählen")

func _show_voting_pending(room: Dictionary) -> void:
	var votes: Dictionary = room.get("votes", {}) if room.get("votes") is Dictionary else {}
	var v := VBoxContainer.new()
	v.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	v.alignment = BoxContainer.ALIGNMENT_CENTER
	v.add_theme_constant_override("separation", 14)
	_body.add_child(v)

	var target_id := ""
	if votes.has(Global.player_id):
		target_id = str(votes[Global.player_id])
	elif _voted_target != "":
		target_id = _voted_target

	if votes.has(Global.player_id):
		v.add_child(UI.label("✅ Stimme abgegeben!", 34, UI.GREEN, HORIZONTAL_ALIGNMENT_CENTER))
		v.add_child(UI.label("Du hast für %s gestimmt." % _player_name(target_id), 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	elif target_id != "":
		v.add_child(UI.label("🗳️ Stimme wird gesendet...", 32, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER))
		v.add_child(UI.label("Für %s" % _player_name(target_id), 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	else:
		v.add_child(UI.label("🗳️ Abstimmung läuft...", 32, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER))
	v.add_child(UI.label("Warte auf die anderen Spieler...", 24, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	_pending_label = UI.label("", 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
	v.add_child(_pending_label)

func _on_vote_pressed(target: String) -> void:
	if _voted_target != "":
		return
	var votes: Dictionary = Global.room.get("votes", {}) if Global.room.get("votes") is Dictionary else {}
	if votes.has(Global.player_id):
		return
	_voted_target = target
	Global.send_ws({"event": "vote", "target_player_id": target})
	_toast("Stimme abgegeben!", UI.GREEN)
	_built_signature = ""
	_render()

# ───────────────────────── RESULT ─────────────────────────
func _show_result(room: Dictionary) -> void:
	var raw_last = room.get("last_result", {})
	var last: Dictionary = raw_last if raw_last is Dictionary else {}
	if last.is_empty():
		return

	var winner_ids: Array = []
	if last.get("winner_ids") is Array:
		for wid in last["winner_ids"]:
			winner_ids.append(str(wid))
	if winner_ids.is_empty() and str(last.get("winner_id", "")) != "":
		winner_ids.append(str(last.get("winner_id", "")))
	var winner_set := {}
	for wid in winner_ids:
		winner_set[wid] = true

	var winners: Array = last.get("winners", []) if last.get("winners") is Array else []
	var winner_names: Array = []
	if last.get("winner_names") is Array:
		for n in last["winner_names"]:
			winner_names.append(str(n))
	if winner_names.is_empty():
		for w in winners:
			if w is Dictionary:
				winner_names.append(str(w.get("name", "?")))
	if winner_names.is_empty() and not winner_ids.is_empty():
		for wid in winner_ids:
			winner_names.append(_player_name(wid))

	var is_tie := bool(last.get("is_tie", false))
	var is_full_tie := bool(last.get("is_full_tie", false))
	var is_final := bool(last.get("is_final", false))
	var top_votes := int(last.get("top_votes", 0))
	var win_score := int(last.get("win_score", room.get("win_score", 5)))
	var rounds_limit := int(room.get("rounds_limit", 0))
	var scores: Dictionary = last.get("scores", {}) if last.get("scores") is Dictionary else {}
	if scores.is_empty() and room.get("scores") is Dictionary:
		scores = room["scores"]

	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_body.add_child(scroll)
	var v := VBoxContainer.new()
	v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	v.add_theme_constant_override("separation", 10)
	scroll.add_child(v)

	var headline := ""
	var subline := ""
	if is_full_tie:
		headline = "🤝 Volles Patt!"
		subline = "Alle Spieler bekommen +1 Punkt"
	elif is_tie:
		headline = "🤝 Gleichstand!"
		subline = "%s bekommen je +1 Punkt" % " & ".join(winner_names)
	else:
		var wname := str(winner_names[0]) if not winner_names.is_empty() else str(last.get("winner_name", "?"))
		headline = "🎉 %s gewinnt die Runde!" % wname
		subline = "+1 Punkt · %d Stimme(n)" % top_votes

	v.add_child(UI.label(headline, 32, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER))
	var sub_lbl := UI.label(subline, 23, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
	sub_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(sub_lbl)

	# Gewinner-Meme (bei Patt mehrere, scrollbar)
	if not winners.is_empty():
		var cards := GridContainer.new()
		cards.columns = 2 if winners.size() > 1 else 1
		cards.add_theme_constant_override("h_separation", 10)
		cards.add_theme_constant_override("v_separation", 10)
		cards.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		v.add_child(cards)
		for w in winners:
			if not (w is Dictionary):
				continue
			var wid := str(w.get("id", ""))
			var card := PanelContainer.new()
			var sb := StyleBoxFlat.new()
			sb.bg_color = Color("0d1b2a")
			sb.border_color = UI.GOLD
			sb.set_border_width_all(2)
			sb.set_corner_radius_all(12)
			sb.content_margin_left = 8.0
			sb.content_margin_right = 8.0
			sb.content_margin_top = 8.0
			sb.content_margin_bottom = 8.0
			card.add_theme_stylebox_override("panel", sb)
			card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			cards.add_child(card)
			var box := VBoxContainer.new()
			box.add_theme_constant_override("separation", 4)
			card.add_child(box)
			var rect := TextureRect.new()
			rect.custom_minimum_size = Vector2(0, 210 if winners.size() == 1 else 118)
			rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
			rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
			box.add_child(rect)
			Global.fetch_texture(str(w.get("meme_url", "")), _set_rect_texture.bind(rect))
			var nm := str(w.get("name", _player_name(wid)))
			if wid == Global.player_id:
				nm += " (Du)"
			var nm_lbl := UI.label(_short_name(nm, 22), 20, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
			nm_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			box.add_child(nm_lbl)
			var votes_lbl := UI.label("🏆 %d Stimme(n) · +1 Punkt" % int(w.get("votes", top_votes)),
				18, UI.GREEN, HORIZONTAL_ALIGNMENT_CENTER)
			box.add_child(votes_lbl)

	# Punktestand
	var standings := PackedStringArray()
	for p in room.get("players", []):
		var pid := str(p.get("id", ""))
		var s := int(scores.get(pid, 0))
		var nm := _short_name(str(p.get("name", "?")), 14)
		var mark := " ⭐" if winner_set.has(pid) else ""
		standings.append("%s: %d%s" % [nm, s, mark])
	var st_lbl := UI.label("Punktestand: " + ",  ".join(standings), 21, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	st_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	v.add_child(st_lbl)

	if is_final:
		var reason := ""
		if rounds_limit > 0:
			reason = " (%d Runden gespielt)" % rounds_limit
		else:
			reason = " (Ziel: %d Punkte)" % win_score
		v.add_child(UI.label("🏁 Finale! Der Sieger wird gekürt...%s" % reason, 25, UI.GREEN, HORIZONTAL_ALIGNMENT_CENTER))
	else:
		var next_text := "Nächste Runde startet gleich..."
		if rounds_limit == 0:
			next_text += " (Ziel: %d Punkte)" % win_score
		v.add_child(UI.label(next_text, 21, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

# ───────────────────────── MATCH-CHAT ─────────────────────────
func _on_chat_toggle() -> void:
	# Öffnen/Schließen ist absichtlich O(1): Der Chat-Log wird inkrementell
	# gepflegt, damit der Button auch bei vielen Nachrichten sofort reagiert.
	_chat_panel.visible = not _chat_panel.visible
	if _chat_panel.visible:
		_chat_unread = 0
		_update_chat_button()
		if _chat_rendered_count < _current_chat_message_count():
			_sync_chat_log()
		call_deferred("_scroll_chat_bottom")

func _update_chat_button() -> void:
	if _chat_button == null:
		return
	_chat_button.text = "💬 Chat" if _chat_unread <= 0 else "💬 (%d)" % _chat_unread

func _current_chat_message_count() -> int:
	var msgs = Global.room.get("messages", [])
	if msgs is Array:
		return msgs.size()
	return 0

func _sync_chat_log() -> void:
	if _chat_log == null:
		return
	var raw = Global.room.get("messages", [])
	var msgs: Array = raw if raw is Array else []
	if msgs.size() < _chat_rendered_count:
		# Nur bei seltener Array-Kürzung (z. B. Server-Limit 100) neu aufbauen.
		for c in _chat_log.get_children():
			if c != _chat_empty_label:
				_chat_log.remove_child(c)
				c.queue_free()
		_chat_rendered_count = 0
	var added := false
	while _chat_rendered_count < msgs.size():
		var item = msgs[_chat_rendered_count]
		_chat_rendered_count += 1
		if item is Dictionary and str(item.get("message", "")) != "":
			_append_chat_message(item)
			added = true
	if _chat_empty_label != null and is_instance_valid(_chat_empty_label):
		_chat_empty_label.visible = _chat_rendered_count == 0
	if added and _chat_panel.visible:
		call_deferred("_scroll_chat_bottom")

func _append_chat_message(msg: Dictionary) -> void:
	if _chat_log == null:
		return
	var pid := str(msg.get("player_id", ""))
	var pname := str(msg.get("player_name", "?"))
	var text := str(msg.get("message", ""))
	if text == "":
		return
	var line := "%s: %s" % [pname, text]
	var color := UI.GREEN if pid == Global.player_id else UI.TEXT
	var lbl := UI.label(line, 18, color, HORIZONTAL_ALIGNMENT_LEFT)
	lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_chat_log.add_child(lbl)

func _on_chat_text_submitted(_text: String) -> void:
	_on_chat_send_pressed()

func _on_chat_input_gui_input(event: InputEvent) -> void:
	# Enter im Web zuverlässig abfangen (text_submitted feuert dort nicht immer).
	if event is InputEventKey:
		var key_event := event as InputEventKey
		if key_event.pressed and not key_event.echo and (key_event.keycode == KEY_ENTER or key_event.keycode == KEY_KP_ENTER):
			_on_chat_send_pressed()
			_chat_input.accept_event()

func _on_chat_send_pressed() -> void:
	if _chat_input == null:
		return
	var text := _chat_input.text.strip_edges()
	if text == "":
		return
	Global.send_ws({"event": "chat", "message": text})
	_chat_input.text = ""

func _scroll_chat_bottom() -> void:
	if _chat_scroll != null and is_instance_valid(_chat_scroll):
		_chat_scroll.scroll_vertical = int(_chat_scroll.get_v_scroll_bar().max_value)

# ───────────────────────── Helfer ─────────────────────────
func _set_rect_texture(tex: ImageTexture, rect: TextureRect) -> void:
	if rect != null and is_instance_valid(rect) and tex != null:
		rect.texture = tex

func _toast(text: String, color: Color = UI.TEXT) -> void:
	_status.text = text
	_status.add_theme_color_override("font_color", color)
	_toast_gen += 1
	var gen := _toast_gen
	var t := get_tree().create_timer(3.0)
	t.timeout.connect(func() -> void:
		if is_inside_tree() and gen == _toast_gen:
			_status.text = ""
	)

# Android-Zurück-Button → Raum verlassen
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		_leave_to_home()
