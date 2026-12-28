extends Node
## What Meme - Globaler Zustand, HTTP-Helfer, WebSocket und Bild-Cache (Autoload)

signal ws_message(msg: Dictionary)
signal ws_open
signal ws_closed
signal ws_error(message: String)
signal avatar_picked(data_url: String)
signal avatar_pick_error(message: String)

# ═══════════════════════════════════════════════════════════════
# SERVER-KONFIGURATION
# - Fester öffentlicher Server (aus jedem Netzwerk erreichbar):
#   https://whatmeme.duckdns.org
# Kann auch per Umgebungsvariable WM_API_BASE überschrieben werden.
# ═══════════════════════════════════════════════════════════════
const DEFAULT_API_BASE := "https://whatmeme.duckdns.org"
const VERSION := "10.0.0"
const SESSION_PATH := "user://session.json"
const WEB_SESSION_KEY := "whatmeme_session"
const PREFS_PATH := "user://prefs.json"
const WEB_PREFS_KEY := "whatmeme_prefs"
const AVATAR_PICK_SIZE := 512
const AVATAR_PICK_TIMEOUT_MS := 120000
const SOUND_KEYS := ["vine_boom", "bruh", "among_us", "emotional_damage", "taco_bell", "what_da_dog_doin"]
const IMG_POOL_SIZE := 3
const IMG_TIMEOUT := 12.0
const HTTP_TIMEOUT := 15.0
const TEXTURE_CACHE_MAX := 80

var API_BASE: String
var WS_BASE: String

# Auth
var token := ""
var refresh_token := ""
var user: Dictionary = {}
var stats: Dictionary = {}

# Raum / Spiel
var room: Dictionary = {}
var player_id := ""
var room_code := ""
var last_error := ""
var auth_notice := ""

# WebSocket
var _ws: WebSocketPeer
var _ws_connecting := false

# HTTP-Warteschlange (HTTPRequest kann nur 1 Anfrage gleichzeitig)
var _http: HTTPRequest
var _queue: Array[Dictionary] = []
var _current: Dictionary = {}
var _busy := false
var _refreshing := false
var _refresh_original: Dictionary = {}
var _refresh_original_result := 0
var _refresh_original_code := 0
var _refresh_original_body := PackedByteArray()
var _session_epoch := 0

# Bild-Warteschlange (mehrere parallele Downloads für flüssiges Laden)
var _img_requests: Array[HTTPRequest] = []
var _img_queue: Array[String] = []
var _img_in_flight: Dictionary = {}   # pool index -> url
var _img_waiters: Dictionary = {}     # url -> Array[Callable]
var _img_queued: Dictionary = {}      # url -> true (wartet in _img_queue)
var _texture_order: Array[String] = []
var texture_cache: Dictionary = {}    # url -> ImageTexture (LRU, begrenzt)
var texture_failed: Dictionary = {}   # url -> true (nur bei 404)

# Sound-Effekte (echte virale MP3s, selten & abschaltbar)
var sound_enabled := true
var _sound_cache: Dictionary = {}      # key -> AudioStreamMP3
var _sound_players: Array[AudioStreamPlayer] = []
var _next_sound_player := 0

# Profilbild-Auswahl (Web: verstecktes <input type=file>, Nativ: FileDialog)
var _avatar_pick_active := false
var _avatar_pick_started := 0

func _ready() -> void:
	# Auf 60 FPS begrenzen → weniger GPU/CPU-Last und Akku auf Handys (auch 4 GB RAM)
	Engine.max_fps = 60
	# 2D-Spiel: 3D-Rendering im Viewport deaktivieren spart RAM/GPU
	var vp := get_viewport()
	if vp != null:
		vp.disable_3d = true

	var env := OS.get_environment("WM_API_BASE")
	API_BASE = env if env != "" else DEFAULT_API_BASE
	WS_BASE = API_BASE.replace("https://", "wss://").replace("http://", "ws://")
	load_session()
	_load_prefs()
	if OS.has_feature("web"):
		_setup_web_enter_bridge()

	_http = HTTPRequest.new()
	_http.timeout = HTTP_TIMEOUT
	add_child(_http)
	_http.request_completed.connect(_on_http_done)

	for i in IMG_POOL_SIZE:
		var req := HTTPRequest.new()
		req.timeout = IMG_TIMEOUT
		add_child(req)
		req.request_completed.connect(_on_img_done.bind(i))
		_img_requests.append(req)

