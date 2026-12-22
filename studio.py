# SPDX-License-Identifier: GPL-3.0-or-later
"""EggyAI Character Forge. Manual standalone preview, no player controls."""
from dataclasses import replace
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
import textwrap
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import audition
from characters import STARTERS, starter, generate_character
from forge import (AUDIO_BATCH, CAST, MOODS, SCOPES, SHOWS, TWINS, Memory, add_line,
                   episode, improvise, next_actor, render, selection)
from casting import (CUSTOM, FIELDS, REQUIRED, TEMPLATES, Library, Scene,
                     field_limit, random_cast, template_for_topic)
from forge import DraftForEdit, direct, recent_events, spoken, topic_turns
from jobs import Jobs
from relationships import LEVELS, TRAITS, MAX_EVENTS, EVENT_SIZE, Relationship, Relationships
from providers import Llama, Options, Piper, clean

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
        self.library = Library(self.memory.path.with_name("characters.sqlite"), CAST)
        self.relationships = Relationships(self.memory.path.with_name("relationships.sqlite"))
        self.pair = {}
        self.scene = None
        self.actors = TWINS
        self.continuous = False
        self.profiles = self.read_profiles()
        self.paths = {key: "" for key in ("exe", "model", *TWINS)}
        self.notes, self.moods, self.voices = {}, {}, {}
        self.topic, self.input = tk.StringVar(), tk.StringVar()
        self.facts = ""
        self.status = tk.StringVar()
        root.title("EggyAI   /   Character Forge")
        root.configure(bg=INK)
        root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Sheet.TNotebook", background=PANEL, borderwidth=0)
        style.configure("Sheet.TNotebook.Tab", font=(FONT, 10, "bold"), padding=(15, 7))
        style.map("Sheet.TNotebook.Tab", background=[("selected", MINT), ("!selected", FIELD)],
                  foreground=[("selected", INK), ("!selected", TEXT)])
        style.configure("TCombobox", padding=5, bordercolor=FIELD, arrowcolor=GOLD,
                        background=FIELD, foreground=TEXT, fieldbackground=FIELD)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
                  selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", TEXT)])
        top = tk.Frame(root, bg=INK)
        top.pack(fill="x", padx=20, pady=12)
        label(top, "EGGY AI    /    CHARACTER FORGE", MINT, 10, True).pack(side="left")
        self.language = combo(top, ("Dansk", "English"), self.change_language, 9)
        self.language.pack(side="right")
        button(top, "Cast & scene", self.casting, MINT).pack(side="right", padx=(0, 10))
        button(top, "Local setup", self.setup).pack(side="right", padx=12)
        self.lab_btn = button(top, "Voice A/B", self.audition)
        self.lab_btn.pack(side="right")
        main = tk.Frame(root, bg=INK)
        main.pack(fill="both", expand=True, padx=20)
        right = self.right = tk.Frame(main, bg=INK)
        right.pack(side="right", fill="y", padx=(14, 0))
        left = tk.Frame(main, bg=PANEL, padx=16, pady=12)
        left.pack(fill="both", expand=True)
        masthead = tk.Frame(left, bg=PANEL)
        masthead.pack(fill="x")
        label(masthead, "BAWK FM    /    STUDIO 01", GOLD, 9, True).pack(side="left")
        self.pair_btn = button(masthead, "Relationships…", self.edit_pair)
        self.pair_btn.configure(pady=3)
        self.pair_btn.pack(side="right")
        self.heading = label(left, "The Meathead Hour", TEXT, 20, True)
        self.heading.pack(fill="x", pady=(1, 8))
        bar = tk.Frame(left, bg=PANEL)
        bar.pack(fill="x")
        self.show = combo(bar, self.titles(), self.change_show, 22)
        self.show.pack(side="left", fill="x", expand=True)
        button(bar, "Reset scene", self.reset).pack(side="right", padx=(8, 0))
        director = tk.Frame(left, bg=PANEL)
        director.pack(fill="x", pady=(6, 3))
        self.facts_btn = button(director, "Scene memory…", self.edit_facts)
        self.facts_btn.configure(pady=3)
        self.facts_btn.pack(side="right")
        label(director, "DIRECTOR    /    Situation · off mic", GOLD, 9, True).pack(side="left")
        entry(left, self.topic).pack(fill="x", ipady=4)
        script = tk.Frame(left, bg=INK)
        script.pack(fill="both", expand=True, pady=10)
        self.page = tk.Text(script, width=47, height=10, wrap="word", padx=12, pady=10,
                            bg=INK, fg=TEXT, font=(FONT, 11), relief="flat", state="disabled")
        scroll = ttk.Scrollbar(script, command=self.page.yview)
        scroll.pack(side="right", fill="y")
        self.page.configure(yscrollcommand=scroll.set)
        self.page.pack(fill="both", expand=True)
        self.page.bind("<Double-Button-1>", self.edit_turn)
        self.page.tag_configure("line", spacing3=8)
        self.next = label(left, "", MINT, 10, True)
        self.next.pack(fill="x", pady=(0, 4))
        row = tk.Frame(left, bg=PANEL)
        row.pack(fill="x")
        field = self.line_entry = entry(row, self.input)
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
        self.run_btn = button(controls, "Draft to end", self.finish, GOLD)
        self.rebuild_cards()
        label(root, color=DIM, textvariable=self.status, size=10,
              wraplength=830, justify="left").pack(fill="x", padx=20, pady=10)
        self.topic.trace_add("write", self.topic_changed)
        self.load_scene()
        self.load_cards()
        self.tick()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())

    def read_profiles(self):
        try:
            return self.library.cards(self.lang)
        except (sqlite3.Error, OSError, TypeError, ValueError):
            messagebox.showwarning("Local library", "Local cards unavailable. Built-ins still work.", parent=self.root)
            return self.library.builtins(self.lang)

    def rebuild_cards(self):
        for widget in self.right.winfo_children():
            widget.destroy()
        self.cards, self.moods, self.notes, self.voices = {}, {}, {}, {}
        for i, name in enumerate(self.actors):
            self.paths.setdefault(name, "")
            self.page.tag_configure("actor" + str(i), foreground=(GOLD, MINT)[i], font=(FONT, 10, "bold"))
            self.card(self.right, name)
            if self.paths[name]:
                self.voices[name].configure(text="Voice ✓", fg=MINT)

    def casting(self):
        self.invalidate()
        panel = tk.Toplevel(self.root, bg=PANEL, padx=18, pady=14)
        panel.title("EggyAI   /   Cast & scene")
        panel.transient(self.root)
        panel.grab_set()
        cards = self.read_profiles()
        label(panel, "01    /    CAST     ·     Choose Solo under Host 2 for a monologue", MINT, 10, True).pack(fill="x")
        selectors = []
        solo = "— Solo —"
        for i in range(2):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", pady=4)
            label(row, f"Host {i+1}", DIM, width=9).pack(side="left")
            box = combo(row, ([solo] if i else []) + list(cards), lambda e: None, 32)
            box.set(self.actors[i] if i < len(self.actors) else solo)
            box.pack(side="left", fill="x", expand=True)
            selectors.append(box)
            button(row, "Profile…", lambda n=i: edit(n)).pack(side="left", padx=(8, 0))

        def saved(index, key):
            cards.update(self.read_profiles())
            for j, selector in enumerate(selectors):
                selector.configure(values=([solo] if j else []) + list(cards))
            selectors[index].set(key)

        def edit(index):
            name = selectors[index].get()
            if name != solo:
                self.edit_card(panel, name, cards[name], lambda key: saved(index, key))

        def new(suggestion="", card=None):
            self.edit_card(panel, "", card or {}, lambda key: saved(0, key), suggestion)

        def shuffle():
            chosen = random_cast(cards, 1 if selectors[1].get() == solo else 2)
            for box, host in zip(selectors, chosen):
                box.set(host)
        tools = tk.Frame(panel, bg=PANEL)
        tools.pack(fill="x", pady=4)
        button(tools, "New character", new, MINT).pack(side="left")
        presets = tk.Menubutton(tools, text="Radio hosts ▾", bg=FIELD, fg=TEXT, padx=10, pady=6,
                                bd=0, font=(FONT, 10, "bold"), cursor="hand2")
        menu = tk.Menu(presets, tearoff=False, bg=FIELD, fg=TEXT)
        presets.configure(menu=menu)
        for host in STARTERS:
            card = starter(host, self.lang)
            menu.add_command(label=host + "  ·  " + card["role"],
                             command=lambda n=host, c=card: new(n, c))
        presets.pack(side="left", padx=8)
        button(tools, "Generate…", lambda: self.generator(panel, new), GOLD).pack(side="left")
        button(tools, "Random cast", shuffle).pack(side="right")
        label(panel, "02    /    SCENE DIRECTOR", GOLD, 11, True).pack(fill="x", pady=(12, 4))
        templates = (*TEMPLATES[self.lang], CUSTOM[self.lang])
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill="x", pady=4)
        def fill(event=None):
            for var, value in zip(fields, templates[template.current()][1:]):
                var.set(value)

        def roll():
            template.current(secrets.randbelow(len(templates)-1))
            fill()
            shuffle()

        template = combo(row, [t[0] for t in templates], fill, 25)
        template.pack(side="left", fill="x", expand=True)
        button(row, "Roll cast + scene", roll, GOLD).pack(side="right", padx=(8, 0))
        fields = []
        for title in ("Situation", "Host 1 goal", "Host 2 goal", "Complication", "Escalation", "Ending"):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", pady=3)
            label(row, title, DIM, width=14).pack(side="left")
            var = tk.StringVar()
            fields.append(var)
            widget = entry(row, var)
            widget.configure(width=53)
            widget.pack(side="left", fill="x", expand=True, ipady=3)
        fill()
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill="x", pady=8)
        label(row, "Max lines", DIM).pack(side="left")
        limit = combo(row, (4, 6, 8, 10, 12, 16, 20, 30, 40), lambda e: None, 5)
        limit.set("10")
        limit.pack(side="left", padx=8)
        label(row, "Target seconds · estimated", DIM).pack(side="left")
        duration = combo(row, (15, 30, 45, 60, 90, 120, 180, 300), lambda e: None, 6)
        duration.set("45")
        duration.pack(side="left", padx=8)
        if self.scene:
            active = template_for_topic(self.scene.template, self.topic.get(), self.lang)
            template.set(active[0])
            for var, value in zip(fields, active[1:]):
                var.set(value)
            fields[0].set(self.topic.get())
            limit.set(str(self.scene.limit))
            duration.set(str(self.scene.seconds))
        notice = "Starting replaces the current script and unsaved notes."
        warning = label(panel, notice, DIM, 9)
        warning.pack(fill="x", pady=(2, 8))

        def adapt_defaults(*args):
            # Show the actual goals and beats before the user presses Start.
            base = templates[template.current()]
            defaults = template_for_topic(base, fields[0].get(), self.lang)
            warning.configure(text=("Custom topic. Review the updated goals and events. " if defaults != base else "")
                              + notice, fg=DIM, wraplength=560, justify="left")
            for i, var in enumerate(fields[1:], 2):
                if var.get() in (base[i], CUSTOM[self.lang][i]):
                    var.set(defaults[i])
        watcher = fields[0].trace_add("write", adapt_defaults)
        panel.bind("<Destroy>", lambda event: fields[0].trace_remove("write", watcher)
                   if event.widget is panel else None, add="+")

        def start(classic=False):
            try:
                actors = tuple(box.get() for box in selectors if box.get() != solo)
                scene = None
                if not classic:
                    active = template_for_topic(templates[template.current()], fields[0].get(), self.lang)
                    plan = (active[0], *(clean(var.get()) for var in fields))
                    scene = Scene(actors, plan, int(limit.get()), int(duration.get()))
            except ValueError as exc:
                warning.configure(text=str(exc) + "  ·  Check all fields (1–160 characters).", fg=GOLD)
                return
            panel.destroy()
            self.activate(scene)

        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill="x")
        button(row, "Classic twins", lambda: start(True)).pack(side="left")
        button(row, "Start scene", start, MINT).pack(side="right")
        button(row, "Cancel", panel.destroy).pack(side="right", padx=8)
        return panel

    def generator(self, parent, ready):
        panel = tk.Toplevel(parent, bg=PANEL, padx=16, pady=14)
        panel.title("EggyAI   /   Character generator")
        panel.transient(parent)
        panel.grab_set()
        jobs, lang = Jobs(), self.lang
        timer = None

        def cleanup(event):
            if event.widget is panel:
                jobs.cancel()
                if timer is not None:
                    panel.after_cancel(timer)
                if parent.winfo_exists():
                    parent.grab_set()
        panel.bind("<Destroy>", cleanup)
        label(panel, "LOCAL DRAFT    /    " + self.language.get(), MINT, 11, True).pack(fill="x")
        label(panel, "Describe a fictional character in up to 480 characters.", DIM).pack(fill="x", pady=6)
        idea = tk.Text(panel, width=58, height=5, bg=FIELD, fg=TEXT, insertbackground=TEXT,
                       font=(FONT, 11), wrap="word", padx=8, pady=8, relief="flat", undo=True)
        idea.pack(fill="x")
        idea.focus_set()
        status = label(panel, "Only this idea goes to your local model. Review the sheet before saving.",
                       DIM, wraplength=480, justify="left")
        status.pack(fill="x", pady=10)

        def check():
            nonlocal timer
            timer = None
            result = jobs.poll()
            if result is None:
                timer = panel.after(90, check)
                return
            draft, detail = result
            if draft is None:
                idea.configure(state="normal")
                generate.configure(state="normal")
                status.configure(text=detail, fg=GOLD)
                return
            panel.destroy()
            ready(*draft)

        def start():
            nonlocal timer
            text = idea.get("1.0", "end-1c")
            model = Llama(self.paths["exe"], self.paths["model"])
            options = Options(lang=lang, seed=secrets.randbelow(2**30))
            idea.configure(state="disabled")
            generate.configure(state="disabled")
            status.configure(text="Writing a character sheet locally… Cancel stops generation.", fg=MINT)
            jobs.submit(lambda cancel: generate_character(text, model, options, cancel))
            timer = panel.after(90, check)

        generate = button(panel, "Generate draft", start, MINT)
        generate.pack(side="right")
        button(panel, "Cancel", panel.destroy).pack(side="right", padx=8)
        if not self.paths["exe"] or not self.paths["model"]:
            status.configure(text="Choose llama-completion and a GGUF under Local setup first.", fg=GOLD)
            generate.configure(state="disabled")
        return panel

    def edit_card(self, parent, name, card, saved, suggestion=""):
        panel = tk.Toplevel(parent, bg=PANEL, padx=16, pady=14)
        panel.title("Character library   /   " + self.lang.upper())
        panel.transient(parent)
        panel.grab_set()
        if parent is not self.root:
            panel.bind("<Destroy>", lambda e: parent.grab_set() if e.widget == panel and parent.winfo_exists() else None)
        builtin = name in CAST
        preview = saved is None
        title = ("Character sheet" if preview else "Save a copy" if builtin else "Edit character" if name else
                 "Review character" if suggestion else "New character")
        head = tk.Frame(panel, bg=PANEL)
        head.pack(fill="x", pady=(0, 10))
        label(head, title, MINT, 13, True).pack(side="left")
        actor = panel.actor = tk.StringVar(value=name or suggestion)
        field = entry(head, actor)
        field.configure(width=28)
        field.pack(side="right", ipady=4)
        label(head, "Name *", DIM).pack(side="right", padx=8)
        if preview or (name and not builtin):
            field.configure(state="readonly", readonlybackground=FIELD)
        else:
            field.focus_set()
            field.selection_range(0, "end")

        tabs = ttk.Notebook(panel, style="Sheet.TNotebook")
        tabs.pack(fill="both", expand=True)
        def advance(event):
            event.widget.tk_focusNext().focus_set()
            return "break"

        groups = (("Identity", ("role", "bio", "appearance", "goal")),
                  ("Behaviour", ("belief", "logic", "trigger", "reaction", "boundary")),
                  ("On air", ("voice", "example", "music", "likes")))
        fields = {}
        for title, keys in groups:
            page = tk.Frame(tabs, bg=PANEL)
            tabs.add(page, text=title)
            for key in keys:
                caption = FIELDS[key] + (" *" if key in REQUIRED else "")
                label(page, caption + "   ·   " + str(field_limit(key)), DIM, 9).pack(fill="x", pady=(7, 2))
                widget = tk.Text(page, name=key, width=64, height=4 if key == "bio" else 2,
                                 font=(FONT, 10), bg=FIELD, fg=TEXT, insertbackground=TEXT,
                                 relief="flat", wrap="word", padx=7, pady=4, undo=True)
                widget.insert("1.0", card.get(key, ""))
                if preview:
                    widget.configure(state="disabled")
                else:
                    widget.bind("<Tab>", advance)
                widget.pack(fill="both", expand=True)
                fields[key] = widget

        values = {}
        row = tk.Frame(panel, bg=PANEL)
        row.pack(fill="x", pady=8)
        for key, title, options, default in (
                ("mood", "Mood", MOODS[self.lang], MOODS[self.lang][0]),
                ("speed", "Rate", (.75, .85, .91, 1.0, 1.08, 1.2, 1.4), 1.0),
                ("volume", "Level %", (20, 35, 50, 65, 80, 90, 100), 65)):
            label(row, title, DIM).pack(side="left")
            options = tuple(dict.fromkeys((*options, card.get(key, default))))
            values[key] = combo(row, options, lambda e: None, 14 if key == "mood" else 6)
            values[key].set(str(card.get(key, default)))
            values[key].pack(side="left", padx=8)
            if preview:
                values[key].configure(state="disabled")
        if preview:
            button(panel, "Close", panel.destroy, MINT).pack(side="right")
            return panel
        hint = "Use a new name to copy this built-in." if builtin else "* Required fields across all three tabs."
        warning = label(panel, hint, DIM, 10, wraplength=530, justify="left")
        warning.pack(fill="x", pady=6)

        def store():
            data = {k: v.get() for k, v in values.items()}
            for k, widget in fields.items():
                data[k] = " ".join(widget.get("1.0", "end-1c").split())
            try:
                key = self.library.save(self.lang, actor.get(), data,
                                        editing=name if name and not builtin else None)
            except ValueError as exc:
                warning.configure(text=str(exc), fg=GOLD)
                for k, widget in fields.items():
                    if str(exc).startswith(FIELDS[k] + " ·"):
                        tabs.select(widget.master)
                        widget.focus_set()
                        break
                return
            except (OSError, sqlite3.Error):
                warning.configure(text="Could not save the local library.", fg=GOLD)
                return
            saved(key)
            panel.destroy()

        button(panel, "Save locally", store, MINT).pack(side="right")
        button(panel, "Cancel", panel.destroy).pack(side="right", padx=8)
        return panel

    def titles(self):
        return [s["title"] for s in SHOWS[self.lang]]

    def card(self, parent, name):
        box = tk.Frame(parent, bg=PANEL, padx=14, pady=12)
        box.pack(fill="both", expand=True, pady=(0, 10 if name == self.actors[0] else 0))
        head = tk.Frame(box, bg=PANEL)
        head.pack(fill="x")
        label(head, name, (GOLD, MINT)[self.actors.index(name)], 14, True, wraplength=220, justify="left").pack(side="left")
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
        return self.edit_card(self.root, name, self.profiles[name], None)

    def save(self, name, forget=False):
        value = "" if forget else self.notes[name].get()
        try:
            self.memory.save(self.lang, name, value)
            self.notes[name].set(self.memory.read(self.lang, name))
            self.status.set(name + (" · saved locally" if value.strip() else " · note cleared"))
        except (sqlite3.Error, OSError, ValueError):
            self.status.set("Could not save. Check local storage and use plain text up to 240 characters.")

    def load_cards(self):
        self.load_pair()
        for i, name in enumerate(self.actors):
            self.cards[name].configure(text=self.profiles[name]["belief"])
            self.moods[name].configure(values=MOODS[self.lang])
            self.moods[name].set(self.profiles[name]["mood"])
            try:
                self.notes[name].set(self.memory.read(self.lang, name))
            except (sqlite3.Error, OSError, ValueError):
                self.notes[name].set("")
                self.status.set("Local notes unavailable. You can still play a scene.")

    def load_pair(self):
        self.pair = {}
        if len(self.actors) == 2:
            try:
                self.pair = self.relationships.read(self.lang, self.actors)
            except (sqlite3.Error, OSError, ValueError, TypeError, RecursionError):
                self.status.set("Relationship storage unavailable. Scene continues without pair memory.")
        active = any(not r.empty and not r.paused for r in self.pair.values())
        self.pair_btn.configure(text="Relationships ✓" if active else "Relationships…",
                                fg=MINT if active else TEXT)

    def edit_pair(self):
        if len(self.actors) != 2 or self.pending or self.listening:
            return
        self.load_pair()
        if self.pair:
            return PairEditor(self)

    def pick(self, key, ext, parent=None):
        path = filedialog.askopenfilename(parent=parent or self.root, title="Trusted local files only",
                                          filetypes=[(ext.upper(), "*." + ext)])
        if path:
            self.invalidate()
            self.paths[key] = path
            if key in self.actors:
                self.voices[key].configure(text="Voice ✓", fg=MINT)
            self.status.set("Selected " + Path(path).name + " for this session.")

    def audition(self):
        if not self.pending and not self.listening:
            return VoiceLab(self)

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
                                *((name, name + " · Piper", "onnx") for name in self.actors)):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", pady=6)
            label(row, title, width=22).pack(side="left")
            value = label(row, Path(self.paths[key]).name or "Optional", DIM, width=32)
            value.pack(side="left")
            def browse(k=key, e=ext, display=value):
                self.pick(k, e, panel)
                display.configure(text=Path(self.paths[k]).name or "Optional")
            button(row, "Browse…", browse).pack(side="right")
        label(panel, "Choose one shared voice or individual matching voices. Review text before rendering.\n"
              "Trusted local providers only. Paths last until exit. No auto-downloads.", DIM, 10,
              justify="left").pack(fill="x", pady=8)
        button(panel, "Done", panel.destroy, MINT).pack(anchor="e")

    def change_language(self, event=None):
        self.lang = ("da", "en")[self.language.current()]
        self.paths = {k: self.paths[k] for k in ("model", "exe")}
        self.activate(None)

    def activate(self, scene):
        self.invalidate()
        self.scene = scene
        self.actors = scene.actors if scene else TWINS
        self.profiles = self.read_profiles()
        self.rebuild_cards()
        self.heading.configure(text="Character Forge" if scene else "The Meathead Hour")
        if scene:
            self.show.configure(values=[scene.template[0]], state="disabled")
            self.show.current(0)
            self.run_btn.pack(side="left")
        else:
            self.show.configure(values=self.titles(), state="readonly")
            self.show.current(self.index)
            self.run_btn.pack_forget()
        self.load_scene()
        self.load_cards()

    def change_show(self, event=None):
        self.index = self.show.current()
        self.load_scene()

    def reset(self):
        self.load_scene()

    def topic_changed(self, *args):
        self.invalidate()
        if self.scene:
            active = template_for_topic(self.scene.template, self.topic.get(), self.lang)
            self.show.set(active[0])

    def load_scene(self):
        self.facts = ""
        if self.scene:
            self.topic.set(self.scene.template[1])
            self.input.set("")
            self.refresh(())
            self.status.set("Choose AI reply or Draft to end. Double-click dialogue to edit before rendering.")
            return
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
            self.page.insert("end", turn.speaker.upper() + "   ", "actor" + str(self.actors.index(turn.speaker)))
            self.page.insert("end", turn.line + "\n", "line")
        self.page.configure(state="disabled")
        self.page.see("end")
        name = next_actor(turns, self.actors)
        hint = "Spoken dialogue · type a line or use AI reply"
        if self.scene:
            hint = f"Dialogue {len(turns)+1}/{self.scene.limit}  ·  ~{self.scene.seconds} s target"
        if self.scene and self.scene.done(turns):
            self.next.configure(text="Scene complete   /   Review or double-click to edit", fg=MINT)
        else:
            self.next.configure(text=f"{name}   /   {hint}", fg=(GOLD, MINT)[self.actors.index(name)])
        self.buttons()

    def edit_facts(self):
        if self.pending or self.listening:
            return
        hint = ("Shared facts for this scene only (160 characters).\n"
                "Keep while changing the situation. Clear to unpin.\n"
                "Reset scene also clears these facts.")
        events = recent_events(topic_turns(self.turns, self.topic.get()) if self.scene else self.turns)
        if events:
            hint += "\n\nRecent director cues (Undo to rewind)\n"
            hint += "\n".join(textwrap.fill(e, 55) for e in events)
        text = simpledialog.askstring("Scene memory", hint + "\n\nPinned facts",
                                      initialvalue=self.facts, parent=self.root)
        if text is None:
            return
        try:
            self.facts = clean(text) if text.strip() else ""
        except ValueError:
            self.status.set("Scene memory unchanged. Use one line of plain text, up to 160 characters.")
            return
        self.buttons()
        self.status.set("Facts pinned for this scene." if self.facts else "Pinned facts cleared.")

    def edit_turn(self, event):
        if self.pending or self.listening:
            return
        i = int(self.page.index(f"@{event.x},{event.y}").split(".")[0]) - 1
        if not 0 <= i < len(self.turns):
            return
        text = simpledialog.askstring("Edit dialogue", self.turns[i].speaker,
                                      initialvalue=self.turns[i].line, parent=self.root)
        if text is not None:
            try:
                line = replace(self.turns[i], line=spoken(text, self.turns[i].speaker))
                self.refresh((*self.turns[:i], line, *self.turns[i+1:]))
                self.status.set("Edited. Review the script before rendering.")
            except ValueError:
                self.status.set("Use one spoken line of up to 160 characters without stage directions.")
        return "break"

    def add(self, event=None):
        if self.pending or self.listening:
            return
        try:
            if self.scene and self.scene.done(self.turns):
                return
            self.refresh(add_line(self.turns, self.input.get(), self.actors,
                                  situation=self.topic.get()[:160] if self.scene else ""))
            self.input.set("")
            self.status.set("Line added. Review before rendering.")
        except ValueError:
            self.status.set("Use one spoken line of up to 160 characters without stage directions.")

    def undo(self):
        if self.turns:
            self.refresh(self.turns[:-1])
            self.status.set("Last line removed.")

    def buttons(self):
        ready = not self.pending and not self.listening
        self.lab_btn.configure(state="normal" if ready else "disabled")
        self.facts_btn.configure(state="normal" if ready else "disabled",
                                 text="Scene memory ✓" if self.facts else "Scene memory…",
                                 fg=MINT if self.facts else TEXT)
        self.pair_btn.configure(state="normal" if ready and len(self.actors) == 2 else "disabled")
        count = len(self.turns)
        first = count - len(selection(self.turns, self.scope.get())) + 1
        self.range.configure(text=f"Lines {first}–{count} of {count}" if count else "No lines")
        can_add = ready and not (self.scene and self.scene.done(self.turns))
        for btn, active in ((self.add_btn, can_add), (self.write_btn, can_add), (self.run_btn, can_add),
                            (self.undo_btn, ready and self.turns), (self.render_btn, ready and self.turns),
                            (self.play_btn, ready and self.clip), (self.stop_btn, not ready)):
            btn.configure(state="normal" if active else "disabled")

    def finish(self):
        if self.scene:
            self.write(True)

    def write(self, continuous=False):
        if self.pending or self.listening or (self.scene and self.scene.done(self.turns)):
            return
        if self.input.get().strip():
            self.status.set("Add or clear your typed line before asking for a reply.")
            return
        if not self.paths["exe"] or not self.paths["model"]:
            self.status.set("Choose llama-completion and a GGUF under Local setup first.")
            return
        self.invalidate()
        script = self.turns
        actor = next_actor(script, self.actors)
        mood, note, topic = self.moods[actor].get(), self.notes[actor].get(), self.topic.get()
        model = Llama(self.paths["exe"], self.paths["model"])
        options = Options(lang=self.lang, seed=secrets.randbelow(2**30))
        self.pending = "text"
        self.status.set(f"{actor} is improvising locally…")
        self.continuous = continuous
        view, facts = self.pair.get(actor), self.facts
        if self.scene:
            scene, profiles = self.scene, self.profiles
            self.jobs.submit(lambda cancel: direct(scene, profiles, script, topic, mood, note, model, options,
                                                   cancel, relationship=view, facts=facts))
        else:
            self.jobs.submit(lambda cancel: improvise(script, topic, mood, note, model, options,
                                                      cancel, relationship=view, facts=facts))
        self.buttons()

    def speak(self):
        path = next((self.paths[k] for k in self.actors if self.paths[k]), "")
        if not path:
            self.status.set("Choose a local Piper voice with Voice… on a character.")
            return
        self.invalidate()
        self.approved = selection(self.turns, self.scope.get())
        self.speakers = {name: Piper(self.paths[name] or path) for name in self.actors}
        self.batch(0)
        self.status.set(f"Preparing {min(AUDIO_BATCH, len(self.approved))} of {len(self.approved)} lines locally…")
        self.buttons()

    def batch(self, start):
        lines = self.approved[start:start+AUDIO_BATCH]
        lang, speakers, profiles = self.lang, self.speakers, self.profiles
        self.pending = "audio" if start == 0 else "next"
        self.jobs.submit(lambda cancel: render(lines, speakers, lang, cancel, profiles))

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
            gap = self.approved[end-1].pause_ms / 1000 if more else .2
            self.until = time.monotonic() + w.getnframes() / w.getframerate() + gap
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
        self.continuous = False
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
            elif kind == "text" and isinstance(value, DraftForEdit):
                self.continuous = False
                if self.input.get():
                    self.status.set("Draft paused. Your typed text was kept.")
                else:
                    self.input.set(value.text)
                    self.line_entry.focus_set()
                    self.line_entry.icursor("end")
                    self.line_entry.xview_moveto(1)
                    hint = "Prewritten director suggestion" if value.director else "Check the ending"
                    if value.check_voice:
                        hint = "Keep it short. Use Trog for self-reference"
                    self.status.set(f"{value.speaker} · {hint}. Edit and press Add line or clear to retry.")
            elif kind == "text":
                again, self.continuous = self.continuous, False
                self.refresh((*self.turns, value))
                if self.scene and self.scene.done(self.turns):
                    self.status.set("Scene complete. Review or edit the dialogue before rendering.")
                elif again:
                    self.finish()
                else:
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


