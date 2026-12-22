# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic provider checks derived from MANTRA BAWK FM."""
import io
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import wave
from providers import (Options, Llama, Piper, Discard, run, completion, provider_error, local, level)
from jobs import Jobs


class Providers(unittest.TestCase):
    def setUp(self):
        self.cancel=threading.Event()

    def test_completion(self):
        self.assertEqual(completion(b"\xef\xbb\xbfHello\x1b[0m [end of text]\r\n"),"Hello")

    def test_local_command(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/("llama-completion.exe" if os.name=="nt" else "llama-completion")
            exe.touch()
            model=Path(d)/"test.gguf"
            model.write_bytes(b"GGUF")
            with patch("providers.run",return_value=b"Hello.") as stub:
                text=Llama(exe,model).generate("Test","Fixture prompt",Options(),self.cancel)
                self.assertEqual(text,"Hello.")
                argv=stub.call_args.args[0]
                self.assertIn("--offline",argv)
                self.assertNotIn("Fixture prompt",argv)
                self.assertFalse(Path(argv[argv.index("-f")+1]).exists())
                self.assertEqual(argv[argv.index("-n")+1],"64")
                Llama(exe,model).generate_card("System","Private idea",Options(),self.cancel)
                argv,_,timeout=stub.call_args.args
                self.assertEqual(argv[argv.index("-n")+1],"640")
                self.assertEqual(timeout,120)
                self.assertIn("--offline",argv)
                self.assertNotIn("Private idea",argv)
                self.assertFalse(Path(argv[argv.index("-f")+1]).exists())

    def test_diagnostics(self):
        for msg,hint in ((b"No module named piper_tts","Piper missing"),(b"DLL load failed","DLL"),
                         (b"Invalid_Protobuf","ONNX"),(b"unknown error","code 1")):
            result=provider_error("Piper",1,b"C:\\private\\secret "+msg)
            self.assertIn(hint,result)
            self.assertNotIn("private",result)
        with self.assertRaisesRegex(ValueError,"Piper missing"):
            run([sys.executable,"-c","import sys;sys.exit('No module named piper_tts')"],
                self.cancel,5,name="Piper")
        # Windows pipes must deliver UTF-8 once across repeated communicate timeouts.
        data="Hønen læser højt.\n".encode()
        self.assertEqual(run([sys.executable,"-c",
            "import sys,time;time.sleep(.25);sys.stdout.buffer.write(sys.stdin.buffer.read())"],
            self.cancel,5,data),data)

    def test_voice_files(self):
        with tempfile.TemporaryDirectory() as d:
            model=Path(d)/"voice.onnx"
            voice=Piper(model)
            model.write_bytes(b"version https://git-lfs.github.com/spec/v1")
            with self.assertRaisesRegex(ValueError,"onnx.json"):
                voice.render("Hej",Options(),self.cancel)
            config=Path(str(model)+".json")
            config.write_text('{"language":{"code":"da_DK"},"phoneme_type":"espeak"}')
            with self.assertRaisesRegex(ValueError,"actual ONNX"):
                voice.render("Hej",Options(),self.cancel)
            model.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError,"matching Danish"):
                voice.render("Hi",Options(lang="en"),self.cancel)
            data=io.BytesIO()
            with wave.open(data,"wb") as w:
                w.setparams((1,2,16000,0,"NONE",""))
                w.writeframes(bytes(32000))
            with patch("providers.run",return_value=data.getvalue()) as stub:
                self.assertEqual(voice.render("Hønen",Options(),self.cancel),data.getvalue())
                args=stub.call_args.args
                self.assertEqual(args[0][:6],[sys.executable,"-I","-X","utf8","-m","piper_tts"])
                self.assertEqual(args[3],"Hønen\n".encode())

    def test_audio(self):
        data=io.BytesIO()
        with wave.open(data,"wb") as w:
            w.setparams((1,2,16000,0,"NONE",""))
            w.writeframes(b"\x20\x00"*80000)
        with self.assertRaises(ValueError):
            level(data.getvalue(),Options(seconds=4))
        with wave.open(io.BytesIO(level(data.getvalue(),Options(volume=0)))) as w:
            self.assertEqual(w.readframes(1),b"\0\0")

    def test_missing(self):
        with self.assertRaises(ValueError):
            local(r"\\server\file.gguf",".gguf")
        with self.assertRaises(ValueError):
            Llama("","").generate("","",Options(),self.cancel)
        with self.assertRaises(ValueError):
            Piper("").render("Hello",Options(),self.cancel)

    def test_cancel(self):
        timer=threading.Timer(.25,self.cancel.set)
        timer.start()
        start=time.monotonic()
        with self.assertRaises(Discard):
            run([sys.executable,"-c","import time;time.sleep(20)"],self.cancel,10)
        self.assertLess(time.monotonic()-start,5)
        jobs=Jobs()
        started=threading.Event()
        def slow(cancel):
            started.set()
            cancel.wait(2)
            return "stale"
        jobs.submit(slow)
        self.assertTrue(started.wait(1))
        jobs.submit(lambda c:"fresh")
        for _ in range(100):
            msg=jobs.poll()
            if msg:
                break
            time.sleep(.02)
        self.assertEqual(msg[0],"fresh")
        self.assertIsNone(jobs.poll())
