#!/usr/bin/env python3
"""Inspect a folder of ripped WAV files without any external audio tools.

Parses RIFF headers directly, so ffmpeg/ffprobe are not required.

Usage:
    python inspect_wavs.py <dir> [--json out.json]

Prints a table grouped by "set" (a set = one album). Files that share a
`~0` / `~1` suffix belong to a later copy of the same-named set, which is
what Windows/SMB does instead of overwriting when a second disc is copied
into a folder that already holds TRK1.WAV, TRK2.WAV, ...
"""
import console
import argparse
import json
import os
import re
import struct
import sys

APPLE_DOUBLE_MAGIC = b"\x00\x05\x16\x07"


def wav_info(path):
    """Return {channels, sample_rate, bits, duration_s} or None if not RIFF."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        riff = fh.read(12)
        if len(riff) < 12 or riff[:4] not in (b"RIFF", b"RF64"):
            return None
        fmt = {}
        data_size = None
        pos = 12
        while pos + 8 <= size:
            fh.seek(pos)
            cid = fh.read(4)
            szb = fh.read(4)
            if len(cid) < 4 or len(szb) < 4:
                break
            csize = struct.unpack("<I", szb)[0]
            if cid == b"fmt ":
                body = fh.read(min(csize, 64))
                if len(body) >= 16:
                    fmt = {
                        "channels": struct.unpack("<H", body[2:4])[0],
                        "sample_rate": struct.unpack("<I", body[4:8])[0],
                        "byte_rate": struct.unpack("<I", body[8:12])[0],
                        "bits": struct.unpack("<H", body[14:16])[0],
                    }
            elif cid == b"data":
                # RF64 / >4GB streams use 0xFFFFFFFF as a placeholder.
                if csize in (0, 0xFFFFFFFF):
                    csize = size - (pos + 8)
                data_size = csize
                break
            pos += 8 + csize + (csize & 1)
    if not fmt or data_size is None:
        return None
    rate = fmt["byte_rate"] or (
        fmt["sample_rate"] * fmt["channels"] * fmt["bits"] // 8
    )
    if not rate:
        return None
    return {
        "channels": fmt["channels"],
        "sample_rate": fmt["sample_rate"],
        "bits": fmt["bits"],
        "duration_s": round(data_size / rate, 2),
    }


def is_apple_double(path):
    try:
        if os.path.getsize(path) == 4096:
            with open(path, "rb") as fh:
                return fh.read(4) == APPLE_DOUBLE_MAGIC
        return False
    except OSError:
        return False


def parse_name(name):
    """Split 'TRK12~0.WAV' -> index 12, dup '~0'. Returns (index, dup) or None."""
    stem = os.path.splitext(name)[0]
    m = re.search(r"~(?:[0-9A-Z]{1,4})$", stem)
    dup = m.group(0) if m else None
    base = stem[: m.start()] if m else stem
    nums = re.findall(r"\d+", base)
    if not nums:
        return None
    return int(nums[-1]), dup


def scan(directory):
    sets = {}
    junk = []
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        if name.startswith("._") or is_apple_double(path):
            junk.append(name)
            continue
        if os.path.splitext(name)[1].lower() not in (".wav", ".wave", ".rf64"):
            continue
        info = wav_info(path)
        if info is None:
            junk.append(name)
            continue
        parsed = parse_name(name)
        if parsed is None:
            continue
        index, dup = parsed
        sets.setdefault(dup or "base", []).append(
            dict(name=name, path=path, index=index, dup=dup, **info)
        )
    for entry in sets.values():
        entry.sort(key=lambda e: e["index"])
    return sets, junk


def main():
    console.utf8_stdio()
    ap = argparse.ArgumentParser()
    ap.add_argument("directory")
    ap.add_argument("--json", help="write machine-readable JSON here")
    args = ap.parse_args()

    sets, junk = scan(args.directory)
    if not sets:
        print("No RIFF/WAV files found in", args.directory)
        return 1

    print(f"Found {len(sets)} set(s) in {args.directory}\n")
    for key, tracks in sets.items():
        total = sum(t["duration_s"] for t in tracks)
        print(f"[set: {key}]  {len(tracks)} tracks, {total/60:.1f} min")
        params = {(t["channels"], t["sample_rate"], t["bits"]) for t in tracks}
        for ch, sr, bits in params:
            print(f"    {sr} Hz / {bits} bit / {ch} ch")
        if len(params) > 1:
            print("    WARNING: mixed formats inside one set")
        for t in tracks:
            mins, secs = divmod(t["duration_s"], 60)
            print(f"    {t['index']:>3}. {t['name']:<20} {int(mins):d}:{secs:05.2f}")
        print()

    if junk:
        print("Ignored (macOS resource forks / non-audio):", ", ".join(junk))

    if args.json:
        payload = {
            "directory": os.path.abspath(args.directory),
            "sets": {
                k: [
                    {
                        "name": t["name"],
                        "path": os.path.abspath(t["path"]),
                        "index": t["index"],
                        "dup": t["dup"],
                        "channels": t["channels"],
                        "sample_rate": t["sample_rate"],
                        "bits": t["bits"],
                        "duration_s": t["duration_s"],
                    }
                    for t in v
                ]
                for k, v in sets.items()
            },
            "junk": junk,
        }
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print("\nJSON written to", args.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