class PairEditor:
    """Edit two independent perspectives together. Nothing persists until Save."""
    def __init__(self, studio):
        self.studio = studio
        self.fields = {}
        win = self.win = tk.Toplevel(studio.root, bg=INK, padx=16, pady=14)
        win.title("EggyAI   /   Relationship memory")
        win.transient(studio.root)
        win.grab_set()
        label(win, "RELATIONSHIPS    /    " + studio.language.get(), MINT, 11, True).pack(fill="x")
        label(win, "Each host remembers their own side of the story. Only Save pair changes local memory.",
              DIM).pack(fill="x", pady=(3, 10))
        sides = tk.Frame(win, bg=INK)
        sides.pack(fill="x")
        sides.columnconfigure((0, 1), weight=1, uniform="hosts")
        for i, actor in enumerate(studio.actors):
            partner = studio.actors[1 - i]
            view = studio.pair[actor]
            side = tk.Frame(sides, bg=PANEL, padx=14, pady=12)
            side.grid(row=0, column=i, padx=(0, 6) if not i else (6, 0), sticky="nsew")
            label(side, actor, (GOLD, MINT)[i], 12, True, wraplength=310).pack(fill="x")
            label(side, "toward " + partner, DIM, wraplength=310).pack(fill="x", pady=(0, 7))
            ratings = []
            for title, level in zip(TRAITS, view.levels):
                row = tk.Frame(side, bg=PANEL)
                row.pack(fill="x", pady=2)
                label(row, title).pack(side="left")
                box = combo(row, LEVELS, lambda e: None, 14)
                box.current(level)
                box.pack(side="right")
                ratings.append(box)
            label(side, f"Past events   ·   {EVENT_SIZE} characters each", DIM, 9).pack(fill="x", pady=(10, 4))
            events = []
            for index in range(MAX_EVENTS):
                var = tk.StringVar(side, view.events[index] if index < len(view.events) else "")
                entry(side, var).pack(fill="x", ipady=3, pady=3)
                events.append(var)
            controls = tk.Frame(side, bg=PANEL)
            controls.pack(fill="x", pady=(8, 0))
            paused = tk.BooleanVar(side, view.paused)
            tk.Checkbutton(controls, text="Pause recall", variable=paused, bg=PANEL, fg=TEXT,
                           activebackground=PANEL, activeforeground=MINT, selectcolor=INK,
                           font=(FONT, 10)).pack(side="left")
            button(controls, "Reset side", lambda name=actor: self.reset(name)).pack(side="right")
            self.fields[actor] = ratings, events, paused
        self.hint = label(win, "Events guide the opening exchange. Attitudes stay active throughout the scene.",
                          DIM, 9, wraplength=620, justify="left")
        self.hint.pack(fill="x", pady=10)
        button(win, "Save pair", self.save, MINT).pack(side="right")
        button(win, "Cancel", win.destroy).pack(side="right", padx=8)

    def reset(self, actor):
        ratings, events, paused = self.fields[actor]
        for box in ratings:
            box.current(0)
        for var in events:
            var.set("")
        paused.set(False)
        self.hint.configure(text=f"{actor} · Save pair to forget this side. Cancel to keep it.", fg=GOLD)

    def save(self):
        app = self.studio
        try:
            pair = {}
            for actor, (ratings, events, paused) in self.fields.items():
                pair[actor] = Relationship(tuple(box.current() for box in ratings),
                                           tuple(v.get().strip() for v in events if v.get().strip()),
                                           paused.get())
            app.relationships.save(app.lang, app.actors, pair)
        except ValueError as exc:
            self.hint.configure(text=f"{actor} · {exc}", fg=GOLD)
            return
        except (OSError, sqlite3.Error):
            self.hint.configure(text="Could not save this pair. Check local storage.", fg=GOLD)
            return
        app.status.set("Pair saved locally. Reset the scene to replay the opening with these memories.")
        app.load_pair()
        self.win.destroy()


