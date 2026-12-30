#!/usr/bin/env python3
"""Build a metadata manifest for a ripped album.

Two complementary sources, because neither one alone is enough:

  MusicBrainz  -> authoritative tracklist, track lengths, label, catalog
                  number, barcode, release-group and recording IDs.
                  (Cover Art Archive is useless behind the GFW: it 307s to
                  archive.org, which times out -- hence NetEase below.)
  NetEase      -> album cover image, reachable from mainland China,
                  and a useful independent check on track names/order.

Usage:
    python fetch_metadata.py --artist 宋冬野 --album 安和桥北 \
        --out manifest.json --cover cover.jpg

The manifest it writes is the input for convert_tag.py and verify.py.
Nothing is written to the audio folder.
"""
import console
import argparse
import json
import sys
import time
import urllib.parse
import urllib.request

UA_MB = "cd-rip-tagger/1.0 ( +https://github.com/wzq-xzwj/cd-rip-tagger )"
UA_NE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

# MusicBrainz mixes simplified and traditional Chinese freely: 草東沒有派對 vs
# 草东没有派对, 醜奴兒 vs 丑奴儿. Normalising to simplified before comparing is
# what makes the album lookup work at all. opencc is optional so the script
# still runs without it (the comparison then just falls back to exact text).
try:
    from opencc import OpenCC

    _t2s = OpenCC("t2s")
except Exception:  # not installed
    _t2s = None


def norm(text):
    text = (text or "").strip().lower()
    if _t2s is not None:
        try:
            text = _t2s.convert(text)
        except Exception:
            pass
    return text


def title_matches(title, album):
    t, a = norm(title), norm(album)
    return bool(t) and bool(a) and (t == a or a in t or t in a)


def detect_system_proxy():
    """Read the Windows system proxy (Clash & friends set it here)."""
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        )
        enabled = winreg.QueryValueEx(key, "ProxyEnable")[0]
        server = winreg.QueryValueEx(key, "ProxyServer")[0]
        if enabled and server:
            return "http://" + server if "://" not in server else server
    except Exception:
        pass
    return None


def _get_curl(url, ua, timeout, proxy=None):
    import shutil
    import subprocess

    exe = shutil.which("curl")
    if not exe:
        return None
    cmd = [exe, "-sS", "-L", "--max-time", str(timeout), "-A", ua, url]
    if proxy:
        cmd[1:1] = ["-x", proxy]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip()[:200])
    return proc.stdout


def _get_urllib(url, ua, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_get(url, ua, timeout=30, proxy=None):
    """Prefer curl over urllib.

    Python's urllib handshake to musicbrainz.org fails outright on some
    Windows setups with `SSL: UNEXPECTED_EOF_WHILE_READING` while curl on the
    very same machine returns 200. curl also ships with Windows 10+, so it is
    the safer transport here.

    A proxy is needed for archive.org / Cover Art Archive, which are otherwise
    unreachable from mainland China.
    """
    curl_error = None
    try:
        raw = _get_curl(url, ua, timeout, proxy)
        if raw is not None:
            return raw
    except Exception as exc:
        curl_error = exc
    try:
        return _get_urllib(url, ua, timeout)
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        if curl_error:
            detail += f" (curl: {curl_error})"
        raise RuntimeError(detail)


def http_json(url, ua, tries=6, expect_key=None, proxy=None):
    """GET JSON with retries. MusicBrainz answers 200 + {"error": "...busy"}."""
    last = ""
    for attempt in range(tries):
        try:
            raw = http_get(url, ua, proxy=proxy)
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict) and "error" in data:
                last = str(data["error"])
            elif expect_key and isinstance(data, dict) and expect_key not in data:
                last = "unexpected payload: " + str(raw[:200])
            else:
                return data
        except Exception as exc:  # network flake, timeout, 5xx
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}\n  last error: {last}")


def mb_escape(s):
    return urllib.parse.quote(s)


def artist_candidates(name):
    url = (
        "https://musicbrainz.org/ws/2/artist/?query=artist:"
        f"{mb_escape(name)}&fmt=json&limit=25"
    )
    data = http_json(url, UA_MB, expect_key="artists")
    return data.get("artists") or []


