extends SceneTree
## E2E-Test: 3 Spieler, kompletter Spielfluss gegen ein echtes Backend
## Ausführen:
##   WM_API_BASE=http://localhost:8001 godot --headless -s res://tests/test_e2e.gd

const TIMEOUT_MS := 20000

var g: Node
var ts := str(int(Time.get_unix_time_from_system()))
var emails := ["e2e1%s@test.de" % ts, "e2e2%s@test.de" % ts, "e2e3%s@test.de" % ts]
var names := ["e2ep1%s" % ts, "e2ep2%s" % ts, "e2ep3%s" % ts]
var password := "password123"

var tokens := {}        # name -> token
var ids := {}           # name -> user id (int)
var dev_codes := {}     # name -> verifizierungs-code
var login_codes := {}   # name -> anmelde-code (Passwort vergessen)
var room_code := ""

var ws := {}            # "p2"/"p3" -> WebSocketPeer
var _mail: Dictionary = {"p1": [], "p2": [], "p3": []}

var phase := 0
var _cond: Callable = Callable()
var _next_phase := 0
var _deadline := 0.0
var _http_done := false
var _http_code := 0
var _http_text := ""
var _expect_round := 0
var fails := 0
var passes := 0
var _closed_printed: Dictionary = {}

func _initialize() -> void:
	g = load("res://scripts/global.gd").new()
	root.add_child(g)
	g.ws_message.connect(func(m): _mail["p1"].append(m))
	print("=== WHAT MEME E2E-TEST (3 Spieler) ===")
	print("API: ", g.API_BASE)
	phase = 1

func _wait(cond: Callable, next_p: int) -> void:
	_cond = cond
	_next_phase = next_p
	_deadline = Time.get_ticks_msec() + TIMEOUT_MS
	phase = -1

func _process(_delta: float) -> bool:
	for p in ["p2", "p3"]:
		if ws.has(p):
			var peer: WebSocketPeer = ws[p]
			peer.poll()
			match peer.get_ready_state():
				WebSocketPeer.STATE_OPEN:
					while peer.get_available_packet_count() > 0:
						var msg = JSON.parse_string(peer.get_packet().get_string_from_utf8())
						if msg is Dictionary:
							_mail[p].append(msg)
				WebSocketPeer.STATE_CLOSED:
					if not _closed_printed.has(p):
						_closed_printed[p] = true
						print("  ⚠️ %s WS CLOSED code=%d reason=%s" % [p, peer.get_close_code(), peer.get_close_reason()])

	if phase == -1:
		if _cond.is_valid() and _cond.call():
			phase = _next_phase
			_cond = Callable()
		elif Time.get_ticks_msec() > _deadline:
			_fail("Timeout in Phase %d" % _next_phase)
			return true
	else:
		match phase:
			1: _send_register(0, 2)
			2: _check_register(0) ; _send_verify(0, 3)
			3: _check_verify(0) ; _send_login(0, 4)
			4: _check_login(0) ; _send_register(1, 5)
			5: _check_register(1) ; _send_verify(1, 6)
			6: _check_verify(1) ; _send_login(1, 7)
			7: _check_login(1) ; _send_register(2, 8)
			8: _check_register(2) ; _send_verify(2, 9)
			9: _check_verify(2) ; _send_login(2, 10)
			10: _check_login(2) ; _send_forgot_code(0, 27)
			27: _check_forgot_code(0) ; _send_code_login(0, login_codes.get(names[0], ""), 28)
			28: _check_code_login(0) ; _send_code_login(0, login_codes.get(names[0], ""), 29)
			29: _check_code_reuse_rejected() ; _send_password_login(0, 30)
			30: _check_password_login(0) ; _send_guest(24)
			13: _open_ws()
			14: _join_room()
			15: _start_game()
			16: _submit_memes()
			17: _vote()
			18: _after_round()
			19: _final_checks()
			24: _check_guest() ; _send_guest_stats(25)
			25: _check_guest_stats() ; _create_room()
			20: _done()
	return false

