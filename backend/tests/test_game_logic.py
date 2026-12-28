"""Unit-Tests für die v10-Spielregeln (GameLogic, ohne DB/Redis/Netzwerk).

Ausführen:
    python3 -m unittest discover -s backend/tests -p 'test_game_logic.py' -v
"""
import copy
import importlib.util
import json
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

_spec = importlib.util.spec_from_file_location("whatmeme_backend", BACKEND_DIR / "backend.py")
app_module = importlib.util.module_from_spec(_spec)
sys.modules["whatmeme_backend"] = app_module
_spec.loader.exec_module(app_module)


class FakeStore:
    def __init__(self):
        self.rooms = {}
        self.client = self

    async def keys(self, pattern):
        prefix = pattern.rstrip("*")
        return [f"room:{code}" for code in self.rooms if f"room:{code}".startswith(prefix)]

    async def delete(self, key):
        return 1

    async def set_room_state(self, room_code, room, ttl=86400):
        self.rooms[room_code] = json.loads(json.dumps(room))

    async def get_room_state(self, room_code):
        raw = self.rooms.get(room_code)
        return json.loads(json.dumps(raw)) if raw is not None else None

    async def delete_room_state(self, room_code):
        self.rooms.pop(room_code, None)


class FakeManager:
    def __init__(self):
        self.events = []

    async def send_to_room(self, room_code, message):
        self.events.append(("room", room_code, copy.deepcopy(message)))

    async def send_to_player(self, room_code, player_id, message):
        self.events.append(("player", room_code, player_id, copy.deepcopy(message)))

    def events_of(self, event, room_code=None):
        out = []
        for item in self.events:
            msg = item[2] if item[0] == "room" else item[3]
            if msg.get("event") != event:
                continue
            if room_code is not None and item[1] != room_code:
                continue
            out.append(msg)
        return out

    def clear(self):
        self.events.clear()


class GameLogicTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._orig_store = app_module.store
        self._orig_manager = app_module.manager
        self._orig_win_score = app_module.settings.WIN_SCORE
        self.store = FakeStore()
        self.manager = FakeManager()
        app_module.store = self.store
        app_module.manager = self.manager
        self.logic = app_module.GameLogic()

        def _no_schedule(room_code, coro, delay=6.0):
            close = getattr(coro, "close", None)
            if callable(close):
                close()

        self.logic._schedule = _no_schedule

        async def _no_history(room_code, room):
            return None

        self.logic._save_game_history = _no_history

    async def asyncTearDown(self):
        # Offene Sperren/Timer dieses Tests aufräumen
        app_module._timers.clear()
        app_module._locks.clear()
        app_module.store = self._orig_store
        app_module.manager = self._orig_manager
        app_module.settings.WIN_SCORE = self._orig_win_score

    async def make_room(self, n=3, max_players=10, rounds_limit=3, win_score=None):
        if win_score is not None:
            app_module.settings.WIN_SCORE = win_score
        await self.logic.create_room(
            "1234", "1", "Host", max_players=max_players, rounds_limit=rounds_limit
        )
        for i in range(2, n + 1):
            room = await self.logic.join_room("1234", str(i), f"Player{i}")
            self.assertIsNotNone(room)
        room = await self.logic.start_game("1234", "1")
        # start_game setzt den Raum auf PLAYING; die erste Runde startet danach.
        self.assertEqual(room["state"], "playing")
        return room

    async def begin_round(self):
        await self.logic.start_round("1234")
        room = await self.logic.get_room_state("1234")
        self.assertEqual(room["state"], "playing")
        self.assertEqual(room["current_round"], 1)
        return room

    async def submit_all(self, room, meme_id=None):
        room = await self.logic.get_room_state("1234")
        players = [p["id"] for p in room["players"]]
        memes = room["round_memes"]
        for i, pid in enumerate(players):
            if pid in room["submissions"]:
                continue
            m = memes[(i if meme_id is None else meme_id) % len(memes)]
            await self.logic.submit_meme("1234", pid, int(m["id"]))
        after = await self.logic.get_room_state("1234")
        self.assertEqual(after["state"], "voting")
        return after

    async def test_all_players_submit_and_vote_duplicates_rejected(self):
        await self.make_room(3)
        room = await self.begin_round()
        self.assertEqual(sorted(room["round_submitters"]), ["1", "2", "3"])
        self.assertEqual(sorted(room["round_voters"]), ["1", "2", "3"])
        self.assertNotIn("judge_index", room)
        self.assertNotIn("judge_id", room)

        mid = int(room["round_memes"][0]["id"])
        await self.logic.submit_meme("1234", "1", mid)
        with self.assertRaises(ValueError):
            await self.logic.submit_meme("1234", "1", mid)
        with self.assertRaises(ValueError):
            await self.logic.submit_meme("1234", "1", 99999)
        with self.assertRaises(ValueError):
            await self.logic.submit_meme("1234", "99", mid)

        after = await self.submit_all(room)
        self.assertEqual(sorted(after["submissions"].keys()), ["1", "2", "3"])
        voting_events = self.manager.events_of("voting_started")
        self.assertEqual(len(voting_events), 1)
        ev = voting_events[0]
        self.assertEqual(len(ev["submissions"]), 3)
        for key in ("judge_id", "judge_index", "judge"):
            self.assertNotIn(key, ev)
        for sub in ev["submissions"]:
            self.assertNotIn("judge", sub)

        with self.assertRaises(ValueError):
            await self.logic.vote("1234", "1", "1")
        with self.assertRaises(ValueError):
            await self.logic.vote("1234", "1", "99")
        await self.logic.vote("1234", "1", "2")
        with self.assertRaises(ValueError):
            await self.logic.vote("1234", "1", "2")

    async def test_full_tie_awards_point_to_everyone(self):
        await self.make_room(3)
        room = await self.begin_round()
        await self.submit_all(room)
        # Jeder stimmt für den nächsten im Kreis → alle 1 Stimme
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "3")
        final = await self.logic.vote("1234", "3", "1")
        result = final["last_result"]
        self.assertTrue(result["is_tie"])
        self.assertTrue(result["is_full_tie"])
        self.assertEqual(result["top_votes"], 1)
        self.assertEqual(result["points_awarded"], 3)
        self.assertEqual(sorted(result["winner_ids"]), ["1", "2", "3"])
        self.assertEqual(result["winner_id"], "")
        self.assertEqual(len(result["winners"]), 3)
        self.assertEqual(result["scores"], {"1": 1, "2": 1, "3": 1})
        ev = self.manager.events_of("round_result")[-1]
        self.assertTrue(ev["is_full_tie"])
        self.assertNotIn("judge_id", ev)

    async def test_partial_top_tie_awards_only_top_scorers(self):
        await self.make_room(4)
        room = await self.begin_round()
        await self.submit_all(room)
        # p1 & p2 bekommen je 2 Stimmen, p3 & p4 0
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "1")
        await self.logic.vote("1234", "3", "1")
        final = await self.logic.vote("1234", "4", "2")
        result = final["last_result"]
        self.assertTrue(result["is_tie"])
        self.assertFalse(result["is_full_tie"])
        self.assertEqual(result["top_votes"], 2)
        self.assertEqual(result["points_awarded"], 2)
        self.assertEqual(sorted(result["winner_ids"]), ["1", "2"])
        self.assertEqual(result["winner_id"], "")
        self.assertEqual(result["scores"], {"1": 1, "2": 1, "3": 0, "4": 0})
        self.assertEqual(result["votes"], {"1": 2, "2": 2})

    async def test_unique_winner_gets_one_point(self):
        await self.make_room(3)
        room = await self.begin_round()
        await self.submit_all(room)
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "3")
        final = await self.logic.vote("1234", "3", "2")
        result = final["last_result"]
        self.assertFalse(result["is_tie"])
        self.assertFalse(result["is_full_tie"])
        self.assertEqual(result["winner_id"], "2")
        self.assertEqual(result["winner_ids"], ["2"])
        self.assertEqual(result["points_awarded"], 1)
        self.assertEqual(result["top_votes"], 2)
        self.assertEqual(result["scores"], {"1": 0, "2": 1, "3": 0})

    async def test_unlimited_game_full_tie_reaches_win_score_final(self):
        await self.make_room(2, rounds_limit=0, win_score=1)
        room = await self.begin_round()
        await self.submit_all(room)
        # Bei 2 Spielern bleibt nur die fremde Einsendung → beide je 1 Stimme
        await self.logic.vote("1234", "1", "2")
        final = await self.logic.vote("1234", "2", "1")
        result = final["last_result"]
        self.assertTrue(result["is_full_tie"])
        self.assertTrue(result["is_final"])
        self.assertEqual(result["win_score"], 1)
        self.assertEqual(result["scores"], {"1": 1, "2": 1})

    async def test_finish_game_shares_victory_between_top_scorers(self):
        await self.make_room(3, rounds_limit=1)
        room = await self.begin_round()
        # Manuell Punktestand für geteilten Sieg setzen (z. B. nach mehreren Runden)
        room = await self.store.get_room_state("1234")
        room["scores"] = {"1": 2, "2": 2, "3": 1}
        for p in room["players"]:
            p["score"] = room["scores"][p["id"]]
        room["state"] = "result"
        await self.store.set_room_state("1234", room)
        await self.logic.finish_game("1234")
        after = await self.store.get_room_state("1234")
        self.assertEqual(after["state"], "game_over")
        self.assertTrue(after["is_tie"])
        self.assertEqual(sorted(after["winner_ids"]), ["1", "2"])
        self.assertEqual(after["winner_id"], "")
        self.assertEqual(len(after["winners"]), 2)
        self.assertEqual(sorted(after["winner_names"]), ["Host", "Player2"])
        ev = self.manager.events_of("game_over")[-1]
        self.assertTrue(ev["is_tie"])
        self.assertEqual(sorted(ev["winner_ids"]), ["1", "2"])
        self.assertEqual(ev["scores"], {"1": 2, "2": 2, "3": 1})

    async def test_finish_game_after_rounds_limit_single_winner(self):
        await self.make_room(3, rounds_limit=1)
        room = await self.begin_round()
        # p1 gewinnt Runde 1 knapp (2 Spieler stimmen für p1, p2 stimmt für p3)
        await self.submit_all(room)
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "3")
        end = await self.logic.vote("1234", "3", "1")
        # p2 hat 1, p3 hat 1, p1 hat 1 → full tie; wir setzen den Sieg manuell
        room = await self.store.get_room_state("1234")
        self.assertTrue(end["last_result"]["is_full_tie"])
        room["scores"] = {"1": 3, "2": 1, "3": 1}
        room["last_result"]["is_final"] = True
        await self.store.set_room_state("1234", room)
        await self.logic.finish_game("1234")
        after = await self.store.get_room_state("1234")
        self.assertEqual(after["winner_id"], "1")
        self.assertEqual(after["winner_ids"], ["1"])
        self.assertFalse(after["is_tie"])

    async def test_leave_during_playing_cleans_submission_and_transfers_host(self):
        await self.make_room(3)
        room = await self.begin_round()
        memes = room["round_memes"]
        await self.logic.submit_meme("1234", "1", int(memes[0]["id"]))
        await self.logic.submit_meme("1234", "2", int(memes[1]["id"]))
        # Host (p1) verlässt während der Einsendephase
        after = await self.logic.leave_room("1234", "1")
        self.assertIsNotNone(after)
        self.assertEqual(sorted(p["id"] for p in after["players"]), ["2", "3"])
        self.assertEqual(after["host_id"], "2")
        host_flags = {p["id"]: p["is_host"] for p in after["players"]}
        self.assertEqual(host_flags, {"2": True, "3": False})
        self.assertNotIn("1", after["submissions"])
        self.assertNotIn("1", after["scores"])
        self.assertEqual(sorted(after["round_submitters"]), ["2", "3"])
        # p3 sendet ein → jetzt haben beide verbliebenen eingesendet → Voting
        after = await self.logic.submit_meme("1234", "3", int(memes[2]["id"]))
        after = await self.store.get_room_state("1234")
        self.assertEqual(after["state"], "voting")
        self.assertEqual(sorted(after["submissions"].keys()), ["2", "3"])
        self.assertEqual(sorted(after["round_voters"]), ["2", "3"])

    async def test_leave_during_voting_recalculates_voters(self):
        await self.make_room(3)
        room = await self.begin_round()
        await self.submit_all(room)
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "3")
        # p3 verlässt: übrig bleiben p1,p2; p1 hat für p2 gestimmt, p2 für p3 (entfernt)
        after = await self.logic.leave_room("1234", "3")
        self.assertEqual(after["state"], "voting")
        self.assertEqual(sorted(after["round_voters"]), ["1", "2"])
        self.assertEqual(after["votes"], {"1": "2"})
        # p2 stimmt jetzt für p1 → alle übrigen haben abgestimmt → Ergebnis
        final = await self.logic.vote("1234", "2", "1")
        self.assertEqual(final["state"], "result")
        result = final["last_result"]
        # 1:1-Gleichstand zwischen den verbliebenen Spielern → beide +1
        self.assertTrue(result["is_tie"])
        self.assertTrue(result["is_full_tie"])
        self.assertEqual(result["scores"], {"1": 1, "2": 1})

    async def test_two_players_minimum_reset_on_leave(self):
        await self.make_room(2)
        room = await self.begin_round()
        await self.submit_all(room)
        after = await self.logic.leave_room("1234", "2")
        self.assertIsNotNone(after)
        self.assertEqual(after["state"], "lobby")
        self.assertEqual(after["players"][0]["id"], "1")
        self.assertEqual(after["current_round"], 0)
        self.assertEqual(after["submissions"], {})
        self.assertEqual(after["votes"], {})

    async def test_leave_during_result_removes_winner_and_recomputes_fields(self):
        await self.make_room(4)
        room = await self.begin_round()
        await self.submit_all(room)
        # p1 & p2 bekommen je 2 Stimmen -> geteilter Sieg
        await self.logic.vote("1234", "1", "2")
        await self.logic.vote("1234", "2", "1")
        await self.logic.vote("1234", "3", "1")
        final = await self.logic.vote("1234", "4", "2")
        self.assertTrue(final["last_result"]["is_tie"])
        self.assertEqual(sorted(final["last_result"]["winner_ids"]), ["1", "2"])
        # p2 (Mitgewinner) verlässt die Ergebnis-Ansicht
        after = await self.logic.leave_room("1234", "2")
        last = after["last_result"]
        self.assertEqual(after["state"], "result")
        self.assertEqual(last["winner_ids"], ["1"])
        self.assertEqual(last["winner_id"], "1")
        self.assertEqual(last["winner_names"], ["Host"])
        self.assertEqual(last["winner_name"], "Host")
        self.assertFalse(last["is_tie"])
        self.assertFalse(last["is_full_tie"])
        self.assertEqual(last["points_awarded"], 1)
        self.assertEqual(len(last["winners"]), 1)
        self.assertEqual(last["meme_url"], last["winners"][0]["meme_url"])
        self.assertNotIn("2", last["scores"])

    async def test_v10_curated_round_same_category(self):
        """v10: Caption und alle 6 Memes einer Runde kommen aus derselben Kategorie."""
        await self.make_room(3)
        for _ in range(5):
            room = await self.begin_round()
            cat = room["drawn_category"]
            self.assertIn(cat, app_module.CAPTION_BANK)
            self.assertIn(room["drawn_caption"], app_module.CAPTION_BANK[cat])
            self.assertEqual(len(room["round_memes"]), 6)
            ids = set()
            for meme in room["round_memes"]:
                self.assertIn(cat, app_module.MEME_BY_ID[int(meme["id"])]["categories"])
                ids.add(int(meme["id"]))
            self.assertEqual(len(ids), 6)
            ev = self.manager.events_of("round_started")[-1]
            self.assertEqual(ev["category"], cat)
            # Nächste Runde starten, ohne das Spiel zu beenden
            room = await self.store.get_room_state("1234")
            room["current_round"] = 0
            room["state"] = "playing"
            await self.store.set_room_state("1234", room)

    async def test_v10_random_match_groups_exact_settings_and_autostarts(self):
        """v10: Random Match gruppiert nur identische Einstellungen und startet automatisch."""
        first = await self.logic.join_random_match("1", "Host", 2, 2)
        self.assertTrue(first["code"].isdigit())
        self.assertFalse(first["joined"])
        code = first["code"]
        self.assertTrue(first["room"]["is_random"])
        # Host darf Random-Match nicht vorzeitig starten
        with self.assertRaises(ValueError):
            await self.logic.start_game(code, "1")
        # Andere Einstellungen dürfen nicht in denselben Raum kommen
        other = await self.logic.join_random_match("9", "Andere", 4, 2)
        self.assertNotEqual(other["code"], code)
        self.assertFalse(other["joined"])
        # Gleiche Einstellungen → in bestehenden Raum, voll → Auto-Start + Runde 1
        second = await self.logic.join_random_match("2", "Player2", 2, 2)
        self.assertEqual(second["code"], code)
        self.assertTrue(second["joined"])
        self.assertEqual(second["room"]["state"], "playing")
        self.assertEqual(second["room"]["current_round"], 1)
        self.assertEqual(len(second["room"]["players"]), 2)
        self.assertEqual(len(second["room"]["round_memes"]), 6)
        self.assertTrue(self.manager.events_of("game_started", code))
        self.assertTrue(self.manager.events_of("round_started", code))

    async def test_v10_filter_insults(self):
        self.assertEqual(app_module.filter_insults("Du Idiot!"), "Du #####!")
        self.assertEqual(len(app_module.filter_insults("Hurensohn, du dummer Trottel")), len("Hurensohn, du dummer Trottel"))
        self.assertEqual(app_module.filter_insults("Alter, dein Spruch ist fresh 😂"),
                         "Alter, dein Spruch ist fresh 😂")

    async def test_lobby_permissions_and_reconnect(self):
        await self.make_room(2, max_players=2)
        # Raum voll → neuer Spieler kann nicht beitreten
        full = await self.logic.join_room("1234", "9", "Late")
        self.assertIsNone(full)
        # Nur Host darf starten
        with self.assertRaises(PermissionError):
            await self.logic.start_game("1234", "2")
        room = await self.begin_round()
        # Neuer Spieler darf laufendem Spiel nicht beitreten
        mid_join = await self.logic.join_room("1234", "9", "Late")
        self.assertIsNone(mid_join)
        # Bestehender Spieler darf reconnecten
        rejoined = await self.logic.join_room("1234", "1", "HostNeu")
        self.assertIsNotNone(rejoined)
        self.assertEqual(rejoined["players"][0]["name"], "HostNeu")
        with self.assertRaises(PermissionError):
            await self.logic.skip_result("1234", "9")
        with self.assertRaises(PermissionError):
            await self.logic.add_chat_message("1234", "9", "Late", "hallo")
        msg = await self.logic.add_chat_message("1234", "2", "Player2", "hallo")
        self.assertEqual(msg["message"], "hallo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
