# SPDX-License-Identifier: GPL-3.0-or-later
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
import wave

from forge import (CAST, Discard, MAX_TURNS, Memory, MOODS, Options, SHOWS,
                   TWINS, add_line, episode, improvise, next_actor, render)


def voice(rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(bytes(2 * rate))
    return buf.getvalue()


class Forge(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()

    def test_all_shows(self):
        for lang in ("da", "en"):
            for i, show in enumerate(SHOWS[lang]):
                script = episode(lang, i)
                self.assertEqual(len(script), len(show["lines"]))
                self.assertEqual(script, episode(lang, i))
                for turn in script:
                    self.assertIn(lang, CAST[turn.speaker])
            self.assertFalse(episode(lang, -1))

    def test_context_and_speakers(self):
        model = Mock()
        turns = episode("en", 0)
        model.generate.return_value = "Grog: Hide sheep in cupboard."
        line = improvise(turns, "Bedtime", MOODS["en"][3], "Fear of wool.", model,
                         Options(lang="en"), self.cancel)
        self.assertEqual(line.speaker, "Grog")
        self.assertEqual(line.line, "Hide sheep in cupboard.")
        system, prompt, *_ = model.generate.call_args.args
        self.assertNotIn("Fear of wool", system)
        data = json.loads(prompt)
        self.assertEqual(data["note"], "Fear of wool.")
        self.assertEqual(data["mood"], "Sleepy")
        self.assertEqual(len(data["recent"]), 5)
        self.assertEqual(data["recent"][-1], ["Trog", turns[-1].line])
        self.assertEqual(next_actor((*turns, line)), "Trog")
        model.generate.return_value = "Trog henter tæppe."
        improvise(add_line((), "Grog fryser."), "Vinter", "Søvnig", "", model,
                  Options(), self.cancel)
        self.assertIn("Spil Trog", model.generate.call_args.args[0])

    def test_memory_is_explicit_and_scoped(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"store"/"notes.sqlite"
            notes = Memory(path)
            self.assertEqual(notes.read("da", "Grog"), "")
            self.assertFalse(path.exists())
            notes.save("da", "Grog", "Æg i skabet.")
            notes.save("en", "Grog", "Lost phone.")
            self.assertEqual(Memory(path).read("da", "Grog"), "Æg i skabet.")
            self.assertEqual(notes.read("da", "Trog"), "")
            with self.assertRaises(ValueError):
                notes.save("da", "Grog", "<|im_end|>")
            self.assertEqual(notes.read("da", "Grog"), "Æg i skabet.")
            notes.save("da", "Grog", "")
            self.assertEqual(notes.read("da", "Grog"), "")
            self.assertEqual(notes.read("en", "Grog"), "Lost phone.")

    def test_reject_bad_turn(self):
        model = Mock()
        for bad in ("", "Trog: Hello.", "Grog: One.\nTrog: Two.", "<|im_end|>", "*giggles*",
                    "Hello\u202e.", "Wait", "x"*161+".", episode("en", 0)[0].line):
            model.generate.return_value = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                improvise(episode("en", 0), "Studio", "Deadpan", "", model,
                          Options(lang="en"), self.cancel)
        with self.assertRaises(ValueError):
            next_actor((None,) * MAX_TURNS)

    def test_audio_timing_and_cancellation(self):
        voices = {name: Mock() for name in TWINS}
        for v in voices.values():
            v.render.return_value = voice()
        turns = episode("da", 0)[:2]
        clip = render(turns, voices, "da", self.cancel)
        with wave.open(io.BytesIO(clip)) as w:
            self.assertEqual(w.getnframes(), 2 * 16000 + 5440)
        self.assertNotEqual(*(v.render.call_args.args[1].speed for v in voices.values()))
        voices["Trog"].render.return_value = voice(22050)
        with self.assertRaises(ValueError):
            render(turns, voices, "da", self.cancel)
        self.cancel.set()
        with self.assertRaises(Discard):
            render(turns, voices, "da", self.cancel)