class VoiceLab:
    """Modal A/B bench. Never replace or approve a Character Forge scene."""
    def __init__(self, studio):
        self.studio, self.lang = studio, studio.lang
        self.jobs, self.pending = Jobs(), None
        self.takes = {}
        self.paths = [studio.paths[name] for name in studio.actors]
        if len(self.paths) == 1:
            self.paths.append("")
        win = self.win = tk.Toplevel(studio.root, bg=INK, padx=16, pady=12)
        win.title("EggyAI   /   Voice A/B")
        win.transient(studio.root)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.grab_set()
        self.status = tk.StringVar(win, "Offline  ·  Nothing is uploaded. Never paste an API key here.")
        label(win, "BAWK FM    /    VOICE TEST     ·     " + self.lang.upper(), MINT, 10, True).pack(fill="x")
        label(win, "The Leg Day Incident", TEXT, 18, True).pack(fill="x", pady=(1, 8))
        page = tk.Frame(win, bg=PANEL, padx=12, pady=8)
        page.pack(fill="x")
        for i, turn in enumerate(audition.scene(self.lang)):
            label(page, turn.speaker, (GOLD, MINT)[i % 2], 10, True, width=12).grid(row=i, column=0)
            label(page, turn.line, TEXT, 11).grid(row=i, column=1, sticky="w")
        label(win, "A    /    Piper     ·     One or two voices with the same sample rate", GOLD, 10, True).pack(
            fill="x", pady=(10, 4))
        self.files = []
        for i, role in enumerate(audition.ROLES):
            row = tk.Frame(win, bg=INK)
            row.pack(fill="x", pady=2)
            button(row, role + "…", lambda n=i: self.choose(n)).pack(side="left")
            value = label(row, Path(self.paths[i]).name or "Shared if empty", DIM, width=38)
            value.pack(side="left", padx=8)
            self.files.append(value)
        row = tk.Frame(win, bg=INK)
        row.pack(fill="x", pady=4)
        button(row, "Approve + render A", self.speak, GOLD).pack(side="left")
        self.save_btn = button(row, "Save A…", self.save)
        self.save_btn.pack(side="left", padx=6)
        label(win, "B    /    External WAV     ·     Optional Gemini developer comparison", MINT, 10, True).pack(
            fill="x", pady=(8, 2))
        label(win, "Speaker 1 = Grog (Algenib)     ·     Speaker 2 = Evil Grog (Algieba)", TEXT).pack(fill="x")
        label(win, audition.DIRECTION, DIM, 9, wraplength=540, justify="left").pack(fill="x", pady=4)
        row = tk.Frame(win, bg=INK)
        row.pack(fill="x", pady=(1, 10))
        button(row, "Copy script", lambda: self.copy(audition.script(self.lang))).pack(side="left")
        button(row, "Copy style", lambda: self.copy(audition.DIRECTION)).pack(side="left", padx=6)
        button(row, "Load B WAV…", self.load, MINT).pack(side="left")
        self.info = label(win, color=DIM, size=9)
        self.info.pack(fill="x")
        row = tk.Frame(win, bg=INK)
        row.pack(fill="x", pady=6)
        self.listen = {}
        for take, title, tint in (("A", "A   Piper", GOLD), ("B", "B   WAV", MINT)):
            btn = button(row, title, lambda k=take: self.play(k), tint)
            btn.pack(side="left", padx=(0, 6))
            self.listen[take] = btn
        button(row, "Stop", self.stop).pack(side="left")
        button(row, "Close", self.close).pack(side="right")
        label(win, textvariable=self.status, color=DIM, size=9, wraplength=550, justify="left").pack(fill="x")
        self.update()
        self.tick()

    def update(self):
        for take, btn in self.listen.items():
            btn.configure(state="normal" if take in self.takes else "disabled")
        self.save_btn.configure(state=self.listen["A"]["state"])
        parts = []
        for key in ("A", "B"):
            if key in self.takes:
                with wave.open(io.BytesIO(self.takes[key])) as w:
                    parts.append(f"{key}    {w.getnframes()/w.getframerate():.1f} s   /   {w.getframerate()} Hz")
            else:
                parts.append(key + "    No take")
        self.info.configure(text="          ".join(parts))

    def copy(self, text):
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(text)
            self.status.set("Copied to clipboard. Paste manually only if you approve sharing it.")
        except tk.TclError:
            self.status.set("Clipboard busy. Try again.")

    def choose(self, i):
        if self.pending:
            return
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("Local Piper voice", "*.onnx")])
        if path:
            self.stop()
            self.paths[i] = path
            self.files[i].configure(text=Path(path).name)
            self.takes.pop("A", None)
            self.update()
            self.status.set("Voice changed. Review the lines and render A again.")

    def begin(self, take, work):
        self.stop()
        self.pending = take
        self.takes.pop(take, None)
        self.update()
        self.status.set("Rendering six lines locally…" if take == "A" else "Checking reference WAV…")
        self.jobs.submit(work)

    def speak(self):
        if not self.pending:
            paths = tuple(self.paths)
            self.begin("A", lambda cancel: audition.piper_take(self.lang, paths, cancel))

    def load(self):
        if self.pending:
            return
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("Local PCM WAV", "*.wav")])
        if path:
            self.begin("B", lambda cancel: audition.reference(path))

    def tick(self):
        result = self.jobs.poll()
        if result:
            take, self.pending = self.pending, None
            value, elapsed = result
            if value is None:
                self.status.set(elapsed)
            else:
                self.takes[take] = value
                self.status.set(f"{take} ready. Click A or B to listen from the start.")
            self.update()
        self.timer = self.win.after(90, self.tick)

    def play(self, take):
        self.studio.stop_sound()
        if os.name == "nt" and self.studio.start_sound(self.takes[take]):
            self.status.set(f"Selected {take}  ·  Windows default output")
        else:
            self.status.set("Windows playback unavailable.")

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=".wav",
                    initialfile=f"BAWK-Leg-Day-{self.lang}-Piper.wav",
                    filetypes=[("New WAV file", "*.wav")], confirmoverwrite=False)
        if path:
            try:
                audition.save_take(path, self.takes["A"])
                self.status.set("Saved local Piper WAV.")
            except FileExistsError:
                self.status.set("File already exists. Choose a new name.")
            except (ValueError, OSError):
                self.status.set("Cannot save. Choose a new .wav on a writable local drive.")

    def stop(self):
        self.jobs.cancel()
        self.pending = None
        self.studio.stop_sound()
        self.status.set("Stopped.")

    def close(self):
        self.stop()
        self.win.after_cancel(self.timer)
        self.win.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    Studio(window)
    window.mainloop()
