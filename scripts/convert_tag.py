#!/usr/bin/env python3
"""Map ripped WAV files to manifest tracks, convert to FLAC, write tags + cover.

Requires: pip install soundfile mutagen
(libsndfile ships inside the soundfile wheel, so no ffmpeg is needed.)

Usage:
    python convert_tag.py --manifest manifest.json --inspect inspect.json \
        --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]"

    # try it on one or two tracks first
    ... --only 1,12

Track order is decided by matching durations against the manifest, not by
file name or by assuming order. Rips routinely differ by a couple of seconds
at track boundaries, so a small tolerance is normal -- but a large mismatch
means the files and the metadata are not the same album, and that check is
what stops us from writing wrong titles.
"""
import console
import argparse
import json
import os
import struct
import sys
import unicodedata

import soundfile as sf
from mutagen.flac import FLAC, Picture

ILLEGAL = '<>:"/\\|?*'
MAX_DELTA_WARN = 3.0


def img_size(blob):
    """Read pixel dimensions from a JPEG or PNG without Pillow."""
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        w, h = struct.unpack(">II", blob[16:24])
        return w, h, 24
    if blob[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB):
                h, w = struct.unpack(">HH", blob[i + 5 : i + 9])
                return w, h, 24
            i += 2 + struct.unpack(">H", blob[i + 2 : i + 4])[0]
    return 0, 0, 0


def safe_name(text):
    cleaned = "".join("_" if c in ILLEGAL else c for c in text)
    # Windows silently strips trailing dots/spaces, which would break the
    # ".flac" suffix on titles like "Intro..".
    return cleaned.strip().rstrip(". ")


def pad(text, width):
    """Left-justify to a display width. `str.ljust` counts code points, so a
    CJK title (two columns per character) leaves every column after it
    misaligned."""
    shown = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)
    return text + " " * max(0, width - shown)


def track_filename(track, manifest):
    """Output file name for one track of a manifest.

    Track numbers restart at 1 on every disc. When a manifest holds more than
    one disc, the disc number goes into the name, otherwise disc 2's
    "01 - Title.flac" silently overwrites disc 1's.
    """
    title = safe_name(track["title"])
    discs = {x.get("medium") or 1 for x in manifest["tracks"]}
    if len(discs) > 1:
        return f"{track.get('medium') or 1}-{track['number']:02d} - {title}.flac"
    return f"{track['number']:02d} - {title}.flac"


def newest_pool(sets):
    """Return the files of the most recently copied album.

    When a second disc is copied into a folder that already holds TRK1.WAV…,
    every colliding name gets a `~0` suffix, but tracks beyond the old album's
    length keep their plain names (TRK11.WAV, TRK12.WAV). So the newest album
    is: the `~0` group, plus plain files whose index is past that group.

    Pooling *every* file instead (--set all) invites the old album's tracks to
    win a duration match, which silently attaches the wrong audio.
    """
    plain = sets.get("base", [])
    dup_keys = sorted(k for k in sets if k != "base")
    if not dup_keys:
        return plain, "base"
    key = dup_keys[-1]
    dup = sets[key]
    max_idx = max(f["index"] for f in dup)
    extras = [f for f in plain if f["index"] > max_idx]
    return dup + extras, key


