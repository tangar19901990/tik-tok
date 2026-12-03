"""Quiet generated ambient pad (no external files, no licensing issues)."""
import subprocess

PERIOD = 5.0  # seconds per chord
CHORDS = [  # Am, F, C, G - low and warm
    [110.00, 164.81, 220.00, 261.63, 329.63],
    [87.31, 130.81, 174.61, 220.00, 261.63],
    [130.81, 196.00, 261.63, 329.63, 392.00],
    [98.00, 146.83, 196.00, 246.94, 293.66],
]


def make_music(duration, target):
    chord_terms = []
    for index, notes in enumerate(CHORDS):
        waves = "+".join(f"sin(2*PI*{f}*t)" for f in notes)
        chord_terms.append(f"eq(mod(floor(t/{PERIOD}),{len(CHORDS)}),{index})*({waves})")
    envelope = f"pow(sin(PI*mod(t,{PERIOD})/{PERIOD}),2)"
    expr = f"0.09*{envelope}*(" + "+".join(chord_terms) + ")"
    fade_out = max(0.0, duration - 2.0)
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i",
        f"aevalsrc='{expr}':s=44100:d={duration:.2f}",
        "-af",
        "lowpass=f=1400,aecho=0.8:0.55:90:0.35,"
        f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out:.2f}:d=2",
        "-ac", "2", "-c:a", "pcm_s16le", str(target),
    ], check=True)
