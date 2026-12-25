"""E2E-Test v9: Gast-Modus - 3 Gast-Spieler spielen ein komplettes Spiel.

Regeln v9:
- Alle Spieler reichen ein Meme ein und stimmen ab (kein Richter/Director).
- Runde 1: zyklische Stimmen -> alle je 1 Stimme -> volles Patt -> alle +1.
- Runde 2: Host bekommt 2 Stimmen -> alleiniger Sieger -> Spielende.
- Zusätzlich: Bild-/Cache-Endpunkte, WS-Identität und Teilnehmer-Schutz.

Ausführen (Backend muss laufen):
    WM_API_BASE=http://localhost:8000 python3 tests/test_guest_e2e.py

Ohne WM_API_BASE wird http://localhost:8000 verwendet.
"""
import asyncio
import json
import os
import sys

import aiohttp

BASE = os.getenv("WM_API_BASE", "http://localhost:8000").rstrip("/")
WS_BASE = BASE.replace("https://", "wss://").replace("http://", "ws://")
ROUNDS_LIMIT = 2

results = {"ok": [], "fail": []}


def check(name: str, cond: bool, extra: str = ""):
    if cond:
        results["ok"].append(name)
        print(f"  ✅ {name} {extra}")
    else:
        results["fail"].append(name)
        print(f"  ❌ {name} {extra}")


async def guest_login(session: aiohttp.ClientSession) -> dict:
    async with session.post(f"{BASE}/api/auth/guest", json={}) as r:
        data = await r.json()
        assert r.status == 200, f"Gast-Login fehlgeschlagen: {r.status} {data}"
        return data


async def ws_recv_until(ws, events: set, timeout: float = 20.0) -> dict:
    """Liest Nachrichten bis eines der gewünschten Events kommt."""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        remaining = deadline - loop.time()
        try:
            raw = await asyncio.wait_for(ws.receive(), timeout=remaining)
        except asyncio.TimeoutError:
            return {"event": "__timeout__"}
        if raw.type == aiohttp.WSMsgType.TEXT:
            msg = json.loads(raw.data)
            if msg.get("event") in events:
                return msg
        elif raw.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED,
                          aiohttp.WSMsgType.CLOSING):
            return {"event": "__closed__", "code": ws.close_code}
    return {"event": "__timeout__"}


