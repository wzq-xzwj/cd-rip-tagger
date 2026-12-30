#!/usr/bin/env python3
"""Prove the FLAC output is bit-identical to the source WAV, and that tags stuck.

Decoding FLAC is exact by definition of the format, but "the format is
lossless" is a claim; comparing MD5 of the decoded PCM against the source is
evidence. This script is what lets us tell the user "verified" instead of
"should be fine".

Usage:
    python verify.py --manifest manifest.json --inspect inspect.json \
        --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]"

Exit code 0 = everything matched, 1 = at least one problem.
"""
import console
import argparse
import hashlib
import json
import os
import sys

import soundfile as sf
from mutagen.flac import FLAC


def pcm_md5(path):
    audio, rate = sf.read(path, dtype="int16", always_2d=True)
    return hashlib.md5(audio.tobytes()).hexdigest(), audio.shape, rate, len(audio) / rate


def main():
    console.utf8_stdio()
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--inspect", required=True)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--set", dest="set_key")
    ap.add_argument("--only", help="comma separated track numbers (testing)")
    args = ap.parse_args()
    only = {int(n) for n in args.only.split(",")} if args.only else None

    manifest = json.load(open(args.manifest, encoding="utf-8"))
    inspected = json.load(open(args.inspect, encoding="utf-8"))
    sets = inspected["sets"]
    if args.set_key == "all":
        files = [f for group in sets.values() for f in group]
    elif args.set_key:
        files = sets[args.set_key]
    elif len(sets) == 1:
        files = next(iter(sets.values()))
    else:
        from convert_tag import newest_pool

        files, _ = newest_pool(sets)

    # Reuse the exact same mapping logic so verification can never disagree
    # with what convert_tag.py wrote.
    from convert_tag import assign_tracks, pad, track_filename

    mapping, _ = assign_tracks(manifest["tracks"], files)

    problems = 0
    print(f"{pad('file', 34)} {'dur':>7}  {'audio':<8} {'tags':<6} cover")
    print("-" * 72)

    for i, t in enumerate(manifest["tracks"]):
        if only and t["number"] not in only:
            continue
        src, _ = mapping[i]
        src_path = src["path"]
        if not os.path.isabs(src_path):
            src_path = os.path.join(args.src, src["name"])

        fname = track_filename(t, manifest)
        dst = os.path.join(args.out, fname)
        if not os.path.exists(dst):
            print(f"{pad(fname, 34)} MISSING")
            problems += 1
            continue

        a_md5, a_shape, a_rate, dur = pcm_md5(src_path)
        b_md5, b_shape, b_rate, _ = pcm_md5(dst)
        audio_ok = a_md5 == b_md5 and a_shape == b_shape and a_rate == b_rate

        f = FLAC(dst)
        tags_ok = (
            f.get("TITLE", [""])[0] == t["title"]
            and f.get("ALBUM", [""])[0] == manifest["album"]
            and f.get("TRACKNUMBER", [""])[0] == str(t["number"])
            and f.get("ARTIST", [""])[0] == manifest["artist"]
        )
        pics = f.pictures
        # Only demand an embedded cover if the manifest actually supplied one;
        # runs without cover art are legitimate (e.g. no reachable image).
        expect_cover = bool(manifest.get("cover_file"))
        has_cover = bool(pics) and pics[0].width > 0 and pics[0].height > 0
        cover_ok = has_cover or not expect_cover
        cover_txt = (
            f"{pics[0].width}x{pics[0].height}" if pics else ("none" if expect_cover else "n/a")
        )

        if not (audio_ok and tags_ok and cover_ok):
            problems += 1
        print(
            f"{pad(fname, 34)} {dur:6.1f}s  "
            f"{'OK' if audio_ok else 'DIFF':<8} "
            f"{'OK' if tags_ok else 'BAD':<6} {cover_txt}"
        )

    print("-" * 72)
    if problems:
        print(f"FAILED: {problems} file(s) need attention")
        return 1
    cover_note = (
        "tags and embedded cover present"
        if manifest.get("cover_file")
        else "tags present (no cover was available)"
    )
    print(f"All files bit-identical to source, {cover_note}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
