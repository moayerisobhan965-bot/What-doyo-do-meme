class_name GoogleLogin
extends RefCounted
## Google-Login: lokaler Server fängt den Browser-Redirect ab
## Ablauf:
## 1. start()            → URL + State vom Backend holen
## 2. Browser öffnet     → Google-Login
## 3. Redirect           → Browser ruft http://127.0.0.1:{port}/?code=...&state=... auf
## 4. Lokaler Server     → fängt Code ab, zeigt Erfolgsseite
## 5. Callback           → Code ans Backend, JWT-Tokens zurück → completed(true)

signal completed(success: bool, message: String)
signal got_tokens(data: Dictionary)

const DEFAULT_PORT := 8123

var _server: TCPServer
var _peer: StreamPeerTCP
var _pending_data := ""
var _state := ""
var _port := DEFAULT_PORT
var _open_browser := true
var _finished := false

## Startet den Google-Login. open_browser=false für Tests.
func start(port: int = DEFAULT_PORT, open_browser: bool = true) -> void:
	_port = port
	_open_browser = open_browser
	_finished = false
	if OS.has_feature("web"):
		_start_web()
		return
	_global().http(HTTPClient.METHOD_GET, "/api/auth/google/url?port=%d" % port, null, _on_url)

## Web-Variante: Browser kann keinen lokalen TCP-Server starten.
## Deshalb leitet die Seite auf die Backend-Mock-Login-Seite um; danach kommt
## sie mit den Tokens im URL-Fragment zurück zur App.
func _start_web() -> void:
	var g := _global()
	var base := ""
	if g != null:
		base = str(g.API_BASE)
	JavaScriptBridge.eval("window.location.href = %s;" % JSON.stringify(base + "/api/auth/google/web/start"))

## Autoload "Global" zur Laufzeit holen (vermeidet Compile-Order-Probleme)
func _global() -> Node:
	var main: SceneTree = Engine.get_main_loop()
	if main and main.root:
		return main.root.get_node_or_null("Global")
	return null

func is_finished() -> bool:
	return _finished

func _on_url(result: int, code: int, text: String) -> void:
	if code != 200:
		_finished = true
		completed.emit(false, "Google-Login konnte nicht gestartet werden")
		return
	var data = JSON.parse_string(text)
	if not (data is Dictionary) or not data.has("url"):
		_finished = true
		completed.emit(false, "Ungültige Server-Antwort")
		return

	_state = str(data.get("state", ""))
	_port = int(data.get("port", DEFAULT_PORT))

	_server = TCPServer.new()
	var err := _server.listen(_port, "127.0.0.1")
	if err != OK:
		_finished = true
		completed.emit(false, "Lokaler Server konnte nicht gestartet werden")
		return

	if _open_browser:
		OS.shell_open(str(data["url"]))

## Jeden Frame vom Aufrufer aufrufen!
func _poll() -> void:
	if _finished:
		return
	if _server == null or not _server.is_listening():
		return
	if _peer == null and _server.is_connection_available():
		_peer = _server.take_connection()
		_pending_data = ""
	if _peer == null:
		return
	_peer.poll()
	while _peer.get_available_bytes() > 0:
		_pending_data += _peer.get_utf8_string(_peer.get_available_bytes())
		if _pending_data.length() > 16384:
			_pending_data = ""
			break
	if _pending_data.contains("\r\n\r\n") or _pending_data.contains("\n\n"):
		var done := _handle_request(_pending_data)
		_pending_data = ""
		_peer = null
		if done:
			_server.stop()
			_server = null