# ─────────────── HTTP-Helfer ───────────────
func _http(method: int, path: String, body: Variant) -> void:
	_http_done = false
	g.http(method, path, body, func(_r, c, t):
		_http_code = c
		_http_text = t
		_http_done = true
	)

func _check_http(expected: int, what: String) -> bool:
	if not _http_done or _http_code != expected:
		_fail("%s: HTTP %d erwartet, bekam %d (%s)" % [what, expected, _http_code, _http_text.left(150)])
		return false
	passes += 1
	print("  ✅ %s" % what)
	return true

# ─────────────── Auth ───────────────
func _send_register(idx: int, next_p: int) -> void:
	print("Registriere %s..." % names[idx])
	_http(HTTPClient.METHOD_POST, "/api/auth/register",
		{"email": emails[idx], "username": names[idx], "password": password})
	_wait(func(): return _http_done, next_p)

func _check_register(idx: int) -> void:
	if not _check_http(200, "%s registriert" % names[idx]):
		return
	var data = JSON.parse_string(_http_text)
	if data is Dictionary and data.has("dev_code"):
		dev_codes[names[idx]] = str(data["dev_code"])
	else:
		_fail("Kein dev_code - Backend mit DEV_CODE_RETURN=1 starten")
		return

func _send_verify(idx: int, next_p: int) -> void:
	_http(HTTPClient.METHOD_POST, "/api/auth/verify-email", {"token": dev_codes[names[idx]]})
	_wait(func(): return _http_done, next_p)

func _check_verify(idx: int) -> void:
	_check_http(200, "%s E-Mail verifiziert" % names[idx])

func _send_login(idx: int, next_p: int) -> void:
	_http(HTTPClient.METHOD_POST, "/api/auth/login",
		{"email": emails[idx], "password": password})
	_wait(func(): return _http_done, next_p)

func _check_login(idx: int) -> void:
	if not _check_http(200, "%s eingeloggt" % names[idx]):
		return
	var data = JSON.parse_string(_http_text)
	if data is Dictionary and data.has("access_token"):
		tokens[names[idx]] = str(data["access_token"])
		ids[names[idx]] = int(data["user"]["id"])
	else:
		_fail("Login-Antwort ohne access_token")
		return

# ─────────────── E-Mail-Code-Login ("Passwort vergessen") ───────────────
func _send_forgot_code(idx: int, next_p: int) -> void:
	print("Passwort vergessen / Anmelde-Code für %s anfordern..." % emails[idx])
	_http(HTTPClient.METHOD_POST, "/api/auth/forgot-password", {"email": emails[idx]})
	_wait(func(): return _http_done, next_p)

func _check_forgot_code(idx: int) -> void:
	if not _check_http(200, "Anmelde-Code per E-Mail angefordert"):
		return
	var data = JSON.parse_string(_http_text)
	var code := ""
	if data is Dictionary:
		code = str(data.get("dev_code", ""))
	if code.length() != 6 or not code.is_valid_int():
		_fail("Kein 6-stelliger dev_code in forgot-password Antwort")
		return
	login_codes[names[idx]] = code
	passes += 1
	print("  ✅ 6-stelliger Anmelde-Code erzeugt (%s)" % code)

func _send_code_login(idx: int, code: String, next_p: int) -> void:
	_http(HTTPClient.METHOD_POST, "/api/auth/login-code", {"email": emails[idx], "code": code})
	_wait(func(): return _http_done, next_p)

func _check_code_login(idx: int) -> void:
	if not _check_http(200, "Login mit E-Mail-Code erfolgreich"):
		return
	var data = JSON.parse_string(_http_text)
	if not (data is Dictionary) or not data.has("access_token"):
		_fail("Code-Login Antwort ohne access_token")
		return
	var u: Dictionary = data.get("user", {})
	if str(u.get("email", "")) != emails[idx]:
		_fail("Code-Login falscher User: %s" % str(u.get("email", "")))
		return
	passes += 1
	print("  ✅ Code-Login liefert Token für %s (ohne neues Passwort)" % emails[idx])

