"""Render a batch of Ukrainian phrases with one open-source TTS engine.

Run inside the engine's own virtualenv:
    python tts_render.py <engine> <voice> <jobs.json>
jobs.json: [{"text": "...", "out": "/path/file.wav"}, ...]
Engines: ukrainian-tts (github.com/robinhad/ukrainian-tts, MIT),
         tts_uk (github.com/egorsmkv/tts_uk, MIT).
"""
import json
import sys

import numpy as np
import soundfile as sf


def main():
    engine, voice, jobs_path = sys.argv[1:4]
    jobs = json.load(open(jobs_path, encoding="utf-8"))
    if engine == "ukrainian-tts":
        from ukrainian_tts.tts import TTS, Voices, Stress
        tts = TTS(device="cpu")
        v = getattr(Voices, voice).value
        for j in jobs:
            with open(j["out"], "wb") as f:
                _, accented = tts.tts(j["text"], v, Stress.Dictionary.value, f)
            print("accented:", accented, flush=True)
    elif engine == "tts_uk":
        from tts_uk.inference import synthesis
        for j in jobs:
            _, wave, _ = synthesis(
                text=j["text"], voice=voice, n_takes=1, use_latest_take=False,
                token_dur_scaling=1, f0_mean=0, f0_std=0, energy_mean=0, energy_std=0,
                sigma_decoder=0.8, sigma_token_duration=0.666, sigma_f0=1, sigma_energy=1)
            sf.write(j["out"], np.squeeze(wave.detach().cpu().numpy()), 44100, subtype="PCM_16")
            print("done:", j["out"], flush=True)
    else:
        raise SystemExit(f"unknown engine {engine}")


if __name__ == "__main__":
    main()