## Gibt true zurück, wenn der Login abgeschlossen ist (Server kann stoppen).
func _handle_request(raw: String) -> bool:
	var first_line: String = str(raw.split("\n")[0].strip_edges())
	# Format: GET /?code=XXX&state=YYY HTTP/1.1
	var parts := first_line.split(" ")
	var path := ""
	if parts.size() >= 2:
		path = parts[1]

	var query := ""
	var qpos := path.find("?")
	if qpos >= 0:
		query = path.substr(qpos + 1)
		path = path.substr(0, qpos)

	var params := {}
	for pair in query.split("&"):
		var eq := pair.find("=")
		if eq > 0:
			params[pair.substr(0, eq)] = pair.substr(eq + 1).uri_decode()

	# Mock-Loginseite (Demo-Modus ohne Google-Keys): Formular anzeigen
	if path.find("mock-google") >= 0:
		_respond_raw(_mock_html())
		return false  # Server bleibt offen - warte auf das Formular-Submit

	if params.has("error"):
		_respond_html(false, "Login abgebrochen")
		_finished = true
		completed.emit(false, "Google-Login abgebrochen")
		return true

	var code: String = str(params.get("code", ""))
	if code == "":
		# Kein Code (z.B. favicon.ico oder andere Anfrage) → ignorieren, weiter warten
		_respond_raw("HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
		return false

	if params.get("state", "") != _state:
		_respond_html(false, "Ungültiger Login-Versuch")
		_finished = true
		completed.emit(false, "Ungültiger Login-Versuch")
		return true

	_respond_html(true, "Erfolgreich! Du kannst zur App zurückkehren.")
	var g := _global()
	if g:
		g.http(HTTPClient.METHOD_POST, "/api/auth/google/callback",
			{"code": code, "state": _state, "port": _port}, _on_callback)
	else:
		_finished = true
		completed.emit(false, "Interner Fehler (Global nicht gefunden)")
	return true

func _mock_html() -> String:
	var html := """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Anmelden - What Meme</title>
<style>
body{font-family:Roboto,Arial,sans-serif;background:#fff;display:flex;justify-content:center;padding-top:70px;margin:0}
.box{border:1px solid #dadce0;border-radius:8px;padding:48px 40px 36px;width:380px}
.logo{color:#4285F4;font-size:30px;font-weight:600;margin-bottom:10px}
.title{font-size:24px;color:#202124;margin-bottom:6px}
.sub{font-size:15px;color:#5f6368;margin-bottom:26px}
input{width:100%;padding:13px;font-size:16px;border:1px solid #dadce0;border-radius:4px;margin-bottom:22px;box-sizing:border-box}
button{background:#1a73e8;color:#fff;border:none;padding:11px 26px;font-size:15px;font-weight:500;border-radius:4px;cursor:pointer}
button:hover{background:#1765cc}
.hint{font-size:13px;color:#80868b;margin-top:18px}
</style></head><body>
<div class="box">
<div class="logo">G</div>
<div class="title">Anmelden</div>
<div class="sub">Weiter mit <b>What Meme</b></div>
<form method="GET" action="/">
<input type="email" name="code" placeholder="deine@email.de" autofocus required>
<input type="hidden" name="state" value="__STATE__">
<button type="submit">Weiter</button>
</form>
<div class="hint">Demo-Modus: echtes Google-Login wird aktiviert, sobald GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET im Backend konfiguriert sind.</div>
</div></body></html>"""
	return _http_response(html.replace("__STATE__", _state))

func _http_response(html: String) -> String:
	return "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % [html.to_utf8_buffer().size(), html]

func _on_callback(result: int, code: int, text: String) -> void:
	_finished = true
	if code != 200:
		var detail := ""
		var data = JSON.parse_string(text)
		if data is Dictionary and data.has("detail"):
			detail = str(data["detail"])
		completed.emit(false, detail if detail != "" else "Google-Login fehlgeschlagen")
		return
	var data = JSON.parse_string(text)
	if data is Dictionary and data.has("access_token"):
		got_tokens.emit(data)
		completed.emit(true, "Erfolgreich eingeloggt!")
	else:
		completed.emit(false, "Ungültige Server-Antwort")

func _respond_html(success: bool, message: String) -> void:
	if _peer == null:
		return
	var color := "#4CAF50" if success else "#FF5722"
	var html := """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>What Meme Login</title></head>
<body style="font-family:sans-serif;background:#1a1a2e;color:#eee;text-align:center;padding-top:80px">
<h1 style="color:%s">%s</h1><p style="font-size:18px">Du kannst dieses Fenster jetzt schließen.</p>
</body></html>""" % [color, message]
	_respond_raw(_http_response(html))

func _respond_raw(response: String) -> void:
	if _peer == null:
		return
	_peer.put_data(response.to_utf8_buffer())
