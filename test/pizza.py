"""One minute of BAWK FM, made to find out if it is funny or a car alarm for ducks.
Voices: CoRal Roest v3 (Chatterbox). Every other sound is made here with maths."""
import base64, difflib, os, re, subprocess, sys, time, traceback
import numpy as np, soundfile as sf, torch
from huggingface_hub import snapshot_download, list_repo_files

SR = 24000
rng = np.random.default_rng(15)
torch.set_num_threads(os.cpu_count())
REPO = "CoRal-project/roest-v3-chatterbox-500m"
print("files", list_repo_files(REPO))
d = snapshot_download(REPO, allow_patterns=["*.safetensors", "*.json", "*.txt", "*.pt", "*.model", "*.wav", "*.md"])
print(open(d + "/README.md").read()[:6000])

# two voices that were given to the public (CC0): one clip each
from datasets import load_dataset, Audio
import io
ref = {}
for name in ("CoRal-project/coral-tts", "alexandrainst/coral-tts"):
    try:
        ds = load_dataset(name, split="train", streaming=True).cast_column("audio", Audio(decode=False))
        for n, r in enumerate(ds):
            who = str(r.get("speaker_id", r.get("speaker", "x")))
            a, sr = sf.read(io.BytesIO(r["audio"]["bytes"]))
            if n == 0: print("columns", {k: str(v)[:60] for k, v in r.items() if k != "audio"})
            if who not in ref and 6 < len(a) / sr < 14:
                sf.write(f"ref_{who}.wav", a, sr); ref[who] = f"ref_{who}.wav"
                f = np.abs(np.fft.rfft(a[: sr * 5])); fr = np.fft.rfftfreq(min(len(a), sr * 5), 1 / sr)
                m = (fr > 70) & (fr < 300); print("voice", who, sr, len(a) / sr, "strongest", fr[m][f[m].argmax()])
            if len(ref) == 2 or n > 12000: break
        break
    except Exception as e: print("dataset", name, repr(e)[:300])
print("ref", ref)

from chatterbox.mtl_tts import ChatterboxMultilingualTTS
model = ChatterboxMultilingualTTS.from_local(d, device="cpu")
from faster_whisper import WhisperModel
ear = WhisperModel("small", device="cpu", compute_type="int8")

import librosa
def pitch(path):
    y, sr = librosa.load(path, sr=16000); f, v, _ = librosa.pyin(y, fmin=60, fmax=400, sr=sr); return float(np.nanmedian(f))
order = sorted(ref.values(), key=pitch); print("pitches", {p: pitch(p) for p in order})
LOW, HIGH = order[0], order[-1]

clean = lambda s: re.sub(r"[^a-zæøå0-9 ]", "", s.lower())
def speak(text, voice, tries=3):
    best = None
    for k in range(tries):
        torch.manual_seed(100 * k + len(text)); t = time.time()
        w = model.generate(text, language_id="da", audio_prompt_path=voice, temperature=0.7).squeeze().cpu().numpy()
        w = librosa.effects.trim(w, top_db=35)[0]
        heard = " ".join(s.text for s in ear.transcribe(librosa.resample(w, orig_sr=model.sr, target_sr=16000), language="da")[0])
        score = difflib.SequenceMatcher(None, clean(text), clean(heard)).ratio()
        print(f"LINE {score:.2f} {len(w)/model.sr:.1f}s made in {time.time()-t:.0f}s | {text} | {heard}", flush=True)
        if best is None or score > best[0]: best = (score, w)
        if score > 0.9: break
    return best[1]

def body(w, size):            # slower and deeper, as from a bigger chest
    return librosa.resample(w, orig_sr=int(SR * size), target_sr=SR) if size != 1 else w
def loud(w, rms=0.11):
    w = w * rms / (np.sqrt(np.mean(w ** 2)) + 1e-9); return np.tanh(w * 1.2) / 1.2
def n(sec): return int(SR * sec)
def env(L, k): return np.exp(-k * np.arange(L) / SR)

def bell():
    t = np.arange(n(1.6)) / SR; o = np.zeros_like(t)
    for at, f in ((0, 660), (0.5, 523)):
        u = np.clip(t - at, 0, None); o += (t >= at) * sum(a * np.sin(2*np.pi*f*h*u) * np.exp(-k*u) for h, a, k in ((1, .5, 4), (2.76, .2, 7), (5.4, .08, 12)))
    return o * 0.3
