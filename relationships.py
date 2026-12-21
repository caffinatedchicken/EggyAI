# SPDX-License-Identifier: GPL-3.0-or-later
"""Small, opt-in, directional memories. No transcript or character card writes."""
from contextlib import closing
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sqlite3

from casting import actor_name
from providers import clean


TRAITS = ("Friendship", "Irritation", "Trust", "Rivalry")
LEVELS = ("Unspecified", "Low", "Medium", "High")
MAX_EVENTS = 3
EVENT_SIZE = 120


@dataclass(frozen=True)
class Relationship:
    levels: tuple = (0,) * len(TRAITS)
    events: tuple = ()
    paused: bool = False

    def __post_init__(self):
        if (type(self.paused) is not bool or not isinstance(self.levels, tuple)
                or len(self.levels) != len(TRAITS)
                or any(type(n) is not int or n not in range(len(LEVELS)) for n in self.levels)):
            raise ValueError("Invalid relationship settings.")
        if not isinstance(self.events, tuple) or len(self.events) > MAX_EVENTS:
            raise ValueError("Too many memories.")
        try:
            events = tuple(clean(event, EVENT_SIZE) for event in self.events)
        except ValueError:
            raise ValueError(f"Use plain text up to {EVENT_SIZE} characters per memory.") from None
        object.__setattr__(self, "events", events)

    @property
    def empty(self):
        return not any(self.levels) and not self.events

    def context(self, partner, lang, include_events):
        if self.paused or self.empty:
            return {}
        traits = TRAITS if lang == "en" else ("Venskab", "Irritation", "Tillid", "Rivalisering")
        words = LEVELS if lang == "en" else ("", "Lav", "Middel", "Høj")
        data = {field.lower(): words[n].lower() for field, n in zip(traits, self.levels) if n}
        if include_events and self.events:
            data["past"] = self.events
        return dict(toward=partner, **data) if data else {}


def directions(lang, actors):
    if (lang not in ("en", "da") or len(actors) != 2 or any(actor_name(a) != a for a in actors)
            or actors[0].casefold() == actors[1].casefold()):
        raise ValueError("Choose two distinct characters.")
    a, b = actors
    return ((lang, a, b), (lang, b, a))


class Relationships:
    def __init__(self, path):
        self.path = Path(path)

    def read(self, lang, actors):
        keys = directions(lang, actors)
        pair = {a: Relationship() for _, a, _ in keys}
        if not self.path.exists():
            return pair
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute("BEGIN")
            for key in keys:
                row = db.execute("SELECT body FROM relationships WHERE lang=? AND actor=? AND partner=?",
                                 key).fetchone()
                if row:
                    if not isinstance(row[0], str) or len(row[0]) > 4096:
                        raise ValueError("Unreadable relationship.")
                    data = json.loads(row[0])
                    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
                        raise ValueError("Unreadable relationship.")
                    pair[key[1]] = Relationship(tuple(data.get("levels", ())), tuple(data["events"]),
                                                data.get("paused"))
        return pair

    def save(self, lang, actors, pair):
        keys = directions(lang, actors)
        if set(pair) != set(actors) or not all(isinstance(v, Relationship) for v in pair.values()):
            raise ValueError("Incomplete pair.")
        if not self.path.exists() and all(v.empty for v in pair.values()):
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS relationships (lang TEXT, actor TEXT, partner TEXT,"
                       "body TEXT NOT NULL, PRIMARY KEY(lang, actor, partner))")
            for key in keys:
                view = pair[key[1]]
                if view.empty:
                    db.execute("DELETE FROM relationships WHERE lang=? AND actor=? AND partner=?", key)
                else:
                    db.execute("INSERT OR REPLACE INTO relationships VALUES(?,?,?,?)",
                               (*key, json.dumps(asdict(view), ensure_ascii=False)))
