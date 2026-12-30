#!/usr/bin/env python3
"""Self-test the toolchain on synthetic audio, no CD or network needed.

Builds a fake rip in a temporary directory (shuffled file order, a `~0`
duplicate set, an AppleDouble junk file), then runs inspect -> convert ->
verify and checks that the verifier accepts the result.

Usage:
    python selftest.py

Exit code 0 = toolchain healthy. Run this after editing any script.
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *args):
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, script), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout + proc.stderr


def build_rip(root):
    import numpy as np
    import soundfile as sf

    sr = 44100

    def make(name, dur, freq):
        n = int(dur * sr)
        t = np.arange(n) / sr
        mono = (0.3 * np.sin(2 * np.pi * freq * t) * 32767).astype("int16")
        sf.write(
            os.path.join(root, name),
            np.stack([mono, mono], axis=1),
            sr,
            subtype="PCM_16",
        )

    # durations deliberately shuffled w.r.t. track order
    make("TRK1.WAV", 3.02, 100)   # -> track 1 (3.00s)
    make("TRK2.WAV", 6.12, 200)   # -> track 4 (6.10s)
    make("TRK3.WAV", 4.00, 300)   # -> track 3 (4.00s)
    make("TRK4.WAV", 5.05, 400)   # -> track 2 (5.00s)
    make("TRK4~0.WAV", 2.00, 500)  # other set, must be ignored
    make("TRK12.WAV", 7.00, 600)   # spare file in base set, must stay unused
    with open(os.path.join(root, "._TRK1.WAV"), "wb") as fh:
        fh.write(b"\x00\x05\x16\x07" + b"\x00" * 4092)
    with open(os.path.join(root, "notaudio.WAV"), "wb") as fh:
        fh.write(b"not a wav")

    manifest = {
        "artist": "测试歌手",
        "albumartist": "测试歌手",
        "album": "测试专辑",
        "date": "2024-03-01",
        "year": "2024",
        "label": "测试唱片",
        "catalog_number": "T-001",
        "barcode": "1234567890123",
        "media": "CD",
        "genre": "民谣",
        "musicbrainz": {
            "album_id": "00000000-0000-0000-0000-000000000001",
            "release_group_id": "00000000-0000-0000-0000-000000000002",
            "artist_id": "00000000-0000-0000-0000-000000000003",
        },
        "cover_file": None,
        "tracks": [
            {"number": 1, "title": "雨 (Intro)", "length_s": 3.00, "musicbrainz_recording_id": "r1"},
            {"number": 2, "title": "与我交谈", "length_s": 5.00, "musicbrainz_recording_id": "r2"},
            {"number": 3, "title": "谢谢你", "length_s": 4.00, "musicbrainz_recording_id": "r3"},
            {"number": 4, "title": "后记..", "length_s": 6.10, "musicbrainz_recording_id": "r4"},
        ],
    }
    path = os.path.join(root, "manifest.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    return path


def main():
    with tempfile.TemporaryDirectory() as tmp:
        rip = os.path.join(tmp, "rip")
        out = os.path.join(tmp, "out")
        os.makedirs(rip)
        manifest = build_rip(rip)
        inspect_json = os.path.join(tmp, "inspect.json")

        steps = [
            ("inspect", ("inspect_wavs.py", rip, "--json", inspect_json), 0),
            (
                "convert",
                (
                    "convert_tag.py",
                    "--manifest", manifest,
                    "--inspect", inspect_json,
                    "--src", rip,
                    "--out", out,
                    "--set", "base",
                ),
                0,
            ),
            (
                "verify",
                (
                    "verify.py",
                    "--manifest", manifest,
                    "--inspect", inspect_json,
                    "--src", rip,
                    "--out", out,
                    "--set", "base",
                ),
                0,
            ),
        ]

        failures = 0
        for label, args, want in steps:
            code, log = run(*args)
            ok = code == want
            failures += 0 if ok else 1
            print(f"[{'PASS' if ok else 'FAIL'}] {label} (exit {code})")
            if not ok:
                print("        " + log.replace("\n", "\n        "))

        files = sorted(f for f in os.listdir(out)) if os.path.isdir(out) else []
        expected = 4
        ok = len(files) == expected and all(f.endswith(".flac") for f in files)
        print(f"[{'PASS' if ok else 'FAIL'}] output has {len(files)}/{expected} flac files")
        failures += 0 if ok else 1
        if files:
            print("        " + ", ".join(files))

        # The verifier must actually catch tampering, otherwise it proves nothing.
        if files:
            import soundfile as sf

            target = os.path.join(out, [f for f in files if f.startswith("03")][0])
            swapped, sr = sf.read(os.path.join(rip, "TRK2.WAV"), dtype="int16")
            sf.write(target, swapped, sr, format="FLAC", subtype="PCM_16")
            code, _ = run(
                "verify.py",
                "--manifest", manifest,
                "--inspect", inspect_json,
                "--src", rip,
                "--out", out,
                "--set", "base",
            )
            ok = code == 1
            failures += 0 if ok else 1
            print(f"[{'PASS' if ok else 'FAIL'}] verifier rejects tampered audio (exit {code})")

    print("\nSELFTEST", "PASSED" if failures == 0 else f"FAILED ({failures})")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