async def player_task(name: str, code: str, pid: str, token: str, idx: int,
                      all_ids: list, host_name: str, log, players_expected: int) -> dict:
    """Ein Gast-Spieler: WS verbinden, beitreten, alle Runden spielen."""
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect(
            f"{WS_BASE}/ws/{code}/{pid}?token={token}", timeout=10
        ) as ws:
            await asyncio.sleep(0.3)
            await ws.send_json({"event": "join_room"})
            msg = await ws_recv_until(ws, {"room_joined", "room_state", "error"})
            if idx == 0:
                check("Kein room_state vor join_room (erstes Event room_joined)",
                      msg.get("event") == "room_joined", str(msg.get("event")))
            if msg.get("event") == "room_state":
                msg = await ws_recv_until(ws, {"room_joined", "error"})
            log(f"{name} join: {msg.get('event')}")
            if msg.get("event") != "room_joined":
                return {"name": name, "joined": False, "error": msg.get("message", "join failed")}

            if idx == 0:
                joined_ids = {str(p["id"]) for p in msg.get("room", {}).get("players", [])}
                while len(joined_ids) < players_expected:
                    m = await ws_recv_until(ws, {
                        "room_joined", "room_state", "player_left", "error",
                        "round_started", "game_started", "__timeout__", "__closed__",
                    }, timeout=30)
                    if m.get("event") in ("__timeout__", "__closed__"):
                        return {"name": name, "joined": True,
                                "error": "timeout beim Warten auf Spieler"}
                    if m.get("event") == "error":
                        return {"name": name, "joined": True, "error": m.get("message")}
                    room = m.get("room", {})
                    joined_ids = {str(p["id"]) for p in room.get("players", [])}
                    log(f"{name} sieht {len(joined_ids)}/{players_expected} Spieler")
                await ws.send_json({"event": "start_game"})
                log(f"{name} startet das Spiel!")

            played = 0
            submitted = 0
            voted = 0
            last_event = ""
            rounds = []
            game_over = {}
            while True:
                msg = await ws_recv_until(ws, {
                    "round_started", "voting_started", "round_result",
                    "game_over", "error", "__timeout__", "__closed__",
                }, timeout=30)
                ev = msg.get("event")
                if ev in ("__timeout__", "__closed__"):
                    log(f"{name} TIMEOUT/CLOSED nach {last_event}: {msg}")
                    return {"name": name, "joined": True, "error": f"timeout/closed ({ev})",
                            "played": played, "submitted": submitted, "voted": voted}
                if ev == "error":
                    log(f"{name} error: {msg.get('message')}")
                    return {"name": name, "joined": True, "error": msg.get("message"),
                            "played": played, "submitted": submitted, "voted": voted}
                if ev == "game_over":
                    game_over = msg
                    log(f"{name} game_over, score={msg.get('scores', {}).get(pid)}")
                    break
                if ev == "round_started":
                    played += 1
                    last_event = ev
                    round_no = int(msg.get("round", played))
                    memes = msg.get("memes", [])
                    if idx == 0:
                        for key in ("judge_id", "judge_index", "judge", "judge_name"):
                            check(f"R{round_no} round_started ohne {key}", key not in msg)
                        check(f"R{round_no}: 6 Memes erhalten", len(memes) == 6)
                    if not memes:
                        return {"name": name, "joined": True, "error": "keine Memes",
                                "played": played, "submitted": submitted, "voted": voted}
                    mid = int(memes[idx % len(memes)]["id"])
                    await ws.send_json({"event": "submit_meme", "meme_id": mid})
                    submitted += 1
                    log(f"{name} Runde {played}: Meme {mid} eingereicht")
                elif ev == "voting_started":
                    last_event = ev
                    round_no = int(msg.get("round", 0))
                    subs = msg.get("submissions", [])
                    if idx == 0:
                        for key in ("judge_id", "judge_index", "judge", "judge_name"):
                            check(f"R{round_no} voting_started ohne {key}", key not in msg)
                        for sub in subs:
                            check(f"R{round_no} submission ohne judge",
                                  "judge" not in sub and "judge_id" not in sub)
                        sub_ids = sorted(str(s.get("player_id")) for s in subs)
                        check(f"R{round_no}: alle 3 Spieler haben eingesendet",
                              sub_ids == sorted(all_ids), str(sub_ids))
                        room = msg.get("room", {})
                        voters = sorted(str(x) for x in room.get("round_voters", []))
                        check(f"R{round_no}: alle 3 Spieler sind Wähler",
                              voters == sorted(all_ids), str(voters))
                        check(f"R{round_no}: voting_started round stimmt",
                              round_no == played, f"({round_no}/{played})")
                    # Bestimme Stimme: R1 zyklisch (volles Patt), R2 Host bekommt 2
                    if round_no == 1:
                        target = all_ids[(idx + 1) % len(all_ids)]
                        if idx == 0:
                            # Eigene Stimme muss abgelehnt werden
                            await ws.send_json({"event": "vote", "target_player_id": str(pid)})
                            err = await ws_recv_until(ws, {"error", "round_result", "game_over"}, timeout=15)
                            check("Selbststimme wird abgelehnt",
                                  err.get("event") == "error" and "selbst" in str(err.get("message", "")).lower(),
                                  str(err)[:140])
                    else:
                        target = all_ids[0] if idx != 0 else all_ids[1]
                    await ws.send_json({"event": "vote", "target_player_id": str(target)})
                    voted += 1
                    log(f"{name} Runde {round_no}: Stimme für {target}")
                elif ev == "round_result":
                    last_event = ev
                    rounds.append(msg)
                    log(f"{name} Runde {msg.get('round')}: Gewinner {msg.get('winner_name')}")
                    if idx == 0:
                        round_no = int(msg.get("round", 0))
                        for key in ("judge_id", "judge_index", "judge", "judge_name"):
                            check(f"R{round_no} round_result ohne {key}", key not in msg)
                        if round_no == 1:
                            expected = {str(x): 1 for x in all_ids}
                            check("R1: is_tie & is_full_tie",
                                  msg.get("is_tie") is True and msg.get("is_full_tie") is True)
                            check("R1: winner_ids = alle Spieler",
                                  sorted(str(x) for x in msg.get("winner_ids", [])) == sorted(all_ids),
                                  str(msg.get("winner_ids")))
                            check("R1: winner_id leer bei Patt", msg.get("winner_id") == "")
                            check("R1: points_awarded = 3", msg.get("points_awarded") == 3,
                                  str(msg.get("points_awarded")))
                            check("R1: top_votes = 1", msg.get("top_votes") == 1)
                            check("R1: scores alle 1", msg.get("scores") == expected,
                                  str(msg.get("scores")))
                            check("R1: winners enthält 3 Einträge",
                                  len(msg.get("winners", [])) == 3)
                            check("R1: is_final false", msg.get("is_final") is False)
                        elif round_no == 2:
                            expected_scores = {all_ids[0]: 2, all_ids[1]: 1, all_ids[2]: 1}
                            check("R2: kein Patt",
                                  msg.get("is_tie") is False and msg.get("is_full_tie") is False)
                            check("R2: winner_ids = Host",
                                  [str(x) for x in msg.get("winner_ids", [])] == [all_ids[0]],
                                  str(msg.get("winner_ids")))
                            check("R2: winner_id = Host", str(msg.get("winner_id")) == all_ids[0])
                            check("R2: winner_name = Host", msg.get("winner_name") == host_name,
                                  str(msg.get("winner_name")))
                            check("R2: votes korrekt",
                                  msg.get("votes") == {all_ids[0]: 2, all_ids[1]: 1},
                                  str(msg.get("votes")))
                            check("R2: top_votes = 2", msg.get("top_votes") == 2)
                            check("R2: points_awarded = 1", msg.get("points_awarded") == 1)
                            check("R2: scores korrekt", msg.get("scores") == expected_scores,
                                  str(msg.get("scores")))
                            check("R2: is_final true", msg.get("is_final") is True)
            if idx == 0:
                expected_scores = {all_ids[0]: 2, all_ids[1]: 1, all_ids[2]: 1}
                check("game_over: winner_id = Host",
                      str(game_over.get("winner_id")) == all_ids[0])
                check("game_over: winner_ids = [Host]",
                      [str(x) for x in game_over.get("winner_ids", [])] == [all_ids[0]])
                check("game_over: winner_name = Host",
                      game_over.get("winner_name") == host_name)
                check("game_over: is_tie false", game_over.get("is_tie") is False)
                check("game_over: scores korrekt",
                      game_over.get("scores") == expected_scores,
                      str(game_over.get("scores")))
                check("game_over: top_score = 2", game_over.get("top_score") == 2)
                check("game_over: winners enthält Host",
                      len(game_over.get("winners", [])) == 1
                      and str(game_over.get("winners", [{}])[0].get("id")) == all_ids[0])
                check("game_over ohne judge_id", "judge_id" not in game_over)
            return {
                "name": name, "joined": True, "error": None,
                "played": played, "submitted": submitted, "voted": voted,
                "rounds": rounds, "game_over": game_over,
                "winner": game_over.get("winner_id"),
                "scores": game_over.get("scores", {}),
            }


