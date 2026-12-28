extends SceneTree
## Smoke-Test v10: Alle Szenen + Spielzustände instanziieren und auf Laufzeitfehler prüfen
## Ausführen: godot --headless -s res://tests/test_scenes.gd

var fails := 0
var passes := 0

func _initialize() -> void:
	print("=== SZENEN-SMOKE-TEST (v10) ===")

	var g: Node = root.get_node_or_null("Global")
	if g:
		# Keine echten Netzwerkanfragen während des Smoke-Tests
		g.API_BASE = "http://127.0.0.1:9"
		g.WS_BASE = "ws://127.0.0.1:9"
		g.logout()
		g.auth_notice = ""

	# Login-Seite
	await _check_scene("res://scenes/main_menu.tscn", "Login")

	# Fake-Login für die restlichen Szenen
	if g:
		g.set_auth("fake_token", {
			"id": 1, "username": "TestUser", "email": "t@t.de",
			"is_verified": true, "profile_completed": true,
			"avatar_url": "/avatars/brown_man.png",
		})
	if g:
		if str(g.VERSION) == "10.0.0":
			passes += 1
			print("  ✅ Global.VERSION = 10.0.0")
		else:
			fails += 1
			print("❌ Global.VERSION = %s" % str(g.VERSION))
		var stream = g._get_sound_stream("vine_boom")
		if stream != null and (stream.get_length() > 0.2 or stream.data.size() > 1000):
			passes += 1
			print("  ✅ Echter Sound (vine_boom.mp3) ladbar")
		else:
			fails += 1
			print("❌ Sound vine_boom.mp3 nicht ladbar")
	await _check_scene("res://scenes/menu.tscn", "Menü")
	await _check_scene("res://scenes/home.tscn", "Home (Spielen)")
	await _check_scene("res://scenes/friends.tscn", "Freunde")
	await _check_scene("res://scenes/chat.tscn", "Chat")
	await _check_scene("res://scenes/profile.tscn", "Profil")

	# Lobby (mit Fake-Raum)
	if g:
		g.room = _base_room("lobby")
		g.room_code = "1234"
	await _check_scene("res://scenes/lobby.tscn", "Lobby")

	# Random-Match-Lobby (Warteschlange, kein Start-Button)
	if g:
		g.room = _base_room("lobby")
		g.room["is_random"] = true
		g.room["max_players"] = 4
		g.room["rounds_limit"] = 2
		g.room["players"] = g.room["players"].slice(0, 2)
		g.room_code = "5678"
	await _check_scene("res://scenes/lobby.tscn", "Lobby (Random Match)")

	# Profil mit eigenem Profilbild
	if g:
		g.room = {}
		g.user["avatar_url"] = "/avatars/user_1.png?v=abcdef123456"
	await _check_scene("res://scenes/profile.tscn", "Profil (eigenes Bild)")
	if g:
		g.user["avatar_url"] = "/avatars/brown_man.png"

	# Spiel (Runde läuft - alle Spieler senden ein, kein Richter)
	if g:
		g.room = _base_room("playing")
		g.room["current_round"] = 1
		g.room["round_memes"] = _round_memes()
		g.room["round_submitters"] = ["1", "2", "3"]
		g.room["round_voters"] = ["1", "2", "3"]
		g.room["submissions"] = {}
		g.room["votes"] = {}
		g.room["last_result"] = null
		g.room["messages"] = [
			{"player_id": "1", "player_name": "TestUser", "message": "Hi!"},
			{"player_id": "2", "player_name": "Freund", "message": "Du bist ein #####"},
		]
	await _check_scene("res://scenes/game.tscn", "Spiel (playing, Auswahl)")

	# Einsendung gesendet -> Warteansicht
	if g:
		g.room["submissions"] = {"1": _submission(1)}
	await _check_scene("res://scenes/game.tscn", "Spiel (playing, pending)")

	# Voting-Ansicht (alle 3 Einsendungen, noch keine Stimme)
	if g:
		g.room["state"] = "voting"
		g.room["submissions"] = {
			"1": _submission(1),
			"2": _submission(2),
			"3": _submission(3),
		}
		g.room["votes"] = {}
	await _check_scene("res://scenes/game.tscn", "Spiel (voting, Auswahl)")

	# Stimme abgegeben -> Warteansicht
	if g:
		g.room["votes"] = {"1": "2"}
	await _check_scene("res://scenes/game.tscn", "Spiel (voting, pending)")

	# Ergebnis: eindeutiger Sieger
	if g:
		g.room["state"] = "result"
		g.room["last_result"] = {
			"round": 1,
			"winner_id": "1", "winner_ids": ["1"],
			"winner_name": "TestUser", "winner_names": ["TestUser"],
			"winners": [{
				"id": "1", "name": "TestUser",
				"meme_url": "/meme-images/1.png?v=10", "meme_id": 1, "votes": 2,
			}],
			"meme_url": "/meme-images/1.png?v=10",
			"votes": {"1": 2, "2": 1}, "top_votes": 2,
			"is_tie": false, "is_full_tie": false, "points_awarded": 1,
			"scores": {"1": 1, "2": 0, "3": 0},
			"is_final": false, "win_score": 5,
		}
		g.room["scores"] = {"1": 1, "2": 0, "3": 0}
	await _check_scene("res://scenes/game.tscn", "Spiel (result, eindeutig)")

	# Ergebnis: Teil-Patt (2 Erstplatzierte)
	if g:
		g.room["last_result"] = {
			"round": 1,
			"winner_id": "", "winner_ids": ["1", "2"],
			"winner_name": "TestUser & Freund", "winner_names": ["TestUser", "Freund"],
			"winners": [
				{"id": "1", "name": "TestUser", "meme_url": "/meme-images/1.png?v=10", "meme_id": 1, "votes": 2},
				{"id": "2", "name": "Freund", "meme_url": "/meme-images/2.png?v=10", "meme_id": 2, "votes": 2},
			],
			"meme_url": "/meme-images/1.png?v=10",
			"votes": {"1": 2, "2": 2}, "top_votes": 2,
			"is_tie": true, "is_full_tie": false, "points_awarded": 2,
			"scores": {"1": 1, "2": 1, "3": 0},
			"is_final": false, "win_score": 5,
		}
		g.room["scores"] = {"1": 1, "2": 1, "3": 0}
	await _check_scene("res://scenes/game.tscn", "Spiel (result, Teil-Patt)")

	# Ergebnis: volles Patt (alle +1)
	if g:
		g.room["last_result"] = {
			"round": 1,
			"winner_id": "", "winner_ids": ["1", "2", "3"],
			"winner_name": "TestUser & Freund & Dritte",
			"winner_names": ["TestUser", "Freund", "Dritte"],
			"winners": [
				{"id": "1", "name": "TestUser", "meme_url": "/meme-images/1.png?v=10", "meme_id": 1, "votes": 1},
				{"id": "2", "name": "Freund", "meme_url": "/meme-images/2.png?v=10", "meme_id": 2, "votes": 1},
				{"id": "3", "name": "Dritte", "meme_url": "/meme-images/3.png?v=10", "meme_id": 3, "votes": 1},
			],
			"meme_url": "/meme-images/1.png?v=10",
			"votes": {"1": 1, "2": 1, "3": 1}, "top_votes": 1,
			"is_tie": true, "is_full_tie": true, "points_awarded": 3,
			"scores": {"1": 1, "2": 1, "3": 1},
			"is_final": false, "win_score": 5,
		}
		g.room["scores"] = {"1": 1, "2": 1, "3": 1}
	await _check_scene("res://scenes/game.tscn", "Spiel (result, volles Patt)")

	# Ergebnis: Finale (Rundenlimit erreicht)
	if g:
		g.room["rounds_limit"] = 2
		g.room["current_round"] = 2
		g.room["last_result"] = {
			"round": 2,
			"winner_id": "1", "winner_ids": ["1"],
			"winner_name": "TestUser", "winner_names": ["TestUser"],
			"winners": [{
				"id": "1", "name": "TestUser",
				"meme_url": "/meme-images/1.png?v=10", "meme_id": 1, "votes": 2,
			}],
			"meme_url": "/meme-images/1.png?v=10",
			"votes": {"1": 2, "2": 1}, "top_votes": 2,
			"is_tie": false, "is_full_tie": false, "points_awarded": 1,
			"scores": {"1": 2, "2": 1, "3": 1},
			"is_final": true, "win_score": 5,
		}
		g.room["scores"] = {"1": 2, "2": 1, "3": 1}
	await _check_scene("res://scenes/game.tscn", "Spiel (result, Finale)")

	# Spielende: einzelner Sieger
	if g:
		g.room["state"] = "game_over"
		g.room["current_round"] = 2
		g.room["winner_id"] = "1"
		g.room["winner_ids"] = ["1"]
		g.room["winner_name"] = "TestUser"
		g.room["winner_names"] = ["TestUser"]
		g.room["winners"] = [{"id": "1", "name": "TestUser", "score": 2, "avatar_url": "/avatars/brown_man.png"}]
		g.room["is_tie"] = false
		g.room["scores"] = {"1": 2, "2": 1, "3": 1}
		g.room["players"][0]["score"] = 2
		g.room["players"][1]["score"] = 1
		g.room["players"][2]["score"] = 1
	await _check_scene("res://scenes/game_over.tscn", "Spielende (einzelner Sieger)")

	# Spielende: geteilter Sieg (Punktgleichstand an der Spitze)
	if g:
		g.room["winner_id"] = ""
		g.room["winner_ids"] = ["1", "2"]
		g.room["winner_name"] = "TestUser & Freund"
		g.room["winner_names"] = ["TestUser", "Freund"]
		g.room["winners"] = [
			{"id": "1", "name": "TestUser", "score": 2, "avatar_url": "/avatars/brown_man.png"},
			{"id": "2", "name": "Freund", "score": 2, "avatar_url": "/avatars/brown_man.png"},
		]
		g.room["is_tie"] = true
		g.room["scores"] = {"1": 2, "2": 2, "3": 1}
		g.room["players"][1]["score"] = 2
	await _check_scene("res://scenes/game_over.tscn", "Spielende (geteilter Sieg)")

	if g:
		g.logout()

	print("")
	print("=== ERGEBNIS: %d bestanden, %d fehlgeschlagen ===" % [passes, fails])
	if fails > 0:
		print("❌ TEST FEHLGESCHLAGEN")
		quit(1)
	else:
		print("🎉 ALLE SZENEN OK")
		quit(0)

