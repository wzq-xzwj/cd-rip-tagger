#!/usr/bin/env python3
"""Split a whole-disc WAV into per-track FLAC files using a CUE sheet.

No ffmpeg required: soundfile + libsndfile handles both reading and writing.

The split is sample-exact. CUE INDEX times are mm:ss:ff with 75 frames per
second; at 44.1 kHz one frame is exactly 588 samples, so boundaries land
precisely where the ripper said they should.

Usage:
    python split_cue.py --cue "album.cue" --out "E:/out/Artist - Album [FLAC]" \
        --album 1701 --artist 李志 --date 2014 \
        --label "北京电视艺术中心音像出版社有限公司" --barcode 9787883257196 \
        --genre 民谣 --cover cover.jpg
"""
import console
import argparse
import hashlib
import os
import re
import sys

import soundfile as sf
from mutagen.flac import FLAC, Picture


def read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gbk", "big5"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def parse_cue(path):
    text = read_text(path)
    meta = {"title": None, "performer": None, "file": None}
    tracks = []
    current = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^TITLE\s+"(.*)"$', line, re.I)
        if m:
            if current is None:
                meta["title"] = m.group(1)
            else:
                current["title"] = m.group(1)
            continue
        m = re.match(r'^PERFORMER\s+"(.*)"$', line, re.I)
        if m:
            if current is None:
                meta["performer"] = m.group(1)
            else:
                current.setdefault("performer", m.group(1))
            continue
        m = re.match(r'^FILE\s+"(.*)"\s+\w+$', line, re.I)
        if m:
            meta["file"] = m.group(1)
            continue
        m = re.match(r"^TRACK\s+(\d+)\s+AUDIO$", line, re.I)
        if m:
            current = {"number": int(m.group(1)), "title": None, "performer": None, "start": None}
            tracks.append(current)
            continue
        m = re.match(r"^INDEX\s+01\s+(\d+):(\d+):(\d+)$", line, re.I)
        if m and current is not None:
            mm, ss, ff = (int(x) for x in m.groups())
            current["start"] = mm * 60 + ss + ff / 75.0
    return meta, tracks