async def check_ws_security(code: str, host_id: str, outsider_token: str, log):
    """Prüft WS-Identität, Auth und Teilnehmer-Schutz."""
    # 1) WS ohne Token -> error + close 4401
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"{WS_BASE}/ws/{code}/{host_id}", timeout=10) as ws:
                first = await asyncio.wait_for(ws.receive(), timeout=10)
                if first.type == aiohttp.WSMsgType.TEXT:
                    msg = json.loads(first.data)
                    check("WS ohne Token: error-Event", msg.get("event") == "error", str(msg)[:100])
                else:
                    check("WS ohne Token: error-Event", False, f"type={first.type}")
                closed = await asyncio.wait_for(ws.receive(), timeout=10)
                check("WS ohne Token: close 4401",
                      closed.type == aiohttp.WSMsgType.CLOSE and ws.close_code == 4401,
                      f"code={ws.close_code}")
    except Exception as e:
        check("WS ohne Token: Verbindung", False, f"{type(e).__name__}: {e}")

    # 2) WS mit Token von Spieler 4, aber fremder player_id im Pfad -> 4403
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(
                f"{WS_BASE}/ws/{code}/{host_id}?token={outsider_token}", timeout=10
            ) as ws:
                first = await asyncio.wait_for(ws.receive(), timeout=10)
                if first.type == aiohttp.WSMsgType.TEXT:
                    msg = json.loads(first.data)
                    check("WS Identitäts-Mismatch: error-Event",
                          msg.get("event") == "error" and "Spieler-ID" in str(msg.get("message", "")),
                          str(msg)[:100])
                else:
                    check("WS Identitäts-Mismatch: error-Event", False, f"type={first.type}")
                closed = await asyncio.wait_for(ws.receive(), timeout=10)
                check("WS Identitäts-Mismatch: close 4403",
                      closed.type == aiohttp.WSMsgType.CLOSE and ws.close_code == 4403,
                      f"code={ws.close_code}")
    except Exception as e:
        check("WS Identitäts-Mismatch: Verbindung", False, f"{type(e).__name__}: {e}")

    # 3) Nicht-Teilnehmer kann laufendem/beendetem Raum nicht per WS beitreten
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(
                f"{WS_BASE}/ws/{code}/999999?token={outsider_token}", timeout=10
            ) as ws:
                # Achtung: player_id muss zur Token-ID passen, sonst 4403.
                # Deshalb wird hier die echte ID des 4. Gastes benötigt.
                pass
    except Exception:
        pass


