# SPDX-License-Identifier: GPL-3.0-or-later
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
import wave

from forge import (CAST, Discard, Memory, MOODS, Options, SHOWS,
                   TWINS, add_line, echoes, episode, improvise, next_actor, render, selection)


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

    def test_ransom_survives_press_loop_and_redirect(self):
        turns = episode("en", 1)
        for line in ("Trog, Grog will bench press Evil Grog to save the phone.",
                     "Trog bench presses phone to fix it.",
                     "Grog, stop crushing the phone with those big hands."):
            turns = add_line(turns, line)
        demand = "He demands three buckets of protein powder in exchange for returning Grog's phone."
        topic = "The caller is Evil Grog. " + demand
        facts = "The buckets are empty."
        model = Mock()
        model.generate.side_effect = ["Trog will bench press phone to fix it.",
                                      "Trog pay in empty buckets.", "Grog fills one with concrete."]
        opt = Options(lang="en")
        turn = improvise(turns, topic, "Deadpan", "", model, opt, self.cancel, facts=facts)
        self.assertTrue(turn.redirected)
        self.assertEqual(turn.line, "Trog pay in empty buckets.")
        initial, retry = model.generate.call_args_list
        self.assertNotEqual(initial.args[2].seed, retry.args[2].seed)
        for call in (initial, retry):
            data = json.loads(call.args[1])
            self.assertEqual(data["focus"], demand)
            self.assertEqual(data["facts"], facts)
            self.assertNotIn("event", data)
        improvise((*turns, turn), "The lift breaks.", "Protective", "", model, opt, self.cancel, facts=facts)
        system, prompt, *_ = model.generate.call_args.args
        self.assertIn("third person", system)
        self.assertEqual(json.loads(prompt)["recent"], [["Trog", turn.line]])
        self.assertEqual(json.loads(prompt)["facts"], facts)
        self.assertNotIn("bench", prompt)
        self.assertNotIn("bench-pressed", system)
        self.assertIn("bench-pressed", CAST["Grog"]["en"]["bio"])
        self.assertIn("literally", system)

    def test_cues_and_narration_are_not_spoken(self):
        for lang, narration, reply in (
                ("en", "Grog gently rubs Trog's belly to silence the ringing.", "Grog hear dial tone!"),
                ("da", "Grog gnider forsigtigt Trogs mave.", "Grog hører klartone!")):
            turns = episode(lang, 1)
            model = Mock()
            facts = "Evil Grog demands payment."
            model.generate.side_effect = [narration, reply, facts, reply]
            for _ in range(2):
                turn = improvise(turns, SHOWS[lang][1]["title"], MOODS[lang][0], "", model,
                                 Options(lang=lang), self.cancel, facts=facts)
                self.assertEqual(turn.line, reply)
                self.assertFalse(turn.story_event)
            self.assertEqual(model.generate.call_count, 4)

    def test_long_conversation(self):
        turns = episode("en", 1)
        for i in range(125):
            turns = add_line(turns, f"Caller number {i}.")
        self.assertEqual(len(turns), 131)
        self.assertEqual(next_actor(turns), "Trog")
        self.assertEqual(selection(turns, "Whole conversation"), turns)
        for count in (12, 6, 2):
            self.assertEqual(selection(turns, f"Last {count} lines"), turns[-count:])
        self.assertEqual(selection(turns, "Last line"), turns[-1:])
        self.assertEqual(selection(turns[:3], "Last 12 lines"), turns[:3])
        model = Mock()
        model.generate.return_value = "Trog trace call."
        improvise(turns, "A phone call", "Deadpan", "", model, Options(lang="en"), self.cancel)
        data = json.loads(model.generate.call_args.args[1])
        self.assertEqual(len(data["recent"]), 5)
        self.assertEqual(data["recent"][-1][1], "Caller number 124.")
        self.assertNotIn("example", data)

    def test_leg_day_retry(self):
        turns = add_line(episode("en", 2), "Grog, why are we still here?")
        self.assertEqual(len(turns), 7)
        for bad in ("", "Trog:  ", "x" * 161 + ".", "words " * 25 + ".",
                    "Trog: One.\nGrog: Two.", "Still thinking", "<|im_end|>"):
            with self.subTest(bad=bad):
                model = Mock()
                model.generate.side_effect = [bad, "Trog: Floor has both sets of keys."]
                result = improvise(turns, "Leg day", "Sleepy", "", model,
                                   Options(lang="en"), self.cancel)
                self.assertEqual(result.speaker, "Trog")
                self.assertEqual(result.line, "Floor has both sets of keys.")
                first, second = model.generate.call_args_list
                self.assertEqual(first.args[1], second.args[1])
                self.assertIn("3 to 8 words", second.args[0])
                self.assertNotEqual(first.args[2].seed, second.args[2].seed)

    def test_rejection_reasons_and_retry_boundary(self):
        model = Mock()
        def generate(topic="Leg day", note=""):
            return improvise(episode("en", 2), topic, "Suspicious", note, model,
                             Options(lang="en"), self.cancel)

        for error, topic, note in (("Situation", " ", ""), ("Situation", "x"*161, ""),
                                   ("Grog memory", "Leg day", "x"*241)):
            with self.assertRaisesRegex(ValueError, error):
                generate(topic, note)
        model.generate.assert_not_called()
        for bad, reason in (("Grog:", "empty reply"), ("private"*24, "over 160 characters"),
                            ("Hello.\nBye.", "multiple lines"), ("x "*25+".", "over 24 words")):
            model.reset_mock()
            model.generate.side_effect = ["", bad]
            with self.assertRaisesRegex(ValueError, reason) as caught:
                generate()
            self.assertNotIn("private", str(caught.exception))
            self.assertEqual(model.generate.call_count, 2)

        model.reset_mock()
        model.generate.side_effect = ValueError("Provider failed")
        with self.assertRaisesRegex(ValueError, "Provider failed"):
            generate()
        model.generate.assert_called_once()

        model.reset_mock()
        def stop(*args):
            self.cancel.set()
            return ""
        model.generate.side_effect = stop
        with self.assertRaises(Discard):
            generate()
        model.generate.assert_called_once()

    def test_direction_copy_and_loops(self):
        topic = "Grog discovers that someone has stolen his identity. Trog suspects Grog."
        turns = add_line(episode("en", 1), "I'm the station's legal authority. Show your laminated permit.")
        for echo in (topic, "Grog. Lift quieter. Kitten finally asleep.",
                     "I’m the station’s legal authority! Show YOUR laminated permit.",
                     "I'm the station's legal authority. Show your laminated permit now."):
            model = Mock()
            model.generate.side_effect = [echo, "Trog found two Grogs on the payroll."]
            result = improvise(turns, topic, "Deadpan", "", model, Options(lang="en"), self.cancel)
            self.assertEqual(result.line, "Trog found two Grogs on the payroll.")
            self.assertEqual(model.generate.call_count, 2)
            first, second = model.generate.call_args_list
            self.assertNotEqual(first.args[2].seed, second.args[2].seed)
        model = Mock()
        model.generate.return_value = topic
        with self.assertRaisesRegex(ValueError, "repeated"):
            improvise((), topic, "Deadpan", "", model, Options(lang="en"), self.cancel)
        self.assertEqual(model.generate.call_count, 2)
        self.assertEqual(add_line((), topic)[0].line, topic)

    def test_reworded_loop_retries_with_new_direction(self):
        turns = add_line(episode("en", 2), "Grog will help find keys for the keys.")
        turns = add_line(turns, "Trog will laminate the spare keys.")
        model = Mock()
        model.generate.side_effect = ["Grog wants to help Trog find the keys again.",
                                      "Wait, the floor just unlocked."]
        line = improvise(turns, "After the workout", "Protective", "Bad knees.", model,
                         Options(lang="en"), self.cancel)
        self.assertEqual(line.line, "Wait, the floor just unlocked.")
        first, retry = model.generate.call_args_list
        data = json.loads(first.args[1])
        self.assertEqual(len(data["recent"]), 5)
        data["recent"] = [["Trog", turns[-1].line]]
        self.assertEqual(json.loads(retry.args[1]), data)
        self.assertIn("different object", retry.args[0])
        self.assertNotIn("wants to help", retry.args[1])
        self.assertNotEqual(first.args[2].seed, retry.args[2].seed)
        self.assertEqual(len(turns), 8)

    def test_same_prop_new_outcome_and_manual_repetition(self):
        turns = add_line((), "Grog will help Trog find the missing boots.")
        turns = add_line(turns, "Trog will laminate the boots to prevent loss.")
        turns = add_line(turns, "Where did the boots go?")
        self.assertTrue(echoes("Trog laminates his boots to prevent losing them.", turns, []))
        self.assertTrue(echoes("Trog laminates boots for boots inside the other boots.", turns, []))
        for line in ("The laminated boots won't bend at the ankle.",
                     "Trog laminates the boots and now the machine walks.",
                     "Where did the boots go next?", "Boots?"):
            self.assertFalse(echoes(line, turns, []), line)
        self.assertEqual(add_line(turns, turns[1].line)[-1], turns[1])

    def test_danish_repeated_action_and_running_gag(self):
        turns = add_line((), "Hvor er madpakken?")
        turns = add_line(turns, "Trog laminerer madpakken for at beskytte den.")
        turns = add_line(turns, "Den er stadig varm.")
        model = Mock()
        model.generate.side_effect = ["Nu laminerer Trog din madpakke igen for at beskytte den.",
                                      "Maskinen har spist frokosten."]
        result = improvise(turns, "Frokost", "Søvnig", "", model, Options(), self.cancel)
        self.assertEqual(result.line, "Maskinen har spist frokosten.")
        first, retry = model.generate.call_args_list
        self.assertIn(CAST["Trog"]["da"]["voice"], first.args[0])
        self.assertNotIn(CAST["Trog"]["da"]["belief"], first.args[0])
        self.assertIn("anden genstand", retry.args[0])

    def test_ai_cannot_read_the_direction_as_dialogue(self):
        model = Mock()
        model.generate.side_effect = ["Open the scene with a concrete discovery.",
                                      "The safe is full of sandwiches."]
        line = improvise((), "Bank", "Deadpan", "", model, Options(lang="en"), self.cancel)
        self.assertEqual(line.line, "The safe is full of sandwiches.")
        self.assertEqual(model.generate.call_count, 2)

    def test_shared_loop_and_new_consequence(self):
        turns = ()
        for line in ("My boots are lonely.", "Your boots are lonely too?",
                     "I think the boots are lonely."):
            turns = add_line(turns, line)
        # Trog has only said this once, but both twins are stuck on the same pair.
        self.assertTrue(echoes("I bet the boots are lonely.", turns, []))
        self.assertFalse(echoes("The lonely boots just joined a dating agency.", turns, []))
        self.assertFalse(echoes("Next caller number three.", turns, []))
        solo = ()
        for line in ("Lonely boots.", "What?", "Boots lonely.", "Again?", "Both boots lonely."):
            solo = add_line(solo, line)
        self.assertFalse(echoes("Are the boots lonely?", solo, []))

    def test_prepared_event_is_data_and_custom_situation_takes_priority(self):
        for lang in ("da", "en"):
            for index, show in enumerate(SHOWS[lang]):
                turns = episode(lang, index)
                model = Mock()
                model.generate.return_value = "Giv mig en skovl." if lang == "da" else "Pass me the shovel."
                def generate(script, topic):
                    improvise(script, topic, MOODS[lang][0], "", model, Options(lang=lang), self.cancel)
                    system, prompt, *_ = model.generate.call_args.args
                    data = json.loads(prompt)
                    if "event" in data:
                        self.assertNotIn(data["event"], system)
                    return data
                data = generate(turns, show["title"])
                if turns:
                    self.assertEqual(data["event"], show["events"][0])
                    self.assertNotIn("event", generate(turns[:-1], show["title"]))
                    self.assertNotIn("event", generate(turns, "New situation"))
                    self.assertNotIn("event", generate(add_line(turns, "Okay."), show["title"]))
                else:
                    self.assertNotIn("event", data)

    def test_stalled_dialogue_gets_event_before_next_draft(self):
        turns = episode("en", 2)
        for line in ("The keys are lonely.", "Both keys look lonely.",
                     "I bet the keys are lonely.", "Your keys are lonely."):
            turns = add_line(turns, line)
        model = Mock()
        model.generate.side_effect = ["My keys are lonely.", "Quick, hide in the lockers."]
        line = improvise(turns, "Leg day", "Deadpan", "", model, Options(lang="en"), self.cancel)
        self.assertEqual(line.line, "Quick, hide in the lockers.")
        first, second = [json.loads(c.args[1]) for c in model.generate.call_args_list]
        self.assertEqual(first["recent"], [["Trog", turns[-1].line]])
        self.assertIn(first["event"], SHOWS["en"][2]["events"][1:])
        self.assertNotEqual(first["event"], second["event"])
        self.assertEqual(second["recent"], first["recent"])
        self.assertEqual(line.story_event, second["event"])
        model.generate.side_effect = ["Trog hiding under towels."]
        improvise((*turns, line), "Leg day", "Deadpan", "", model, Options(lang="en"), self.cancel)
        after = json.loads(model.generate.call_args.args[1])
        self.assertEqual(after["earlier_events"], [second["event"]])
        self.assertEqual(after["recent"], [[line.speaker, line.line]])

    def test_director_and_model_asides_stay_out_of_dialogue(self):
        for lang, aside, good in (
                ("en", "I'll try again with a fresh thought.", "I'll try again with a hammer."),
                ("da", "Jeg prøver igen med en ny replik.", "Jeg prøver igen med en hammer.")):
            show = SHOWS[lang][2]
            for bad in (aside, show["events"][0]):
                model = Mock()
                model.generate.side_effect = [bad, good]
                result = improvise(episode(lang, 2), show["title"], MOODS[lang][1], "",
                                   model, Options(lang=lang), self.cancel)
                self.assertEqual(result.line, good)
                self.assertEqual(model.generate.call_count, 2)
                self.assertNotIn(bad, model.generate.call_args.args[1])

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
