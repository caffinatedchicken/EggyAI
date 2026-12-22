# SPDX-License-Identifier: GPL-3.0-or-later
"""Local character cards and the finite radio scene director. No model or UI."""
from contextlib import closing
from dataclasses import dataclass
import json
from pathlib import Path
import random
import sqlite3
import unicodedata

from providers import clean

MOODS = {
    "en": ("Deadpan", "Delighted", "Suspicious", "Sleepy", "Protective", "Furious", "Nervous"),
    "da": ("Gravalvorlig", "Begejstret", "Mistænksom", "Søvnig", "Beskyttende", "Rasende", "Nervøs"),
}

FIELDS = {"role": "Role", "bio": "Background & personality", "voice": "Speech & vocabulary",
          "belief": "Conviction", "example": "Example line", "likes": "Interests & dislikes",
          "trigger": "Fears, triggers & reactions", "music": "Music & opinions",
          "appearance": "Appearance", "goal": "Personal goal", "logic": "Personal logic",
          "boundary": "What they never do", "reaction": "Situation and reaction"}
REQUIRED = ("role", "bio", "voice", "belief", "example")


def field_limit(key):
    return 320 if key == "bio" else 160


def actor_name(name):
    name = clean(unicodedata.normalize("NFKC", name).strip(), 32)
    if name.casefold() in ("exe", "model"):
        raise ValueError("Reserved provider name. Choose another character name.")
    if not name[0].isalpha() or any(not (c.isalnum() or c in " .-'’") for c in name):
        raise ValueError("Use a name of up to 32 letters, spaces, digits or hyphens.")
    return name


def validate_card(data, lang):
    card = {}
    for key, label in FIELDS.items():
        limit = field_limit(key)
        value = data.get(key, "")
        if key not in REQUIRED and isinstance(value, str) and not value.strip():
            continue
        try:
            card[key] = clean(value, limit)
        except ValueError:
            raise ValueError(f"{label} · use plain text, 1–{limit} characters.") from None
    try:
        rate, volume = float(data["speed"]), int(data["volume"])
        if not (.75 <= rate <= 1.4 and 0 <= volume <= 100 and data["mood"] in MOODS[lang]):
            raise ValueError
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("Choose a mood, speed 0.75–1.40 and volume 0–100.") from None
    return dict(card, speed=rate, volume=volume, mood=data["mood"])


class Library:
    """Built-ins remain read-only. Only explicit saves write local cards."""
    def __init__(self, path, originals):
        self.path = Path(path)
        self.originals = originals

    def builtins(self, lang):
        cards = {name: dict(raw[lang], speed=raw["speed"], volume=65,
                            mood=MOODS[lang][raw.get("mood", 0)])
                 for name, raw in self.originals.items()}
        return cards

    def cards(self, lang):
        cards = self.builtins(lang)
        if self.path.is_file():
            with closing(sqlite3.connect(self.path, timeout=1)) as db:
                for name, body in db.execute("SELECT name, body FROM profiles WHERE lang=? ORDER BY name", (lang,)):
                    if name.casefold() not in {n.casefold() for n in cards}:
                        cards[actor_name(name)] = validate_card(json.loads(body), lang)
        return cards

    def save(self, lang, name, data, *, editing=None):
        name = actor_name(name)
        card = validate_card(data, lang)
        if name.casefold() in {n.casefold() for n in self.originals}:
            raise ValueError("Built-in name. Save under a new name.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS profiles (lang TEXT, id TEXT, name TEXT, body TEXT,"
                       " PRIMARY KEY(lang,id))")
            body = json.dumps(card, ensure_ascii=False)
            if editing is not None:
                if name != editing or not db.execute("UPDATE profiles SET body=? WHERE lang=? AND name=?",
                                                     (body, lang, name)).rowcount:
                    raise ValueError("Reopen the saved card before editing.")
            else:
                try:
                    db.execute("INSERT INTO profiles VALUES (?,?,?,?)", (lang, name.casefold(), name, body))
                except sqlite3.IntegrityError:
                    raise ValueError("Name in use. Choose another or edit the existing profile.") from None
        return name


