extends Control
## Login / Registrierung nur per E-Mail-Code (kein Passwort) + Gast

var _email: LineEdit
var _code: LineEdit
var _status: Label
var _login_box: VBoxContainer
var _code_box: VBoxContainer
var _action_button: Button
var _confirm_code_button: Button
var _resend_button: Button
var _retry_button: Button

var _pending_email := ""
var _code_requested := false
var _cooldown_until := 0
var _busy := false
var _restoring := false

func _ready() -> void:
	_build_ui()
	Global.ws_message.connect(_on_ws_message)
	if Global.auth_notice != "":
		_set_status(Global.auth_notice, UI.GOLD)
		Global.auth_notice = ""
	if Global.is_logged_in():
		_validate_session()

func _process(_delta: float) -> void:
	_update_resend_button()

func _exit_tree() -> void:
	if Global.ws_message.is_connected(_on_ws_message):
		Global.ws_message.disconnect(_on_ws_message)

# ───────────────────────── UI-Aufbau ─────────────────────────
func _build_ui() -> void:
	add_child(UI.background())

	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(center)

	var outer := VBoxContainer.new()
	outer.add_theme_constant_override("separation", 22)
	outer.custom_minimum_size = Vector2(600, 0)
	center.add_child(outer)

	outer.add_child(UI.title("🎮 What Meme", 60))
	outer.add_child(UI.label("Das Multiplayer-Meme-Spiel", 24, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))
	outer.add_child(UI.label("Version " + Global.VERSION, 16, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER))

	var panel := UI.panel()
	panel.custom_minimum_size = Vector2(600, 0)
	outer.add_child(panel)

	var box := VBoxContainer.new()
	box.add_theme_constant_override("separation", 14)
	panel.add_child(box)

	_status = UI.label("", 22, UI.MUTED, HORIZONTAL_ALIGNMENT_CENTER)
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.custom_minimum_size = Vector2(0, 60)
	box.add_child(_status)

	_retry_button = UI.button("🔄 Anmeldung erneut prüfen", 24, UI.PANEL)
	_retry_button.visible = false
	_retry_button.pressed.connect(_on_retry_session_pressed)
	box.add_child(_retry_button)

	# Schritt 1: E-Mail eingeben
	_login_box = VBoxContainer.new()
	_login_box.add_theme_constant_override("separation", 14)
	box.add_child(_login_box)

	_email = UI.line_edit("E-Mail", false)
	_email.virtual_keyboard_type = LineEdit.KEYBOARD_TYPE_EMAIL_ADDRESS
	_email.text_submitted.connect(_on_email_submitted)
	_login_box.add_child(_email)

	_action_button = UI.button("📧 Code per E-Mail senden", 28)
	_action_button.pressed.connect(_on_action_pressed)
	_login_box.add_child(_action_button)

	var guest_button := UI.button("🎮 Als Gast spielen", 24, UI.PANEL)
	guest_button.pressed.connect(_on_guest_pressed)
	_login_box.add_child(guest_button)

	# Schritt 2: Code aus E-Mail eingeben
	_code_box = VBoxContainer.new()
	_code_box.add_theme_constant_override("separation", 12)
	_code_box.visible = false
	box.add_child(_code_box)

	_code_box.add_child(UI.label("Wir haben dir einen 6-stelligen Code per E-Mail geschickt.", 22, UI.TEXT, HORIZONTAL_ALIGNMENT_CENTER))
	_code = UI.line_edit("6-stelliger Code aus der E-Mail", false)
	_code.virtual_keyboard_type = LineEdit.KEYBOARD_TYPE_PHONE
	_code.text_submitted.connect(_on_code_submitted)
	_code_box.add_child(_code)
	_confirm_code_button = UI.button("✅ Mit Code anmelden", 28)
	_confirm_code_button.pressed.connect(_on_confirm_code_pressed)
	_code_box.add_child(_confirm_code_button)
	_resend_button = UI.button_secondary("Code erneut senden", 22)
	_resend_button.pressed.connect(_on_resend_pressed)
	_code_box.add_child(_resend_button)
	var change_email := UI.button_secondary("Andere E-Mail verwenden", 22)
	change_email.pressed.connect(_on_change_email_pressed)
	_code_box.add_child(change_email)

func _set_status(text: String, color: Color = UI.MUTED) -> void:
	_status.text = text
	_status.add_theme_color_override("font_color", color)