async def main():
    print("=== E2E Gast-Modus Test v9 (3 Gäste, 2 Runden, kein Richter) ===")
    print(f"Backend: {BASE}\n")

    def log(s):
        print(f"  [{s}]")

    async with aiohttp.ClientSession() as session:
        print("1) Endpunkte, Memes und Cache-Header prüfen...")
        async with session.get(f"{BASE}/health") as r:
            health = await r.json()
            check("/health 200", r.status == 200, str(r.status))
            check("/health version 9.0.0", health.get("version") == "9.0.0",
                  str(health.get("version")))
            cc = str(r.headers.get("Cache-Control", "")).lower()
            check("/health Cache-Control no-store, no-transform",
                  "no-store" in cc and "no-transform" in cc, cc)

        async with session.get(f"{BASE}/api/memes") as r:
            memes = await r.json()
            check("/api/memes 200", r.status == 200, str(r.status))
            check("/api/memes liefert 100 Memes", isinstance(memes, list) and len(memes) == 100,
                  str(len(memes) if isinstance(memes, list) else memes))
            cc = str(r.headers.get("Cache-Control", "")).lower()
            check("/api/memes Cache-Control no-store, no-transform",
                  "no-store" in cc and "no-transform" in cc, cc)
            if isinstance(memes, list) and memes:
                m0 = memes[0]
                check("Memes nur öffentliche Felder",
                      set(m0.keys()) == {"id", "url", "width", "height", "name"},
                      str(sorted(m0.keys())))
                check("Meme-URL mit v=9",
                      all(str(m.get("url", "")).endswith(".png?v=9") for m in memes))

        for mid, expected_ok in ((1, True), (100, True), (101, False)):
            async with session.get(f"{BASE}/meme-images/{mid}.png") as r:
                body = await r.read()
                if expected_ok:
                    check(f"/meme-images/{mid}.png 200 JPEG",
                          r.status == 200 and r.headers.get("Content-Type", "").startswith("image/jpeg")
                          and body[:2] == b"\xff\xd8" and len(body) > 1000,
                          f"status={r.status} type={r.headers.get('Content-Type')} size={len(body)}")
                    cc = str(r.headers.get("Cache-Control", "")).lower()
                    check(f"/meme-images/{mid}.png Cache-Control immutable",
                          "public" in cc and "max-age=86400" in cc and "immutable" in cc
                          and "no-transform" in cc, cc)
                else:
                    check(f"/meme-images/{mid}.png 404", r.status == 404, str(r.status))

        print("\n2) Gast-Logins (3 Spieler + 1 Außenstehender)...")
        users = []
        for i in range(4):
            data = await guest_login(session)
            u = data["user"]
            check(f"Gast-Login {i+1} ({u['username']})",
                  bool(data.get("access_token")) and str(u.get("email", "")).endswith("@guest.local"))
            users.append({"token": data["access_token"], "id": str(u["id"]),
                          "name": u["username"]})
        all_ids = [u["id"] for u in users[:3]]

        print("\n3) Host (Gast) erstellt Raum (3 Spieler, 2 Runden)...")
        headers = {"Authorization": f"Bearer {users[0]['token']}"}
        async with session.post(f"{BASE}/api/rooms",
                                json={"max_players": 3, "rounds_limit": ROUNDS_LIMIT},
                                headers=headers) as r:
            room = await r.json()
            check("Raum erstellen (HTTP 200)", r.status == 200, str(r.status))
            code = str(room.get("code", ""))
            check("4-stelliger Code vorhanden", len(code) == 4, code)
            check("Host ist als Gast markiert",
                  bool(room.get("players", [{}])[0].get("is_guest")) is True)
            check("Kein Richter-Feld im Raum",
                  not any("judge" in str(k).lower() for k in room.keys()))

        # Raum existiert jetzt (Lobby) -> Teilnehmer-Schutz deterministisch prüfen
        outside_headers = {"Authorization": f"Bearer {users[3]['token']}"}
        async with session.get(f"{BASE}/api/rooms/{code}", headers=outside_headers) as r:
            check("GET /api/rooms/{code} für Außenseiter -> 403", r.status == 403, str(r.status))
        async with session.get(f"{BASE}/api/rooms/{code}", headers=headers) as r:
            check("GET /api/rooms/{code} für Teilnehmer -> 200", r.status == 200, str(r.status))
        async with session.get(f"{BASE}/api/rooms/{code}") as r:
            check("GET /api/rooms/{code} ohne Token -> 401", r.status == 401, str(r.status))

        print(f"\n4) 3 Gast-Spieler spielen in Raum {code} (R1 Patt, R2 Host-Sieg)...")
        tasks = [
            player_task("A (Host)", code, users[0]["id"], users[0]["token"], 0,
                        all_ids, users[0]["name"], log, 3),
            player_task("B", code, users[1]["id"], users[1]["token"], 1,
                        all_ids, users[0]["name"], log, 3),
            player_task("C", code, users[2]["id"], users[2]["token"], 2,
                        all_ids, users[0]["name"], log, 3),
        ]
        outcomes = await asyncio.gather(*tasks)

        print("\n5) Ergebnisse prüfen...")
        for o in outcomes:
            check(f"{o['name']}: Raum beigetreten", o.get("joined") is True)
            check(f"{o['name']}: keine Fehler", o.get("error") is None,
                  f"(error={o.get('error')})")
            if o.get("error") is None:
                check(f"{o['name']}: 2 Runden gespielt", o.get("played") == 2,
                      f"({o.get('played')})")
                check(f"{o['name']}: 2x Meme eingereicht", o.get("submitted") == 2)
                check(f"{o['name']}: 2x abgestimmt", o.get("voted") == 2)
        host_out = outcomes[0]
        check("Host: 2 Runden-Ergebnisse erhalten", len(host_out.get("rounds", [])) == 2)
        check("Host: Spiel gewonnen", str(host_out.get("winner")) == all_ids[0])

        print("\n6) Zugriffsschutz für Außenseiter prüfen...")
        async with session.ws_connect(
            f"{WS_BASE}/ws/{code}/{users[3]['id']}?token={users[3]['token']}", timeout=10
        ) as ws:
            await ws.send_json({"event": "join_room"})
            msg = await ws_recv_until(ws, {"room_joined", "room_state", "error"}, timeout=10)
            check("Außenseiter kann beendetem Raum nicht beitreten (error)",
                  msg.get("event") == "error", str(msg)[:130])

        await check_ws_security(code, all_ids[0], users[3]["token"], log)

        print(f"\n✅ Erfolgreich: {len(results['ok'])}  ❌ Fehlgeschlagen: {len(results['fail'])}")
        if results["fail"]:
            print("FEHLER:", ", ".join(results["fail"]))
            sys.exit(1)
        print("\n🎉 GAST-MODUS v9 FUNKTIONIERT KOMPLETT MIT DEM BACKEND!")


if __name__ == "__main__":
    asyncio.run(main())
