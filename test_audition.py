# SPDX-License-Identifier: GPL-3.0-or-later
import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

import audition
from providers import Discard
from test_forge import voice


class Audition(unittest.TestCase):
    def test_piper_matches_external_script_exactly(self):
        for lang in ("da", "en"):
            with patch("providers.Piper.render", autospec=True, return_value=voice()) as synth:
                clip = audition.piper_take(lang, ("first", "second"), threading.Event())
            lines = audition.script(lang).splitlines()
            self.assertEqual(len(lines), 6)
            self.assertEqual(len(synth.call_args_list), 6)
            for i, call in enumerate(synth.call_args_list):
                actor, spoken, options, _ = call.args
                self.assertEqual(lines[i], f"Speaker {i%2+1}: {spoken}")
                self.assertEqual(actor.voice, ("first", "second")[i%2])
                self.assertEqual(options.lang, lang)
            with wave.open(io.BytesIO(clip)) as w:
                self.assertEqual(w.getnframes(), 16000 * 9.6)

    def test_one_voice_is_enough_and_stop_discards(self):
        cancel = threading.Event()
        with patch("providers.Piper.render", autospec=True, return_value=voice()) as synth:
            audition.piper_take("da", ("", "one"), cancel)
            self.assertEqual({call.args[0].voice for call in synth.call_args_list}, {"one"})
            cancel.set()
            with self.assertRaises(Discard):
                audition.piper_take("en", ("one", ""), cancel)
            self.assertEqual(synth.call_count, 6)

    def test_local_files_only_no_replacement_or_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "take.wav"
            data = voice(24000)
            audition.save_take(path, data + b"extra")
            with self.assertRaises(FileExistsError):
                audition.save_take(path, b"x")
            self.assertEqual(audition.reference(path), data)
            self.assertEqual(path.read_bytes(), data + b"extra")
            for bad in (b"", data[:-100], b"not a wav file", voice(7999)):
                path.write_bytes(bad)
                with self.assertRaises(ValueError):
                    audition.reference(path)
            with patch("audition.MAX_WAV", 32), self.assertRaises(ValueError):
                audition.reference(path)
            for bad in ("relative.wav", r"\\server\share\file.wav", str(path.with_suffix(".txt"))):
                with self.assertRaises(ValueError):
                    audition.save_take(bad, data)
                with self.assertRaises(ValueError):
                    audition.reference(bad)

    def test_stereo_playback_gain_and_limit(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "file.wav"
            for seconds in (1, 61):
                with wave.open(str(path), "wb") as w:
                    w.setparams((2, 2, 8000, 0, "NONE", ""))
                    w.writeframes(b"\x64\0\x9c\xff" * (8000 * seconds))
                if seconds > 60:
                    with self.assertRaises(ValueError):
                        audition.reference(path)
                else:
                    with wave.open(io.BytesIO(audition.reference(path))) as w:
                        self.assertEqual(w.getnchannels(), 2)
                        self.assertEqual(w.readframes(1), b"\x41\0\xbf\xff")