func _check_code_reuse_rejected() -> void:
	_check_http(400, "Anmelde-Code ist nur einmal gültig")

func _send_password_login(idx: int, next_p: int) -> void:
	_http(HTTPClient.METHOD_POST, "/api/auth/login",
		{"email": emails[idx], "password": password})
	_wait(func(): return _http_done, next_p)

func _check_password_login(idx: int) -> void:
	if not _check_http(200, "Altes Passwort funktioniert weiterhin"):
		return
	var data = JSON.parse_string(_http_text)
	if not (data is Dictionary) or not data.has("access_token"):
		_fail("Passwort-Login nach Code-Login fehlgeschlagen")
		return
	passes += 1
	print("  ✅ Passwort wurde durch Code-Login nicht geändert")

# ─────────────── Gast-Modus ───────────────
var _guest_token := ""
var _guest_user: Dictionary = {}

func _send_guest(next_p: int) -> void:
	print("Gast-Login (ohne E-Mail)...")
	_http(HTTPClient.METHOD_POST, "/api/auth/guest", {})
	_wait(func(): return _http_done, next_p)

func _check_guest() -> void:
	if not _check_http(200, "Gast-Login (HTTP 200)"):
		return
	var data = JSON.parse_string(_http_text)
	if not (data is Dictionary) or not data.has("access_token"):
		_fail("Gast-Login ohne access_token")
		return
	_guest_token = str(data["access_token"])
	_guest_user = data.get("user", {})
	passes += 1
	print("  ✅ Gast-Login erfolgreich (%s)" % str(_guest_user.get("username", "?")))
	if not str(_guest_user.get("email", "")).ends_with("@guest.local"):
		_fail("Gast-E-Mail endet nicht mit @guest.local: %s" % str(_guest_user.get("email", "")))
		return
	passes += 1
	print("  ✅ Gast-Konto mit @guest.local E-Mail")
	if bool(_guest_user.get("is_verified", false)) != true:
		_fail("Gast-Konto nicht verifiziert")
		return
	passes += 1
	print("  ✅ Gast-Konto ist sofort verifiziert (spielbereit)")

func _send_guest_stats(next_p: int) -> void:
	g.set_auth(_guest_token, _guest_user)
	_http(HTTPClient.METHOD_GET, "/api/users/me/stats", null)
	_wait(func(): return _http_done, next_p)

func _check_guest_stats() -> void:
	if not _check_http(200, "Gast kann eigene Statistiken laden"):
		return
	passes += 1
	print("  ✅ Gast-Token funktioniert für die API")

# ─────────────── Spiel ───────────────
func _create_room() -> void:
	print("Raum erstellen (Host: %s, 2 Runden-Limit)..." % names[0])
	g.set_auth(str(tokens[names[0]]), {"id": ids[names[0]]})
	_http(HTTPClient.METHOD_POST, "/api/rooms", {"max_players": 3, "rounds_limit": 2})
	_wait(func(): return _http_done, 13)

func _open_ws() -> void:
	if not _check_http(200, "Raum erstellt"):
		return
	var data = JSON.parse_string(_http_text)
	if not (data is Dictionary) or not data.has("code"):
		_fail("Raum-Antwort ohne Code")
		return
	room_code = str(data["code"])
	print("  Raumcode: %s" % room_code)

	g.connect_ws(room_code)
	var peer2 := WebSocketPeer.new()
	ws["p2"] = peer2
	peer2.connect_to_url("%s/ws/%s/%s?token=%s" % [g.WS_BASE, room_code, str(ids[names[1]]), tokens[names[1]].uri_encode()])
	var peer3 := WebSocketPeer.new()
	ws["p3"] = peer3
	peer3.connect_to_url("%s/ws/%s/%s?token=%s" % [g.WS_BASE, room_code, str(ids[names[2]]), tokens[names[2]].uri_encode()])
	_wait(_all_ws_open, 14)

