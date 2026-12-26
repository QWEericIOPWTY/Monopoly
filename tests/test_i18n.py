"""Checks for web/i18n.json completeness and consistency with the rule data."""
from __future__ import annotations

import json
import re
import unittest

from support import BOARD, GROUPS, PROPERTY_INDEXES, ROOT

from monopoly.cards import ALL_CARDS

I18N_PATH = ROOT / "web" / "i18n.json"
ENGINE_PATH = ROOT / "monopoly" / "engine.py"

LANGS = ("zh", "en", "ru")
SECTIONS = ("ui", "spaces", "groups", "cards", "events", "actions", "reasons", "taxes", "decks", "sides")


def load_i18n() -> dict:
    return json.loads(I18N_PATH.read_text(encoding="utf-8"))


def collect_placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{([a-z_]+)\}", text))


class TestI18n(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_i18n()

    def test_language_list(self):
        self.assertEqual(self.data["languages"], list(LANGS))
        self.assertEqual(self.data["default_language"], "zh")
        self.assertIn(self.data["default_language"], self.data["languages"])

    def test_section_sizes(self):
        self.assertEqual(len(self.data["spaces"]), 40)
        self.assertEqual(len(self.data["groups"]), len(GROUPS))
        self.assertEqual(len(self.data["cards"]), len(ALL_CARDS))
        self.assertEqual(len(self.data["events"]), 75)
        self.assertEqual(len(self.data["actions"]), 23)
        self.assertEqual(len(self.data["world_events"]), 19)
        self.assertEqual(len(self.data["stocks"]), 5)

    def test_world_events_all_translated(self):
        from monopoly.world_events import WORLD_EVENT_DEFS
        self.assertEqual(set(self.data["world_events"]), {e["id"] for e in WORLD_EVENT_DEFS})
        for eid, entry in self.data["world_events"].items():
            for field in ("name", "warning", "desc"):
                self.assertIn(field, entry, f"Missing {eid}.{field}")
                for lang in LANGS:
                    val = entry[field].get(lang)
                    self.assertTrue(isinstance(val, str) and val.strip(), f"Missing {eid}.{field}.{lang}")

    def test_stocks_all_translated(self):
        from monopoly.stocks import STOCK_IDS
        self.assertEqual(set(self.data["stocks"]), set(STOCK_IDS))
        for sid, entry in self.data["stocks"].items():
            for theme in ("us", "china", "europe"):
                self.assertIn(theme, entry, f"Missing stock {sid}.{theme}")
                for lang in LANGS:
                    val = entry[theme].get(lang)
                    self.assertTrue(isinstance(val, str) and val.strip(), f"Missing stock {sid}.{theme}.{lang}")

    def test_every_entry_translated_in_all_languages(self):
        for section in SECTIONS:
            for key, entry in self.data[section].items():
                for lang in LANGS:
                    with self.subTest(section=section, key=key, lang=lang):
                        self.assertIsInstance(entry, dict)
                        value = entry.get(lang)
                        self.assertIsInstance(value, str)
                        self.assertTrue(value.strip(), "empty translation")

    def test_space_keys_match_board(self):
        self.assertEqual(set(self.data["spaces"]), {str(i) for i in range(40)})
        for idx in PROPERTY_INDEXES:
            self.assertIn(str(idx), self.data["spaces"])

    def test_group_keys_match_board(self):
        self.assertEqual(set(self.data["groups"]), set(GROUPS))

    def test_card_keys_match_cards(self):
        self.assertEqual(set(self.data["cards"]), {c["id"] for c in ALL_CARDS})

    def test_event_keys_cover_every_emitted_event(self):
        source = ENGINE_PATH.read_text(encoding="utf-8")
        emitted = set(re.findall(r'self\._emit\("([a-z_]+)"', source))
        emitted.discard("")  # the method definition itself is not an emit call
        self.assertTrue(emitted)
        self.assertEqual(emitted - set(self.data["events"]), set())

    def test_placeholders_agree_across_languages(self):
        for section in SECTIONS:
            for key, entry in self.data[section].items():
                base = collect_placeholders(entry["zh"])
                for lang in ("en", "ru"):
                    with self.subTest(section=section, key=key, lang=lang):
                        self.assertEqual(
                            collect_placeholders(entry[lang]),
                            base,
                            "placeholder mismatch",
                        )


if __name__ == "__main__":
    unittest.main()
