"""The same three lines from every engine. Usage: stemme.py ENGINE"""
import base64, difflib, io, os, re, subprocess, sys, time, inspect
import numpy as np, soundfile as sf
who = sys.argv[1]
LINES = ["Mester. Den nye video er kommet, og anden er færdig om et kvarter. Igor har allerede dækket bord.",
         "Godaften, og velkommen til. I aften skal vi høre en plade fra halvfemserne, og så har nogen bestilt alt for mange pizzaer.",
         "Undskyld, men hvem af jer har egentlig tænkt sig at betale for det her?"]
def ref():
    from huggingface_hub import HfFileSystem, hf_hub_download
    import pyarrow.parquet as pq
    fs = HfFileSystem(); p = sorted(fs.glob("datasets/CoRal-project/coral-tts/**/*.parquet"))[0]
    with fs.open(p) as f:
        for b in pq.ParquetFile(f).iter_batches(batch_size=20):
            for r in b.to_pylist():
                a, sr = sf.read(io.BytesIO(r["audio"]["bytes"]))
                if r["speaker_id"] == "mic" and 8 < len(a) / sr < 13:
                    sf.write("ref.wav", a, sr); print("ref", len(a) / sr, r["text"]); return "ref.wav", r["text"]
def show(o):
    try: print(inspect.signature(o)); print((inspect.getdoc(o) or "")[:1500])
    except Exception as e: print(e)
def make():
    if who in ("roest500", "chatterbox"):
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS as T
        r, _ = ref()
        if who == "roest500":
            from huggingface_hub import snapshot_download
            m = T.from_local(snapshot_download("CoRal-project/roest-v3-chatterbox-500m", allow_patterns=["*.safetensors","*.json","*.txt","*.pt","*.model"]), device="cpu")
        else: show(T.from_pretrained); m = T.from_pretrained(device="cpu")
        return m.sr, lambda s: m.generate(s, language_id="da", audio_prompt_path=r, temperature=0.7).squeeze().numpy()
    if who == "roest350":
        from chatterbox.tts_turbo import ChatterboxTurboTTS as T
        from huggingface_hub import snapshot_download
        m = T.from_local(snapshot_download("CoRal-project/roest-v3-chatterbox-350m", allow_patterns=["*.safetensors","*.json","*.txt","*.pt","*.model"]), "cpu")
        return m.sr, lambda s: m.generate(s, temperature=0.7).squeeze().numpy()
    if who == "supertonic":
        from supertonic import TTS
        show(TTS.__init__); show(TTS.synthesize); m = TTS(auto_download=True); st = m.get_voice_style(voice_name="M1")
        return getattr(m, "sample_rate", 44100), lambda s: np.asarray(m.synthesize(s, voice_style=st, lang="da")[0]).squeeze()
    if who == "voxcpm":
        from voxcpm import VoxCPM
        show(VoxCPM.generate); r, _ = ref(); m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False)
        return m.tts_model.sample_rate, lambda s: np.asarray(m.generate(text=s, reference_wav_path=r, inference_timesteps=10)).squeeze()
    if who == "piper":
        subprocess.run([sys.executable, "-m", "piper.download_voices", "da_DK-talesyntese-medium"], check=True)
        def go(s):
            subprocess.run([sys.executable, "-m", "piper", "-m", "da_DK-talesyntese-medium", "-f", "p.wav", "--", s], check=True); return sf.read("p.wav")[0]
        go("Hej."); return sf.info("p.wav").samplerate, go
    if who == "plapre":
        from plapre import Plapre
        show(Plapre.__init__); show(Plapre.speak); print([x for x in dir(Plapre) if x[0] != "_"]); m = Plapre("syvai/plapre-nano-v3")
        def go(s): m.speak(s, output="p.wav"); return sf.read("p.wav")[0]
        go("Hej med dig."); return sf.info("p.wav").samplerate, go
t = time.time(); sr, go = make(); print("RESULT loaded", round(time.time() - t))
from faster_whisper import WhisperModel
ear = WhisperModel("small", device="cpu", compute_type="int8"); parts = []; total = used = 0
clean = lambda s: re.sub(r"[^a-zæøå0-9 ]", "", s.lower())
for s in LINES:
    t = time.time(); w = np.asarray(go(s), dtype=np.float32); used += time.time() - t; total += len(w) / sr
    sf.write("l.wav", w, sr); heard = " ".join(x.text for x in ear.transcribe(__import__("librosa").load("l.wav", sr=16000)[0], language="da")[0])
    print(f"RESULT {who} match {difflib.SequenceMatcher(None, clean(s), clean(heard)).ratio():.2f} | {heard}", flush=True)
    parts += [w, np.zeros(int(sr * .8), np.float32)]
print(f"RESULT {who} speech {total:.1f}s made in {used:.0f}s = {used/total:.1f}x, rate {sr}")
sf.write("o.wav", np.concatenate(parts), sr)
subprocess.run(["ffmpeg","-y","-loglevel","error","-i","o.wav","-af","loudnorm=I=-16:TP=-1.5","-ar","44100","-ac","1","-b:a","128k","o.mp3"], check=True)
b = base64.b64encode(open("o.mp3","rb").read()).decode()
for i in range(0, len(b), 4000): print("MP3", b[i:i+4000])