func _update_resend_button() -> void:
	if _resend_button == null or not _code_box.visible:
		return
	if _cooldown_until <= 0:
		_resend_button.disabled = false
		_resend_button.text = "Code erneut senden"
		return
	var remaining := int(ceil((_cooldown_until - Time.get_ticks_msec()) / 1000.0))
	if remaining > 0:
		_resend_button.disabled = true
		_resend_button.text = "Erneut senden in %ds" % remaining
	else:
		_cooldown_until = 0
		_resend_button.disabled = (_busy or _restoring)
		_resend_button.text = "Code erneut senden"

# ───────────────────────── Session wiederherstellen ─────────────────────────
func _validate_session() -> void:
	_restoring = true
	_busy = true
	_login_box.visible = false
	_code_box.visible = false
	_retry_button.visible = false
	_set_status("Anmeldung wird wiederhergestellt...")
	Global.http(HTTPClient.METHOD_GET, "/api/users/me", null, _on_me_result)

func _on_retry_session_pressed() -> void:
	if _busy:
		return
	if Global.is_logged_in():
		_validate_session()
	else:
		_retry_button.visible = false
		_login_box.visible = true
		_set_status("")

func _on_me_result(_result: int, code: int, text: String) -> void:
	_restoring = false
	_busy = false
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("id"):
			Global.update_user(data)
			_route_after_login(false)
			return
	if code == 401 or code == 403:
		Global.logout()
		_retry_button.visible = false
		_login_box.visible = true
		_code_box.visible = false
		_action_button.disabled = false
		_set_status("Bitte melde dich erneut an.", UI.GOLD)
		return
	# Netzwerkfehler: Session bleibt gespeichert, erneuter Versuch möglich
	_login_box.visible = false
	_code_box.visible = false
	_retry_button.visible = true
	_set_status("Keine Verbindung zum Server. Deine Anmeldung bleibt gespeichert – bitte erneut versuchen.", UI.GOLD)

func _normalize_email(raw: String) -> String:
	var s := raw
	for cp in [0x00A0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005,
			0x2006, 0x2007, 0x2008, 0x2009, 0x200A, 0x2028, 0x2029, 0x202F,
			0x205F, 0x3000, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD]:
		s = s.replace(String.chr(cp), "")
	s = s.strip_edges().to_lower()
	var cleaned := ""
	for i in s.length():
		if s.unicode_at(i) > 32:
			cleaned += s[i]
	cleaned = cleaned.strip_edges()
	while cleaned.length() > 0 and ".,;:".contains(cleaned.substr(cleaned.length() - 1, 1)):
		cleaned = cleaned.substr(0, cleaned.length() - 1)
	while cleaned.length() > 0 and ".,;:".contains(cleaned.substr(0, 1)):
		cleaned = cleaned.substr(1)
	return cleaned

func _is_valid_email(email: String) -> bool:
	if email == "" or email.length() > 254:
		return false
	var at := email.find("@")
	if at <= 0 or at != email.rfind("@") or at == email.length() - 1:
		return false
	if email.contains(".."):
		return false
	var local := email.substr(0, at)
	var domain := email.substr(at + 1)
	if local.begins_with(".") or local.ends_with("."):
		return false
	if not domain.contains("."):
		return false
	var parts := domain.split(".", false)
	if parts.size() < 2:
		return false
	var tld: String = parts[parts.size() - 1]
	if tld.length() < 2:
		return false
	for part in parts:
		if part == "" or part.begins_with("-") or part.ends_with("-"):
			return false
	return true

func _on_email_submitted(_text: String) -> void:
	_on_action_pressed()

func _on_code_submitted(_text: String) -> void:
	_on_confirm_code_pressed()

# ───────────────────────── Code anfordern ─────────────────────────
func _on_action_pressed() -> void:
	if _busy or _restoring:
		return
	var email := _normalize_email(_email.text)
	if not _is_valid_email(email):
		_set_status("Bitte eine gültige E-Mail-Adresse eingeben (z. B. name@gmail.com).", UI.RED)
		return
	_email.text = email
	_pending_email = email
	_request_code()

func _request_code() -> void:
	_busy = true
	_action_button.disabled = true
	_resend_button.disabled = true
	_confirm_code_button.disabled = true
	_set_status("Code wird per E-Mail gesendet...")
	Global.http(HTTPClient.METHOD_POST, "/api/auth/email-code/request",
		{"email": _pending_email}, _on_request_code_result)