# Each template supplies a premise, opposing objectives, two complications and a payoff.
TEMPLATES = {
    "en": (
        ("Missing chicken", "Someone ate the first host's entire chicken before the broadcast.",
         "Get a confession without admitting you stole the gravy.", "Hide the evidence and keep the show on air.",
         "The studio microphone picks up crunching.", "A delivery arrives for twelve chickens, cash only.",
         "Reveal who ordered dinner and who has to pay."),
        ("Satellite golf", "A golfer suspects a satellite is cheating at golf.",
         "Prove the satellite is winning unfairly.", "Keep the tournament sponsor happy.",
         "A ball falls out of the sky with a serial number.", "The satellite demands a rematch.",
         "Announce the winner and an absurd prize."),
        ("Porcelain panic", "The world's least patient person joins a porcelain painting class.",
         "Finish the plate before the kettle boils.", "Sell the result to a museum.",
         "The teacher says the paint needs three days.", "A collector bids on the tablecloth.",
         "Name the masterpiece and its ridiculous price."),
        ("Dead air", "Two incompatible hosts have to rescue a live radio show.",
         "Get the sponsor mentioned at any cost.", "Keep the sponsor's name secret.",
         "The phone rings inside the soundproof booth.", "The sponsor's mother calls to complain.",
         "Sign off with a disastrously honest slogan."),
        ("Mystery brownie", "A mysterious brownie makes the host doubt reality.",
         "Find proof the studio exists.", "Pass everything off as normal.",
         "The clock starts counting backwards.", "The next caller claims to be tomorrow's host.",
         "Reveal what was really in the brownie."),
        ("Protein ransom", "Evil Grog has Grog's phone. He demands three buckets of protein powder to return it.",
         "Recover the phone without giving up the protein.", "Bargain with the caller and get proof first.",
         "The caller sends a photo of the phone taken with the phone.",
         "The exchange is upstairs. Evil Grog skipped leg day.",
         "Settle the ransom with a punchline about who has to climb the stairs."),
    ),
    "da": (
        ("Kyllingetyven", "Nogen åd den første værts kylling inden udsendelsen.",
         "Få en tilståelse uden at indrømme at du stjal sovsen.", "Skjul sporene og hold udsendelsen kørende.",
         "Mikrofonen opfanger knaselyde.", "Et bud kræver kontanter for tolv kyllinger.",
         "Afslør hvem der bestilte maden og hvem der skal betale."),
        ("Satellitgolf", "En golfspiller mistænker en satellit for at snyde i golf.",
         "Bevis at satellitten snyder.", "Hold sponsoren glad.",
         "En bold med serienummer falder ned fra himlen.", "Satellitten kræver omkamp.",
         "Annoncér vinderen og en absurd præmie."),
        ("Porcelænskaos", "Verdens mest utålmodige person går til porcelænsmaling.",
         "Mal tallerkenen færdig inden vandet koger.", "Sælg resultatet til et museum.",
         "Malingen skal tørre i tre døgn.", "En samler byder på dugen.",
         "Giv mesterværket et navn og en latterlig pris."),
        ("Død luft", "To uforenelige værter skal redde en direkte radioudsendelse.",
         "Nævn sponsoren for enhver pris.", "Hold sponsorens navn hemmeligt.",
         "Telefonen ringer i den lydtætte boks.", "Sponsorens mor ringer og klager.",
         "Sig farvel med et katastrofalt ærligt slogan."),
        ("Mystisk brownie", "En mystisk brownie får værten til at tvivle på virkeligheden.",
         "Bevis at studiet findes.", "Lad som om alt er normalt.",
         "Uret begynder at gå baglæns.", "Næste lytter påstår at være morgendagens vært.",
         "Afslør hvad der egentlig var i kagen."),
        ("Protein som løsesum", "Onde Grog har Grogs telefon. Han kræver tre spande proteinpulver for at give den tilbage.",
         "Få telefonen igen uden at betale med protein.", "Forhandl med opkalderen og kræv bevis først.",
         "Opkalderen sender et billede af telefonen taget med telefonen.",
         "Byttehandlen foregår ovenpå. Onde Grog sprang bentræning over.",
         "Afgør løsesummen med en pointe om, hvem der skal tage trappen."),
    ),
}

CUSTOM = {
    "en": ("Custom", "", "Propose a very specific solution to this problem in your own style.",
           "Challenge that solution with a detail the other host overlooked.",
           "The proposed solution backfires in an unexpected way.",
           "The very detail everyone dismissed becomes the biggest problem.",
           "Resolve the problem with a short callback to the opening."),
    "da": ("Custom", "", "Foreslå en helt konkret løsning på problemet i din egen stil.",
           "Udfordr løsningen med en detalje, som den anden vært overså.",
           "Den foreslåede løsning giver bagslag på en uventet måde.",
           "Den detalje, alle afviste, bliver pludselig det største problem.",
           "Løs problemet med en kort pointe, der spiller på starten."),
}


