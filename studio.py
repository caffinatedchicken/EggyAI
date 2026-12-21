# SPDX-License-Identifier: GPL-3.0-or-later
"""EggyAI Character Forge. Manual standalone preview, no player controls."""
import ctypes
import io
import time
import wave
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from forge import (AUDIO_BATCH, CAST, MOODS, SCOPES, SHOWS, TWINS, Memory, add_line,
                   episode, improvise, next_actor, render, selection)
from jobs import Jobs
from providers import Llama, Options, Piper

INK, PANEL, FIELD = "#14131c", "#201e2b", "#302d40"
TEXT, DIM, GOLD, MINT = "#faf6f0", "#bcb7cc", "#ffcb83", "#73e2c6"
COLORS = dict(zip(TWINS, (GOLD, MINT)))
FONT = "Segoe UI"


def label(parent, text="", color=TEXT, size=10, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=(FONT, size, "bold" if bold else "normal"), **kw)


def button(parent, text, action, color=FIELD):
    return tk.Button(parent, text=text, command=action, bg=color,
                     fg=TEXT if color == FIELD else INK, padx=10, pady=6,
                     activebackground="#e2dbf3", activeforeground=INK,
                     disabledforeground="#858095", bd=0, highlightthickness=0,
                     cursor="hand2", font=(FONT, 10, "bold"))


def entry(parent, var):
    return tk.Entry(parent, textvariable=var, font=(FONT, 11), width=12, relief="flat",
                    bg=FIELD, fg=TEXT, insertbackground=TEXT, highlightthickness=1,
                    highlightbackground=FIELD, highlightcolor=MINT)


def combo(parent, values, callback, width=16):
    box = ttk.Combobox(parent, values=values, width=width, state="readonly", font=(FONT, 10))
    box.current(0)
    box.bind("<<ComboboxSelected>>", callback)
    return box


