<div align="center">

[简体中文](README.md) | **English**

# cd-rip-tagger

**Turn a pile of `TRK1.WAV` files into fully tagged FLAC — provably lossless**

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skills-compatible-8A2BE2)](https://agentskills.io)
[![CI](https://github.com/wzq-xzwj/cd-rip-tagger/actions/workflows/ci.yml/badge.svg)](https://github.com/wzq-xzwj/cd-rip-tagger/actions/workflows/ci.yml)
[![Stars](https://img.shields.io/github/stars/wzq-xzwj/cd-rip-tagger?style=flat)](https://github.com/wzq-xzwj/cd-rip-tagger/stargazers)

</div>

You ripped a stack of CDs. On disk they are `TRK1.WAV … TRK12.WAV` — no titles, no album, no cover art, and a row of "Unknown Track" entries in every player.

`cd-rip-tagger` is an [Agent Skill](https://agentskills.io): say one sentence to an agent client that supports Agent Skills (ZCode, Claude Code, …) and it identifies which album the files belong to, pulls tracks and label data from MusicBrainz, fetches the cover, converts everything to FLAC — and finally decodes each FLAC back and compares it against the source WAV sample by sample, proving that not a single sample changed.

```
E:/RIP/                            E:/RIP/周杰伦 - 叶惠美 (2003) [FLAC]/
├── TRK1.WAV                       ├── 01 - 以父之名.flac
├── TRK2.WAV                       ├── 02 - 懦夫.flac
├── …                 ────────▶    ├── …
└── TRK11.WAV                      ├── 11 - 雙刀.flac
                                    └── cover.jpg
  untagged · no album grouping       tagged · embedded cover · roughly half the size
```

(Titles are written exactly as MusicBrainz has them — here in traditional Chinese, as on the Taiwanese release. The album is Jay Chou's *Yeh Hui-Mei*, 2003.)

## What it looks like in a terminal

Real output of the `fetch_metadata → inspect → convert → verify` steps below (track list and durations come from the MusicBrainz entry for *Yeh Hui-Mei*; the audio itself is a synthetic signal):

```text
$ python scripts/fetch_metadata.py --artist 周杰伦 --album 叶惠美 \
    --genre 流行 --track-count 11 --out manifest.json --cover cover.jpg --proxy auto
MusicBrainz: resolving artist '周杰伦' ...
  -> 周杰倫  a223958d-5c56-4b2c-a30a-87e357bc121b
  found 280 releases
  -> 葉惠美 Yeh Hui-Mei (2003-07-31) [CD, 11 tracks]
  …
Proxy  : http://127.0.0.1:7897

Cover Art Archive: no image for this release

NetEase: looking for cover art ...
  -> NetEase: cover.jpg (1774150 bytes)

$ python scripts/inspect_wavs.py E:/RIP --json inspect.json
Found 1 set(s) in E:/RIP

[set: base]  11 tracks, 48.0 min
    44100 Hz / 16 bit / 2 ch
      1. TRK1.WAV             5:40.90
      2. TRK2.WAV             3:37.60
      …
     11. TRK11.WAV            4:50.21

Ignored (macOS resource forks / non-audio): ._TRK1.WAV

$ python scripts/convert_tag.py --manifest manifest.json --inspect inspect.json --src E:/RIP --out out
Album : 葉惠美 Yeh Hui-Mei (2003-07-31)
Source: 11 files -> 11 tracks
Note  : duration alone was ambiguous; matched by disc order instead

Track mapping (by duration):
   1. 以父之名           TRK1.WAV         340.9s vs   342.0s  d= 1.1s
   2. 懦夫               TRK2.WAV         217.6s vs   218.0s  d= 0.4s
   3. 晴天               TRK3.WAV         268.9s vs   269.8s  d= 0.8s
   …
  11. 雙刀               TRK11.WAV        290.2s vs   291.4s  d= 1.2s

Cover: 1000x1000, 1774150 bytes

  01 - 以父之名.flac                  340.9s    11.4 MB
  02 - 懦夫.flac                      217.6s     7.9 MB
  …
  11 - 雙刀.flac                      290.2s    10.8 MB

11 file(s) written to out
Next: verify.py, which proves the audio was not altered.

$ python scripts/verify.py --manifest manifest.json --inspect inspect.json --src E:/RIP --out out
file                                   dur  audio    tags   cover
------------------------------------------------------------------------
01 - 以父之名.flac                  340.9s  OK       OK     1000x1000
02 - 懦夫.flac                      217.6s  OK       OK     1000x1000
03 - 晴天.flac                      268.9s  OK       OK     1000x1000
…
11 - 雙刀.flac                      290.2s  OK       OK     1000x1000
------------------------------------------------------------------------
All files bit-identical to source, tags and embedded cover present.
```

## Highlights

- **Conversational** // No flags to memorise. Tell the agent "turn the rips in E:\RIP into tagged FLAC" and the whole pipeline runs
- **Stops when unsure** // Every track's duration must agree with the release data. A gap over 3 seconds aborts the run and writes nothing — it would rather ask you than mislabel a song
- **Provably lossless** // After conversion each FLAC is decoded back to PCM and MD5-compared with the source WAV, sample by sample
- **No ffmpeg needed** // `soundfile` ships libsndfile and reads/writes FLAC directly
- **Knows Chinese releases** // Traditional and simplified names are normalised (`草東沒有派對` = `草东没有派对`); cover art falls back to NetEase when Cover Art Archive is unreachable, and the system proxy is picked up automatically
- **Splits a single WAV + CUE** // Sample-accurate cuts at each `INDEX 01`, then stitches the tracks back together and compares with the original
- **Never touches your sources** // Read-only: no moving, renaming or deleting
- **Offline self-test** // Runs the whole pipeline on synthetic data and checks that the verifier catches tampered audio — no CD, no network

## How it relates to other tools

- **EAC / whipper** are rippers: they read the disc and tag files as they rip. They cannot help with WAVs that are already on disk without tags.
- **Picard / beets** are library managers: they match a release by acoustic fingerprint or by hand, then write tags. Whether the match is right is up to you, and they do not verify that the audio was left untouched.
- **cd-rip-tagger** handles exactly the "I already have the WAVs but nothing else" step: durations lock the track order, it stops when uncertain, and it verifies every sample after conversion. It does not rip discs, and it does not replace your library manager.

| | EAC / whipper | Picard / beets | cd-rip-tagger |
|---|---|---|---|
| Rips from CD | ✅ | ❌ | ❌ |
| Tags existing files | Only while ripping | ✅ | ✅ |
| How it identifies the album | Disc TOC | Acoustic fingerprint / manual pick | Duration + disc order against MusicBrainz |
| When the match is doubtful | — | Shows a similarity score, you decide | **Refuses to write** |
| Sample-level verification after conversion | ❌ | ❌ | ✅ |
| Traditional/simplified Chinese normalisation | — | — | ✅ |
| Driven by natural language | ❌ | ❌ | ✅ |

## Quick start

```bash
# 1. Install into your skills directory
git clone https://github.com/wzq-xzwj/cd-rip-tagger.git ~/.agents/skills/cd-rip-tagger

# 2. Install dependencies (Python 3.10+)
python -m pip install soundfile mutagen opencc-python-reimplemented
```

Clients look in different skills directories: ZCode reads `~/.agents/skills/`, Claude Code reads `~/.claude/skills/` — clone the repository into whichever applies.

Then tell your agent:

> Turn the rips in E:\RIP into FLAC with album info — it's 宋冬野《安和桥北》 (Song Dongye, *Anhe Bridge North*)

The agent runs inspect → fetch metadata → convert → verify, and stops to ask you whenever a duration does not match.

### Running the scripts by hand

```bash
cd ~/.agents/skills/cd-rip-tagger

# 1. Inspect: parse RIFF headers, group files into sets
python scripts/inspect_wavs.py "E:/RIP" --json inspect.json

# 2. Metadata + cover (--proxy auto reads the Windows system proxy; Cover Art Archive needs one in mainland China)
python scripts/fetch_metadata.py --artist 宋冬野 --album 安和桥北 \
    --genre 民谣 --track-count 12 --out manifest.json --cover cover.jpg --proxy auto

# 3. Convert + tag: try two tracks with --only 1,12 first, then run the whole album
python scripts/convert_tag.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]" --only 1,12

# 4. Verify: decode back to PCM and compare MD5 with the sources
python scripts/verify.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]"
```

`--track-count` is the track count from step 1 (`[set: base] 12 tracks`): albums usually exist as single-disc, double-disc and DVD editions, and the release whose count matches is preferred.

`opencc` does the traditional/simplified normalisation; without it everything still runs, but matches for Chinese-language albums succeed less often. Add `pip install av` to accept `.m4a` / ALAC input.

### Single WAV + CUE

```bash
python scripts/split_cue.py --cue "album.cue" --out ".../Artist - Album [FLAC]" \
    --album "叶惠美" --artist 周杰伦 --date 2003-07-31 --genre 流行 --cover cover.jpg
```

Only `INDEX 01` is used (`INDEX 00` is the pre-gap; cutting there drags the previous track's tail into the next one). After splitting, all tracks are stitched back together and MD5-compared with the source, sample count included.

When several discs live in one folder (a multi-disc manifest), the disc number goes into the file name — `1-01 - Title.flac`, `2-01 - Title.flac` — so disc 2's `01` cannot overwrite disc 1's.

## Messy data it has seen

Every case below comes from a real CD and is handled:

| Symptom | Handling |
|---|---|
| Two discs in one folder (`TRK1.WAV` and `TRK1~0.WAV`) | Grouped into sets; only the newest set is used |
| The album exists as single-disc, double-disc and DVD editions, and the original's title carries a Latin transliteration | `--track-count` prefers the release whose track count matches |
| File numbers disagree with track order (`TRK2.WAV` is really track 4) | Matched by duration; file names are not trusted |
| Printed durations run ~3 s long on nearly every track | Disc order by default, overridden only when the duration-based order is clearly better |
| MusicBrainz stores traditional Chinese (`草東沒有派對`) but you typed simplified | Normalised with OpenCC before comparing |
| MusicBrainz track numbers are garbled (`1,2,2,3,3,4,…`) | Numbered by position; its `number` field is ignored |
| Date is a `2021-01-01` "year only" placeholder | Writes the year alone instead of a falsely precise date |
| Cover is embedded but players show nothing | Image width/height are written explicitly (mutagen does not infer them) |
| The physical and digital releases carry a different song in one track | The duration mismatch stops the run; identity is confirmed before writing |
| MusicBrainz answers HTTP 200 + `busy` | Recognised and retried with back-off instead of reporting "album not found" |
| `._TRK1.WAV` junk copied over from macOS | Ignored automatically |

The full field notes (twenty-odd pitfalls) live in [SKILL.md](SKILL.md), which the agent reads every time it runs.

## "Is the resulting FLAC really lossless?"

Two different questions:

1. **FLAC versus your WAV** — yes, and it is proven. `verify.py` decodes each FLAC back to PCM and MD5-compares it with the source WAV; the run is only complete when every line says `OK`.
2. **WAV versus the CD master** — a file cannot prove this by itself. It depends on how the rip was made: EAC / whipper with AccurateRip verification can be bit-perfect; a capture through an analog cable strictly is not. Spectral cut-offs, clipping and quantisation fingerprints reveal a lossy source — see [SKILL.md](SKILL.md).

## Known limitations

- **It does not rip.** Use EAC / whipper / XLD to read a disc.
- **No acoustic fingerprinting.** It relies on MusicBrainz having the album; duration is the only anchor, so a missing track or an extra bonus track is left for you to decide.
- **A single-track WAV without a CUE** cannot be split automatically.
- **MusicBrainz is rate-limited** to 1 request/second and returns `200 + busy` or 503 at peak times. The scripts back off and retry, but you may still need to try again later.
- **Cover Art Archive needs a proxy in mainland China.** `--proxy auto` currently reads the Windows system proxy only; on macOS / Linux pass `--proxy http://127.0.0.1:7890` explicitly. NetEase is used as a fallback when no cover could be fetched.
- **Requires `curl`** (bundled with Windows 10+) to reach MusicBrainz and the cover sources.

## Repository layout

```
cd-rip-tagger/
├── SKILL.md                     Agent Skill entry point: workflow + field notes
├── scripts/
│   ├── inspect_wavs.py          Parse WAV headers, group files into sets
│   ├── fetch_metadata.py        Query MusicBrainz + fetch cover, build manifest.json
│   ├── convert_tag.py           Match by duration → FLAC → tags → embedded cover
│   ├── split_cue.py             Split a single WAV by CUE, self-verified
│   ├── verify.py                Decode back to PCM and MD5-compare with the sources
│   ├── console.py               UTF-8 console output on any Windows locale
│   └── selftest.py              Self-test on synthetic data, offline
└── references/
    ├── metadata-sources.md      MusicBrainz / NetEase / Cover Art Archive API notes
    └── tagging-schema.md        Tag list and player compatibility
```

## Self-test

After changing any script, run:

```bash
python scripts/selftest.py
```

It builds a synthetic rip in a temporary directory (shuffled file names, a `~0` duplicate set, `._` junk files), runs inspect → convert → verify, and confirms that the verifier rejects tampered audio.

## Contributing

Found an album it cannot match, want a new metadata source, or hit a pitfall that is not covered yet? Open an [issue](https://github.com/wzq-xzwj/cd-rip-tagger/issues) or a PR. Please run `python scripts/selftest.py` after touching any script.

## License

[MIT](LICENSE)

---

If it rescued a stack of your rips, a ⭐ helps others find it.