def assign_tracks(manifest_tracks, files):
    """Match files to tracks, preferring duration but using order to break ties.

    Durations alone are not always enough: on 《醜奴兒》 track 4 is 221.0 s and
    track 11 is 219.0 s while the two ripped files are 218.63 s and 218.64 s.
    A pure nearest-duration match gives both files the same preference and can
    swap the two tracks. Ripped discs keep their order, so when two assignments
    are equally good on duration, the one that preserves file order wins.
    """
    lengths = [t.get("length_s") for t in manifest_tracks]
    pairs = []
    for ti, tl in enumerate(lengths):
        if not tl:
            continue
        for fi, f in enumerate(files):
            pairs.append((abs(tl - f["duration_s"]), ti, fi))
    pairs.sort()
    used_t, used_f, greedy = set(), set(), {}
    for delta, ti, fi in pairs:
        if ti in used_t or fi in used_f:
            continue
        used_t.add(ti)
        used_f.add(fi)
        greedy[ti] = (files[fi], delta)

    # Order-preserving alternative: sort the pool by disc position.
    ordered = sorted(
        range(len(files)),
        key=lambda i: (files[i]["index"], 0 if files[i].get("dup") else 1),
    )
    order = {}
    for ti, fi in enumerate(ordered[: len(manifest_tracks)]):
        if not lengths[ti]:
            continue
        order[ti] = (files[fi], abs(lengths[ti] - files[fi]["duration_s"]))

    def total(mapping):
        return sum(d for _, d in mapping.values())

    if len(order) != len(greedy):
        return greedy, False

    # Files are named by track number, so disc order is the safer default.
    # Duration only overrides it when it is dramatically better -- otherwise a
    # uniform offset between the printed and actual durations (《猎户星座》
    # prints every track ~3 s long) makes nearest-duration matching swap
    # neighbouring tracks, e.g. track 1 <-> track 9.
    override = total(greedy) <= total(order) * 0.5
    if override:
        return greedy, True
    return order, order != greedy