func _on_request_code_result(_result: int, code: int, text: String) -> void:
	_busy = false
	if code == 200:
		_code_requested = true
		_cooldown_until = Time.get_ticks_msec() + 20000
		_login_box.visible = false
		_code_box.visible = true
		_code.text = ""
		_confirm_code_button.disabled = false
		_update_resend_button()
		_set_status("📧 Anmelde-Code an %s gesendet! Bitte Code aus der E-Mail eingeben (auch im Spam-Ordner nachsehen)." % _pending_email, UI.GREEN)
		_code.grab_focus()
	else:
		_action_button.disabled = false
		_resend_button.disabled = false
		_confirm_code_button.disabled = false
		_set_status(_error_text(code, text), UI.RED)

func _on_resend_pressed() -> void:
	if _busy or _restoring or Time.get_ticks_msec() < _cooldown_until:
		return
	_request_code()

func _on_change_email_pressed() -> void:
	if _busy:
		return
	_code_requested = false
	_cooldown_until = 0
	_code_box.visible = false
	_login_box.visible = true
	_retry_button.visible = false
	_action_button.disabled = false
	_code.text = ""
	_set_status("")

func _on_confirm_code_pressed() -> void:
	if _busy or _restoring:
		return
	var code_text := ""
	for i in _code.text.length():
		var ch := _code.text[i]
		if ch >= "0" and ch <= "9":
			code_text += ch
	if code_text.length() != 6:
		_set_status("Bitte den 6-stelligen Code eingeben.", UI.RED)
		return
	_busy = true
	_confirm_code_button.disabled = true
	_set_status("Code wird geprüft...")
	Global.http(HTTPClient.METHOD_POST, "/api/auth/login-code",
		{"email": _pending_email, "code": code_text}, _on_code_login_result)

func _on_code_login_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_confirm_code_button.disabled = false
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("access_token"):
			Global.set_auth(str(data["access_token"]), data.get("user", {}), str(data.get("refresh_token", "")))
			_set_status("✅ Erfolgreich eingeloggt!", UI.GREEN)
			_route_after_login(bool(data.get("needs_profile", false)))
		else:
			_set_status("Unerwartete Server-Antwort.", UI.RED)
	else:
		_set_status(_error_text(code, text), UI.RED)

# ───────────────────────── Gast ─────────────────────────
func _on_guest_pressed() -> void:
	if _busy or _restoring:
		return
	_busy = true
	_action_button.disabled = true
	_set_status("Gast-Konto wird erstellt...")
	Global.http(HTTPClient.METHOD_POST, "/api/auth/guest", {}, _on_guest_result)

func _on_guest_result(_result: int, code: int, text: String) -> void:
	_busy = false
	_action_button.disabled = false
	if code == 200:
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("access_token"):
			Global.set_auth(str(data["access_token"]), data.get("user", {}), str(data.get("refresh_token", "")))
			_set_status("✅ Willkommen! Du spielst als Gast.", UI.GREEN)
			_route_after_login(bool(data.get("needs_profile", false)))
		else:
			_set_status("Unerwartete Server-Antwort.", UI.RED)
	else:
		_set_status(_error_text(code, text), UI.RED)

# ───────────────────────── Routing / Helfer ─────────────────────────
func _route_after_login(needs_profile_flag: bool) -> void:
	var user := Global.user
	var needs_profile := needs_profile_flag or not bool(user.get("profile_completed", false))
	if needs_profile:
		get_tree().change_scene_to_file("res://scenes/profile.tscn")
	else:
		get_tree().change_scene_to_file("res://scenes/menu.tscn")

func _detail_from(text: String) -> String:
	var data = JSON.parse_string(text)
	if data is Dictionary and data.has("detail"):
		if data["detail"] is String:
			return str(data["detail"])
		if data["detail"] is Array:
			for item in data["detail"]:
				if item is Dictionary:
					var loc_text := str(item.get("loc", []))
					var msg_text := str(item.get("msg", "")).to_lower()
					if loc_text.contains("email") or msg_text.contains("email"):
						return "Ungültige E-Mail-Adresse. Bitte prüfe deine Eingabe (z. B. name@gmail.com)."
			return "Ungültige Eingabe"
	return ""

func _error_text(code: int, text: String) -> String:
	var detail := _detail_from(text)
	if detail != "":
		return "❌ " + detail
	match code:
		429:
			return "❌ Bitte kurz warten und erneut versuchen."
		0:
			return "❌ Keine Verbindung zum Server. Läuft das Backend?"
		_:
			return "❌ Fehler " + str(code)

func _on_ws_message(_msg: Dictionary) -> void:
	pass

# Android-Zurück-Button → App beenden
func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_GO_BACK_REQUEST:
		get_tree().quit()
