extends Control
## Hauptmenü nach dem Login: Spielen, Freunde, Chat, Abmelden

var _avatar_rect: TextureRect
var _username_label: Label
var _stats_label: Label
var _sound_button: Button

func _ready() -> void:
	if not Global.is_logged_in():
		get_tree().change_scene_to_file("res://scenes/main_menu.tscn")
		return
	_build_ui()
	_load_profile_and_stats()

func _build_ui() -> void:
	add_child(UI.background())

	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 18)
	outer.custom_minimum_size = Vector2(620, 0)
	center.add_child(outer)

	outer.add_child(UI.title("🎮 What Meme", 52))

	var profile_row := HBoxContainer.new()
	profile_row.add_theme_constant_override("separation", 18)
	profile_row.alignment = BoxContainer.ALIGNMENT_CENTER
	outer.add_child(profile_row)

	_avatar_rect = TextureRect.new()
	_avatar_rect.custom_minimum_size = Vector2(96, 96)
	_avatar_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_avatar_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	profile_row.add_child(_avatar_rect)

	var name_box := VBoxContainer.new()
	name_box.alignment = BoxContainer.ALIGNMENT_CENTER
	profile_row.add_child(name_box)
	_username_label = UI.label(str(Global.user.get("username", "Spieler")), 32, UI.TEXT, HORIZONTAL_ALIGNMENT_LEFT)
	name_box.add_child(_username_label)
	_stats_label = UI.label("Spiele: - | Siege: -", 20, UI.MUTED, HORIZONTAL_ALIGNMENT_LEFT)
	name_box.add_child(_stats_label)

	var avatar_url := str(Global.user.get("avatar_url", "/avatars/brown_man.png"))
	if avatar_url == "":
		avatar_url = "/avatars/brown_man.png"
	Global.fetch_texture(avatar_url, _on_avatar_loaded)

	var panel := UI.panel()
	outer.add_child(panel)
	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 14)
	panel.add_child(box)

	var play_btn := UI.button("🎮 Spielen", 30)
	play_btn.pressed.connect(_go.bind("res://scenes/home.tscn"))
	box.add_child(play_btn)

	if not Global.is_guest():
		var friends_btn := UI.button("👥 Freunde", 28, UI.PANEL_LIGHT)
		friends_btn.pressed.connect(_go.bind("res://scenes/friends.tscn"))
		box.add_child(friends_btn)

		var chat_btn := UI.button("💬 Chat mit Freunden", 28, UI.PANEL_LIGHT)
		chat_btn.pressed.connect(_go.bind("res://scenes/chat.tscn"))
		box.add_child(chat_btn)

	if Global.is_guest():
		var guest_hint := UI.label("🎮 Gast-Modus: Nur Spielen und Match-Chat verfügbar. Für Freunde & Chat mit Freunden brauchst du ein Konto.", 18, UI.GOLD, HORIZONTAL_ALIGNMENT_CENTER)
		guest_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		outer.add_child(guest_hint)

	var profile_btn := UI.button_secondary("👤 Profil & Profilbild bearbeiten", 24)
	profile_btn.pressed.connect(_go.bind("res://scenes/profile.tscn"))
	outer.add_child(profile_btn)

	_sound_button = UI.button_secondary("", 24)
	_sound_button.pressed.connect(_on_sound_toggle)
	_update_sound_button()
	outer.add_child(_sound_button)

	var logout_btn := UI.button_danger("🚪 Abmelden", 24)
	logout_btn.pressed.connect(_on_logout_pressed)
	outer.add_child(logout_btn)

func _update_sound_button() -> void:
	if _sound_button != null:
		_sound_button.text = "🔊 Soundeffekte: An" if Global.sound_enabled else "🔇 Soundeffekte: Aus"

func _on_sound_toggle() -> void:
	Global.toggle_sound()
	_update_sound_button()
	if Global.sound_enabled:
		Global.play_sound("vine_boom", -6.0)

func _on_avatar_loaded(tex: ImageTexture) -> void:
	if _avatar_rect != null and is_instance_valid(_avatar_rect) and tex != null:
		_avatar_rect.texture = tex

func _load_profile_and_stats() -> void:
	Global.http(HTTPClient.METHOD_GET, "/api/users/me", null, _on_me_result)
	Global.http(HTTPClient.METHOD_GET, "/api/users/me/stats", null, _on_stats_result)

func _on_me_result(_result: int, code: int, text: String) -> void:
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("id"):
			Global.update_user(data)
			if _username_label != null:
				_username_label.text = str(data.get("username", "Spieler"))
			var new_avatar := str(data.get("avatar_url", "/avatars/brown_man.png"))
			if new_avatar == "":
				new_avatar = "/avatars/brown_man.png"
			Global.fetch_texture(new_avatar, _on_avatar_loaded)
		return
	if code == 401:
		_on_logout_pressed()

func _on_stats_result(_result: int, code: int, text: String) -> void:
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary:
			Global.stats = data
			_stats_label.text = "Spiele: %d  |  Siege: %d  |  Siegquote: %s%%" % [
				int(data.get("total_games", 0)),
				int(data.get("total_wins", 0)),
				str(data.get("win_rate", 0)),
			]

func _go(path: String) -> void:
	get_tree().change_scene_to_file(path)

func _on_logout_pressed() -> void:
	Global.logout()
	get_tree().change_scene_to_file("res://scenes/main_menu.tscn")

func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		# App schließen, ohne abzumelden – Session bleibt erhalten.
		get_tree().quit()
