"""Save file round-trip, validation and replay tests."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from support import Game, GameError, clear_decks, give, make_game, set_dice

from monopoly.save import SCHEMA_VERSION, SaveError, SaveStore


def _advance_a_few_turns(g: Game) -> None:
    """Play deterministic moves so the game has events, ownership and debt."""
    give(g, 0, (1, 3))
    give(g, 1, (39,))
    clear_decks(g)
    g.players[1].cash = 10
    for _ in range(3):
        if g.phase == "game_over":
            break
        set_dice(g, (1, 2))
        if g.phase == "awaiting_jail_choice":
            g.apply_action({"type": "roll_jail"})
        else:
            g.apply_action({"type": "roll"})
        if g.phase == "awaiting_funds":
            g.apply_action({"type": "declare_bankruptcy"})
        elif g.phase == "awaiting_buy":
            g.apply_action({"type": "skip_buy"})
        elif g.phase == "awaiting_turn_end":
            g.apply_action({"type": "end_turn"})


class TestSnapshotRoundTrip(unittest.TestCase):
    def test_snapshot_restores_identical_state(self):
        g = make_game(nplayers=3)
        g.apply_action({"type": "roll"})
        if g.phase == "awaiting_buy":
            g.apply_action({"type": "buy"})
        elif g.phase == "awaiting_turn_end":
            g.apply_action({"type": "end_turn"})
        snap = g.to_snapshot()
        restored = Game.from_snapshot(snap, g.events)
        self.assertEqual(restored.to_snapshot(), snap)
        self.assertEqual(restored.events, g.events)
        self.assertEqual(restored.available_actions(), g.available_actions())
        self.assertEqual(restored.public_state(), g.public_state())

    def test_snapshot_does_not_alias_mutable_state(self):
        g = make_game()
        snap = g.to_snapshot()
        snap["players"][0]["cash"] = 1
        self.assertEqual(g.players[0].cash, 1500)

    def test_restored_game_continues(self):
        g = make_game()
        g.apply_action({"type": "roll"})
        if g.phase == "awaiting_buy":
            g.apply_action({"type": "buy"})
        elif g.phase == "awaiting_turn_end":
            g.apply_action({"type": "end_turn"})
        restored = Game.from_snapshot(json.loads(json.dumps(g.to_snapshot())), g.events)
        a = restored.available_actions()["primary"]
        self.assertEqual(restored.phase, g.phase)
        self.assertEqual(restored.current, g.current)
        self.assertTrue(a)
        if restored.phase == "awaiting_roll":
            restored.apply_action({"type": "roll"})
        elif restored.phase == "awaiting_buy":
            restored.apply_action({"type": "skip_buy"})
        elif restored.phase == "awaiting_turn_end":
            restored.apply_action({"type": "end_turn"})
        self.assertNotEqual(restored.version, g.version)

    def test_resume_phase_round_trip(self):
        g = make_game()
        give(g, 1, (39,))
        give(g, 0, (5,))
        g.players[0].cash = 10
        g.players[0].position = 36
        set_dice(g, (1, 2))
        g.apply_action({"type": "roll"})
        self.assertEqual(g.phase, "awaiting_funds")
        snap = json.loads(json.dumps(g.to_snapshot()))
        restored = Game.from_snapshot(snap, g.events)
        self.assertEqual(restored.phase, "awaiting_funds")
        self.assertEqual(restored.available_actions(), g.available_actions())
        g.apply_action({"type": "mortgage", "space": 5})
        restored.apply_action({"type": "mortgage", "space": 5})
        self.assertEqual(restored.phase, g.phase)
        self.assertEqual(restored.players[0].cash, g.players[0].cash)
        self.assertEqual(g.phase, "awaiting_turn_end")


class TestSaveStore(unittest.TestCase):
    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "saves" / "save.json"
            store = SaveStore(path)
            self.assertFalse(store.exists())
            g = make_game(nplayers=3)
            _advance_a_few_turns(g)
            store.save(g)
            self.assertTrue(path.is_file())
            self.assertTrue(store.exists())
            loaded = store.load()
            self.assertEqual(loaded.to_snapshot(), json.loads(json.dumps(g.to_snapshot())))
            self.assertEqual(loaded.events, g.events)
            self.assertEqual(loaded.public_state(), g.public_state())
            # the loaded game is still playable
            self.assertTrue(loaded.available_actions()["primary"])

    def test_save_is_atomic_and_leaves_no_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "save.json"
            store = SaveStore(path)
            store.save(make_game())
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "save.json"]
            self.assertEqual(leftovers, [])

    def test_export_and_import_payload(self):
        g = make_game()
        store = SaveStore(Path("unused.json"))
        text = store.export_text(g)
        payload = json.loads(text)
        self.assertEqual(payload["schema_version"], SCHEMA_VERSION)
        imported = store.import_payload(payload)
        self.assertEqual(imported.to_snapshot(), json.loads(json.dumps(g.to_snapshot())))

    def test_missing_or_broken_file_raises_invalid_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "save.json"
            store = SaveStore(path)
            with self.assertRaises(SaveError) as ctx:
                store.load()
            self.assertEqual(ctx.exception.code, "invalid_save")
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(SaveError):
                store.load()
            path.write_text(json.dumps({"schema_version": 999, "snapshot": {}, "events": []}), encoding="utf-8")
            with self.assertRaises(SaveError):
                store.load()

    def test_import_rejects_corrupted_snapshots(self):
        store = SaveStore(Path("unused.json"))
        good = json.loads(store.export_text(make_game()))
        cases = [
            [],
            {"schema_version": SCHEMA_VERSION},
            {**good, "snapshot": "nope"},
            {**good, "events": "nope"},
            {**good, "events": [{"seq": 1}]},
            {**good, "snapshot": {k: v for k, v in good["snapshot"].items() if k != "props"}},
            {**good, "snapshot": {**good["snapshot"], "mode": "bogus"}},
            {**good, "snapshot": {**good["snapshot"], "current": 99}},
            {**good, "snapshot": {**good["snapshot"], "phase": "made_up_phase"}},
            {**good, "snapshot": {**good["snapshot"], "players": []}},
        ]
        for bad in cases:
            with self.subTest(bad=str(bad)[:60]):
                with self.assertRaises(SaveError):
                    store.import_payload(bad)

    def test_export_preserves_unicode_names(self):
        g = Game(players=[{"name": "张三"}, {"name": "李四"}])
        store = SaveStore(Path("unused.json"))
        payload = json.loads(store.export_text(g))
        self.assertEqual(payload["snapshot"]["players"][0]["name"], "张三")
        restored = store.import_payload(payload)
        self.assertEqual(restored.players[0].name, "张三")

    def test_save_version_is_current(self):
        self.assertEqual(SCHEMA_VERSION, 1)
        g = make_game()
        snap = g.to_snapshot()
        self.assertEqual(snap["schema"], SCHEMA_VERSION)


if __name__ == "__main__":
    unittest.main()
