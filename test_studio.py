# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import threading
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from forge import Memory, episode
from casting import Scene, TEMPLATES
from characters import STARTERS
from studio import Studio
from test_forge import voice


@unittest.skipUnless(os.name == "nt" or os.getenv("DISPLAY"), "Requires a desktop")
class Window(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = tk.Tk()
        self.ui = Studio(self.root, Memory(Path(self.temp.name)/"test.sqlite"))
        self.addCleanup(self.ui.close)
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.root.update()

    def wait(self):
        deadline = time.monotonic() + 5
        while self.ui.pending and time.monotonic() < deadline:
            self.root.update()
            time.sleep(.025)
        self.assertFalse(self.errors)
        self.assertFalse(self.ui.pending)

    def test_scene_memory_is_shared_but_off_mic(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.paths.update(exe="fixture", model="fixture")
        for scene in (None, Scene(("Grog", "Trog"), TEMPLATES["en"][-1], 6, 90)):
            app.activate(scene)
            facts = "All three buckets are empty."
            with patch("studio.simpledialog.askstring", side_effect=[facts, None, "x"*161, ""]):
                app.facts_btn.invoke()
                app.facts_btn.invoke()
                app.facts_btn.invoke()
                self.assertEqual(app.facts, facts)
                app.topic.set("The lift stops.")
                with patch("studio.Llama.generate", return_value="Grog take stairs.") as model:
                    app.write_btn.invoke()
                    self.wait()
                    self.assertIn(facts, model.call_args.args[1])
                self.assertNotIn(facts, app.page.get("1.0", "end"))
                self.assertEqual(app.turns[-1].line, "Grog take stairs.")
                app.facts_btn.invoke()
                self.assertFalse(app.facts)
            with patch("studio.simpledialog.askstring", return_value=facts):
                app.facts_btn.invoke()
            app.reset()
            self.assertFalse(app.facts)

    def test_director_and_cast_window_agree_on_new_topic(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.activate(Scene(("World's Most Boring Man", "Tin Foil DJ"), TEMPLATES["en"][3]))
        app.topic.set("the problem with microwaves")
        self.assertEqual(app.show.get(), "Custom")
        app.reset()
        self.assertEqual(app.show.get(), "Dead air")
        panel = app.casting()
        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)
        fields = [w for w in widgets(panel) if w.winfo_class() == "Entry"]
        fields[1].delete(0, "end")
        fields[1].insert(0, "Time the microwave.")
        fields[0].delete(0, "end")
        fields[0].insert(0, "the problem with microwaves")
        self.assertFalse(any("sponsor" in w.get().lower() for w in fields))
        next(w for w in widgets(panel) if w.winfo_class() == "Button"
             and w.cget("text") == "Start scene").invoke()
        self.assertEqual(app.scene.template[:3], ("Custom", "the problem with microwaves", "Time the microwave."))
        self.assertFalse(self.errors)

    def test_interview(self):
        app = self.ui
        self.assertIn("Killing", app.page.get("1.0", "end"))
        app.language.current(1)
        app.change_language()
        self.assertIn("Kitten", app.page.get("1.0", "end"))
        app.show.current(3)
        app.change_show()
        self.assertEqual(len(app.turns), 0)
        app.topic.set("Night shift")
        app.input.set("Grog need nap.")
        app.add_btn.invoke()
        self.assertEqual(app.turns[0].speaker, "Grog")
        app.notes["Trog"].set("Bed broken.")
        app.save("Trog")
        app.paths.update(exe="fixture", model="fixture")
        with patch("studio.Llama.generate", return_value="Trog order new bed.") as model:
            app.write_btn.invoke()
            self.wait()
            self.assertIn("Bed broken.", model.call_args.args[1])
        self.assertEqual(app.turns[-1].speaker, "Trog")
        self.assertIsNone(app.clip)
        app.paths["Grog"] = "fixture"
        with patch("studio.Piper.render", return_value=voice()) as synth:
            app.render_btn.invoke()
            self.wait()
            self.assertEqual(synth.call_count, 2)
        self.assertTrue(app.clip)
        self.assertFalse(app.playing)
        self.assertEqual(str(app.play_btn["state"]), "normal")
        app.undo_btn.invoke()
        self.assertFalse(app.clip)
        app.save("Trog", True)
        self.assertFalse(app.memory.read("en", "Trog"))
        app.language.current(0)
        app.change_language()
        self.assertEqual(app.paths["Grog"], "")
        self.assertFalse(self.errors)

    @unittest.skipUnless(os.name == "nt", "Windows playback")
    def test_long_take_and_tail(self):
        app = self.ui
        app.paths["Grog"] = "fixture"
        app.refresh(episode("da", 0) * 2)
        app.input.set("Grog fortsætter.")
        app.add_btn.invoke()
        self.assertEqual(len(app.turns), 13)
        self.assertEqual(str(app.write_btn["state"]), "normal")
        self.assertIn("Grog fortsætter.", app.page.get("1.0", "end"))
        with patch("studio.Piper.render", return_value=voice()) as synth, \
                patch.object(app, "start_sound", return_value=True) as play:
            app.speak()
            self.wait()
            self.assertEqual(synth.call_count, 6)
            self.assertFalse(app.listening)
            app.listen()
            self.wait()
            for end in (6, 12, 13):
                self.assertEqual(app.offset, end)
                self.assertTrue(app.listening)
                app.until = 0
                self.root.after_cancel(app.timer)
                app.tick()
                self.wait()
            self.assertFalse(app.listening)
            self.assertEqual(play.call_count, 3)
            self.assertEqual([x.args[0] for x in synth.call_args_list],
                             [t.line for t in app.turns])
            app.listen()
            app.scope.set("Last 2 lines")
            app.scope.event_generate("<<ComboboxSelected>>")
            self.root.update()
            self.assertFalse(app.listening)
            self.assertIsNone(app.clip)
            self.assertIsNone(app.buffered)
            synth.reset_mock()
            app.speak()
            self.wait()
            self.assertEqual([x.args[0] for x in synth.call_args_list],
                             [t.line for t in app.turns[-2:]])
            app.listen()
            app.stop_btn.invoke()
            self.assertFalse(app.listening)
            self.assertIsNone(app.pending)
            self.assertFalse(self.errors)

    def test_leg_day_recovery(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.show.current(2)
        app.change_show()
        app.moods["Grog"].set("Suspicious")
        app.moods["Trog"].set("Sleepy")
        app.input.set("Grog, why are we still here?")
        app.add_btn.invoke()
        app.paths.update(exe="fixture", model="fixture")
        before = app.turns
        with patch("studio.Llama.generate", side_effect=["", "x"*161]) as provider:
            app.write_btn.invoke()
            self.wait()
            self.assertEqual(provider.call_count, 2)
        self.assertEqual(app.turns, before)
        self.assertIn("Trog", app.status.get())
        self.assertIn("over 160 characters", app.status.get())
        self.assertEqual(str(app.write_btn["state"]), "normal")
        with patch("studio.Llama.generate", side_effect=["Trog:", "Because floor has keys."]):
            app.write_btn.invoke()
            self.wait()
        self.assertEqual(len(app.turns), 8)
        self.assertEqual(app.turns[-1].speaker, "Trog")
        self.assertEqual(app.turns[-1].line, "Because floor has keys.")
        self.assertFalse(app.clip)
        self.assertFalse(app.listening)

    def test_double_echo_keeps_script_editable(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.show.current(2)
        app.change_show()
        app.paths.update(exe="fixture", model="fixture")
        before = app.turns
        with patch("studio.Llama.generate", return_value=before[-1].line) as provider:
            app.write_btn.invoke()
            self.wait()
            self.assertEqual(provider.call_count, 2)
        self.assertIn("Change the situation", app.status.get())
        self.assertEqual(app.turns, before)
        self.assertIsNone(app.clip)
        self.assertEqual(str(app.write_btn["state"]), "normal")
        app.topic.set("Surprise inspection")
        with patch("studio.Llama.generate", return_value="Hide the exercise bike."):
            app.write_btn.invoke()
            self.wait()
        self.assertEqual(app.turns[:-1], before)
        self.assertEqual(app.turns[-1].line, "Hide the exercise bike.")

    def test_cast_and_finish_then_review(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        panel = app.casting()
        self.root.update()
        def all_widgets(widget):
            for child in widget.winfo_children():
                yield child
                yield from all_widgets(child)
        def click(title):
            next(w for w in all_widgets(panel) if w.winfo_class() == "Button"
                 and w.cget("text") == title).invoke()
            self.root.update()
        click("New character")
        editor = next(w for w in panel.winfo_children() if w.winfo_class() == "Toplevel")
        next(w for w in all_widgets(editor) if w.winfo_class() == "Entry").insert(0, "Rita")
        for field in (w for w in all_widgets(editor) if w.winfo_class() == "Text"):
            field.insert("1.0", "Card field " + field.winfo_name())
        click("Save locally")
        self.assertIn("Rita", app.library.cards("en"))
        boxes = [w for w in all_widgets(panel) if w.winfo_class() == "TCombobox"]
        boxes[1].set("Stoner Dave")
        boxes[3].set("4")
        click("Start scene")
        self.assertEqual(app.actors, ("Rita", "Stoner Dave"))
        self.assertTrue(app.run_btn.winfo_ismapped())
        self.assertGreaterEqual(app.run_btn.winfo_width(), app.run_btn.winfo_reqwidth())
        app.paths.update(exe="fixture", model="fixture", Rita="voice")
        with patch("studio.Llama.generate", side_effect=["Who ordered chicken?", "Dude, that was the microphone.",
                                                        "Twelve whole birds?", "You said surround sound."]), \
             patch("studio.Piper.render", return_value=voice()) as synth:
            app.run_btn.invoke()
            self.wait()
            self.assertEqual(len(app.turns), 4, app.status.get())
            self.assertEqual(app.turns[-1].phase, "ending")
            self.assertEqual(str(app.write_btn["state"]), "disabled")
            synth.assert_not_called()
            app.render_btn.invoke()
            self.wait()
            self.assertEqual(synth.call_count, 4)
            self.assertTrue(app.clip)
            with patch("studio.simpledialog.askstring", return_value="Who paid for dinner?"):
                app.edit_turn(type("Click", (), {"x": 1, "y": 1})())
            self.assertEqual(app.turns[0].line, "Who paid for dinner?")
            self.assertFalse(app.clip)
        app.undo()
        self.assertEqual(str(app.write_btn["state"]), "normal")
        app.activate(Scene(("Brian",), TEMPLATES["en"][2]))
        app.input.set("Solo.")
        app.add()
        app.input.set("Still solo.")
        app.add()
        self.assertEqual([t.speaker for t in app.turns], ["Brian", "Brian"])
        app.activate(None)
        self.assertEqual(app.turns, episode("en", 0))

    def test_profile_is_read_only_and_returns_to_studio(self):
        sheet = self.ui.profile("Grog")
        self.root.update()
        self.assertEqual(sheet.actor.get(), "Grog")
        tabs = next(w for w in sheet.winfo_children() if w.winfo_class() == "TNotebook")
        self.assertEqual(len(tabs.tabs()), 3)
        bio = tabs.winfo_children()[0].nametowidget("bio")
        self.assertEqual(str(bio["state"]), "disabled")
        sheet.destroy()
        self.assertIsNone(self.root.grab_current())
        self.assertFalse(self.errors)

    def test_radio_host_and_generated_sheet_require_review(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.paths.update(exe="fixture", model="fixture")
        panel = app.casting()
        self.root.update()

        def find(parent, kind, text=None):
            return next(w for w in parent.winfo_children() if w.winfo_class() == kind
                        and (text is None or w.cget("text") == text))

        menu_button = next(w for row in panel.winfo_children() for w in row.winfo_children()
                           if w.winfo_class() == "Menubutton")
        find(menu_button, "Menu").invoke(0)
        editor = find(panel, "Toplevel")
        self.assertNotIn("Unit 9001", app.library.cards("en"))
        find(editor, "Button", "Save locally").invoke()
        self.assertIn("Unit 9001", app.library.cards("en"))
        self.assertEqual(self.root.grab_current(), panel)
        before = app.turns
        find(menu_button.master, "Button", "Generate…").invoke()
        generator = find(panel, "Toplevel")
        find(generator, "Text").insert("1.0", "A sleepy host.")
        raw = json.dumps(dict(name="Rita", **STARTERS["Nova Vale"]["en"]))
        with patch("studio.Llama.generate_card", return_value=raw), patch("studio.Piper.render") as voice:
            find(generator, "Button", "Generate draft").invoke()
            deadline = time.monotonic() + 4
            while generator.winfo_exists() and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.025)
            self.assertFalse(generator.winfo_exists(), self.errors)
            editor = find(panel, "Toplevel")
            self.assertNotIn("Rita", app.library.cards("en"))
            pages = find(editor, "TNotebook").winfo_children()
            logic = pages[1].nametowidget("logic")
            logic.delete("1.0", "end")
            logic.insert("1.0", "Trust the owl.")
            find(editor, "Button", "Save locally").invoke()
            self.assertEqual(app.library.cards("en")["Rita"]["logic"], "Trust the owl.")
            self.assertNotIn("Rita", app.library.cards("da"))
            self.assertEqual(before, app.turns)
            self.assertFalse(self.errors)
            voice.assert_not_called()
        panel.destroy()

    def test_cancel_character_generator_stops_worker(self):
        app = self.ui
        app.paths.update(exe="fixture", model="fixture")
        panel = app.casting()
        results, started, stopped = [], threading.Event(), threading.Event()
        generator = app.generator(panel, lambda *args: results.append(args))
        def waiting(system, prompt, options, cancel):
            started.set()
            if cancel.wait(3):
                stopped.set()
            return "{}"
        with patch("studio.Llama.generate_card", side_effect=waiting):
            next(w for w in generator.winfo_children() if w.winfo_class() == "Text").insert("1.0", "Natvært")
            next(w for w in generator.winfo_children() if w.winfo_class() == "Button"
                 and w.cget("text") == "Generate draft").invoke()
            self.assertTrue(started.wait(1))
            generator.destroy()
            self.assertTrue(stopped.wait(1))
            self.root.update()
        self.assertFalse(results)
        self.assertFalse(app.library.path.exists())
        self.assertFalse(self.errors)
        panel.destroy()

    def test_missing_chicken_line_two(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.activate(Scene(("Stoner Dave", "Trog"), TEMPLATES["en"][0], 10, 45))
        app.paths.update(exe="fixture", model="fixture", Trog="voice")
        app.input.set("Does the fridge know when we leave?")
        app.add()
        first = app.turns
        with patch("studio.Llama.generate", return_value='Trog: "What about the chicken?"'):
            app.write_btn.invoke()
            self.wait()
        self.assertEqual(app.turns[-1].line, "What about the chicken?")
        app.undo()
        with patch("studio.Llama.generate", return_value="I found the") as model, \
             patch("studio.Piper.render") as voice_provider:
            app.run_btn.invoke()
            self.wait()
            self.assertEqual(model.call_count, 2)
            self.assertFalse(app.continuous)
            self.assertEqual(app.input.get(), "I found the")
            self.assertEqual(app.turns, first)
            self.assertFalse(app.approved)
            voice_provider.assert_not_called()
        app.input.set("I found the receipt.")
        app.add_btn.invoke()
        self.assertEqual(app.turns[-1].speaker, "Trog")
        self.assertEqual(app.turns[-1].line, "I found the receipt.")
        with patch("studio.Llama.generate", return_value="Have you seen"):
            app.write_btn.invoke()
            app.input.set("Keep my own line.")
            self.wait()
        self.assertEqual(app.input.get(), "Keep my own line.")
        self.assertEqual(len(app.turns), 2)

    def test_director_suggestion_requires_add_and_approval(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.activate(Scene(("Stoner Dave", "Trog"), TEMPLATES["en"][0], 10, 45))
        app.paths.update(exe="fixture", model="fixture", Trog="voice")
        for text in ("Dude, the gravy queue.", "Who started the gravy queue?",
                     "I just joined the gravy queue.", "The gravy queue is a technical matter."):
            app.input.set(text)
            app.add()
        before = app.turns
        with patch("studio.Llama.generate", return_value=before[0].line) as model, \
             patch("studio.Piper.render") as synth:
            app.run_btn.invoke()
            self.wait()
            self.assertEqual(model.call_count, 2)
            self.assertIn("director suggestion", app.status.get())
            self.assertIn("wishbone", app.input.get())
            self.assertFalse(app.continuous)
            self.assertEqual(app.turns, before)
            self.assertFalse(app.approved)
            app.input.set("Dude, that wishbone is evidence.")
            app.add_btn.invoke()
            self.assertEqual(app.turns[-1].speaker, "Stoner Dave")
            self.assertEqual(app.turns[-1].line, "Dude, that wishbone is evidence.")
            synth.assert_not_called()

    def test_trog_voice_retake_pauses_without_overwriting_script(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        app.activate(Scene(("Trog", "World's Most Boring Man"), TEMPLATES["en"][2]))
        app.paths.update(exe="fixture", model="fixture")
        with patch("studio.Llama.generate", side_effect=["I prefer beige.", "My plate broke."]) as provider:
            app.run_btn.invoke()
            self.wait()
            self.assertEqual(provider.call_count, 2)
        self.assertEqual(app.turns, ())
        self.assertIn("self-reference", app.status.get())
        self.assertFalse(app.continuous)
        self.assertEqual(app.input.get(), "My plate broke.")
        app.input.set("Trog made two plates.")
        app.add_btn.invoke()
        self.assertEqual(app.turns[-1].line, "Trog made two plates.")

    def test_pair_editor_directions_cancel_recall_and_solo(self):
        app = self.ui
        app.language.current(1)
        app.change_language()
        cast = ("Trog", "Stoner Dave")
        app.activate(Scene(cast, TEMPLATES["en"][0]))
        editor = app.edit_pair()
        self.root.update()
        ratings, events, _ = editor.fields["Trog"]
        ratings[1].current(3)
        events[0].set("Dave ate the chicken.")
        editor.fields[cast[1]][1][0].set("Trog loves sharing.")
        events[1].set("x" * 121)
        editor.save()
        self.assertIn("120", editor.hint["text"])
        self.assertFalse(app.relationships.path.exists())
        events[1].set("")
        editor.save()
        self.assertFalse(editor.win.winfo_exists())
        app.activate(Scene(cast[::-1], TEMPLATES["en"][3]))
        editor = app.edit_pair()
        self.assertEqual(editor.fields["Trog"][0][1].current(), 3)
        editor.reset("Trog")
        editor.win.destroy()
        app.paths.update(exe="fixture", model="fixture")
        with patch("studio.Llama.generate", side_effect=["Dude, turn on the light.", "Trog lost switch."]) as model:
            for name in cast[::-1]:
                app.write_btn.invoke()
                self.wait()
                prompt = model.call_args.args[1]
                self.assertIn(app.pair[name].events[0], prompt)
                self.assertNotIn(app.pair[next(n for n in cast if n != name)].events[0], prompt)
        before = app.turns
        editor = app.edit_pair()
        editor.reset("Trog")
        editor.fields[cast[1]][2].set(True)
        editor.save()
        self.assertTrue(app.pair["Trog"].empty)
        self.assertTrue(app.pair[cast[1]].paused)
        self.assertEqual(before, app.turns)
        app.activate(Scene(("Trog",), TEMPLATES["en"][0]))
        self.assertEqual(app.pair, {})
        self.assertEqual(str(app.pair_btn["state"]), "disabled")
        self.assertFalse(self.errors)

    def test_unavailable_pair_storage_keeps_editor_usable(self):
        app = self.ui
        app.relationships.path.write_bytes(b"damaged")
        app.activate(None)
        self.assertEqual(app.pair, {})
        self.assertIn("unavailable", app.status.get())
        self.assertIsNone(app.edit_pair())
        app.input.set("Grog har kaffe.")
        app.add()
        self.assertEqual(app.turns[-1].line, "Grog har kaffe.")

    def test_voice_lab_isolated_and_manual(self):
        app = self.ui
        app.paths["Grog"] = "previous"
        app.notes["Grog"].set("Private note")
        previous = (app.turns, dict(app.paths), app.approved, app.clip)
        lab = app.audition()
        self.addCleanup(lab.close)
        self.root.update()

        def finish():
            deadline = time.monotonic() + 5
            while lab.pending and time.monotonic() < deadline:
                self.root.update()
                time.sleep(.025)
            self.assertFalse(lab.pending)
            self.assertFalse(self.errors)

        wav = Path(self.temp.name) / "reference.wav"
        wav.write_bytes(voice(24000))
        with patch("studio.Piper.render", return_value=voice()) as synth, \
                patch.object(app, "start_sound", return_value=True) as play:
            with patch("studio.filedialog.askopenfilename", return_value=str(wav)):
                lab.load()
                finish()
            synth.assert_not_called()
            self.assertEqual(list(lab.takes), ["B"])
            lab.speak()
            finish()
            self.assertEqual(synth.call_count, 6)
            play.assert_not_called()
            if os.name == "nt":
                for key in ("B", "A", "B"):
                    lab.listen[key].invoke()
                    play.assert_called_with(lab.takes[key])
            with patch("studio.filedialog.asksaveasfilename", return_value=str(wav)):
                lab.save_btn.invoke()
                self.assertIn("already exists", lab.status.get())
                self.assertEqual(wav.read_bytes(), voice(24000))
            with patch("studio.filedialog.askopenfilename", return_value="new"):
                lab.choose(0)
            self.assertNotIn("A", lab.takes)
            self.assertIn("B", lab.takes)
        self.assertEqual(previous, (app.turns, app.paths, app.approved, app.clip))
        self.assertEqual(app.notes["Grog"].get(), "Private note")
        self.assertFalse(self.errors)

    def test_controls_fit(self):
        app = self.ui
        for widget in (app.stop_btn, app.voices["Grog"], app.voices["Trog"], app.play_btn):
            self.assertTrue(widget.winfo_ismapped())
            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())
        print("Studio geometry", self.root.winfo_width(), self.root.winfo_height())
        app.setup()
        self.root.update()
        self.assertIsInstance(self.root.grab_current(), tk.Toplevel)
        self.root.grab_current().destroy()
        self.assertFalse(self.errors)


@unittest.skipUnless(os.name == "nt", "Windows launcher")
class Launcher(unittest.TestCase):
    def test_launch(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)/"Player (19)"
            app = base/"EggyAI"
            app.mkdir(parents=True)
            shutil.copyfile("Start-EggyAI.cmd", app/"Start-EggyAI.cmd")
            (app/"studio.py").write_text("import sys\nprint(sys.prefix)\n", encoding="utf-8")

            def launch():
                return subprocess.run([os.environ["COMSPEC"], "/d", "/c", r"EggyAI\Start-EggyAI.cmd"],
                                      cwd=base, input=b"\n", capture_output=True, timeout=15)

            self.assertEqual(launch().returncode, 1)
            for folder in (base, app):
                venv = folder/".venv"
                subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
                result = launch()
                self.assertEqual(result.returncode, 0)
                self.assertTrue(Path(result.stdout.decode("utf-8").strip()).samefile(venv))