def name_variants(artist):
    """Bands often differ from MusicBrainz by a suffix.

    MusicBrainz stores the Chinese rock band as `椿`, while the CD spine and
    every streaming service say `椿乐队`. Searching the full name matches
    nothing useful, so also try the name with the suffix stripped.
    """
    variants = [artist]
    for suffix in ("乐队", "乐团", "合唱团", "组合", "Band", "band"):
        if artist.endswith(suffix) and len(artist) > len(suffix):
            variants.append(artist[: -len(suffix)].strip())
    return [v for v in variants if v]


def resolve_artist(artist, album, artist_id=None):
    """Find the MB artist that actually has this album.

    Picking the top-scored search hit is not safe: `artist:椿乐队` returns a
    Hong Kong pop group named Wynners, and choosing it silently would attach
    every tag to the wrong artist. So candidates are validated by checking
    that they have a release matching the album title.
    """
    if artist_id:
        url = f"https://musicbrainz.org/ws/2/artist/{artist_id}?fmt=json"
        return http_json(url, UA_MB, expect_key="name")

    found = {}
    for variant in name_variants(artist):
        for cand in artist_candidates(variant):
            found.setdefault(cand["id"], cand)

    if not found:
        raise SystemExit(f"MusicBrainz: no artist found for {artist!r}")

    variants = name_variants(artist)

    def rank(a):
        name = norm(a.get("name") or "")
        if any(name == norm(v) for v in variants):
            tier = 0
        elif any(norm(v) in name or name in norm(v) for v in variants):
            tier = 1
        else:
            tier = 2
        return (tier, -int(a.get("score") or 0))

    tried = 0
    errors = 0
    top_tier_error = False
    for cand in sorted(found.values(), key=rank):
        # Do not discard candidates whose name merely differs in script or
        # punctuation: MusicBrainz stores 草東沒有派對 (traditional) while the
        # user types 草东没有派对 (simplified), and the search still ranks it
        # first. Every candidate is validated by its releases anyway, so the
        # name test only orders the attempts, it does not filter.
        tried += 1
        if tried > 6:
            break
        time.sleep(1.1)
        try:
            releases = list_releases(cand["id"])
        except RuntimeError:
            errors += 1
            if rank(cand)[0] == 0:
                top_tier_error = True  # the likely artist, but the API failed
            continue
        for rel in releases:
            if title_matches(rel.get("title") or "", album):
                return cand

    # "No such album" is only trustworthy if we actually got to look at the
    # best-matching artist's releases. A 503 there looks identical to a wrong
    # album name otherwise, and sends you off renaming things for nothing.
    if top_tier_error:
        raise SystemExit(
            "MusicBrainz kept failing (busy or timeout) while listing releases "
            "for the best-matching artist, so the album could not be checked.\n"
            "  This is not a 'wrong album name' problem -- retry in a minute, "
            "or pass --artist-id / --release-id directly."
        )

    names = ", ".join(f"{a['name']} ({a.get('disambiguation') or 'no note'})" for a in
                      sorted(found.values(), key=rank)[:6])
    raise SystemExit(
        f"MusicBrainz: none of the artists matching {artist!r} has an album "
        f"named {album!r}.\n  candidates: {names}\n"
        "  Use --artist-id if you know the right MusicBrainz artist."
    )


def list_releases(artist_id):
    """Every release of an artist, following pagination.

    With `inc=recordings` MusicBrainz caps a page well below `limit` (about
    40 entries), so one request sees only a fraction of a prolific artist's
    catalogue and the original pressing may simply be missing.
    """
    out, offset = [], 0
    while True:
        url = (
            f"https://musicbrainz.org/ws/2/release?artist={artist_id}"
            f"&inc=recordings&limit=100&offset={offset}&fmt=json"
        )
        data = http_json(url, UA_MB, expect_key="releases")
        page = data.get("releases") or []
        out.extend(page)
        offset += len(page)
        if not page or offset >= (data.get("release-count") or offset):
            return out
        time.sleep(1)  # MusicBrainz allows one request per second


def release_track_count(release):
    return sum(
        m.get("track-count") or len(m.get("track-list") or [])
        for m in release.get("media", [])
    )


