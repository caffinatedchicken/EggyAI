# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock

from casting import CUSTOM, Library, MOODS, Scene, TEMPLATES, random_cast, template_for_topic
from forge import CAST, DraftForEdit, Memory, Options, Turn, direct, recent_events, render, spoken
from test_forge import voice


class Casting(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name)/"characters.sqlite", CAST)
        self.cards = self.library.cards("en")
        self.cancel = threading.Event()
        self.scene = Scene(("Trog", "Stoner Dave"), TEMPLATES["en"][0], 6, 90)

    def test_local_library_keeps_identity_and_note_separate(self):
        self.assertFalse(self.library.path.exists())
        original = self.cards["Trog"].copy()
        self.library.save("en", "Flo", original)
        notes = Memory(self.library.path.with_name("notes.sqlite"))
        notes.save("en", "Flo", "Dave ate my dinner.")
        fresh = Library(self.library.path, CAST)
        self.assertEqual(fresh.cards("en")["Flo"], original)
        self.assertNotIn("Flo", fresh.cards("da"))
        for name in ("Flo", "FLO", "Trog", "Ｇｒｏｇ", "exe", "model", "a/b"):
            with self.assertRaises(ValueError):
                fresh.save("en", name, original)
        fresh.save("en", "Flo", dict(original, role="Engineer"), editing="Flo")
        self.assertEqual(fresh.cards("en")["Flo"]["role"], "Engineer")
        self.assertEqual(fresh.cards("en")["Trog"], original)
        self.assertEqual(notes.read("en", "Flo"), "Dave ate my dinner.")
        notes.save("en", "Flo", "")
        self.assertEqual(fresh.cards("en")["Flo"]["example"], original["example"])

    def test_protein_ransom_cues_follow_script_and_undo(self):
        for lang, lines in (
                ("en", ("Grog refuse ransom.", "Trog need proof first.", "Who held the camera?",
                        "Trog sees mirror.", "Evil Grog hates stairs!", "Trog sold elevator yesterday.")),
                ("da", ("Grog nægter at betale.", "Trog kræver bevis.", "Hvem holdt kameraet?",
                        "Trog ser spejl.", "Onde Grog hader trapper!", "Trog solgte elevatoren i går."))):
            template = TEMPLATES[lang][-1]
            scene = Scene(("Grog", "Trog"), template, 6, 90)
            cards = self.library.cards(lang)
            model = Mock()
            model.generate.side_effect = lines
            turns = ()
            for _ in lines:
                turn = direct(scene, cards, turns, template[1], MOODS[lang][0], "", model,
                              Options(lang=lang), self.cancel, facts="Studio 9.")
                turns += (turn,)
            self.assertTrue(scene.done(turns))
            self.assertEqual(turns[-1].phase, "ending")
            self.assertEqual(tuple(t.line for t in turns), lines)
            prompts = [json.loads(c.args[1]) for c in model.generate.call_args_list]
            self.assertTrue(all(p["facts"] == "Studio 9." for p in prompts))
            self.assertNotIn("earlier_events", prompts[2])
            self.assertEqual(prompts[-1]["earlier_events"], list(template[4:6]))
            self.assertEqual(recent_events(turns[:-2]), (template[4],))
            self.assertEqual(recent_events(turns[:2]), ())
            self.assertEqual(recent_events(turns + (Turn("Grog", "Oh.", story_event="Door opens."),)),
                             (template[5], "Door opens."))

    def test_microwaves_replace_dead_air_across_entire_scene(self):
        hosts = ("World's Most Boring Man", "Tin Foil DJ")
        for lang, topic in (("en", "the problem with microwaves"), ("da", "problemet med mikrobølgeovne")):
            scene = Scene(hosts, TEMPLATES[lang][3])
            cards = self.library.cards(lang)
            provider = Mock()
            provider.generate.side_effect = [
                "My microwave stops one second early.", "Who gets the stolen second?",
                "I filed a request for a refund.", "Did you sign in invisible ink?",
                "The receipt lists an extra minute.", "Someone is laundering time!",
                "My soup is still cold.", "The turntable just reversed!",
                "Our clock says yesterday.", "Quick, cancel the purchase."]
            script = ()
            for i in range(10):
                turn = direct(scene, cards, script, topic, MOODS[lang][0], "", provider,
                              Options(lang=lang), self.cancel)
                script += (turn,)
                system, raw, *_ = provider.generate.call_args.args
                data = json.loads(raw)
                self.assertEqual(data["scene"], topic)
                self.assertEqual(data["objective"], CUSTOM[lang][2 + i % 2])
                self.assertNotIn("sponsor", (system + raw).lower())
                for cue in scene.template[2:]:
                    self.assertNotIn(cue, raw)
            self.assertEqual(script[-1].phase, "ending")
            self.assertEqual(provider.generate.call_count, 10)
            self.assertEqual(scene.template, TEMPLATES[lang][3])

    def test_topic_change_keeps_edited_fields_and_original_is_reversible(self):
        for lang, templates in TEMPLATES.items():
            for original in templates:
                edited = (*original[:2], "Keep the secret.", *original[3:-1], "Reveal the secret.")
                active = template_for_topic(edited, "Radio waves", lang)
                self.assertEqual(active[2], edited[2])
                self.assertEqual(active[3:6], CUSTOM[lang][3:6])
                self.assertEqual(active[-1], edited[-1])
                self.assertEqual(template_for_topic(edited, original[1].upper(), lang), edited)
                self.assertEqual(template_for_topic(active, "More waves", lang)[2:], active[2:])

    def test_mid_scene_change_keeps_facts_timing_and_new_topic_only(self):
        scene = Scene(("Brian", "Tin Foil DJ"), TEMPLATES["en"][3], 4)
        old = scene.template[1]
        script = (Turn("Brian", "Please mention the sponsor.", situation=old),
                  Turn("Tin Foil DJ", "Her mother called.", situation=old, story_event=scene.template[5]),
                  Turn("Brian", "The line is dead.", situation=old))
        provider = Mock()
        provider.generate.return_value = "Even the microwave wants a refund."
        last = direct(scene, self.cards, script, "Microwaves", "Suspicious", "", provider,
                      Options(lang="en"), self.cancel, facts="The studio is closing.")
        data = json.loads(provider.generate.call_args.args[1])
        self.assertEqual(last.phase, "ending")
        self.assertEqual(last.speaker, "Tin Foil DJ")
        self.assertEqual(data["facts"], "The studio is closing.")
        self.assertEqual(data["recent"], [])
        self.assertNotIn("earlier_events", data)
        self.assertNotIn("opening", data)
        self.assertEqual(recent_events(script), (scene.template[5],))

    def test_limits_and_cast(self):
        for lang in MOODS:
            cards = self.library.cards(lang)
            for name in cards:
                self.library.save(lang, name + " II", cards[name])
            self.assertEqual(len(self.library.cards(lang)), len(cards)*2)
            self.assertEqual(len(set(random_cast(cards))), 2)
            self.assertEqual(len(random_cast(cards, 1)), 1)
        for cast in ((), ("Grog", "Grog"), ("Brian", "Trog", "Grog")):
            with self.assertRaises(ValueError):
                Scene(cast, self.scene.template)
        for key, value in (("speed", 0), ("volume", 105), ("example", "<|end|>"), ("bio", "")):
            with self.assertRaises(ValueError):
                self.library.save("en", "Flo", dict(self.cards["Brian"], **{key: value}))

    def test_complete_comedy_with_reviewed_audio(self):
        model = Mock()
        lines = ["Where Trog chicken?", "Dude, that depends on your definition of inside.",
                 "That Trog dinner crunching?", "The microphone has the munchies.",
                 "Why are twelve chickens demanding payment?", "Dude, you ordered a family bucket."]
        model.generate.side_effect = lines
        turns = ()
        while not self.scene.done(turns):
            turn = direct(self.scene, self.cards, turns, self.scene.template[1], "Suspicious",
                          "Check the gravy." if len(turns) % 2 == 0 else "", model, Options(lang="en"), self.cancel)
            turns += (turn,)
        self.assertEqual([t.line for t in turns], lines)
        self.assertEqual([t.speaker for t in turns], list(self.scene.actors)*3)
        self.assertEqual([t.phase for t in turns],
                         ["opening", "reply", "complication", "reply", "escalation", "ending"])
        for i, call in enumerate(model.generate.call_args_list):
            system, raw = call.args[:2]
            data = json.loads(raw)
            self.assertNotIn("brother", system)
            self.assertEqual(data["character"]["voice"], self.cards[turns[i].speaker]["voice"])
            self.assertNotIn(self.cards[turns[i].speaker]["example"], raw)
            self.assertEqual(data["objective"], self.scene.template[2 + i % 2])
            self.assertEqual(data["audience"], self.scene.actors[1-i%2])
            self.assertEqual(bool(data["note"]), i % 2 == 0)
            self.assertEqual(turns[i].delivery, "Suspicious")
        self.assertEqual(data["opening"], lines[0])
        with self.assertRaisesRegex(ValueError, "complete"):
            direct(self.scene, self.cards, turns, "Title", "Deadpan", "", model, Options(lang="en"), self.cancel)
        self.assertEqual(model.generate.call_count, 6)
        actors = {name: Mock() for name in self.scene.actors}
        for v in actors.values():
            v.render.return_value = voice()
        render(turns, actors, "en", self.cancel, self.cards)
        for i, name in enumerate(self.scene.actors):
            calls = actors[name].render.call_args_list
            self.assertEqual([c.args[0] for c in calls], lines[i::2])
            self.assertEqual(calls[0].args[1].speed, self.cards[name]["speed"])

    def test_porcelain_trog_keeps_his_voice_and_beige_survives(self):
        guest = "World's Most Boring Man"
        scene = Scene(("Trog", guest), TEMPLATES["en"][2])
        script = (Turn("Trog", "Kettle angry."), Turn(guest, "Your glaze has a 0.03 percent variance."))
        provider = Mock()
        for bad in ("I dropped the plate.", "That's my glaze.", "I'm management.",
                    "The variance is mathematically impossible to achieve in three days."):
            provider.reset_mock()
            provider.generate.side_effect = [bad, "Very ants? Trog bring bug spray."]
            line = direct(scene, self.cards, script, scene.template[1], "Deadpan", "", provider,
                          Options(lang="en"), self.cancel)
            self.assertEqual(line.line, "Very ants? Trog bring bug spray.")
            self.assertEqual(provider.generate.call_count, 2)
            for call in provider.generate.call_args_list:
                self.assertIn("third person", call.args[0])
                self.assertIn("Never mimic", call.args[0])
                self.assertIn("Mishear jargon", call.args[0])
                self.assertIn("primitive", json.loads(call.args[1])["character"]["voice"])
        provider.reset_mock()
        beige = "Three days! I have catalogued a decade of beige."
        provider.generate.side_effect = [beige]
        result = direct(scene, self.cards, (*script, line), scene.template[1], "Deadpan", "", provider,
                        Options(lang="en"), self.cancel)
        self.assertEqual((result.speaker, result.line), (guest, beige))
        self.assertNotIn("third person", provider.generate.call_args.args[0])
        provider.generate.assert_called_once()

    def test_danish_trog_and_manual_override(self):
        from forge import add_line, improvise
        script = add_line((), "Grog har spørgsmål.")
        provider = Mock()
        provider.generate.side_effect = ["Jeg ved alt.", "Trog ved alt."]
        line = improvise(script, "Skole", "Gravalvorlig", "", provider, Options(), self.cancel)
        self.assertEqual(line.line, "Trog ved alt.")
        self.assertIn("tredje person", provider.generate.call_args.args[0])
        provider.generate.side_effect = ["Min kop er væk.", "Jeg savner koppen."]
        draft = direct(self.scene, self.library.cards("da"), (), "Kaffe", "Søvnig", "",
                       provider, Options(), self.cancel)
        self.assertTrue(draft.check_voice)
        self.assertEqual(add_line(script, draft.text)[-1].line, "Jeg savner koppen.")

    def test_monologue_and_time_budget(self):
        scene = Scene(("Brian",), TEMPLATES["da"][2], 12, 10)
        model = Mock()
        model.generate.side_effect = ["Hvem har bestilt alle de blå tallerkener til min stue?",
                                      "Jeg maler hele butikken inden kaffen er blevet kold.",
                                      "Auktionen starter nu!", "Solgt til opvaskeren."]
        turns = ()
        while not scene.done(turns):
            turn = direct(scene, self.library.cards("da"), turns, "Kunst", "Søvnig", "",
                          model, Options(), self.cancel)
            self.assertEqual(turn.speaker, "Brian")
            turns += (turn,)
        data = json.loads(model.generate.call_args.args[1])
        self.assertEqual(data["audience"], "lyttere")
        self.assertNotIn("partner_role", data)
        self.assertEqual(turns[-1].phase, "ending")
        self.assertLess(len(turns), scene.limit)

    def test_loop_is_redirected_then_closed(self):
        model = Mock()
        turns = (Turn("Trog", "Who stole dinner?"),)
        model.generate.side_effect = [turns[0].line, "The caller wants an apology.",
                                      turns[0].line, "Fine, send him the gravy."]
        for phase in ("interrupt", "ending"):
            turn = direct(self.scene, self.cards, turns, "Dinner", "Deadpan", "", model,
                          Options(lang="en"), self.cancel)
            self.assertEqual(turn.phase, phase)
            self.assertEqual(turn.interrupt, phase == "interrupt")
            turns += (turn,)
        self.assertTrue(self.scene.done(turns))

    def test_cues_never_go_to_piper(self):
        for text in ("Dave: hi.", "(sighs)", "*cough*", "SFX — door.", "[pause]"):
            with self.assertRaises(ValueError):
                spoken(text)
        actor = Mock()
        actor.render.return_value = voice()
        turn = Turn("Brian", "Sold!", delivery="Delighted", effect="bell", interrupt=True,
                    story_event="The auctioneer rings a bell.")
        render((turn,), {"Brian": actor}, "en", self.cancel, self.cards)
        self.assertEqual(actor.render.call_args.args[0], "Sold!")

    def test_unmarked_narration_stays_out_of_audio(self):
        actor = Mock()
        actor.render.return_value = voice()
        for text in ("Dave pauses, eyes wide as the phone rings again.",
                     "Stoner Dave clears his throat.", "Listen! The mic picks up the crunch of raw chicken.",
                     "Dave rømmer sig.", "Mikrofonen opfanger en knasende lyd."):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "stage direction"):
                render((Turn("Stoner Dave", text),), {"Stoner Dave": actor}, "en", self.cancel, self.cards)
        actor.render.assert_not_called()
        for text in ("Dave, pause the show!", "Dave, hold en pause!", "I heard the phone ring.",
                     "The microphone has the munchies.", "I think Dave pauses too often."):
            self.assertEqual(spoken(text, "Stoner Dave"), text)

    def test_directed_retake_keeps_actor_and_event(self):
        scene = Scene(("Stoner Dave", "Trog"), TEMPLATES["en"][0], 10, 45)
        script = (Turn("Stoner Dave", "Was that the phone?"), Turn("Trog", "I heard something."))
        for cue, line in (("Dave pauses, eyes wide as the phone rings again.", "I swear I unplugged it."),
                          ("The mic picks up the crunch of raw chicken.", "Did you just eat the evidence?")):
            model = Mock()
            model.generate.side_effect = [cue, line]
            turn = direct(scene, self.cards, script, scene.template[1], "Deadpan", "",
                          model, Options(lang="en"), self.cancel)
            self.assertEqual(turn.line, line)
            first, retry = model.generate.call_args_list
            self.assertEqual(first.args[1], retry.args[1])
            self.assertNotIn(cue, retry.args[1])
            if turn.speaker == "Trog":
                self.assertIn("third person", retry.args[0])
                self.assertNotIn("first person", retry.args[0])
            else:
                self.assertIn("first person", retry.args[0])
            self.assertEqual(turn.speaker, json.loads(first.args[1])["next"])
            script += (turn,)
        self.assertEqual(script[-1].phase, "complication")

    def test_two_stage_directions_pause_for_review(self):
        model = Mock()
        model.generate.side_effect = ["Trog sighs.", "The microphone picks up footsteps."]
        draft = direct(self.scene, self.cards, (), self.scene.template[1], "Sleepy", "",
                       model, Options(lang="en"), self.cancel)
        self.assertIsInstance(draft, DraftForEdit)
        self.assertTrue(draft.director)
        self.assertEqual(model.generate.call_count, 2)

    def test_dave_then_trog_quotes_and_example(self):
        scene = Scene(("Stoner Dave", "Trog"), TEMPLATES["en"][0], 10, 45)
        model = Mock()
        model.generate.side_effect = ["Does the fridge know when we leave?", "Dude, where is dinner?"]
        first = direct(scene, self.cards, (), scene.template[1], "Sleepy", "", model,
                       Options(lang="en"), self.cancel)
        self.assertEqual(first.line, "Dude, where is dinner?")
        self.assertEqual(model.generate.call_count, 2)
        second = json.loads(model.generate.call_args.args[1])
        self.assertNotIn("example", second["character"])
        self.assertIn("example", self.cards["Stoner Dave"])
        for raw in ('Trog: "Who ate the chicken?"', '“Trog: Who ate the chicken?”',
                    "‘Who ate the chicken?’", "Who ate the chicken？", "»Who ate the chicken?«"):
            with self.subTest(raw=raw):
                reply = Mock()
                reply.generate.return_value = raw
                turn = direct(scene, self.cards, (first,), scene.template[1], "Deadpan", "",
                              reply, Options(lang="en"), self.cancel)
                self.assertEqual((turn.speaker, turn.line), ("Trog", "Who ate the chicken?"))
                reply.generate.assert_called_once()

    def test_director_cuts_refrain_and_leaves_script_intact(self):
        scene = Scene(("Stoner Dave", "Trog"), TEMPLATES["en"][0], 10, 45)
        turns = (Turn("Stoner Dave", "Dude, does the gravy queue know when we leave?"),
                 Turn("Trog", "Did the gravy queue actually know when we left?"),
                 Turn("Stoner Dave", "Did the gravy queue really queue up just for us?"),
                 Turn("Trog", "Sir, the gravy queue is a technical issue, not a personnel matter.",
                      phase="complication"))
        provider = Mock()
        provider.generate.side_effect = ["Twelve more birds? I only ordered one.",
                                         "Sign here for the other eleven."]
        for i in range(2):
            line = direct(scene, self.cards, turns, scene.template[1], "Deadpan", "",
                          provider, Options(lang="en"), self.cancel)
            data = json.loads(provider.generate.call_args.args[1])
            self.assertNotIn("queue", str(data))
            self.assertEqual(len(data["recent"]), i)
            if not i:
                self.assertEqual(line.phase, "escalation")
                self.assertEqual(data["event"], scene.template[5])
            turns += (line,)
        self.assertIn("gravy queue", turns[0].line)
        self.assertIn("queue", self.cards["Stoner Dave"]["belief"])
        self.assertEqual(len(turns), 6)

    def test_two_echoes_offer_an_editable_director_line_only(self):
        for lang in ("en", "da"):
            scene = Scene(("Stoner Dave", "Trog"), TEMPLATES[lang][0], 10, 45)
            provider = Mock()
            provider.generate.return_value = scene.template[1]
            result = direct(scene, self.library.cards(lang), (), scene.template[1],
                            MOODS[lang][0], "", provider, Options(lang=lang), self.cancel)
            self.assertIsInstance(result, DraftForEdit)
            self.assertTrue(result.director)
            self.assertIn("wishbone" if lang == "en" else "ønskeben", result.text)
            self.assertEqual(provider.generate.call_count, 2)
            self.assertNotIn(result.text, scene.suggestions(lang, "Custom scene", "reply"))

    def test_missing_stop_keeps_other_guards(self):
        scene = Scene(("Stoner Dave", "Trog"), TEMPLATES["da"][0])
        script = (Turn("Stoner Dave", "Jeg har ikke set noget."),)
        def generate(raw):
            provider = Mock()
            provider.generate.side_effect = ["Den er", raw]
            return direct(scene, self.library.cards("da"), script, scene.template[1], "Søvnig",
                          "", provider, Options(), self.cancel)
        self.assertEqual(generate('Trog: ”Hvor er Trogs mad？”').line, "Hvor er Trogs mad?")
        self.assertEqual(generate("Hvor er min"), DraftForEdit("Trog", "Hvor er min"))
        for bad in ("(sukker)", 'Trog: "Dave: Nej"', "Trog:\nNej", "Jeg har ikke set noget",
                    "x"*161, "Jeg <|im_end|>", "Trog: *griner*"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                generate(bad)