func _base_room(state: String) -> Dictionary:
	return {
		"code": "1234", "state": state, "host_id": "1",
		"rounds_limit": 10, "max_players": 10, "win_score": 5,
		"players": [
			{"id": "1", "name": "TestUser", "is_host": true, "is_guest": false, "is_ready": true, "score": 0, "avatar_url": "/avatars/brown_man.png"},
			{"id": "2", "name": "Freund", "is_host": false, "is_guest": false, "is_ready": true, "score": 0, "avatar_url": "/avatars/brown_man.png"},
			{"id": "3", "name": "Dritte", "is_host": false, "is_guest": true, "is_ready": true, "score": 0, "avatar_url": "/avatars/brown_man.png"},
		],
		"scores": {"1": 0, "2": 0, "3": 0},
		"current_round": 1,
		"drawn_caption": "Test-Caption",
		"round_memes": _round_memes(),
		"submissions": {}, "votes": {},
		"round_submitters": ["1", "2", "3"],
		"round_voters": ["1", "2", "3"],
		"last_result": null,
		"messages": [],
	}

func _round_memes() -> Array:
	return [
		{"id": 1, "url": "/meme-images/1.png?v=10", "name": "Drake Hotline Bling"},
		{"id": 2, "url": "/meme-images/2.png?v=10", "name": "Two Buttons"},
		{"id": 3, "url": "/meme-images/3.png?v=10", "name": "Distracted Boyfriend"},
		{"id": 4, "url": "/meme-images/4.png?v=10", "name": "Meme 4"},
		{"id": 5, "url": "/meme-images/5.png?v=10", "name": "Meme 5"},
		{"id": 6, "url": "/meme-images/6.png?v=10", "name": "Meme 6"},
	]

func _submission(mid: int) -> Dictionary:
	return {"id": mid, "url": "/meme-images/%d.png?v=10" % mid, "name": "Meme %d" % mid}

func _check_scene(path: String, name: String) -> void:
	var packed: PackedScene = load(path)
	if packed == null:
		fails += 1
		print("❌ %s: Szene konnte nicht geladen werden" % name)
		return
	var inst := packed.instantiate()
	if inst == null:
		fails += 1
		print("❌ %s: Instanziierung fehlgeschlagen" % name)
		return
	if inst.get_script() == null:
		fails += 1
		print("❌ %s: Skript konnte nicht geladen werden" % name)
		inst.free()
		return
	root.add_child(inst)
	await process_frame
	await process_frame
	# Prüfen ob die Szene noch lebt (kein sofortiger Crash)
	if is_instance_valid(inst):
		passes += 1
		print("  ✅ %s" % name)
	else:
		fails += 1
		print("❌ %s: Szene nach _ready ungültig" % name)
	root.remove_child(inst)
	inst.queue_free()
	await process_frame