class Studio:
    def __init__(self, root, memory=None):
        self.root = root
        self.jobs = Jobs()
        self.pending = self.clip = self.playing = None
        self.approved = ()
        self.buffered = None
        self.listening = False
        self.offset = 0
        self.lang = "da"
        self.index = 0
        self.turns = ()
        self.memory = memory or Memory(Path(os.environ.get("LOCALAPPDATA", Path.home())) /
                                       "EggyAI" / "notes.sqlite")
        self.paths = {key: "" for key in ("exe", "model", *TWINS)}
        self.notes, self.moods, self.voices = {}, {}, {}
        self.topic, self.input = tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar()
        root.title("EggyAI   /   Character Forge")
        root.configure(bg=INK)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TCombobox", padding=5, bordercolor=FIELD, arrowcolor=GOLD,
                        background=FIELD, foreground=TEXT, fieldbackground=FIELD)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        top = tk.Frame(root, bg=INK)
        top.pack(fill="x", padx=20, pady=12)
        label(top, "EGGY AI    /    CHARACTER FORGE", MINT, 10, True).pack(side="left")
        self.language = combo(top, ("Dansk", "English"), self.change_language, 9)
        self.language.pack(side="right")
        button(top, "Local setup", self.setup).pack(side="right", padx=12)
        main = tk.Frame(root, bg=INK)
        main.pack(fill="both", expand=True, padx=20)
        right = tk.Frame(main, bg=INK)
        right.pack(side="right", fill="y", padx=(14, 0))
        left = tk.Frame(main, bg=PANEL, padx=16, pady=12)
        left.pack(fill="both", expand=True)
        label(left, "BAWK FM    /    STUDIO 01", GOLD, 9, True).pack(fill="x")
        label(left, "The Meathead Hour", TEXT, 20, True).pack(fill="x", pady=(1, 8))
        bar = tk.Frame(left, bg=PANEL)
        bar.pack(fill="x")
        self.show = combo(bar, self.titles(), self.change_show, 22)
        self.show.pack(side="left", fill="x", expand=True)
        button(bar, "Reset scene", self.reset).pack(side="right", padx=(8, 0))
        label(left, "Situation for the next AI line", DIM, 9).pack(fill="x", pady=(9, 3))
        entry(left, self.topic).pack(fill="x", ipady=4)
        script = tk.Frame(left, bg=INK)
        script.pack(fill="both", expand=True, pady=10)
        self.page = tk.Text(script, width=47, height=10, wrap="word", padx=12, pady=10,
                            bg=INK, fg=TEXT, font=(FONT, 11), relief="flat", state="disabled")
        scroll = ttk.Scrollbar(script, command=self.page.yview)
        scroll.pack(side="right", fill="y")
        self.page.configure(yscrollcommand=scroll.set)
        self.page.pack(fill="both", expand=True)
        for name in TWINS:
            self.page.tag_configure(name, foreground=COLORS[name], font=(FONT, 10, "bold"))
        self.page.tag_configure("line", spacing3=8)
        self.next = label(left, "", MINT, 10, True)
        self.next.pack(fill="x", pady=(0, 4))
        row = tk.Frame(left, bg=PANEL)
        row.pack(fill="x")
        field = entry(row, self.input)
        field.pack(side="left", fill="x", expand=True, ipady=5)
        field.bind("<Return>", self.add)
        self.add_btn = button(row, "Add line", self.add)
        self.add_btn.pack(side="left", padx=(8, 0))
        self.undo_btn = button(row, "Undo", self.undo)
        self.undo_btn.pack(side="left", padx=(6, 0))
        audio = tk.Frame(left, bg=PANEL)
        audio.pack(fill="x", pady=(10, 0))
        label(audio, "Listen to", DIM).pack(side="left")
        self.scope = combo(audio, tuple(SCOPES), self.invalidate, 20)
        self.scope.pack(side="left", padx=10)
        self.range = label(audio, color=MINT, size=9)
        self.range.pack(side="right")
        controls = tk.Frame(left, bg=PANEL)
        controls.pack(fill="x", pady=(12, 0))
        for key, title, action, color in (
                ("write_btn", "AI reply", self.write, GOLD),
                ("render_btn", "Approve + render", self.speak, MINT),
                ("play_btn", "Listen", self.listen, FIELD),
                ("stop_btn", "Stop", self.stop, FIELD)):
            btn = button(controls, title, action, color)
            btn.pack(side="left", padx=(0, 6))
            setattr(self, key, btn)
        self.cards = {}
        for name in TWINS:
            self.card(right, name)
        label(root, color=DIM, textvariable=self.status, size=10,
              wraplength=830, justify="left").pack(fill="x", padx=20, pady=10)
        self.topic.trace_add("write", self.invalidate)
        self.load_scene()
        self.load_cards()
        self.tick()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())

    def titles(self):
        return [s["title"] for s in SHOWS[self.lang]]

    def card(self, parent, name):
        box = tk.Frame(parent, bg=PANEL, padx=14, pady=12)
        box.pack(fill="both", expand=True, pady=(0, 10 if name == "Grog" else 0))
        head = tk.Frame(box, bg=PANEL)
        head.pack(fill="x")
        label(head, name, COLORS[name], 16, True).pack(side="left")
        button(head, "Profile", lambda: self.profile(name)).pack(side="right")
        self.cards[name] = label(box, color=TEXT, wraplength=280, justify="left")
        self.cards[name].pack(fill="x", pady=(5, 9))
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill="x")
        label(row, "AI mood", DIM).pack(side="left")
        self.moods[name] = combo(row, MOODS[self.lang], self.invalidate, 15)
        self.moods[name].pack(side="right")
        label(box, "Memory note   ·   local to this language", DIM, 9).pack(fill="x", pady=(10, 4))
        self.notes[name] = tk.StringVar()
        entry(box, self.notes[name]).pack(fill="x", ipady=4)
        self.notes[name].trace_add("write", self.invalidate)
        actions = tk.Frame(box, bg=PANEL)
        actions.pack(fill="x", pady=(8, 0))
        button(actions, "Remember", lambda: self.save(name)).pack(side="left")
        button(actions, "Forget", lambda: self.save(name, True)).pack(side="left", padx=6)
        self.voices[name] = button(actions, "Voice…", lambda: self.pick(name, "onnx"))
        self.voices[name].pack(side="right")

    def profile(self, name):
        card = CAST[name][self.lang]
        messagebox.showinfo(card["role"], "\n\n".join(card[k] for k in ("bio", "voice", "belief", "example")),
                            parent=self.root)

    def save(self, name, forget=False):
        value = "" if forget else self.notes[name].get()
        try:
            self.memory.save(self.lang, name, value)
            self.notes[name].set(self.memory.read(self.lang, name))
            self.status.set(name + (" · saved locally" if value.strip() else " · note cleared"))
        except (sqlite3.Error, OSError, ValueError):
            self.status.set("Could not save. Check local storage and use plain text up to 240 characters.")

    def load_cards(self):
        for i, name in enumerate(TWINS):
            self.cards[name].configure(text=CAST[name][self.lang]["belief"])
            self.moods[name].configure(values=MOODS[self.lang])
            self.moods[name].current(4 if i == 0 else 0)
            try:
                self.notes[name].set(self.memory.read(self.lang, name))
            except (sqlite3.Error, OSError, ValueError):
                self.notes[name].set("")
                self.status.set("Local notes unavailable. You can still play a scene.")

    def pick(self, key, ext, parent=None):
        path = filedialog.askopenfilename(parent=parent or self.root, title="Trusted local files only",
                                          filetypes=[(ext.upper(), "*." + ext)])
        if path:
            self.invalidate()
            self.paths[key] = path
            if key in TWINS:
                self.voices[key].configure(text="Voice ✓", fg=MINT)
            self.status.set("Selected " + Path(path).name + " for this session.")

    def setup(self):
        self.invalidate()
        panel = tk.Toplevel(self.root, bg=PANEL, padx=18, pady=16)
        panel.title("Local setup")
        panel.transient(self.root)
        panel.grab_set()
        try:
            piper = version("piper-tts")
        except PackageNotFoundError:
            piper = "not installed"
        runtime = "venv" if sys.prefix != sys.base_prefix else "system"
        label(panel, f"Python {sys.version_info.major}.{sys.version_info.minor} ({runtime})    ·    Piper {piper}",
              MINT, 11, True).pack(fill="x")
        for key, title, ext in (("exe", "AI   ·   llama-completion", "exe"), ("model", "AI   ·   Qwen", "gguf"),
                                ("Grog", "Grog   ·   Piper", "onnx"), ("Trog", "Trog   ·   Piper", "onnx")):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", pady=6)
            label(row, title, width=22).pack(side="left")
            value = label(row, Path(self.paths[key]).name or "Optional", DIM, width=32)
            value.pack(side="left")
            def browse(k=key, e=ext, display=value):
                self.pick(k, e, panel)
                display.configure(text=Path(self.paths[k]).name or "Optional")
            button(row, "Browse…", browse).pack(side="right")
        label(panel, "Choose one voice for both twins or two matching voices. Review text before rendering.\n"
              "Trusted local providers only. Paths last until exit. No auto-downloads.", DIM, 10,
              justify="left").pack(fill="x", pady=8)
        button(panel, "Done", panel.destroy, MINT).pack(anchor="e")

    def change_language(self, event=None):
        self.lang = ("da", "en")[self.language.current()]
        self.show.configure(values=self.titles())
        self.show.current(self.index)
        for name in TWINS:
            self.paths[name] = ""
            self.voices[name].configure(text="Voice…", fg=TEXT)
        self.load_scene()
        self.load_cards()

    def change_show(self, event=None):
        self.index = self.show.current()
        self.load_scene()

    def reset(self):
        self.load_scene()

    def load_scene(self):
        self.topic.set(self.titles()[self.index])
        self.input.set("")
        self.refresh(episode(self.lang, self.index))
        self.status.set("Review the script. Pick a Piper voice for speech or open Local setup for AI.")

    def refresh(self, turns):
        self.invalidate()
        append = len(turns) == len(self.turns) + 1 and turns[:-1] == self.turns
        self.turns = turns
        self.page.configure(state="normal")
        if not append:
            self.page.delete("1.0", "end")
        for turn in (turns[-1:] if append else turns):
            self.page.insert("end", turn.speaker.upper() + "   ", turn.speaker)
            self.page.insert("end", turn.line + "\n", "line")
        self.page.configure(state="disabled")
        self.page.see("end")
        name = next_actor(turns)
        self.next.configure(text=f"{name}   /   Type a line or choose AI reply", fg=COLORS[name])
        self.buttons()

    def add(self, event=None):
        if self.pending or self.listening:
            return
        try:
            self.refresh(add_line(self.turns, self.input.get()))
            self.input.set("")
            self.status.set("Line added. Review before rendering.")
        except ValueError:
            self.status.set("Use one plain line up to 160 characters.")

    def undo(self):
        if self.turns:
            self.refresh(self.turns[:-1])
            self.status.set("Last line removed.")

    def buttons(self):
        ready = not self.pending and not self.listening
        count = len(self.turns)
        first = count - len(selection(self.turns, self.scope.get())) + 1
        self.range.configure(text=f"Lines {first}–{count} of {count}" if count else "No lines")
        for btn, active in ((self.add_btn, ready), (self.write_btn, ready),
                            (self.undo_btn, ready and self.turns), (self.render_btn, ready and self.turns),
                            (self.play_btn, ready and self.clip), (self.stop_btn, not ready)):
            btn.configure(state="normal" if active else "disabled")

    def write(self):
        if self.input.get().strip():
            self.status.set("Add or clear your typed line before asking for a reply.")
            return
        if not self.paths["exe"] or not self.paths["model"]:
            self.status.set("Choose llama-completion and a GGUF under Local setup first.")
            return
        self.invalidate()
        script = self.turns
        actor = next_actor(script)
        mood, note, topic = self.moods[actor].get(), self.notes[actor].get(), self.topic.get()
        model = Llama(self.paths["exe"], self.paths["model"])
        options = Options(lang=self.lang, seed=secrets.randbelow(2**30))
        self.pending = "text"
        self.status.set(f"{actor} is improvising locally…")
        self.jobs.submit(lambda cancel: improvise(script, topic, mood, note, model, options, cancel))
        self.buttons()

    def speak(self):
        path = self.paths["Grog"] or self.paths["Trog"]
        if not path:
            self.status.set("Choose a local Piper voice with Voice… on either character.")
            return
        self.invalidate()
        self.approved = selection(self.turns, self.scope.get())
        self.speakers = {name: Piper(self.paths[name] or path) for name in TWINS}
        self.batch(0)
        self.status.set(f"Preparing {min(AUDIO_BATCH, len(self.approved))} of {len(self.approved)} lines locally…")
        self.buttons()

    def batch(self, start):
        lines = self.approved[start:start+AUDIO_BATCH]
        lang, speakers = self.lang, self.speakers
        self.pending = "audio" if start == 0 else "next"
        self.jobs.submit(lambda cancel: render(lines, speakers, lang, cancel))

    def listen(self):
        if not self.clip or self.pending or self.listening:
            return
        if os.name != "nt":
            self.status.set("Audio preview requires Windows and a rendered clip.")
            return
        self.offset = 0
        self.listening = True
        self.play_batch(self.clip)

    def play_batch(self, clip):
        if not self.start_sound(clip):
            self.stop()
            self.status.set("Audio device unavailable.")
            return
        end = min(self.offset + AUDIO_BATCH, len(self.approved))
        base = len(self.turns) - len(self.approved)
        self.status.set(f"Playing lines {base + self.offset + 1}–{base + end} on the Windows default device.")
        self.offset = end
        more = end < len(self.approved)
        with wave.open(io.BytesIO(clip)) as w:
            self.until = time.monotonic() + w.getnframes() / w.getframerate() + (.34 if more else .2)
        if more:
            self.batch(end)
        self.buttons()

    def start_sound(self, clip):
        import winsound
        # WinMM requires the WAV buffer to live until the async sound ends.
        self.playing = ctypes.create_string_buffer(clip)
        play = ctypes.WinDLL("winmm").PlaySoundW
        play.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
        return play(self.playing, None, winsound.SND_MEMORY | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def stop_sound(self):
        if self.playing:
            import winsound
            winsound.PlaySound(None, 0)
            self.playing = None

    def stop(self):
        self.jobs.cancel()
        self.pending = self.buffered = None
        self.listening = False
        self.stop_sound()
        self.status.set("Stopped.")
        self.buttons()

    def invalidate(self, *args):
        if self.pending or self.listening:
            self.stop()
        if self.clip:
            self.status.set("Playback selection changed. Review and render again.")
        self.approved = ()
        self.clip = None
        self.buttons()

    def tick(self):
        result = self.jobs.poll()
        if result:
            kind, self.pending = self.pending, None
            value, elapsed = result
            if value is None:
                self.stop()
                self.status.set(elapsed)
            elif kind == "text":
                self.refresh((*self.turns, value))
                self.status.set("AI draft added. Review before rendering or undo to retry.")
            elif kind == "audio":
                self.clip = value
                self.status.set(f"Ready in {elapsed} s. Press Listen." +
                                (" Later lines render during playback." if len(self.approved) > AUDIO_BATCH else ""))
            elif kind == "next":
                self.buffered = value
            self.buttons()
        if self.listening and time.monotonic() >= self.until:
            self.stop_sound()
            if self.buffered:
                clip, self.buffered = self.buffered, None
                self.play_batch(clip)
            elif self.pending:
                self.status.set("Preparing the next lines locally…")
            else:
                self.stop()
                self.status.set("Ready to replay.")
        self.timer = self.root.after(90, self.tick)

    def close(self):
        self.stop()
        self.root.after_cancel(self.timer)
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Studio(window)
    window.mainloop()
