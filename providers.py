# SPDX-License-Identifier: GPL-3.0-or-later
"""Local voice and language adapters derived from MANTRA BAWK FM. No imports from the player, sockets or automatic installers."""
from __future__ import annotations
from dataclasses import dataclass
import array
import ctypes as c
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from typing import Protocol
import unicodedata
import wave


@dataclass(frozen=True)
class Options:
    lang: str = "da"
    threads: int = 2
    context: int = 2048
    gpu_layers: int = 0
    seconds: int = 18
    volume: int = 65
    speed: float = 1.0
    seed: int = 42

    def check(self):
        if not (self.lang in ("da","en") and 1 <= self.threads <= 8 and
                1024 <= self.context <= 4096 and 0 <= self.gpu_layers <= 32 and
                4 <= self.seconds <= 30 and 0 <= self.volume <= 100 and
                .75 <= self.speed <= 1.4):
            raise ValueError("Check limits")


class TextProvider(Protocol):
    def generate(self, system: str, prompt: str, opt: Options, cancel: threading.Event) -> str: ...


class VoiceProvider(Protocol):
    def render(self, text: str, opt: Options, cancel: threading.Event) -> bytes: ...


def clean(text,limit=160):
    if not isinstance(text,str) or not text.strip() or len(text)>limit:
        raise ValueError("Invalid text")
    if any(unicodedata.category(x).startswith("C") or x in "<>|/@\\[]{}" for x in text):
        raise ValueError("Unsupported characters")
    return " ".join(text.split())


def local_path(path, *, new=False):
    p=Path(path)
    if not p.is_absolute() or ".." in p.parts or str(p).startswith(("\\\\","//")):
        raise ValueError("Choose an absolute local file")
    if os.name=="nt":
        if not re.fullmatch("[a-zA-Z]:",p.drive) or ":" in str(p)[2:]:
            raise ValueError("Invalid drive")
        device=c.create_unicode_buffer(1024)
        if not c.windll.kernel32.QueryDosDeviceW(p.drive,device,len(device)) or not device.value.startswith("\\Device\\HarddiskVolume"):
            raise ValueError("Choose a local disk")
        if p.is_reserved():
            raise ValueError("Choose a regular file")
        for part in reversed(p.parents if new else (p, *p.parents)):
            if part.lstat().st_file_attributes & 1024:
                raise ValueError("No links or cloud placeholders")
    return p


def local(path,ext):
    if Path(path).suffix.lower()!=ext:
        raise ValueError("Choose an absolute local file")
    p=local_path(path)
    if not p.is_file():
        raise ValueError("Missing local file")
    return p


class Discard(Exception):
    pass


def provider_error(name,code,err):
    # Never echo stderr. Models and runtimes can include prompts or user paths.
    err=err.lower()
    if b"no module named" in err and b"piper_tts" in err:
        return "Piper missing in this Python environment · install piper-tts==1.9.2 here"
    if b"no module named" in err:
        return name+" · missing Python dependency in this environment"
    if b"dll load failed" in err or code & 0xffffffff==0xc0000135:
        return name+" · required DLL unavailable. Check the x64 runtime and package."
    if b"invalid_protobuf" in err or b"load model from" in err:
        return name+" · cannot load voice. Check the ONNX download and matching JSON."
    if b"unrecognized arguments" in err or b"invalid argument:" in err:
        return name+" · unsupported options. Check the version in README.md."
    if b"permissionerror" in err or b"access is denied" in err:
        return name+" · access denied. Check local file permissions."
    return f"{name} exited with code {code} · check the local installation and model"


def run(argv,cancel,timeout,data=b"",name="Provider"):
    if cancel.is_set():
        raise Discard()
    env={k:v for k,v in os.environ.items() if not k.startswith(("LLAMA_","HF_"))}
    env.update(PYTHONIOENCODING="utf-8",PYTHONUTF8="1",HF_HUB_OFFLINE="1",OMP_NUM_THREADS="2")
    flags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0
    deadline=time.monotonic()+timeout
    with subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          env=env,creationflags=flags) as p:
        try:
            while not cancel.is_set() and time.monotonic()<deadline:
                try:
                    out,err=p.communicate(data,timeout=.08)
                    if p.returncode:
                        raise ValueError(provider_error(name,p.returncode,err))
                    if cancel.is_set():
                        raise Discard()
                    return out
                except subprocess.TimeoutExpired:
                    data=None
            if cancel.is_set():
                raise Discard()
            raise ValueError(f"{name} timed out after {timeout} seconds")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()


