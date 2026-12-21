# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from forge import Memory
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