def pick_release(releases, album, track_count=None):
    """Prefer an exact title match; then a loose (script-insensitive) match.

    Given the number of ripped files (`track_count`), releases with a
    different track count rank last. Exact titles alone are not enough:
    《葉惠美》 is listed as an 11-track CD titled "葉惠美 Yeh Hui-Mei" next
    to a 14-track CD+VCD edition titled exactly "葉惠美", and without the
    track count the latter wins the "CD first, then earliest" ranking.
    """
    exact_ids = {r["id"] for r in releases if norm(r.get("title")) == norm(album)}
    loose = [r for r in releases if title_matches(r.get("title"), album)]
    exact = [r for r in loose if r["id"] in exact_ids]
    pool = loose if track_count else (exact or loose)
    if not pool:
        titles = ", ".join(f"{r['title']} ({r.get('date','?')})" for r in releases)
        raise SystemExit(f"MusicBrainz: no release matching {album!r}. Found: {titles}")
    # Prefer CDs, then the earliest date (the original pressing).
    def rank(r):
        formats = [(m.get("format") or "") for m in r.get("media", [])]
        is_cd = 0 if any("CD" in f for f in formats) else 1
        keys = (is_cd, r.get("date") or "9999")
        if track_count:
            wrong_count = release_track_count(r) != track_count
            keys = (wrong_count,) + keys + (r["id"] not in exact_ids,)
        return keys
    return sorted(pool, key=rank)[0]


def release_detail(release_id):
    url = (
        f"https://musicbrainz.org/ws/2/release/{release_id}"
        "?inc=recordings+labels+release-groups+artist-credits&fmt=json"
    )
    return http_json(url, UA_MB, expect_key="title")


def ne_cover(artist, album):
    query = urllib.parse.quote(f"{artist} {album}")
    url = (
        "https://music.163.com/api/search/get/web?csrf_token=&hlpretag=&hlposttag="
        f"&s={query}&type=10&offset=0&total=true&limit=10"
    )
    try:
        data = http_json(url, UA_NE, tries=2, expect_key="result")
    except RuntimeError:
        return None
    albums = (data.get("result") or {}).get("albums") or []
    for a in albums:
        # Titles differ by script between the two services (MB: 醜奴兒,
        # NetEase: 丑奴儿), so compare normalised, not raw.
        if not title_matches(a.get("name"), album):
            continue
        ne_artist = norm((a.get("artist") or {}).get("name"))
        want = norm(artist)
        if ne_artist and want not in ne_artist and ne_artist not in want:
            continue
        pic = a.get("picUrl")
        if not pic:
            continue
        # `param` returns a resized copy at the requested square size.
        return pic.split("?")[0] + "?param=1000y1000"
    return None


def caa_cover(release_id, proxy=None):
    """Front cover from the Cover Art Archive.

    Unreachable from mainland China without a proxy (it redirects to
    archive.org), but when one is available this is the best source: the image
    is tied to the exact MusicBrainz release, so it cannot be the wrong album.
    """
    try:
        data = http_json(
            f"https://coverartarchive.org/release/{release_id}",
            UA_MB,
            tries=2,
            expect_key="images",
            proxy=proxy,
        )
    except RuntimeError:
        return None
    images = data.get("images") or []
    for im in images:
        if im.get("front"):
            return im.get("image")
    return images[0].get("image") if images else None


def download(url, dest, proxy=None):
    blob = http_get(url, UA_NE, timeout=60, proxy=proxy)
    if len(blob) < 2000:
        raise RuntimeError(f"cover download too small ({len(blob)} bytes)")
    with open(dest, "wb") as fh:
        fh.write(blob)
    return len(blob)


