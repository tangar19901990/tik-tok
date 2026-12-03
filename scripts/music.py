"""Generated 120 BPM beat bed (no external files, no licensing issues)."""
import subprocess

BPM = 120
BEAT = 60.0 / BPM
CUT_SECONDS = 1.5  # 3 beats: scene cuts land on downbeats


def make_music(duration, target):
    kick = (f"0.9*sin(2*PI*(55+90*exp(-28*mod(t,{BEAT})))*mod(t,{BEAT}))"
            f"*exp(-9*mod(t,{BEAT}))")
    hat = f"0.16*(random(0)-0.5)*exp(-70*mod(t+{BEAT / 2},{BEAT}))"
    bass = f"0.22*sin(2*PI*55*t)*(0.5+0.5*sin(2*PI*t/{BEAT * 4}))"
    expr = f"{kick}+{hat}+{bass}"
    fade_out = max(0.0, duration - 1.2)
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        f"aevalsrc='{expr}':s=44100:d={duration:.2f}",
        "-af",
        "lowpass=f=9000,"
        f"afade=t=in:st=0:d=0.15,afade=t=out:st={fade_out:.2f}:d=1.2,"
        "alimiter=limit=0.95",
        "-ac", "2", "-c:a", "pcm_s16le", str(target),
    ], check=True)