func _join_room() -> void:
	passes += 1
	print("  ✅ Alle 3 verbunden - Raum beitreten")
	g.send_ws({"event": "join_room"})
	for p in ["p2", "p3"]:
		ws[p].send_text(JSON.stringify({"event": "join_room"}))
	_wait(_all_have_room, 15)

func _start_game() -> void:
	passes += 1
	print("  ✅ Alle im Raum - Spiel starten")
	g.send_ws({"event": "start_game"})
	_expect_round = 1
	_wait(_all_have_round_started, 16)

func _submit_memes() -> void:
	print("Runde %d gestartet - alle 3 Spieler senden ein..." % _expect_round)
	for n in names:
		var rm := _msg_by_name(n, "round_started", _expect_round)
		if rm.is_empty():
			_fail("Kein round_started für %s" % n)
			return
		for key in ["judge_id", "judge_index", "judge"]:
			if rm.has(key):
				_fail("round_started enthält noch %s (v9/v10: kein Richter)" % key)
				return
		if not rm.has("category") or not str(rm.get("category", "")) in ["alltag", "arbeit", "gaming", "reaktion", "beziehungen", "tiere"]:
			_fail("round_started ohne gültige v10-Kategorie: %s" % str(rm.get("category", "")))
			return
		var memes: Array = rm.get("memes", [])
		if memes.size() < 3:
			_fail("Zu wenige Memes in round_started: %d" % memes.size())
			return
		var pidx := names.find(n)
		var mid := int(memes[pidx % memes.size()].get("id", 0))
		if n == names[0]:
			g.send_ws({"event": "submit_meme", "meme_id": mid})
		else:
			ws[_key(n)].send_text(JSON.stringify({"event": "submit_meme", "meme_id": mid}))
	passes += 1
	print("  ✅ Alle 3 Spieler haben Memes eingesendet (Runde %d)" % _expect_round)
	_wait(_all_have_voting_started, 17)

func _vote() -> void:
	print("Runde %d: alle 3 Spieler stimmen ab..." % _expect_round)
	for n in names:
		var vm := _msg_by_name(n, "voting_started", _expect_round)
		if vm.is_empty():
			_fail("Kein voting_started für %s" % n)
			return
		for key in ["judge_id", "judge_index", "judge"]:
			if vm.has(key):
				_fail("voting_started enthält noch %s (v9: kein Richter)" % key)
				return
		var subs: Array = vm.get("submissions", [])
		if subs.size() != 3:
			_fail("voting_started: nicht alle 3 Einsendungen (%d) für %s" % [subs.size(), n])
			return
		for s in subs:
			if s.has("judge"):
				_fail("submit-Eintrag enthält noch judge")
				return
		var pidx := names.find(n)
		var my_id := str(ids[n])
		var target := ""
		if _expect_round == 1:
			# Zyklisch: p1→p2, p2→p3, p3→p1 → alle je 1 Stimme → volles Patt
			target = str(ids[names[(pidx + 1) % names.size()]])
		else:
			# Runde 2: Host (p1) bekommt 2 Stimmen, p2 bekommt 1
			target = str(ids[names[1]]) if pidx == 0 else str(ids[names[0]])
		var valid := false
		for s in subs:
			if str(s.get("player_id", "")) == target:
				valid = true
		if not valid or target == my_id:
			_fail("Ungültiges Abstimmungsziel %s für %s (subs=%s)" % [target, n, str(subs)])
			return
		if n == names[0]:
			g.send_ws({"event": "vote", "target_player_id": target})
		else:
			ws[_key(n)].send_text(JSON.stringify({"event": "vote", "target_player_id": target}))
	passes += 1
	print("  ✅ Alle 3 Spieler haben abgestimmt (Runde %d)" % _expect_round)
	_wait(_all_have_round_result, 18)

