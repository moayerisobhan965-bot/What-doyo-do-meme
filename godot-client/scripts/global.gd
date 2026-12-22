extends Node
## What Meme - Globaler Zustand, HTTP-Helfer, WebSocket und Bild-Cache (Autoload)

signal ws_message(msg: Dictionary)
signal ws_open
signal ws_closed
signal ws_error(message: String)

# ═══════════════════════════════════════════════════════════════
# SERVER-KONFIGURATION
# - Fester öffentlicher Server (aus jedem Netzwerk erreichbar):
#   https://python-sig-cove-departmental.trycloudflare.com
# Kann auch per Umgebungsvariable WM_API_BASE überschrieben werden.
# ═══════════════════════════════════════════════════════════════
const DEFAULT_API_BASE := "https://python-sig-cove-departmental.trycloudflare.com"
const VERSION := "5.0.0"
const SESSION_PATH := "user://session.json"
const IMG_POOL_SIZE := 3
const IMG_TIMEOUT := 12.0
const HTTP_TIMEOUT := 15.0

var API_BASE: String
var WS_BASE: String

# Auth
var token := ""
var user: Dictionary = {}
var stats: Dictionary = {}

# Raum / Spiel
var room: Dictionary = {}
var player_id := ""
var room_code := ""
var last_error := ""

# WebSocket
var _ws: WebSocketPeer
var _ws_connecting := false

# HTTP-Warteschlange (HTTPRequest kann nur 1 Anfrage gleichzeitig)
var _http: HTTPRequest
var _queue: Array[Dictionary] = []
var _current: Dictionary = {}
var _busy := false

# Bild-Warteschlange (mehrere parallele Downloads für flüssiges Laden)
var _img_requests: Array[HTTPRequest] = []
var _img_queue: Array[Dictionary] = []
var _img_in_flight: Dictionary = {}   # pool index -> {"url": String, "cb": Callable}
var texture_cache: Dictionary = {}    # url -> ImageTexture
var texture_failed: Dictionary = {}   # url -> true (nur bei 404)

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
	return not token.is_empty()

func is_guest() -> bool:
	# Gast-Konten haben immer eine @guest.local E-Mail-Adresse
	return str(user.get("email", "")).ends_with("@guest.local")

func set_auth(tok: String, u: Dictionary) -> void:
	token = tok
	user = u
	player_id = str(int(u.get("id", 0)))
	save_session()

func update_user(u: Dictionary) -> void:
	user = u
	player_id = str(int(u.get("id", 0)))
	save_session()

func save_session() -> void:
	if token.is_empty():
		clear_session()
		return
	var f := FileAccess.open(SESSION_PATH, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify({"access_token": token, "user": user}))

func load_session() -> bool:
	if not FileAccess.file_exists(SESSION_PATH):
		return false
	var f := FileAccess.open(SESSION_PATH, FileAccess.READ)
	if f == null:
		return false
	var data = JSON.parse_string(f.get_as_text())
	if data is Dictionary and str(data.get("access_token", "")) != "":
		token = str(data["access_token"])
		user = data.get("user", {}) if data.get("user") is Dictionary else {}
		player_id = str(int(user.get("id", 0)))
		return true
	return false

func clear_session() -> void:
	if FileAccess.file_exists(SESSION_PATH):
		DirAccess.remove_absolute(ProjectSettings.globalize_path(SESSION_PATH))

func logout() -> void:
	close_ws()
	token = ""
	user = {}
	stats = {}
	room = {}
	room_code = ""
	last_error = ""
	clear_session()

# ─────────────────────────── HTTP ───────────────────────────
func http(method: int, path: String, body: Variant = null, cb: Callable = Callable()) -> void:
	_queue.append({"method": method, "path": path, "body": body, "cb": cb})
	_drain_queue()

func _drain_queue() -> void:
	if _busy or _queue.is_empty():
		return
	_busy = true
	_current = _queue.pop_front()
	var headers := PackedStringArray(["Content-Type: application/json"])
	if not token.is_empty():
		headers.append("Authorization: Bearer " + token)
	var body_str := ""
	if _current["body"] != null:
		body_str = JSON.stringify(_current["body"])
	var err := _http.request(API_BASE + _current["path"], headers, _current["method"], body_str)
	if err != OK:
		_finish_http(err, 0, PackedStringArray(), PackedByteArray())

func _on_http_done(result: int, code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	_finish_http(result, code, _headers, body)

func _finish_http(result: int, code: int, _h: PackedStringArray, body: PackedByteArray) -> void:
	_busy = false
	var req: Dictionary = _current
	_current = {}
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
		if cb.is_valid():
			cb.call(texture_cache[url])
		return
	if texture_failed.has(url):
		if cb.is_valid():
			cb.call(null)
		return
	_img_queue.append({"url": url, "cb": cb})
	_drain_img_queue()

func _drain_img_queue() -> void:
	if _img_queue.is_empty():
		return
	for i in _img_requests.size():
		if _img_queue.is_empty():
			return
		if _img_in_flight.has(i):
			continue
		var req: HTTPRequest = _img_requests[i]
		var job: Dictionary = _img_queue.pop_front()
		_img_in_flight[i] = job
		var err := req.request(job["url"], PackedStringArray(), HTTPClient.METHOD_GET)
		if err != OK:
			_img_in_flight.erase(i)
			_finish_img(job, 0, PackedByteArray())

func _on_img_done(_r: int, code: int, _h: PackedStringArray, body: PackedByteArray, idx: int) -> void:
	var job: Dictionary = _img_in_flight.get(idx, {})
	_img_in_flight.erase(idx)
	if not job.is_empty():
		_finish_img(job, code, body)

func _finish_img(req: Dictionary, code: int, body: PackedByteArray) -> void:
	var url: String = req.get("url", "")
	var cb: Callable = req.get("cb", Callable())
	var tex: ImageTexture = null
	if code == 200 and body.size() > 0:
		var img := Image.new()
		if img.load_png_from_buffer(body) == OK:
			tex = ImageTexture.create_from_image(img)
	if tex != null:
		texture_cache[url] = tex
	elif code == 404:
		texture_failed[url] = true
	if cb.is_valid():
		cb.call(tex)
	_drain_img_queue()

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
