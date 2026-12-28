extends Control
## Spielende - alle Sieger (auch geteilte Siege) und Endstand

func _ready() -> void:
	_build_ui()
	Global.play_random_sound(0.5)

func _build_ui() -> void:
	add_child(UI.background())

	var scroll := ScrollContainer.new()
	scroll.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	add_child(scroll)

	var center := CenterContainer.new()
	center.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 16)
	outer.custom_minimum_size = Vector2(660, 0)
	center.add_child(outer)

	outer.add_child(UI.title("🏁 Spiel vorbei!", 54))

	var room := Global.room
	var players: Array = room.get("players", []) if room.get("players") is Array else []
	var scores: Dictionary = room.get("scores", {}) if room.get("scores") is Dictionary else {}

	# Alle Sieger ermitteln (geteilte Siege bei Gleichstand)
	var winner_ids: Array = []
	if room.get("winner_ids") is Array:
		for wid in room["winner_ids"]:
			winner_ids.append(str(wid))
	if winner_ids.is_empty() and str(room.get("winner_id", "")) != "":
		winner_ids.append(str(room.get("winner_id", "")))
	var winner_set := {}
	for wid in winner_ids:
		winner_set[wid] = true

	var winner_names: Array = []
	if room.get("winner_names") is Array:
		for n in room["winner_names"]:
			winner_names.append(str(n))
	if winner_names.is_empty() and room.get("winners") is Array:
		for w in room["winners"]:
			if w is Dictionary:
				winner_names.append(str(w.get("name", "?")))
	if winner_names.is_empty():
		for wid in winner_ids:
			winner_names.append(_player_name(players, wid))

	var i_won := winner_set.has(Global.player_id)
	var multiple := winner_ids.size() > 1
	var win_text := ""
	if winner_ids.is_empty():
		win_text = "Kein Sieger ermittelt"
	elif multiple:
		win_text = "🎉 DU TEILST DIR DEN SIEG!" if i_won else "🤝 Gleichstand!"
	else:
		var only_name := str(winner_names[0]) if not winner_names.is_empty() else "Unbekannt"
		win_text = "🎉 DU HAST GEWONNEN!" if i_won else "🎉 %s hat gewonnen!" % only_name

	var win_label := UI.label(win_text, 38, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
	win_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	outer.add_child(win_label)

	if multiple and not winner_names.is_empty():
		var names_lbl := UI.label("👑 " + " & ".join(winner_names), 24, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER)
		names_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		outer.add_child(names_lbl)

	var panel := UI.panel()
	panel.custom_minimum_size = Vector2(660, 0)
	outer.add_child(panel)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 10)
	panel.add_child(box)

	box.add_child(UI.label("Endstand:", 28, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))

	var rows: Array = []
	for p in players:
		if not (p is Dictionary):
			continue
		var pid := str(p.get("id", ""))
		rows.append({
			"id": pid,
			"name": str(p.get("name", "?")),
			"score": int(scores.get(pid, int(p.get("score", 0)))),
			"winner": winner_set.has(pid),
		})
	rows.sort_custom(func(a, b):
		if int(a["score"]) == int(b["score"]):
			return str(a["name"]).to_lower() < str(b["name"]).to_lower()
		return int(a["score"]) > int(b["score"])
	)

	var rows_box := VBoxContainer.new()
	rows_box.add_theme_constant_override("separation", 8)
	box.add_child(rows_box)

	for r in rows:
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 10)
		rows_box.add_child(row)
		var nm := UI.label(str(r["name"]), 25)
		if bool(r["winner"]):
			nm.text = "👑 " + str(r["name"])
			nm.add_theme_color_override("font_color", UI.GOLD)
		if str(r["id"]) == Global.player_id:
			nm.text += " (Du)"
			if not bool(r["winner"]):
				nm.add_theme_color_override("font_color", UI.GREEN)
		nm.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		nm.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		row.add_child(nm)
		row.add_child(UI.label("%d Punkte" % int(r["score"]), 25, UI.TEXT, HORIZONTAL_ALIGNMENT_RIGHT))

	if not winner_ids.is_empty() and not i_won:
		var cheer := "👏 Gut gespielt!"
		outer.add_child(UI.label(cheer, 22, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

	var again_btn := UI.button("🔄 Neuer Match", 28)
	again_btn.pressed.connect(_on_new_match_pressed)
	outer.add_child(again_btn)

	var menu_btn := UI.button_secondary("🏠 Zurück zum Menü", 28)
	menu_btn.pressed.connect(_on_menu_pressed)
	outer.add_child(menu_btn)

func _player_name(players: Array, pid: String) -> String:
	for p in players:
		if p is Dictionary and str(p.get("id", "")) == pid:
			return str(p.get("name", "?"))
	return pid if pid != "" else "Unbekannt"

func _leave_to(path: String) -> void:
	Global.send_ws({"event": "leave_room"})
	Global.close_ws()
	Global.room = {}
	Global.room_code = ""
	get_tree().change_scene_to_file(path)

func _on_menu_pressed() -> void:
	_leave_to("res://scenes/menu.tscn")

func _on_new_match_pressed() -> void:
	_leave_to("res://scenes/home.tscn")

# Android-Zurück-Button → Menü
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		_on_menu_pressed()