def topic_key(text):
    return " ".join(text.casefold().split()).rstrip(".!?")


def template_for_topic(template, topic, lang):
    """Replace inherited plot cues together, preserving individually edited fields."""
    original = next((t for t in TEMPLATES[lang] if t[0] == template[0]), None)
    if original is None or topic_key(topic) == topic_key(original[1]):
        return template
    custom = CUSTOM[lang]
    return (custom[0], topic, *(custom[i] if template[i] == original[i] else template[i]
                               for i in range(2, 7)))


def random_cast(names, count=2):
    return tuple(random.sample(list(names), count))


@dataclass(frozen=True)
class Scene:
    actors: tuple
    template: tuple
    limit: int = 10
    seconds: int = 45

    def __post_init__(self):
        if not 1 <= len(self.actors) <= 2 or len(set(self.actors)) != len(self.actors):
            raise ValueError("Choose one or two distinct actors.")
        if not 4 <= self.limit <= 40 or not 10 <= self.seconds <= 300:
            raise ValueError("Choose 4–40 lines and 10–300 seconds.")
        if len(self.template) != 7:
            raise ValueError("Incomplete scene.")
        for field in self.template:
            clean(field)

    def done(self, turns):
        return len(turns) >= self.limit or bool(turns and turns[-1].phase == "ending")

    def suggestions(self, lang, topic, phase):
        """Local writing prompts for the editor after two rejected echoes."""
        if phase == "ending":
            return (("Vi sender regningen til den, der tændte mikrofonen.", "Det var derfor, jeg sagde op i går.")
                    if lang == "da" else
                    ("Bill whoever switched this microphone on.", "And that's why I resigned yesterday."))
        options = (("Vent, hvem har sat studiet til salg?", "Der står en mand med en faktura udenfor.")
                   if lang == "da" else
                   ("Hang on, who put the studio up for sale?", "There's a man outside with an invoice."))
        if topic == self.template[1] and self.template in TEMPLATES[lang]:
            lines = (("Hvorfor ligger der et ønskeben i din lomme?", "Satellitten vil have sit medlemskort tilbage.",
                      "Hvem har malet lærerens kop fast til bordet?", "Hvorfor er vores sponsor i håndjern?",
                      "Min skygge har lige bedt om et stykke til.", "Hvorfor sendte opkalderen en tom spand?")
                     if lang == "da" else
                     ("Why is there a wishbone in your pocket?", "The satellite wants its membership card back.",
                      "Who painted the teacher's mug to the table?", "Why is our sponsor in handcuffs?",
                      "My shadow just asked for another slice.", "Why did the caller send an empty bucket?"))
            return (lines[TEMPLATES[lang].index(self.template)], *options)
        return options

    def plan(self, turns, lang, stalled=False, *, retry=False):
        if self.done(turns):
            raise ValueError("Scene complete. Undo or reset for another take.")
        n = len(turns)
        elapsed = sum(len(t.line.split()) / 2.5 + t.pause_ms / 1000 for t in turns)
        ratio = max(n / self.limit, elapsed / self.seconds)
        if n == self.limit - 1 or (n >= 2 and elapsed + 3 >= self.seconds):
            return "ending", self.template[6]
        if stalled:
            # One disruption, then wrap up if the cast gets stuck again.
            if any(t.phase == "interrupt" for t in turns[-3:]):
                return "ending", self.template[6]
            if not retry:
                # Bring forward an unused event from the user's own scene.
                phases = {t.phase for t in turns}
                if "escalation" not in phases:
                    if "complication" not in phases:
                        return "complication", self.template[4]
                    return "escalation", self.template[5]
            return "interrupt", ("En lytter afbryder og kræver en offentlig undskyldning."
                                 if lang == "da" else "A caller interrupts and demands a public apology.")
        if n == 0:
            return "opening", ("Åbn midt i problemet." if lang == "da" else "Open in the middle of the problem.")
        if (ratio >= .65 or n == self.limit - 2) and not any(t.phase == "escalation" for t in turns):
            return "escalation", self.template[5]
        if (ratio >= .3 or n == self.limit - 3) and not any(t.phase in ("complication", "escalation") for t in turns):
            return "complication", self.template[4]
        return "reply", ""