def img_size(blob):
    import struct

    if blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        w, h = struct.unpack(">II", blob[16:24])
        return w, h
    if blob[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            if blob[i + 1] in (0xC0, 0xC1, 0xC2):
                h = int.from_bytes(blob[i + 5 : i + 7], "big")
                w = int.from_bytes(blob[i + 7 : i + 9], "big")
                return w, h
            i += 2 + int.from_bytes(blob[i + 2 : i + 4], "big")
    return 0, 0


def main():
    console.utf8_stdio()
    ap = argparse.ArgumentParser()
    ap.add_argument("--cue", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--album")
    ap.add_argument("--artist")
    ap.add_argument("--date")
    ap.add_argument("--label")
    ap.add_argument("--barcode")
    ap.add_argument("--catalog")
    ap.add_argument("--genre")
    ap.add_argument("--cover")
    ap.add_argument("--skip", help="comma separated track numbers to drop (e.g. a hidden track)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    meta, tracks = parse_cue(args.cue)
    if not tracks:
        raise SystemExit("no TRACK entries found in the cue sheet")

    cue_dir = os.path.dirname(os.path.abspath(args.cue))
    wav = os.path.join(cue_dir, meta["file"] or "")
    if not os.path.isfile(wav):
        candidates = [f for f in os.listdir(cue_dir) if f.lower().endswith((".wav", ".flac"))]
        raise SystemExit(
            f"cue points at {meta['file']!r} but it is not next to the cue.\n"
            f"  found: {candidates}"
        )

    info = sf.info(wav)
    print(f"source : {os.path.basename(wav)}  {info.samplerate} Hz / {info.channels} ch / "
          f"{info.subtype}  {info.duration:.2f}s")
    print(f"cue    : {len(tracks)} tracks, album title {meta['title']!r}, performer {meta['performer']!r}")

    total_samples = int(round(info.duration * info.samplerate))
    bounds = []
    for t in tracks:
        if t["start"] is None:
            raise SystemExit(f"track {t['number']} has no INDEX 01")
        bounds.append(int(round(t["start"] * info.samplerate)))
    if bounds[0] != 0:
        print(f"warning: first track starts at {bounds[0]} samples, not 0; "
              "a pre-gap will be dropped from the split")
    bounds.append(total_samples)

    skip = {int(x) for x in args.skip.split(",")} if args.skip else set()

    album = args.album or meta["title"]
    artist = args.artist or meta["performer"]
    cover_blob = None
    if args.cover and os.path.exists(args.cover):
        cover_blob = open(args.cover, "rb").read()

    if not args.dry_run:
        os.makedirs(args.out, exist_ok=True)

    src = sf.SoundFile(wav)
    written = []
    for i, t in enumerate(tracks):
        start, end = bounds[i], bounds[i + 1]
        dur = (end - start) / info.samplerate
        if t["number"] in skip:
            print(f"  skip  {t['number']:>2}. {t['title']}")
            continue
        safe = "".join("_" if c in '<>:"/\\|?*' else c for c in t["title"]).strip()
        name = "%02d - %s.flac" % (t["number"], safe)
        dst = os.path.join(args.out, name)
        if args.dry_run:
            print(f"  {t['number']:>2}. {t['title']:<16} {dur:7.2f}s  -> {name}")
            continue

        src.seek(start)
        audio = src.read(end - start, dtype="int16", always_2d=True)
        sf.write(dst, audio, info.samplerate, format="FLAC", subtype="PCM_16")

        f = FLAC(dst)
        f["ALBUM"] = album
        f["ALBUMARTIST"] = artist
        f["ARTIST"] = t.get("performer") or artist
        f["TITLE"] = t["title"]
        f["TRACKNUMBER"] = str(t["number"])
        f["TRACKTOTAL"] = str(len([x for x in tracks if x["number"] not in skip]))
        f["DISCNUMBER"] = "1"
        f["DISCTOTAL"] = "1"
        for key, val in (("DATE", args.date), ("LABEL", args.label),
                         ("BARCODE", args.barcode), ("CATALOGNUMBER", args.catalog),
                         ("GENRE", args.genre), ("MEDIA", "CD")):
            if val:
                f[key] = val
        if cover_blob:
            w, h = img_size(cover_blob)
            pic = Picture()
            pic.type = 3
            pic.mime = "image/jpeg" if cover_blob[:2] == b"\xff\xd8" else "image/png"
            pic.desc = "Front Cover"
            pic.width, pic.height, pic.depth, pic.colors = w, h, 24, 0
            pic.data = cover_blob
            f.add_picture(pic)
        f.save()
        written.append((dst, start, end))
        print(f"  {t['number']:>2}. {t['title']:<16} {dur:7.2f}s  {os.path.getsize(dst)/1048576:6.1f} MB  {name}")
    src.close()

    if args.dry_run:
        return 0

    # ---- verification: the split must reproduce the source exactly ----
    print("\nverifying split against the source ...")
    src_md5 = hashlib.md5()
    with sf.SoundFile(wav) as fh:
        while True:
            chunk = fh.read(1 << 20, dtype="int16", always_2d=True)
            if len(chunk) == 0:
                break
            src_md5.update(chunk.tobytes())

    cat_md5 = hashlib.md5()
    covered = 0
    for dst, start, end in written:
        with sf.SoundFile(dst) as fh:
            while True:
                chunk = fh.read(1 << 20, dtype="int16", always_2d=True)
                if len(chunk) == 0:
                    break
                cat_md5.update(chunk.tobytes())
        covered += end - start

    same = src_md5.hexdigest() == cat_md5.hexdigest()
    print(f"  samples written: {covered} / {total_samples}")
    print(f"  concatenated PCM identical to source: {same}")
    if not same:
        print("  NOTE: a mismatch here usually means the cue starts after 00:00 "
              "or a track was skipped on purpose.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