func _after_round() -> void:
	var rr := _msg_by_name(names[0], "round_result", _expect_round)
	if rr.is_empty():
		_fail("Kein round_result für Runde %d" % _expect_round)
		return
	var host_id := str(ids[names[0]])
	var scores: Dictionary = rr.get("scores", {})
	var room: Dictionary = rr.get("room", {})
	for key in ["judge_id", "judge_index", "judge"]:
		if rr.has(key):
			_fail("round_result enthält noch %s (v9: kein Richter)" % key)
			return
	if _expect_round == 1:
		var winner_ids: Array = rr.get("winner_ids", [])
		if not bool(rr.get("is_tie", false)) or not bool(rr.get("is_full_tie", false)):
			_fail("Runde 1 muss volles Patt sein: %s" % str(rr))
			return
		if str(rr.get("winner_id", "x")) != "":
			_fail("Runde 1: winner_id muss bei Patt leer sein")
			return
		if winner_ids.size() != 3:
			_fail("Runde 1: 3 winner_ids erwartet: %s" % str(winner_ids))
			return
		if int(rr.get("points_awarded", 0)) != 3 or int(rr.get("top_votes", 0)) != 1:
			_fail("Runde 1: points_awarded/top_votes falsch: %s" % str(rr))
			return
		for n in names:
			if int(scores.get(str(ids[n]), -1)) != 1:
				_fail("Runde 1: nicht alle Spieler +1: %s" % str(scores))
				return
		if bool(rr.get("is_final", true)):
			_fail("Runde 1 darf nicht final sein")
			return
		if int(room.get("current_round", 0)) != 1:
			_fail("Runde 1: current_round falsch: %s" % str(room.get("current_round", 0)))
			return
		passes += 1
		print("  ✅ Runde 1 beendet: volles Patt, alle +1 (scores=%s)" % str(scores))
		g.send_ws({"event": "next_round"})
		_expect_round = 2
		_wait(_all_have_round_started, 16)
	else:
		var winner_ids2: Array = rr.get("winner_ids", [])
		if bool(rr.get("is_tie", true)) or bool(rr.get("is_full_tie", true)):
			_fail("Runde 2 darf kein Patt sein: %s" % str(rr))
			return
		if str(rr.get("winner_id", "")) != host_id or winner_ids2.size() != 1 or str(winner_ids2[0]) != host_id:
			_fail("Runde 2: Host muss alleiniger Gewinner sein: %s" % str(rr))
			return
		if int(rr.get("top_votes", 0)) != 2 or int(rr.get("points_awarded", 0)) != 1:
			_fail("Runde 2: top_votes/points_awarded falsch")
			return
		if int(scores.get(host_id, 0)) != 2 or int(scores.get(str(ids[names[1]]), 0)) != 1 or int(scores.get(str(ids[names[2]]), 0)) != 1:
			_fail("Runde 2: scores falsch: %s" % str(scores))
			return
		if not bool(rr.get("is_final", false)):
			_fail("Runde 2 muss final sein (is_final)")
			return
		passes += 1
		print("  ✅ Runde 2 beendet: %s gewinnt allein (scores=%s)" % [str(rr.get("winner_name", "?")), str(scores)])
		_wait(_all_have_game_over, 19)