func is_logged_in() -> bool:
	return not token.is_empty() or not refresh_token.is_empty()

func is_guest() -> bool:
	# Gast-Konten haben immer eine @guest.local E-Mail-Adresse
	return str(user.get("email", "")).ends_with("@guest.local")

func _user_id_str(u: Dictionary) -> String:
	var raw = u.get("id", "")
	if raw is int or raw is float:
		return str(int(raw))
	var s := str(raw).strip_edges()
	if s.is_valid_int():
		return str(int(s))
	return ""

func set_auth(tok: String, u: Dictionary, refresh_tok: String = "") -> void:
	token = tok
	if refresh_tok != "":
		refresh_token = refresh_tok
	user = u
	player_id = _user_id_str(u)
	save_session()

func update_user(u: Dictionary) -> void:
	user = u
	player_id = _user_id_str(u)
	save_session()

# ─────────────────── Persistente Session (Web + App) ───────────────────
func _web_storage_get(key: String) -> String:
	if not OS.has_feature("web"):
		return ""
	var js := "window.localStorage.getItem(%s) || ''" % JSON.stringify(key)
	var value = JavaScriptBridge.eval(js, true)
	if value == null:
		return ""
	return str(value)

func _web_storage_set(key: String, value: String) -> void:
	if not OS.has_feature("web"):
		return
	var js := "window.localStorage.setItem(%s, %s)" % [JSON.stringify(key), JSON.stringify(value)]
	JavaScriptBridge.eval(js, true)

func _web_storage_remove(key: String) -> void:
	if not OS.has_feature("web"):
		return
	JavaScriptBridge.eval("window.localStorage.removeItem(%s)" % JSON.stringify(key), true)

func _session_json() -> String:
	return JSON.stringify({
		"access_token": token,
		"refresh_token": refresh_token,
		"user": user,
	})

func save_session() -> void:
	if token.is_empty() and refresh_token.is_empty():
		clear_session()
		return
	var text := _session_json()
	if OS.has_feature("web"):
		# localStorage überlebt Browser-Neustarts zuverlässig (bis zum Abmelden).
		_web_storage_set(WEB_SESSION_KEY, text)
		return
	var f := FileAccess.open(SESSION_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(text)
		f.flush()

func _parse_session_text(text: String) -> bool:
	if text.strip_edges() == "":
		return false
	var data = JSON.parse_string(text)
	if not (data is Dictionary):
		return false
	var access := str(data.get("access_token", ""))
	var refresh := str(data.get("refresh_token", ""))
	if access == "" and refresh == "":
		return false
	token = access
	refresh_token = refresh
	user = data.get("user", {}) if data.get("user") is Dictionary else {}
	player_id = _user_id_str(user)
	return true

func load_session() -> bool:
	if OS.has_feature("web"):
		if _parse_session_text(_web_storage_get(WEB_SESSION_KEY)):
			return true
	if FileAccess.file_exists(SESSION_PATH):
		var f := FileAccess.open(SESSION_PATH, FileAccess.READ)
		if f != null and _parse_session_text(f.get_as_text()):
			return true
	return false

func clear_session() -> void:
	if OS.has_feature("web"):
		_web_storage_remove(WEB_SESSION_KEY)
	if FileAccess.file_exists(SESSION_PATH):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(SESSION_PATH))

# ─────────────────── Einstellungen (Sound an/aus) ───────────────────
func _load_prefs() -> void:
	var text := ""
	if OS.has_feature("web"):
		text = _web_storage_get(WEB_PREFS_KEY)
	elif FileAccess.file_exists(PREFS_PATH):
		var f := FileAccess.open(PREFS_PATH, FileAccess.READ)
		if f != null:
			text = f.get_as_text()
	if text.strip_edges() == "":
		return
	var data = JSON.parse_string(text)
	if data is Dictionary:
		sound_enabled = bool(data.get("sound_enabled", true))