def completion(data):
    # Strip only known terminal decoration and one trailing llama end marker.
    text=data.decode("utf-8-sig")
    text=re.sub(r"\x1b\[[0-9;]*m","",text).strip()
    return re.sub(r"(?:\[end of text\]|<\|im_end\|>|<\|endoftext\|>)\Z","",text).strip()


class Llama:
    """One bounded, single-purpose ChatML completion. Process exit unloads the model."""
    def __init__(self,exe,model):
        self.exe,self.model=exe,model

    def generate(self,system,prompt,opt,cancel):
        return self._complete(system,prompt,opt,cancel,64,40)

    def generate_card(self,system,prompt,opt,cancel):
        return self._complete(system,prompt,opt,cancel,640,120)

    def _complete(self,system,prompt,opt,cancel,tokens,timeout):
        opt.check()
        exe=local(self.exe,".exe" if os.name=="nt" else "")
        if exe.stem.lower()!="llama-completion":
            raise ValueError("Select llama-completion")
        model=local(self.model,".gguf")
        with model.open("rb") as f:
            if f.read(4)!=b"GGUF":
                raise ValueError("Invalid GGUF")
        content=("<|im_start|>system\n"+system+"<|im_end|>\n<|im_start|>user\n"+prompt+
                 "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/"input.txt"
            src.write_bytes(content.encode("utf-8"))
            cmd=[str(exe),"--offline","-m",str(model),"-ngl",str(opt.gpu_layers),
                 "-t",str(opt.threads),"-tb",str(opt.threads),"-c",str(opt.context),
                 "-n",str(tokens),"-no-cnv","--no-display-prompt","--no-escape",
                 "--simple-io","--color","off",
                 "--no-warmup","-s",str(opt.seed),"--temp","0.55","-f",str(src)]
            return completion(run(cmd,cancel,timeout,name="llama-completion"))


class Piper:
    def __init__(self,voice):
        self.voice=voice

    def render(self,text,opt,cancel):
        opt.check()
        try:
            model=local(self.voice,".onnx")
            config=local(str(model)+".json",".json")
        except (OSError,ValueError):
            raise ValueError("Piper · choose a local .onnx with its matching .onnx.json beside it") from None
        with model.open("rb") as f:
            prefix=f.read(96).lstrip().lower()
        if not prefix or prefix.startswith((b"version https://git-lfs",b"<html",b"<!doctype")):
            raise ValueError("Piper · download the actual ONNX voice file from its Files page")
        if config.stat().st_size>262144:
            raise ValueError("Voice configuration too large")
        try:
            info=json.loads(config.read_text(encoding="utf-8-sig"))
        except (OSError,ValueError):
            raise ValueError("Piper · unreadable voice .onnx.json") from None
        if not isinstance(info,dict) or not isinstance(info.get("language"),dict):
            raise ValueError("Piper · invalid voice configuration")
        if not isinstance(info["language"].get("code"),str) or info["language"]["code"].split("_")[0]!=opt.lang or info.get("phoneme_type")!="espeak":
            raise ValueError("Choose a matching Danish or English eSpeak-based Piper voice")
        data=run([sys.executable,"-I","-X","utf8","-m","piper_tts","-m",str(model),
                  "-c",str(config),"--length-scale",str(1/opt.speed),"-f","-"],cancel,30,
                 (clean(text,440)+"\n").encode(),name="Piper")
        return level(data,opt)


def level(data,opt):
    with wave.open(io.BytesIO(data),"rb") as src:
        rate=src.getframerate()
        if (src.getsampwidth()!=2 or src.getnchannels()!=1 or not 8000<=rate<=48000 or
            not 0<src.getnframes()<=rate*opt.seconds):
            raise ValueError("Unsupported or overlong voice clip")
        samples=array.array("h",src.readframes(src.getnframes()))
        if len(samples)!=src.getnframes():
            raise ValueError("Truncated clip")
    dest=io.BytesIO()
    with wave.open(dest,"wb") as w:
        w.setparams((1,2,rate,0,"NONE",""))
        w.writeframes(array.array("h",(round(s*opt.volume/100) for s in samples)).tobytes())
    return dest.getvalue()
