# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed, bilingual listening test. No access to notes, live scripts, keys or web APIs."""
import array
import io
import wave
from pathlib import Path

from forge import Turn, render
from providers import Piper, local, local_path

ROLES = ("Grog", "Evil Grog")
LINES = {
    "en": ("Evil Grog hurt kittens?", "No. Me skip leg day.",
           "You... monster.", "Ha! You never catch me!",
           "Grog no need. Stairs.", "Is... is there an elevator?"),
    "da": ("Gør onde Grog killinger fortræd?", "Nej. Mig springe bentræning over.",
           "Dit... monster.", "Ha! Du fanger aldrig mig!",
           "Grog behøver ikke. Trapper.", "Er... er der en elevator?"),
}
DIRECTION = (
    "Two distinct voices in a deadpan radio comedy. Speaker 1 is deep, gravelly and "
    "genuinely worried about kittens. Pause in horror before his second line. "
    "Deliver his last word very calmly. Speaker 2 is smooth and smug until the last "
    "line. Then his bravado collapses into a tiny, polite request. No narration."
)
MAX_WAV = 12 * 1024 * 1024


def scene(lang):
    return tuple(Turn(ROLES[i % 2], line, pause_ms=pause)
                 for i, (line, pause) in enumerate(zip(
                     LINES[lang], (300, 1350, 400, 450, 1100, 0), strict=True)))


def script(lang):
    return "\n".join(f"Speaker {i % 2 + 1}: {turn.line}" for i, turn in enumerate(scene(lang)))


def piper_take(lang, paths, cancel):
    shared = next((p for p in paths if p), "")
    if not shared:
        raise ValueError("Choose at least one local Piper voice.")
    voices = {name: Piper(path or shared) for name, path in zip(ROLES, paths, strict=True)}
    return render(scene(lang), voices, lang, cancel,
                  {"Grog": {"speed": .90}, "Evil Grog": {"speed": 1.08}})


def reference(path):
    """Bound reads and rebuild PCM, keeping untrusted chunks out of WinMM."""
    source = local(path, ".wav")
    with source.open("rb") as f:
        data = f.read(MAX_WAV + 1)
    if len(data) > MAX_WAV:
        raise ValueError("Choose a WAV under 12 MiB.")
    try:
        with wave.open(io.BytesIO(data)) as wav:
            channels, width, rate, count = wav.getparams()[:4]
            if (channels not in (1, 2) or width != 2 or not 8000 <= rate <= 48000
                    or not 0 < count <= 60 * rate):
                raise ValueError("Choose 16-bit mono or stereo PCM WAV, 8–48 kHz, up to 60 s.")
            samples = array.array("h", wav.readframes(count))
            if len(samples) != channels * count:
                raise ValueError("The WAV is incomplete.")
    except (EOFError, wave.Error, OverflowError, RuntimeError) as exc:
        raise ValueError("Cannot read this WAV. Choose a 16-bit PCM file.") from exc
    # Match the studio's default Piper playback gain. Keep the original file intact.
    result = io.BytesIO()
    with wave.open(result, "wb") as target:
        target.setparams((channels, width, rate, 0, "NONE", ""))
        target.writeframes(array.array("h", (round(s * .65) for s in samples)).tobytes())
    return result.getvalue()


def save_take(path, data):
    dest = Path(path)
    if dest.suffix.lower() != ".wav":
        raise ValueError("Save the Piper take as a WAV.")
    local_path(dest, new=True)
    with dest.open("xb") as f:
        f.write(data)