def boom(sec=1.0, f=70):
    t = np.arange(n(sec)) / SR
    return (np.sin(2*np.pi*(f*t + 30*(1-np.exp(-20*t))/20)) * np.exp(-9*t) + 0.5*np.convolve(rng.normal(size=t.size), np.ones(12)/12, "same") * np.exp(-14*t)) * 0.8
def crash():
    o = np.zeros(n(2.6))
    for _ in range(26):
        L = n(0.5); t = np.arange(L)/SR; at = int(rng.beta(1.2, 3) * n(1.9)); f = rng.uniform(300, 3800)
        o[at:at+L] += rng.uniform(.08, .3) * (np.sin(2*np.pi*f*t) + .6*np.sin(2*np.pi*f*2.71*t) + rng.normal(size=L)*.5) * np.exp(-rng.uniform(9, 30)*t)
    o[:n(1.0)] += boom(1.0, 55); at = n(0.7); o[at:at+n(.8)] += boom(.8, 80)*.7
    return np.tanh(o)
def riff(sec):                # an own, very simple piece of doom
    o = np.zeros(n(sec) + SR); beat = 0.42; notes = [0, 0, 3, 0, 5, 3, 1, 0]
    for i in range(int(sec / beat)):
        f = 55 * 2 ** (notes[i % 8] / 12); L = n(beat * 0.96); t = np.arange(L) / SR; at = n(i * beat)
        s = sum(((g*t*k) % 1 - .5) for g in (f, f*1.498, f*2.003) for k in (1, 1.004)); s = np.tanh(3*s)
        s = np.convolve(s, np.hanning(9)/4.5, "same"); o[at:at+L] += s * .25 * np.minimum(1, (L - np.arange(L))/300)
        if i % 2 == 0: o[at:at+n(.4)] += boom(.4, 60)
        else: q = n(.25); o[at:at+q] += rng.normal(size=q) * env(q, 18) * .4
    return o[:n(sec)]

GROG, THROG, BUD = (LOW, 0.74), (LOW, 0.83), (HIGH, 1.0)
script = [("say", BUD, "Du lytter til Bawk F M. Vi er straks tilbage i studiet."), ("gap", .7),
 ("say", GROG, "Der er femten pizzaer."), ("gap", .5), ("say", GROG, "Og så er der femten pizzaer."), ("gap", .8),
 ("say", GROG, "Og så, er der femten pizzaer."), ("gap", .7),
 ("say", THROG, "Det hedder femogfyrre femten."), ("gap", .6), ("say", GROG, "Throg er så klog."), ("gap", .5),
 ("fx", bell), ("gap", .1), ("say", BUD, "Undskyld, hvem af jer skal betale for de hundrede pizzaer?"), ("gap", 2.6),
 ("say", GROG, "Hvad er hundrede?"), ("gap", .9), ("say", THROG, "Det er et tal, de har fundet på."), ("gap", .7),
 ("say", BUD, "Det bliver otte tusind kroner."), ("gap", 2.2), ("say", GROG, "Grog har femten."), ("gap", 1.1),
 ("fx", lambda: boom(1.0)), ("gap", .05), ("say", BUD, "Nej! Ikke mikserpulten!"), ("gap", -.35), ("fx", crash), ("gap", -1.1), ("music", 9),]

track, music = [np.zeros(n(.4))], None
def put(w, gap=0):
    global out
out = np.zeros(n(120)); pos = n(.4)
for step in script:
    if step[0] == "gap": pos += int(step[1] * SR); continue
    w = loud(body(speak(step[2], step[1][0]), step[1][1])) if step[0] == "say" else step[1]() if step[0] == "fx" else riff(step[1])
    if step[0] == "music":
        f = np.ones(w.size); f[-n(3):] = np.linspace(1, 0, n(3)); w = w * f * .5
    out[pos:pos+w.size] += w; pos += w.size
out = out[:pos + n(.3)]
# a small room round it all
ir = rng.normal(size=n(.22)) * env(n(.22), 28); ir /= np.abs(np.fft.rfft(ir)).max()
wet = np.convolve(out, ir)[:out.size]; out = out + .35 * wet
out *= .89 / np.abs(out).max(); sf.write("pizza.wav", out, SR)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "pizza.wav", "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "44100", "-b:a", "96k", "pizza.mp3"], check=True)
print("DONE", out.size / SR, os.path.getsize("pizza.mp3"))
b = base64.b64encode(open("pizza.mp3", "rb").read()).decode()
for i in range(0, len(b), 4000): print("MP3", b[i:i+4000])
