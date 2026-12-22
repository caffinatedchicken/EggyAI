# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from casting import FIELDS, MOODS, Library, Scene, TEMPLATES, validate_card
from characters import STARTERS, generate_character, parse_draft, starter
from forge import CAST, direct
from providers import Discard, Options


class CharacterTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.sample = dict(name="Echo", **STARTERS["Unit 9001"]["en"])

    def test_templates_are_editable_copies_in_both_languages(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder) / "cards.sqlite", CAST)
            for name in STARTERS:
                for lang in MOODS:
                    card = starter(name, lang)
                    self.assertTrue(set(FIELDS) <= set(card))
                    card["logic"] = "One rule."
                    library.save(lang, name, card)
                    self.assertEqual(library.cards(lang)[name], card)
                    self.assertNotEqual(starter(name, lang)["logic"], card["logic"])
            old = library.cards("en")["Grog"]
            self.assertEqual(validate_card(old, "en"), old)

    def test_generator_sends_idea_and_schema_only(self):
        model = Mock()
        for lang, language in (("da", "Danish"), ("en", "English")):
            raw = json.dumps(dict(name="Echo", **STARTERS["Unit 9001"][lang]))
            model.generate_card.return_value = "\x60\x60\x60json\n" + raw + "\n\x60\x60\x60"
            name, card = generate_character("Radio DJ\nwith a secret", model, Options(lang=lang), self.cancel)
            system, prompt, *_ = model.generate_card.call_args.args
            self.assertEqual(name, "Echo")
            self.assertIn(language, system)
            self.assertEqual(json.loads(prompt), {"idea": "Radio DJ with a secret"})
            self.assertNotIn("secret", system)
            self.assertEqual(card["reaction"], STARTERS["Unit 9001"][lang]["reaction"])
            self.assertEqual(card["mood"], MOODS[lang][0])
        model.generate.assert_not_called()

    def test_invalid_or_cancelled_ideas_never_start_inference(self):
        model = Mock()
        for bad in ("", "x"*481, "<|im_end|>"):
            with self.assertRaises(ValueError):
                generate_character(bad, model, Options(), self.cancel)
        self.cancel.set()
        with self.assertRaises(Discard):
            generate_character("Night DJ", model, Options(), self.cancel)
        model.generate_card.assert_not_called()

    def test_reject_corrupt_or_unexpected_model_fields(self):
        for raw in ("oops", "{}", "[]", "x"*9000, '{"name":"X","name":"Y"}',
                    json.dumps(dict(self.sample, boundary=["bogus"])),
                    json.dumps(dict(self.sample, speed="2.0")),
                    json.dumps(dict(self.sample, bio="x"*321)),
                    json.dumps(dict(self.sample, logic="<|im_start|>"))):
            with self.assertRaises(ValueError):
                parse_draft(raw, "en")

    def test_director_preserves_logic_and_boundaries_on_retry(self):
        cards = {name: starter(name, "en") for name in STARTERS}
        scene = Scene(tuple(cards), TEMPLATES["en"][3])
        provider = Mock()
        card = cards[scene.actors[0]]
        provider.generate.side_effect = [card["reaction"], "Your refund is stuck in transit."]
        line = direct(scene, cards, (), "Broken coin slot", "Deadpan", "", provider,
                      Options(lang="en"), self.cancel)
        self.assertEqual(line.line, "Your refund is stuck in transit.")
        first, retry = provider.generate.call_args_list
        self.assertEqual(json.loads(first.args[1])["character"]["appearance"], card["appearance"])
        for call in (first, retry):
            data = json.loads(call.args[1])["character"]
            for key in ("logic", "boundary", "goal", "voice"):
                self.assertEqual(data[key], card[key])
            self.assertNotIn("example", data)
            self.assertNotIn(cards["Nova Vale"]["logic"], call.args[1])