def main():
    console.utf8_stdio()
    ap = argparse.ArgumentParser()
    ap.add_argument("--artist", required=True)
    ap.add_argument("--album", required=True)
    ap.add_argument("--release-id", help="skip the search and use this MB release")
    ap.add_argument("--artist-id", help="skip the artist search and use this MB artist")
    ap.add_argument("--genre", default="")
    ap.add_argument("--proxy", help="e.g. http://127.0.0.1:7897, or 'auto' to read the system proxy")
    ap.add_argument("--track-count", type=int,
                    help="number of ripped files; releases with another track count rank last")
    ap.add_argument("--out", default="manifest.json")
    ap.add_argument("--cover", default="cover.jpg")
    args = ap.parse_args()

    print(f"MusicBrainz: resolving artist {args.artist!r} ...")
    artist = resolve_artist(args.artist, args.album, args.artist_id)
    print(f"  -> {artist['name']}  {artist['id']}")

    if args.release_id:
        rel = release_detail(args.release_id)
    else:
        releases = list_releases(artist["id"])
        print(f"  found {len(releases)} releases")
        picked = pick_release(releases, args.album, args.track_count)
        formats = "/".join(m.get("format") or "?" for m in picked.get("media", []))
        print(f"  -> {picked['title']} ({picked.get('date','?')}) "
              f"[{formats}, {release_track_count(picked)} tracks]")
        time.sleep(1.2)
        rel = release_detail(picked["id"])

    rg = rel.get("release-group") or {}
    labels = rel.get("label-info") or []
    tracks = []
    seq = 0
    for medium in rel.get("media", []):
        for t in medium.get("tracks", []):
            rec = t.get("recording") or {}
            seq += 1
            # Never trust `number`: some MusicBrainz releases carry garbled
            # values (e.g. 1,2,2,3,3,4,6,7,8,10 on a 10 track disc). `position`
            # is the actual slot on the medium, so number the tracks from it.
            tracks.append(
                {
                    "number": int(t.get("position") or seq),
                    "mb_track_number": t.get("number"),
                    "title": rec.get("title") or t.get("title"),
                    "length_s": round((rec.get("length") or 0) / 1000, 2),
                    "musicbrainz_recording_id": rec.get("id"),
                    "medium": medium.get("position"),
                }
            )

    manifest = {
        "artist": args.artist,
        "albumartist": args.artist,
        "album": rel.get("title"),
        "date": rel.get("date"),
        "year": (rel.get("date") or "")[:4],
        "country": rel.get("country"),
        "label": (labels[0].get("label") or {}).get("name") if labels else None,
        "catalog_number": (labels[0].get("catalog-number") if labels else None),
        "barcode": rel.get("barcode"),
        "media": "CD",
        "genre": args.genre,
        "musicbrainz": {
            "album_id": rel.get("id"),
            "release_group_id": rg.get("id"),
            "artist_id": artist["id"],
        },
        "cover_file": None,
        "tracks": tracks,
    }

    print(f"\n{album_line(manifest)}")
    for t in tracks:
        print(f"  {t['number']:>2}. {t['title']:<20} {t['length_s']:6.1f}s")

    proxy = args.proxy
    if proxy == "auto":
        proxy = detect_system_proxy()
        print(f"\nProxy  : {proxy or 'none detected'}")

    manifest["cover_file"] = None
    pic_url = None
    source = None
    if rel.get("id"):
        pic_url = caa_cover(rel["id"], proxy=proxy)
        source = "Cover Art Archive"
        if not pic_url:
            print("\nCover Art Archive: no image for this release")

    if not pic_url:
        print("\nNetEase: looking for cover art ...")
        # Search the name the user typed first: MusicBrainz titles may carry
        # a Latin transliteration ("葉惠美 Yeh Hui-Mei") that a Chinese
        # service does not index.
        for title in dict.fromkeys([args.album, manifest["album"]]):
            pic_url = ne_cover(args.artist, title)
            if pic_url:
                break
        source = "NetEase"

    if pic_url:
        try:
            n = download(pic_url, args.cover, proxy=proxy)
            manifest["cover_file"] = args.cover
            print(f"  -> {source}: {args.cover} ({n} bytes)")
        except Exception as exc:
            print(f"  cover download failed: {exc}")
    else:
        print("  no cover found; continuing without one")

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    print("\nManifest written to", args.out)
    print("Next: inspect_wavs.py, then convert_tag.py")


def album_line(m):
    bits = [m["album"], m.get("date") or "?", m.get("label") or "?"]
    if m.get("catalog_number"):
        bits.append(m["catalog_number"])
    return " / ".join(str(b) for b in bits)


if __name__ == "__main__":
    sys.exit(main())
