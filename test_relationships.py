# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from casting import Library, Scene, TEMPLATES
from forge import CAST, Memory, direct, episode, improvise
from providers import Options
from relationships import Relationship, Relationships


class PairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "relationships.sqlite"
        self.store = Relationships(self.path)
        self.cast = ("Trog", "Stoner Dave")
        self.pair = {"Trog": Relationship((1, 3, 1, 2), ("Dave stole dinner.",)),
                     "Stoner Dave": Relationship((3, 0, 3, 0), ("Trog offered to share.",))}
        self.cancel = threading.Event()

    def test_isolation_reopen_reverse_edit_pause_and_reset(self):
        blank = {name: Relationship() for name in self.cast}
        self.assertEqual(self.store.read("en", self.cast), blank)
        self.store.save("en", self.cast, blank)
        self.assertFalse(self.path.exists())
        notes = Memory(self.path.with_name("notes.sqlite"))
        notes.save("en", "Trog", "Keep the original note.")
        self.store.save("en", self.cast, self.pair)
        reopened = Relationships(self.path)
        self.assertEqual(reopened.read("en", self.cast[::-1]), self.pair)
        self.assertEqual(reopened.read("da", self.cast), blank)
        self.assertTrue(reopened.read("en", ("Trog", "Brian"))["Trog"].empty)
        changed = dict(self.pair, Trog=Relationship(events=("Dinner returned.",), paused=True))
        reopened.save("en", self.cast[::-1], changed)
        self.assertEqual(self.store.read("en", self.cast), changed)
        self.assertFalse(changed["Trog"].context("Stoner Dave", "en", True))
        changed["Trog"] = Relationship()
        self.store.save("en", self.cast, changed)
        self.assertEqual(reopened.read("en", self.cast), changed)
        self.assertEqual(notes.read("en", "Trog"), "Keep the original note.")

    def test_limits_and_invalid_inputs(self):
        for kwargs in (dict(levels=(1, 2, 3, 4)), dict(levels=(1, 2, True, 2)),
                       dict(events=("a",)*4), dict(events=("x"*121,)),
                       dict(events=("New\nline",)), dict(events=("<|im_start|>",))):
            with self.assertRaises(ValueError):
                Relationship(**kwargs)
        for actors in (("Trog",), ("Trog", "trog"), ("Trog", "exe")):
            with self.assertRaises(ValueError):
                self.store.read("en", actors)
        with self.assertRaises(ValueError):
            self.store.save("en", self.cast, {"Trog": Relationship()})
        self.assertFalse(self.path.exists())

    def test_opening_recall_persistent_attitude_and_no_profile_changes(self):
        cards = Library(self.path.with_name("actors.sqlite"), CAST).cards("en")
        original = copy.deepcopy(cards)
        scene = Scene(self.cast, TEMPLATES["en"][0])
        model = Mock()
        model.generate.side_effect = ["Trog lock fridge.", "Dude, that fridge has windows!",
                                      "Trog buy curtains.", "The butcher sent us a bill."]
        turns = ()
        for i in range(4):
            actor = self.cast[i % 2]
            line = direct(scene, cards, turns, scene.template[1], "Deadpan", "Private note.",
                          model, Options(lang="en"), self.cancel, relationship=self.pair[actor])
            data = json.loads(model.generate.call_args.args[1])
            rel = data["relationship"]
            self.assertEqual(rel["toward"], self.cast[1-i%2])
            self.assertEqual(rel["trust"], "high" if i%2 else "low")
            self.assertEqual(data["note"], "Private note.")
            self.assertEqual(rel.get("past"), list(self.pair[actor].events) if i < 2 else None)
            self.assertEqual(data["character"]["voice"], original[actor]["voice"])
            turns += (line,)
        self.assertEqual(cards, original)
        self.assertFalse(self.path.exists())

    def test_no_context_when_solo_paused_or_empty(self):
        cards = Library(self.path.with_name("actors.sqlite"), CAST).cards("en")
        for actors, view in [(self.cast[:1], self.pair["Trog"]), (self.cast, Relationship()),
                             (self.cast, Relationship(events=("Secret.",), paused=True))]:
            model = Mock()
            model.generate.return_value = "Trog found cookies."
            direct(Scene(actors, TEMPLATES["en"][0]), cards, (), "Lunch", "Deadpan", "",
                   model, Options(lang="en"), self.cancel, relationship=view)
            self.assertNotIn("relationship", json.loads(model.generate.call_args.args[1]))
            self.assertNotIn("Secret.", model.generate.call_args.args[1])

    def test_classic_twins_danish_recall_rejects_recitation(self):
        model = Mock()
        view = Relationship((0, 0, 3, 0), ("Trog spiste is.",))
        model.generate.side_effect = ["Trog spiste is.", "Hvor er vaflen?"]
        result = improvise(episode("da", 0), "Stille tanker", "Gravalvorlig", "",
                           model, Options(), self.cancel, relationship=view)
        self.assertEqual(result.line, "Hvor er vaflen?")
        for call in model.generate.call_args_list:
            data = json.loads(call.args[1])
            self.assertEqual(data["relationship"], {"toward": "Trog", "tillid": "høj",
                                                     "past": ["Trog spiste is."]})