func _save_prefs() -> void:
	var text := JSON.stringify({"sound_enabled": sound_enabled})
	if OS.has_feature("web"):
		_web_storage_set(WEB_PREFS_KEY, text)
		return
	var f := FileAccess.open(PREFS_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(text)
		f.flush()

func set_sound_enabled(enabled: bool) -> void:
	sound_enabled = enabled
	_save_prefs()

func toggle_sound() -> bool:
	set_sound_enabled(not sound_enabled)
	return sound_enabled

# ─────────────────── Sound-Effekte ───────────────────
func _get_sound_stream(key: String) -> AudioStreamMP3:
	if _sound_cache.has(key):
		return _sound_cache[key]
	var path := "res://assets/sounds/%s.mp3" % key
	var stream: AudioStreamMP3 = null
	# In Export-Builds (Web/Android) liegen MP3s importiert in der PCK/AAB.
	if ResourceLoader.exists(path):
		var res = ResourceLoader.load(path)
		if res is AudioStreamMP3:
			stream = res as AudioStreamMP3
	# Fallback für lokale Rohdateien (z. B. direkt aus dem Projektordner).
	if stream == null:
		var bytes := FileAccess.get_file_as_bytes(path)
		if bytes.is_empty():
			return null
		stream = AudioStreamMP3.new()
		stream.data = bytes
	_sound_cache[key] = stream
	return stream

func _get_sound_player() -> AudioStreamPlayer:
	if _sound_players.is_empty():
		for i in 3:
			var p := AudioStreamPlayer.new()
			add_child(p)
			_sound_players.append(p)
	var p := _sound_players[_next_sound_player % _sound_players.size()]
	_next_sound_player += 1
	return p

func play_sound(key: String, volume_db: float = 0.0) -> bool:
	if not sound_enabled:
		return false
	var stream := _get_sound_stream(key)
	if stream == null:
		return false
	var player := _get_sound_player()
	player.stream = stream
	player.volume_db = volume_db
	player.play()
	return true

func play_random_sound(chance: float = 0.4, keys: Array = []) -> String:
	if not sound_enabled or randf() > clampf(chance, 0.0, 1.0):
		return ""
	var pool: Array = keys if not keys.is_empty() else SOUND_KEYS
	var key := str(pool[randi() % pool.size()])
	if play_sound(key, -4.0):
		return key
	return ""

# ─────────────────── Web: Enter aus dem Handy-Keyboard weiterleiten ───────────────────
# Godot 4.3 Web nutzt auf Touch-Geräten ein verstecktes Eingabefeld (VK) und
# leitet nur "input"-Events an die Engine. Enter löst dort kein "input" aus.
# Dieser Brücken-Listener schickt Enter als Tastatur-Event an den Canvas.
func _setup_web_enter_bridge() -> void:
	var js := """
(function() {
  if (window.__wmEnterBridgeInstalled) return;
  window.__wmEnterBridgeInstalled = true;
  function isVkField(t) {
    return !!t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') && t.id !== 'wm-avatar-input';
  }
  ['keydown', 'keyup'].forEach(function(type) {
    document.addEventListener(type, function(e) {
      if (!isVkField(e.target)) return;
      if (e.key !== 'Enter' && e.keyCode !== 13) return;
      var c = document.getElementById('canvas');
      if (!c) return;
      var ev = new KeyboardEvent(type, {
        key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
        bubbles: true, cancelable: true, repeat: e.repeat,
        shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, altKey: e.altKey, metaKey: e.metaKey
      });
      c.dispatchEvent(ev);
      e.preventDefault();
      e.stopPropagation();
    }, true);
  });
})();
"""
	JavaScriptBridge.eval(js, true)

# ─────────────────── Eigenes Profilbild auswählen ───────────────────
func pick_avatar_image() -> void:
	if OS.has_feature("web"):
		_pick_avatar_web()
	else:
		_pick_avatar_native()

func _pick_avatar_web() -> void:
	_avatar_pick_active = true
	_avatar_pick_started = Time.get_ticks_msec()
	var js := """
(function() {
  window.__wmAvatarPick = null;
  var inp = document.getElementById('wm-avatar-input');
  if (!inp) {
    inp = document.createElement('input');
    inp.id = 'wm-avatar-input';
    inp.type = 'file';
    inp.accept = 'image/png,image/jpeg,image/webp';
    inp.style.display = 'none';
    document.body.appendChild(inp);
    inp.addEventListener('change', function() {
      var f = inp.files && inp.files[0];
      if (!f) { inp.value = ''; return; }
      if (!/^image\\//.test(f.type)) {
        window.__wmAvatarPick = {error: 'Bitte eine Bilddatei auswählen.'};
        inp.value = '';
        return;
      }
      var reader = new FileReader();
      reader.onerror = function() {
        window.__wmAvatarPick = {error: 'Bild konnte nicht gelesen werden.'};
        inp.value = '';
      };
      reader.onload = function() {
        var img = new Image();
        img.onload = function() {
          try {
            var s = 512;
            var c = document.createElement('canvas');
            c.width = s; c.height = s;
            var ctx = c.getContext('2d');
            var side = Math.min(img.width, img.height);
            var sx = (img.width - side) / 2;
            var sy = (img.height - side) / 2;
            ctx.drawImage(img, sx, sy, side, side, 0, 0, s, s);
            window.__wmAvatarPick = {data: c.toDataURL('image/jpeg', 0.86)};
          } catch (e) {
            window.__wmAvatarPick = {error: 'Bild konnte nicht verarbeitet werden.'};
          }
          inp.value = '';
        };
        img.onerror = function() {
          window.__wmAvatarPick = {error: 'Ungültiges Bild.'};
          inp.value = '';
        };
        img.src = reader.result;
      };
      reader.readAsDataURL(f);
    });
  }
  inp.value = '';
  inp.click();
})();
"""
	JavaScriptBridge.eval(js, true)

func _poll_avatar_pick() -> void:
	if not _avatar_pick_active:
		return
	if Time.get_ticks_msec() - _avatar_pick_started > AVATAR_PICK_TIMEOUT_MS:
		_avatar_pick_active = false
		return
	if not OS.has_feature("web"):
		return
	var raw = JavaScriptBridge.eval(
		"window.__wmAvatarPick ? JSON.stringify(window.__wmAvatarPick) : ''", true)
	if raw == null:
		return
	var text := str(raw)
	if text == "":
		return
	JavaScriptBridge.eval("window.__wmAvatarPick = null;", true)
	var data = JSON.parse_string(text)
	if not (data is Dictionary):
		return
	_avatar_pick_active = false
	if data.has("error"):
		avatar_pick_error.emit(str(data["error"]))
	elif data.has("data"):
		avatar_picked.emit(str(data["data"]))

func _pick_avatar_native() -> void:
	var dlg := FileDialog.new()
	dlg.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	dlg.access = FileDialog.ACCESS_FILESYSTEM
	dlg.filters = PackedStringArray(["*.png, *.jpg, *.jpeg, *.webp ; Bilder"])
	dlg.title = "Profilbild auswählen"
	dlg.current_dir = OS.get_system_dir(OS.SYSTEM_DIR_PICTURES)
	if dlg.get("use_native_dialog") != null:
		dlg.set("use_native_dialog", true)
	add_child(dlg)
	dlg.file_selected.connect(_on_native_avatar_selected.bind(dlg))
	dlg.canceled.connect(_on_native_avatar_canceled.bind(dlg))
	dlg.popup_centered_ratio(0.9)

func _on_native_avatar_canceled(dlg: FileDialog) -> void:
	if dlg != null and is_instance_valid(dlg):
		dlg.queue_free()

func _on_native_avatar_selected(path: String, dlg: FileDialog) -> void:
	if dlg != null and is_instance_valid(dlg):
		dlg.queue_free()
	var img := Image.new()
	var err := img.load(path)
	if err != OK or img.is_empty():
		avatar_pick_error.emit("Bild konnte nicht geladen werden.")
		return
	if img.is_compressed():
		img.decompress()
	var w := img.get_width()
	var h := img.get_height()
	if w <= 0 or h <= 0:
		avatar_pick_error.emit("Ungültiges Bild.")
		return
	var side := mini(w, h)
	var rect := Rect2i((w - side) / 2, (h - side) / 2, side, side)
	var square := img.get_region(rect)
	if square.get_width() != AVATAR_PICK_SIZE or square.get_height() != AVATAR_PICK_SIZE:
		square.resize(AVATAR_PICK_SIZE, AVATAR_PICK_SIZE, Image.INTERPOLATE_LANCZOS)
	var jpg := square.save_jpg_to_buffer(0.86)
	if jpg.is_empty():
		avatar_pick_error.emit("Bild konnte nicht verarbeitet werden.")
		return
	avatar_picked.emit("data:image/jpeg;base64," + Marshalls.raw_to_base64(jpg))

func upload_avatar(data_url: String, cb: Callable) -> void:
	http(HTTPClient.METHOD_POST, "/api/users/me/avatar",
		{"image_base64": data_url}, cb)

func _clear_auth_state() -> void:
	close_ws()
	token = ""
	refresh_token = ""
	user = {}
	stats = {}
	player_id = ""
	room = {}
	room_code = ""
	last_error = ""
	clear_session()

func _abort_http() -> void:
	if _http != null:
		_http.cancel_request()
	_busy = false
	_current = {}
	_refreshing = false
	_refresh_original = {}
	_queue.clear()

func _send_logout_request(refresh_tok: String) -> void:
	if refresh_tok == "":
		return
	var req := HTTPRequest.new()
	req.timeout = 8.0
	add_child(req)
	req.request_completed.connect(_on_logout_request_done.bind(req))
	var body := JSON.stringify({"refresh_token": refresh_tok})
	var err := req.request(API_BASE + "/api/auth/logout",
		PackedStringArray(["Content-Type: application/json"]), HTTPClient.METHOD_POST, body)
	if err != OK:
		req.queue_free()

func _on_logout_request_done(_result: int, _code: int, _headers: PackedStringArray,
		_body: PackedByteArray, req: HTTPRequest) -> void:
	if is_instance_valid(req):
		req.queue_free()

func logout() -> void:
	var old_refresh := refresh_token
	close_ws()
	_session_epoch += 1
	_abort_http()
	_clear_auth_state()
	# Serverseitig die Keycloak-Sitzung beenden (Refresh-Token widerrufen).
	_send_logout_request(old_refresh)

func _route_after_expiry() -> void:
	if not is_inside_tree():
		return
	var scene := get_tree().current_scene
	if scene != null and str(scene.scene_file_path).ends_with("main_menu.tscn"):
		return
	auth_notice = "Bitte melde dich erneut an."
	get_tree().change_scene_to_file("res://scenes/main_menu.tscn")

# ─────────────────────────── HTTP ───────────────────────────
func http(method: int, path: String, body: Variant = null, cb: Callable = Callable()) -> void:
	_queue.append({
		"method": method, "path": path, "body": body, "cb": cb,
		"epoch": _session_epoch,
	})
	_drain_queue()

func _drain_queue() -> void:
	if _busy or _queue.is_empty():
		return
	_busy = true
	_current = _queue.pop_front()
	if int(_current.get("epoch", _session_epoch)) != _session_epoch:
		_busy = false
		_current = {}
		_drain_queue()
		return
	_send_current()

func _send_current() -> void:
	var headers := PackedStringArray(["Content-Type: application/json"])
	if not bool(_current.get("no_auth", false)) and not token.is_empty():
		headers.append("Authorization: Bearer " + token)
	var body_str := ""
	if _current.get("body", null) != null:
		body_str = JSON.stringify(_current["body"])
	var err := _http.request(
		API_BASE + str(_current.get("path", "")),
		headers,
		int(_current.get("method", HTTPClient.METHOD_GET)),
		body_str,
	)
	if err != OK:
		_finish_http(err, 0, PackedStringArray(), PackedByteArray())

func _on_http_done(result: int, code: int, headers: PackedStringArray, body: PackedByteArray) -> void:
	if _refreshing:
		_handle_refresh_done(result, code, body)
		return
	var req: Dictionary = _current
	var path := str(req.get("path", ""))
	if code == 401 and not bool(req.get("_auth_retried", false)) \
			and not refresh_token.is_empty() and not path.begins_with("/api/auth/"):
		req["_auth_retried"] = true
		_start_refresh(req, result, code, body)
		return
	_finish_http(result, code, headers, body)

func _start_refresh(original: Dictionary, orig_result: int, orig_code: int, orig_body: PackedByteArray) -> void:
	_refreshing = true
	_refresh_original = original
	_refresh_original_result = orig_result
	_refresh_original_code = orig_code
	_refresh_original_body = orig_body
	var body_str := JSON.stringify({"refresh_token": refresh_token})
	var err := _http.request(
		API_BASE + "/api/auth/refresh",
		PackedStringArray(["Content-Type: application/json"]),
		HTTPClient.METHOD_POST,
		body_str,
	)
	if err != OK:
		_handle_refresh_done(err, 0, PackedByteArray())

func _handle_refresh_done(result: int, code: int, body: PackedByteArray) -> void:
	_refreshing = false
	var original: Dictionary = _refresh_original
	_refresh_original = {}
	if original.is_empty() or int(original.get("epoch", _session_epoch)) != _session_epoch:
		_busy = false
		_current = {}
		_drain_queue()
		return
	if result == OK and code == 200:
		var data = JSON.parse_string(body.get_string_from_utf8())
		if data is Dictionary and data.has("access_token"):
			token = str(data["access_token"])
			if str(data.get("refresh_token", "")) != "":
				refresh_token = str(data["refresh_token"])
			if data.get("user") is Dictionary:
				user = data["user"]
				player_id = _user_id_str(user)
			save_session()
			original["_auth_retried"] = true
			_current = original
			_send_current()
			return
	if result == OK and (code == 400 or code == 401 or code == 403):
		# Refresh-Token ungültig/abgelaufen -> Sitzung wirklich beendet.
		# Der ursprüngliche Aufrufer erhält noch seinen 401/400-Code, danach
		# wird (außer im Login-Screen) zur Anmeldung umgeleitet.
		_clear_auth_state()
		_queue.clear()
		_current = original
		_finish_http(_refresh_original_result, _refresh_original_code,
			PackedStringArray(["Content-Type: application/json"]), _refresh_original_body)
		call_deferred("_route_after_expiry")
		return
	# Netzwerk-/Serverfehler: Session nicht löschen, Aufrufer bekommt "keine Verbindung"
	_current = original
	_finish_http(ERR_CONNECTION_ERROR, 0, PackedStringArray(), PackedByteArray())

func _finish_http(result: int, code: int, _h: PackedStringArray, body: PackedByteArray) -> void:
	_busy = false
	var req: Dictionary = _current
	_current = {}
	if int(req.get("epoch", _session_epoch)) != _session_epoch:
		_drain_queue()
		return
	var text := body.get_string_from_utf8()
	var cb: Callable = req.get("cb", Callable())
	if cb.is_valid():
		cb.call(result, code, text)
	_drain_queue()

# ─────────────────────────── Bilder ───────────────────────────
func fetch_texture(url: String, cb: Callable = Callable()) -> void:
	if url.begins_with("/"):
		url = API_BASE + url
	if texture_cache.has(url):
		var cached: ImageTexture = texture_cache[url]
		_touch_texture(url)
		if cb.is_valid():
			cb.call(cached)
		return
	if texture_failed.has(url):
		if cb.is_valid():
			cb.call(null)
		return
	var waiters: Array = _img_waiters.get(url, [])
	if cb.is_valid():
		waiters.append(cb)
	_img_waiters[url] = waiters
	# Bereits geplant oder unterwegs? Dann nur auf das Ergebnis warten.
	if _img_queued.has(url) or _img_is_in_flight(url):
		return
	_img_queued[url] = true
	_img_queue.append(url)
	_drain_img_queue()

func _img_is_in_flight(url: String) -> bool:
	for i in _img_requests.size():
		if str(_img_in_flight.get(i, "")) == url:
			return true
	return false

func _touch_texture(url: String) -> void:
	if not texture_cache.has(url):
		return
	_texture_order.erase(url)
	_texture_order.append(url)

func _store_texture(url: String, tex: ImageTexture) -> void:
	texture_cache[url] = tex
	_texture_order.erase(url)
	_texture_order.append(url)
	while _texture_order.size() > TEXTURE_CACHE_MAX:
		var old: String = _texture_order.pop_front()
		texture_cache.erase(old)
		if texture_failed.has(old):
			texture_failed.erase(old)

func _drain_img_queue() -> void:
	if _img_queue.is_empty():
		return
	for i in _img_requests.size():
		if _img_queue.is_empty():
			return
		if _img_in_flight.has(i):
			continue
		var url: String = _img_queue.pop_front()
		_img_queued.erase(url)
		if texture_cache.has(url):
			_resolve_img_waiters(url, texture_cache[url])
			continue
		if texture_failed.has(url):
			_resolve_img_waiters(url, null)
			continue
		var req: HTTPRequest = _img_requests[i]
		_img_in_flight[i] = url
		var err := req.request(url, PackedStringArray(), HTTPClient.METHOD_GET)
		if err != OK:
			_img_in_flight.erase(i)
			_finish_img(url, 0, PackedByteArray())

func _on_img_done(_r: int, code: int, _h: PackedStringArray, body: PackedByteArray, idx: int) -> void:
	var url := str(_img_in_flight.get(idx, ""))
	_img_in_flight.erase(idx)
	if url != "":
		_finish_img(url, code, body)

func _finish_img(url: String, code: int, body: PackedByteArray) -> void:
	var tex: ImageTexture = null
	if code == 200 and body.size() > 0:
		var img := Image.new()
		var loaded := ERR_CANT_OPEN
		# Signatur erkennen, damit nicht der falsche Decoder Fehler loggt
		if body.size() >= 8 and body[0] == 0x89 and body[1] == 0x50 and body[2] == 0x4E and body[3] == 0x47:
			loaded = img.load_png_from_buffer(body)
		elif body.size() >= 2 and body[0] == 0xFF and body[1] == 0xD8:
			loaded = img.load_jpg_from_buffer(body)
		elif body.size() >= 12 and body[0] == 0x52 and body[1] == 0x49 and body[2] == 0x46 and body[3] == 0x46 and body[8] == 0x57 and body[9] == 0x45 and body[10] == 0x42 and body[11] == 0x50:
			loaded = img.load_webp_from_buffer(body)
		else:
			loaded = img.load_png_from_buffer(body)
			if loaded != OK:
				loaded = img.load_jpg_from_buffer(body)
		if loaded == OK:
			tex = ImageTexture.create_from_image(img)
	if tex != null:
		_store_texture(url, tex)
	elif code == 404:
		texture_failed[url] = true
	_resolve_img_waiters(url, tex)
	_drain_img_queue()

func _resolve_img_waiters(url: String, tex: ImageTexture) -> void:
	var waiters: Array = _img_waiters.get(url, [])
	_img_waiters.erase(url)
	for cb in waiters:
		if cb is Callable and cb.is_valid():
			cb.call(tex)

# ─────────────────────────── WebSocket ───────────────────────────
func connect_ws(code: String) -> void:
	close_ws()
	room_code = code
	_ws = WebSocketPeer.new()
	var url := "%s/ws/%s/%s" % [WS_BASE, code, player_id]
	if not token.is_empty():
		url += "?token=" + token.uri_encode()
	_ws_connecting = true
	var err := _ws.connect_to_url(url)
	if err != OK:
		_ws = null
		_ws_connecting = false
		ws_error.emit("WebSocket-Verbindung fehlgeschlagen")

func send_ws(ev: Dictionary) -> void:
	if _ws != null and _ws.get_ready_state() == WebSocketPeer.STATE_OPEN:
		_ws.send_text(JSON.stringify(ev))

func is_ws_open() -> bool:
	return _ws != null and _ws.get_ready_state() == WebSocketPeer.STATE_OPEN

func close_ws() -> void:
	if _ws != null:
		_ws.close()
		_ws = null
	_ws_connecting = false

func _process(_delta: float) -> void:
	_poll_avatar_pick()
	if _ws == null:
		return
	_ws.poll()
	var state := _ws.get_ready_state()
	match state:
		WebSocketPeer.STATE_OPEN:
			if _ws_connecting:
				_ws_connecting = false
				ws_open.emit()
			while _ws.get_available_packet_count() > 0:
				var pkt := _ws.get_packet()
				var text := pkt.get_string_from_utf8()
				var msg = JSON.parse_string(text)
				if msg is Dictionary:
					ws_message.emit(msg)
		WebSocketPeer.STATE_CLOSING:
			pass
		WebSocketPeer.STATE_CLOSED:
			var was_connecting := _ws_connecting
			_ws = null
			_ws_connecting = false
			if was_connecting:
				ws_error.emit("Verbindung zum Server fehlgeschlagen")
			else:
				ws_closed.emit()
