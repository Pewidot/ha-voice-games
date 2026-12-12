"""Synthesize the sound effects and the background music of Voice Games.

Everything is generated from scratch (oscillators, noise and envelopes); no
samples are used. Run:  python tools/make_sounds.py  (needs numpy and ffmpeg)
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = (
    Path(__file__).resolve().parents[1] / "custom_components" / "voice_games" / "sounds"
)
RNG = np.random.default_rng(7)


# -- basics ------------------------------------------------------------------


def midi(note: float) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


def n(name: str) -> float:
    """'C4' -> frequency."""
    names = {
        "C": 0,
        "C#": 1,
        "D": 2,
        "D#": 3,
        "E": 4,
        "F": 5,
        "F#": 6,
        "G": 7,
        "G#": 8,
        "A": 9,
        "A#": 10,
        "B": 11,
    }
    pitch, octave = name[:-1], int(name[-1])
    return midi(12 * (octave + 1) + names[pitch])


def t(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def env(
    length: int, attack=0.005, decay=0.2, sustain=0.0, release=0.05, hold=None
) -> np.ndarray:
    """ADSR envelope with exponential decay."""
    total = length / SR
    a = np.minimum(np.arange(length) / SR / max(attack, 1e-4), 1.0)
    time = np.arange(length) / SR
    d = sustain + (1 - sustain) * np.exp(
        -np.maximum(time - attack, 0) / max(decay, 1e-4)
    )
    out = a * d
    if release:
        end = total if hold is None else min(hold + release, total)
        rel_start = end - release
        r = np.clip((end - time) / release, 0, 1)
        out *= np.where(time > rel_start, r, 1.0)
    return out


def sine(f, dur, phase=0.0):
    return np.sin(2 * np.pi * f * t(dur) + phase)


def saw(f, dur, harmonics=24):
    x = t(dur)
    out = np.zeros_like(x)
    for k in range(1, harmonics + 1):
        if f * k > SR / 2.2:
            break
        out += np.sin(2 * np.pi * f * k * x) / k
    return out * 0.6


def square(f, dur, harmonics=15):
    x = t(dur)
    out = np.zeros_like(x)
    for k in range(1, harmonics * 2, 2):
        if f * k > SR / 2.2:
            break
        out += np.sin(2 * np.pi * f * k * x) / k
    return out * 0.8


def bell(f, dur, decay=0.6, index=2.5, ratio=3.5):
    """Small FM bell."""
    x = t(dur)
    mod_env = np.exp(-x / (decay * 0.4))
    tone = np.sin(
        2 * np.pi * f * x + index * mod_env * np.sin(2 * np.pi * f * ratio * x)
    )
    return tone * env(len(x), 0.002, decay, 0, 0.05)


def noise(dur):
    return RNG.uniform(-1, 1, int(dur * SR))


def lowpass(x, cutoff, order=2):
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    spec /= (1 + (freqs / cutoff) ** (2 * order)) ** 0.5
    return np.fft.irfft(spec, len(x))


def highpass(x, cutoff, order=2):
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    with np.errstate(divide="ignore"):
        spec *= 1 / (1 + (cutoff / np.maximum(freqs, 1e-3)) ** (2 * order)) ** 0.5
    return np.fft.irfft(spec, len(x))


def reverb(x, seconds=1.2, mix=0.25):
    ir_len = int(seconds * SR)
    ir = RNG.normal(0, 1, ir_len) * np.exp(-np.arange(ir_len) / SR / (seconds / 5))
    ir = lowpass(ir, 6000)
    ir /= np.sqrt(np.sum(ir**2))
    size = len(x) + ir_len
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)
    out = np.zeros(size)
    out[: len(x)] += x * (1 - mix)
    out += wet * mix
    return out


def mix(length: float, *parts):
    """Mix (start_seconds, signal, gain) parts into one buffer."""
    out = np.zeros(int(length * SR))
    for start, sig, gain in parts:
        i = int(start * SR)
        seg = sig[: max(0, len(out) - i)]
        out[i : i + len(seg)] += seg * gain
    return out


def brass(f, dur, bright=1.0):
    """Synth brass: detuned saws with an opening filter."""
    raw = saw(f, dur) + saw(f * 1.004, dur) + 0.5 * saw(f * 0.5, dur)
    x = t(dur)
    sweep = 400 + 3000 * bright * (1 - np.exp(-x / 0.08))
    # time-varying filter approximated in slices
    out = np.zeros_like(raw)
    step = int(0.02 * SR)
    for i in range(0, len(raw), step):
        seg = raw[max(0, i - step) : i + step * 2]
        filtered = lowpass(seg, float(sweep[min(i, len(sweep) - 1)]))
        off = i - max(0, i - step)
        out[i : i + step] = filtered[off : off + step][: len(out[i : i + step])]
    return out * env(len(x), 0.03, 0.6, 0.55, 0.12)


def chord(notes, dur, voice=brass, **kw):
    return sum(voice(n(x), dur, **kw) for x in notes) / len(notes)


def kick(dur=0.35):
    x = t(dur)
    f = 45 + 90 * np.exp(-x / 0.04)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(len(x), 0.001, 0.12, 0, 0.05)


def snare(dur=0.18):
    x = t(dur)
    body = sine(190, dur) * np.exp(-x / 0.03)
    hiss = highpass(noise(dur), 1500) * np.exp(-x / 0.05)
    return body * 0.4 + hiss * 0.8


def hat(dur=0.05):
    return highpass(noise(dur), 7000) * env(int(dur * SR), 0.001, 0.015, 0, 0.01)


def crash(dur=1.6):
    return highpass(noise(dur), 4000) * env(int(dur * SR), 0.002, 0.5, 0, 0.2)


def clap_crowd(dur, density=90):
    """Synthetic applause: many short filtered noise bursts."""
    out = np.zeros(int(dur * SR))
    count = int(dur * density)
    for _ in range(count):
        start = RNG.uniform(0, dur - 0.05)
        clap = highpass(noise(0.03), RNG.uniform(900, 1800)) * np.exp(-t(0.03) / 0.006)
        i = int(start * SR)
        out[i : i + len(clap)] += clap * RNG.uniform(0.3, 1.0)
    return lowpass(out, 7000)


def pop(f0, f1, dur=0.07):
    x = t(dur)
    f = f0 + (f1 - f0) * (x / dur) ** 0.5
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(len(x), 0.002, 0.03, 0, 0.02)


def finish(x, peak_db=-1.0, fade=0.02, trim_db=-45.0):
    """Normalize; for one-shots cut the silent reverb tail and fade out."""
    x = x - np.mean(x)
    x = x / (np.max(np.abs(x)) + 1e-9)
    f = int(fade * SR)
    if f:
        loud = np.nonzero(np.abs(x) > 10 ** (trim_db / 20))[0]
        end = min(len(x), loud[-1] + int(0.05 * SR)) if len(loud) else len(x)
        x = x[:end]
        f = min(int(0.25 * SR), end // 4)
        x[-f:] *= np.linspace(1, 0, f) ** 2
        x[: int(0.002 * SR)] *= np.linspace(0, 1, int(0.002 * SR))
    return x * 10 ** (peak_db / 20)


# -- sounds ------------------------------------------------------------------


def s_intro():
    roll_len = 1.1
    roll = np.zeros(int(roll_len * SR))
    pos = 0.0
    while pos < roll_len - 0.05:
        gap = 0.09 - 0.06 * (pos / roll_len)
        hit = snare(0.12) * (0.25 + 0.75 * pos / roll_len)
        i = int(pos * SR)
        roll[i : i + len(hit)] += hit[: len(roll) - i]
        pos += gap
    stab = chord(["C4", "E4", "G4", "C5"], 0.5)
    arp = [bell(n(x), 0.7, 0.5) for x in ("G5", "C6", "E6", "G6")]
    final = chord(["C4", "G4", "C5", "E5", "G5"], 1.5)
    shimmer = bell(n("C7"), 1.4, 0.9, index=1.2) + bell(n("G7"), 1.4, 0.7, index=1.0)
    x = mix(
        3.4,
        (0.0, roll, 0.7),
        (1.1, kick(), 0.9),
        (1.1, crash(), 0.25),
        (1.1, stab, 0.8),
        (1.28, arp[0], 0.35),
        (1.40, arp[1], 0.35),
        (1.52, arp[2], 0.35),
        (1.64, arp[3], 0.35),
        (1.8, kick(), 0.9),
        (1.8, crash(2.0), 0.3),
        (1.8, final, 0.9),
        (1.82, shimmer, 0.2),
    )
    return finish(reverb(x, 1.4, 0.22))


def s_players():
    parts = [
        (0.0, pop(300, 900), 0.9),
        (0.14, pop(380, 1100), 0.9),
        (0.28, pop(460, 1350), 0.9),
    ]
    parts.append((0.42, bell(n("E7"), 0.6, 0.4, index=1.0), 0.25))
    return finish(reverb(mix(1.1, *parts), 0.8, 0.2))


def s_round():
    whoosh_len = 0.65
    x = t(whoosh_len)
    w = noise(whoosh_len)
    w = sum(
        lowpass(highpass(w, 300 + 2500 * k / 6), 900 + 5000 * k / 6)
        * np.exp(-((x / whoosh_len - k / 6) ** 2) / 0.02)
        for k in range(7)
    )
    timp = (
        sine(n("D2"), 0.9) * np.exp(-t(0.9) / 0.25)
        + sine(n("D3"), 0.9) * np.exp(-t(0.9) / 0.15) * 0.3
    )
    stab = chord(["D4", "F#4", "A4", "D5"], 0.7)
    return finish(
        reverb(
            mix(
                1.7,
                (0.0, w * (x / whoosh_len) ** 2, 0.6),
                (0.62, timp, 0.9),
                (0.62, stab, 0.7),
            ),
            1.2,
            0.25,
        )
    )


def s_question():
    return finish(
        reverb(
            mix(
                1.5,
                (0.0, bell(n("E5"), 1.0, 0.7), 0.8),
                (0.22, bell(n("A5"), 1.2, 0.8), 0.9),
            ),
            1.0,
            0.25,
        )
    )


def s_correct():
    notes = ("C6", "E6", "G6", "C7")
    parts = [(i * 0.07, bell(n(x), 0.8, 0.5), 0.6) for i, x in enumerate(notes)]
    parts.append(
        (
            0.28,
            chord(
                ["C5", "E5", "G5"],
                0.6,
                voice=lambda f, d: sine(f, d) * env(int(d * SR), 0.01, 0.4),
            ),
            0.5,
        )
    )
    parts.append((0.3, bell(n("G7"), 0.6, 0.4, index=0.8), 0.2))
    return finish(reverb(mix(1.2, *parts), 0.9, 0.2))


def s_wrong():
    buzz = (square(n("A#2"), 0.45) + square(n("A#2") * 1.03, 0.45)) * env(
        int(0.45 * SR), 0.005, 2.0, 1.0, 0.04
    )
    x = t(0.7)
    f = 150 * np.exp(-x / 0.5) + 60
    bwomp = lowpass(
        np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * 0.6
        + np.sin(2 * np.pi * np.cumsum(f) / SR),
        900,
    ) * env(len(x), 0.01, 0.4, 0.3, 0.15)
    return finish(
        reverb(
            mix(1.25, (0.0, lowpass(buzz, 2500), 0.6), (0.48, bwomp, 0.9)), 0.7, 0.15
        )
    )


def s_accept():
    return finish(
        reverb(
            mix(
                0.6,
                (0.0, bell(n("A6"), 0.5, 0.3, index=1.5), 0.8),
                (0.05, bell(n("E7"), 0.4, 0.25, index=1.0), 0.4),
            ),
            0.6,
            0.2,
        )
    )


def s_finale():
    fan = ("G4", "C5", "E5", "G5")
    parts = [(i * 0.13, brass(n(x), 0.3), 0.7) for i, x in enumerate(fan)]
    big = chord(["C4", "G4", "C5", "E5", "G5"], 2.8)
    vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t(2.8))
    parts += [
        (0.55, big * vib, 0.9),
        (0.55, kick(), 0.9),
        (0.55, crash(2.5), 0.3),
        (0.6, bell(n("C7"), 2.0, 1.0, index=1.0), 0.2),
        (
            0.5,
            clap_crowd(3.6)
            * np.minimum(t(3.6) / 0.6, 1)
            * np.minimum((3.6 - t(3.6)) / 1.2, 1),
            0.35,
        ),
    ]
    return finish(reverb(mix(4.2, *parts), 1.6, 0.22))


def s_outro():
    notes = ("G5", "E5", "C5")
    parts = [(i * 0.16, bell(n(x), 0.9, 0.6), 0.6) for i, x in enumerate(notes)]
    pad = chord(
        ["C4", "G4", "E5"],
        1.6,
        voice=lambda f, d: (
            (sine(f, d) + 0.3 * sine(f * 2, d)) * env(int(d * SR), 0.05, 0.9)
        ),
    )
    parts.append((0.48, pad, 0.6))
    return finish(reverb(mix(2.3, *parts), 1.2, 0.3))


def s_menu():
    return finish(
        reverb(
            mix(
                1.0,
                (0.0, pop(400, 1000), 0.6),
                (0.08, bell(n("C6"), 0.6, 0.4), 0.6),
                (0.22, bell(n("G6"), 0.7, 0.5), 0.6),
            ),
            0.8,
            0.2,
        )
    )


# -- music loop ------------------------------------------------------------------


def s_music_loop():
    bpm = 120
    beat = 60 / bpm
    bar = 4 * beat
    bars = 32
    length = bars * bar  # 64 s
    out = np.zeros(int(length * SR) + SR * 2)
    progression = [
        ("C3", ["C4", "E4", "G4"]),
        ("A2", ["A3", "C4", "E4"]),
        ("F2", ["F3", "A3", "C4"]),
        ("G2", ["G3", "B3", "D4"]),
    ]

    def add(start, sig, gain):
        i = int(start * SR)
        out[i : i + len(sig)] += sig * gain

    pluck_cache: dict[str, np.ndarray] = {}

    def pluck(note, dur=0.35):
        if note not in pluck_cache:
            x = t(dur)
            raw = saw(n(note), dur, 12)
            pluck_cache[note] = lowpass(raw, 1800) * np.exp(-x / 0.09)
        return pluck_cache[note]

    def marimba(note, dur=0.3):
        key = "m" + note
        if key not in pluck_cache:
            x = t(dur)
            f = n(note)
            pluck_cache[key] = (
                np.sin(2 * np.pi * f * x)
                + 0.25 * np.sin(2 * np.pi * f * 4 * x) * np.exp(-x / 0.02)
            ) * np.exp(-x / 0.12)
        return pluck_cache[key]

    k, h = kick(0.3), hat(0.04)
    for b in range(bars):
        root, notes = progression[b % 4]
        start = b * bar
        for q in range(4):
            if q in (0, 2):
                add(start + q * beat, k, 0.55)
            for e in range(2):
                add(start + q * beat + e * beat / 2, h, 0.10 if e else 0.06)
        # bass: root on beats, octave pops
        for e in range(8):
            octave = root[:-1] + str(int(root[-1]) + (1 if e % 4 == 3 else 0))
            x = t(beat / 2)
            tone = (
                np.sin(2 * np.pi * n(octave) * x) + 0.3 * saw(n(octave), beat / 2, 6)
            ) * env(len(x), 0.005, 0.12, 0.3, 0.03)
            add(start + e * beat / 2, lowpass(tone, 700), 0.35)
        # offbeat chord plucks
        for q in (1, 3):
            for note in notes:
                add(start + q * beat + beat / 2, pluck(note), 0.12)
        # thinking marimba: chord tones in sixteenths, every other bar a variation
        pattern = (
            [0, 1, 2, 1, 2, 0, 1, 2] if (b // 4) % 2 == 0 else [2, 1, 0, 1, 0, 2, 1, 0]
        )
        if b % 8 >= 2:
            for s, idx in enumerate(pattern):
                note = notes[idx][:-1] + str(int(notes[idx][-1]) + 1)
                add(start + s * beat / 2, marimba(note), 0.07 if s % 2 else 0.1)
    # wrap the tail around for a seamless loop
    n_len = int(length * SR)
    tail = out[n_len:]
    loop = out[:n_len].copy()
    loop[: len(tail)] += tail
    loop = reverb(loop, 0.8, 0.12)[:n_len]
    # A bed under the players' voices, well below the jingles and the speech.
    return finish(loop, peak_db=-17.0, fade=0)


SOUNDS = {
    "intro": s_intro,
    "players": s_players,
    "round": s_round,
    "question": s_question,
    "correct": s_correct,
    "wrong": s_wrong,
    "accept": s_accept,
    "finale": s_finale,
    "outro": s_outro,
    "menu": s_menu,
    "music_loop": s_music_loop,
}


def write_mp3(name: str, data: np.ndarray, bitrate: str) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(data, -1, 1) * 32767).astype(np.int16)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        with wave.open(tmp.name, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        target = OUT / f"{name}.mp3"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-i",
                tmp.name,
                "-ac",
                "1",
                "-b:a",
                bitrate,
                "-map_metadata",
                "-1",
                str(target),
            ],
            check=True,
        )
    Path(tmp.name).unlink()
    return target


def main(names: list[str]) -> None:
    for name, make in SOUNDS.items():
        if names and name not in names:
            continue
        data = make()
        path = write_mp3(name, data, "128k" if name == "music_loop" else "96k")
        print(f"{name:11} {len(data) / SR:5.1f}s  {path.stat().st_size // 1024:4d} KiB")


if __name__ == "__main__":
    main(sys.argv[1:])  # optional: names of the sounds to regenerate