func _final_checks() -> void:
	var go := _msg_by_name(names[0], "game_over", 0)
	if go.is_empty():
		_fail("Kein game_over erhalten")
		return
	var host_id := str(ids[names[0]])
	var scores: Dictionary = go.get("scores", {})
	var room: Dictionary = go.get("room", {})
	if str(go.get("winner_id", "")) != host_id:
		_fail("game_over: winner_id falsch: %s" % str(go.get("winner_id", "")))
		return
	var winner_ids: Array = go.get("winner_ids", [])
	if winner_ids.size() != 1 or str(winner_ids[0]) != host_id:
		_fail("game_over: winner_ids falsch: %s" % str(winner_ids))
		return
	if bool(go.get("is_tie", true)):
		_fail("game_over: darf kein geteilter Sieg sein")
		return
	if str(go.get("winner_name", "")) != names[0]:
		_fail("game_over: winner_name falsch: %s" % str(go.get("winner_name", "")))
		return
	for key in ["judge_id", "judge_index", "judge"]:
		if go.has(key):
			_fail("game_over enthält noch %s" % key)
			return
	passes += 1
	print("  ✅ Spiel vorbei! Sieger: %s" % str(go.get("winner_name", "?")))

	var expected := {host_id: 2, str(ids[names[1]]): 1, str(ids[names[2]]): 1}
	for k in expected:
		if int(scores.get(k, -1)) != int(expected[k]):
			_fail("game_over: scores falsch: %s (erwartet %s)" % [str(scores), str(expected)])
			return
	passes += 1
	print("  ✅ Endstand korrekt (%s)" % str(scores))

	var max_score := 0
	for s in scores.values():
		max_score = maxi(max_score, int(s))
	if int(scores.get(host_id, 0)) != max_score:
		_fail("Gewinner hat nicht die höchste Punktzahl: %s" % str(scores))
		return
	passes += 1
	if int(room.get("current_round", 0)) != 2:
		_fail("Spiel endete nicht nach 2 Runden: %s" % str(room.get("current_round", 0)))
		return
	passes += 1
	print("  ✅ Runden-Limit (2) korrekt eingehalten")

	var url := "/meme-images/1.png"
	g.fetch_texture(url, func(tex):
		if tex != null:
			passes += 1
			print("  ✅ Meme-Bild vom Server geladen")
		else:
			fails += 1
			print("❌ Meme-Bild konnte nicht geladen werden")
	)
	_wait(func(): return g.texture_cache.has(g.API_BASE + url) or g.texture_failed.has(g.API_BASE + url), 20)

func _done() -> void:
	if g.is_ws_open():
		g.send_ws({"event": "leave_room"})
	g.close_ws()
	g.logout()
	for p in ["p2", "p3"]:
		if ws.has(p):
			ws[p].close()
	print("")
	print("=== ERGEBNIS: %d bestanden, %d fehlgeschlagen ===" % [passes, fails])
	if fails > 0:
		print("❌ TEST FEHLGESCHLAGEN")
		quit(1)
	else:
		print("🎉 ALLE TESTS BESTANDEN")
		quit(0)

func _fail(message: String) -> void:
	fails += 1
	print("❌ FEHLER: " + message)
	_done()

# ─────────────── Bedingungen ───────────────
func _key(player_name: String) -> String:
	return "p1" if player_name == names[0] else ("p2" if player_name == names[1] else "p3")

func _msg_by_name(player_name: String, event: String, round: int) -> Dictionary:
	return _msg(_key(player_name), event, round)

func _msg(p: String, event: String, round: int) -> Dictionary:
	for m in _mail[p]:
		if str(m.get("event", "")) != event:
			continue
		if round > 0:
			var r := int(m.get("round", 0))
			if r == 0:
				var room: Dictionary = m.get("room", {})
				r = int(room.get("current_round", 0))
			if r != round:
				continue
		return m
	return {}

func _all_have(event: String, round: int) -> bool:
	for p in ["p1", "p2", "p3"]:
		if _msg(p, event, round).is_empty():
			return false
	return true

func _all_ws_open() -> bool:
	if not g.is_ws_open():
		return false
	for p in ["p2", "p3"]:
		if not ws.has(p) or ws[p].get_ready_state() != WebSocketPeer.STATE_OPEN:
			return false
	return true

func _all_have_room() -> bool:
	for p in ["p1", "p2", "p3"]:
		var found := false
		for m in _mail[p]:
			if m.has("room"):
				found = true
		if not found:
			return false
	return true

func _all_have_round_started() -> bool:
	return _all_have("round_started", _expect_round)

func _all_have_voting_started() -> bool:
	return _all_have("voting_started", _expect_round)

func _all_have_round_result() -> bool:
	return _all_have("round_result", _expect_round)

func _all_have_game_over() -> bool:
	return _all_have("game_over", 0)