def main():
    console.utf8_stdio()
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--inspect", required=True, help="JSON from inspect_wavs.py")
    ap.add_argument("--src", required=True, help="folder with the WAV files")
    ap.add_argument("--out", required=True, help="folder for the FLAC output")
    ap.add_argument("--set", dest="set_key", help="which inspect set to use")
    ap.add_argument("--only", help="comma separated track numbers (testing)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--force",
        action="store_true",
        help="proceed even if a duration gap exceeds %.0fs" % MAX_DELTA_WARN,
    )
    args = ap.parse_args()

    manifest = json.load(open(args.manifest, encoding="utf-8"))
    inspected = json.load(open(args.inspect, encoding="utf-8"))
    sets = inspected["sets"]

    if args.set_key == "all":
        files = [f for group in sets.values() for f in group]
    elif args.set_key:
        if args.set_key not in sets:
            raise SystemExit(f"set {args.set_key!r} not found; have {list(sets)}")
        files = sets[args.set_key]
    elif len(sets) == 1:
        files = next(iter(sets.values()))
    else:
        files, key = newest_pool(sets)
        print(
            f"Folder holds {len(sets)} sets ({list(sets)}); using the newest one "
            f"({key}) with {len(files)} files.\n"
            "  Pass --set <name> to choose another."
        )

    tracks = manifest["tracks"]
    mapping, used_order = assign_tracks(tracks, files)

    print(f"Album : {manifest['album']} ({manifest.get('date')})")
    print(f"Source: {len(files)} files -> {len(tracks)} tracks")
    if used_order:
        print("Note  : duration alone was ambiguous; matched by disc order instead")
    print()

    missing = [t["number"] for i, t in enumerate(tracks) if i not in mapping]
    if missing:
        raise SystemExit(f"could not map source files to tracks: {missing}")

    worst = 0.0
    print("Track mapping (by duration):")
    for i, t in enumerate(tracks):
        src, delta = mapping[i]
        worst = max(worst, delta)
        flag = "  <-- check" if delta > MAX_DELTA_WARN else ""
        print(
            f"  {t['number']:>2}. {pad(t['title'], 18)} {pad(src['name'], 14)}"
            f" {src['duration_s']:7.1f}s vs {t['length_s']:7.1f}s  d={delta:4.1f}s{flag}"
        )
    if worst > MAX_DELTA_WARN and not args.force:
        print(
            f"\nERROR: worst duration gap {worst:.1f}s exceeds the {MAX_DELTA_WARN:.0f}s "
            "tolerance. Either the track boundaries differ a lot, or these files are "
            "not this release.\n"
            "Nothing was written. Verify the album/release against the file durations, "
            "then re-run with --force only if you are sure."
        )
        return 2
    if worst > MAX_DELTA_WARN:
        print(f"\nWARNING: proceeding anyway because --force was given ({worst:.1f}s gap).")
    print()

    only = None
    if args.only:
        only = {int(n) for n in args.only.split(",")}

    cover_blob, cover_w, cover_h, cover_depth = None, 0, 0, 0
    cover_path = manifest.get("cover_file")
    if cover_path:
        full = cover_path if os.path.isabs(cover_path) else os.path.join(
            os.path.dirname(os.path.abspath(args.manifest)), cover_path
        )
        if os.path.exists(full):
            cover_blob = open(full, "rb").read()
            cover_w, cover_h, cover_depth = img_size(cover_blob)
            print(f"Cover: {cover_w}x{cover_h}, {len(cover_blob)} bytes\n")
        else:
            print(f"Cover file {full} missing; embedding skipped\n")

    if not args.dry_run:
        os.makedirs(args.out, exist_ok=True)

    mb = manifest.get("musicbrainz") or {}
    done = 0
    for i, t in enumerate(tracks):
        if only and t["number"] not in only:
            continue
        src, _ = mapping[i]
        src_path = src["path"]
        if not os.path.isabs(src_path):
            src_path = os.path.join(args.src, src["name"])

        fname = track_filename(t, manifest)
        dst = os.path.join(args.out, fname)
        if args.dry_run:
            print(f"[dry-run] {src['name']} -> {fname}")
            continue

        audio, rate = sf.read(src_path, dtype="int16", always_2d=True)
        sf.write(dst, audio, rate, format="FLAC", subtype="PCM_16")

        f = FLAC(dst)
        f["ALBUM"] = manifest["album"]
        f["ALBUMARTIST"] = manifest.get("albumartist") or manifest["artist"]
        f["ARTIST"] = manifest["artist"]
        f["TITLE"] = t["title"]
        f["TRACKNUMBER"] = str(t["number"])
        f["TRACKTOTAL"] = str(len(tracks))
        f["DISCNUMBER"] = str(t.get("medium") or 1)
        # A single ripped disc of a multi-disc set must still say "1 of 2";
        # manifest["disctotal"] carries the real total.
        f["DISCTOTAL"] = str(
            manifest.get("disctotal") or len({x.get("medium") or 1 for x in tracks})
        )
        if manifest.get("date"):
            f["DATE"] = manifest["date"]
        if manifest.get("year"):
            f["YEAR"] = manifest["year"]
        if manifest.get("label"):
            f["LABEL"] = manifest["label"]
        if manifest.get("catalog_number"):
            f["CATALOGNUMBER"] = manifest["catalog_number"]
        if manifest.get("barcode"):
            f["BARCODE"] = manifest["barcode"]
        if manifest.get("genre"):
            f["GENRE"] = manifest["genre"]
        if manifest.get("media"):
            f["MEDIA"] = manifest["media"]
        if mb.get("album_id"):
            f["MUSICBRAINZ_ALBUMID"] = mb["album_id"]
        if mb.get("release_group_id"):
            f["MUSICBRAINZ_RELEASEGROUPID"] = mb["release_group_id"]
        if mb.get("artist_id"):
            f["MUSICBRAINZ_ALBUMARTISTID"] = mb["artist_id"]
        if t.get("musicbrainz_recording_id"):
            f["MUSICBRAINZ_TRACKID"] = t["musicbrainz_recording_id"]

        if cover_blob:
            pic = Picture()
            pic.type = 3
            pic.mime = "image/jpeg" if cover_blob[:2] == b"\xff\xd8" else "image/png"
            pic.desc = "Front Cover"
            # mutagen does not derive these from the image data, and players
            # that trust the header will show nothing if they stay 0.
            pic.width = cover_w
            pic.height = cover_h
            pic.depth = cover_depth
            pic.colors = 0
            pic.data = cover_blob
            f.add_picture(pic)

        f.save()
        done += 1
        print(f"  {pad(fname, 34)} {len(audio)/rate:6.1f}s  {os.path.getsize(dst)/1048576:6.1f} MB")

    if args.dry_run:
        return 0
    print(f"\n{done} file(s) written to {args.out}")
    print("Next: verify.py, which proves the audio was not altered.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
