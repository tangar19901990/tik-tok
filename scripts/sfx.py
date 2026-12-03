"""Generated sound design: beat-aligned whooshes, opening impact, closing riser."""
import subprocess
from pathlib import Path

IMPACT = "0.95*sin(2*PI*(70-45*t)*t)*exp(-7*t)+0.35*(random(0)-0.5)*exp(-45*t)"
RISER = "0.35*sin(2*PI*(180+700*t/1.2)*t)*min(1,t/1.2)"


def _gen(expr, dur, target, af):
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        f"aevalsrc='{expr}':s=44100:d={dur:.2f}",
        "-af", af, "-ac", "2", "-c:a", "pcm_s16le", str(target),
    ], check=True)


def make_sfx(duration, target, cut=1.5):
    folder = Path(target).parent
    impact = folder / "sfx-impact.wav"
    riser = folder / "sfx-riser.wav"
    bed = folder / "sfx-whoosh.wav"

    _gen(IMPACT, 0.6, impact, "alimiter=limit=0.95")
    _gen(RISER, 1.2, riser, "highpass=f=150,afade=t=out:st=1.05:d=0.15")

    window = cut * 0.30
    phase = f"mod(t+{window / 2:.3f},{cut})"
    whoosh = (f"0.5*(random(0)-0.5)*between({phase},0,{window:.3f})"
              f"*sin(PI*{phase}/{window:.3f})")
    _gen(whoosh, duration, bed, "highpass=f=400,lowpass=f=7000")

    riser_ms = int(max(0.0, duration - 1.6) * 1000)
    subprocess.run([
        "ffmpeg", "-y", "-i", str(impact), "-i", str(riser), "-i", str(bed),
        "-filter_complex",
        "[0:a]adelay=0|0[i];"
        f"[1:a]adelay={riser_ms}|{riser_ms}[r];"
        "[2:a]volume=0.8[b];"
        "[i][r][b]amix=inputs=3:duration=longest:dropout_transition=0:normalize=0,"
        "alimiter=limit=0.95[a]",
        "-map", "[a]", "-t", f"{duration:.2f}",
        "-ac", "2", "-c:a", "pcm_s16le", str(target),
    ], check=True)
