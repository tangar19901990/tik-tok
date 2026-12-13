"""Pick the clearest open-source Ukrainian voice for a GT TIRES video.

Each candidate voice reads the same test phrase; faster-whisper transcribes it
and the voice with the fewest word errors (WER) wins. Writes:
  output/tts-sample-<engine>-<voice>.mp3   (listen and compare)
  output/tts-compare.json                  (WER table + choice)
"""
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
TMP = ROOT / "temp" / "tts-compare"
VENVS = {"ukrainian-tts": os.environ.get("VENV_UKRTTS", "/tmp/venv-ukrtts"),
         "tts_uk": os.environ.get("VENV_TTSUK", "/tmp/venv-ttsuk")}
CANDIDATES = [("tts_uk", "mykyta"), ("ukrainian-tts", "Mykyta"), ("ukrainian-tts", "Dmytro"),
              ("ukrainian-tts", "Oleksa"), ("tts_uk", "tetiana"), ("ukrainian-tts", "Tetiana")]
PHRASE = ("Шина тепла вже після півтора кілометра, тож краще, щоб авто постояло "
          "близько трьох годин. Нижчий індекс, ніж вказав виробник авто, ставити не можна.")


def norm(text):
    text = text.lower().replace("’", "'").replace("ʼ", "'")
    return re.findall(r"[а-щьюяіїєґ']+", text)


def wer(ref, hyp):
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = d[j]
            d[j] = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev = cur
    return d[len(h)] / max(1, len(r))


def main():
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    from faster_whisper import WhisperModel
    asr = WhisperModel("small", device="cpu", compute_type="int8")
    rows = []
    for engine, voice in CANDIDATES:
        wav = TMP / f"{engine}-{voice}.wav"
        jobs = TMP / f"jobs-{engine}-{voice}.json"
        jobs.write_text(json.dumps([{"text": PHRASE, "out": str(wav)}], ensure_ascii=False), encoding="utf-8")
        py = Path(VENVS[engine]) / "bin" / "python"
        res = subprocess.run([str(py), str(ROOT / "scripts" / "tts_render.py"), engine, voice, str(jobs)],
                             capture_output=True, text=True)
        if res.returncode != 0 or not wav.exists():
            print(f"{engine}/{voice}: FAILED\n{res.stderr[-1500:]}")
            rows.append({"engine": engine, "voice": voice, "ok": False})
            continue
        segs, _ = asr.transcribe(str(wav), language="uk", beam_size=5)
        heard = " ".join(s.text for s in segs).strip()
        score = wer(PHRASE, heard)
        mp3 = OUT / f"tts-sample-{engine}-{voice}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "128k", str(mp3)], check=True)
        print(f"{engine}/{voice}: WER {score:.2f} | {heard}")
        rows.append({"engine": engine, "voice": voice, "ok": True, "wer": round(score, 3),
                     "heard": heard, "sample": mp3.name})
    good = [r for r in rows if r.get("ok")]
    if not good:
        raise SystemExit("no open-source TTS engine worked")
    best = min(good, key=lambda r: (r["wer"], CANDIDATES.index((r["engine"], r["voice"]))))
    result = {"phrase": PHRASE, "results": rows, "choice": {"engine": best["engine"], "voice": best["voice"]}}
    (OUT / "tts-compare.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("CHOICE:", best["engine"], best["voice"], best["wer"])


if __name__ == "__main__":
    main()
