<div align="center">

**简体中文** | [English](README.en.md)

# cd-rip-tagger

**把一叠 `TRK1.WAV` 变成带完整专辑信息、可证明无损的 FLAC**

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skills-compatible-8A2BE2)](https://agentskills.io)
[![CI](https://github.com/wzq-xzwj/cd-rip-tagger/actions/workflows/ci.yml/badge.svg)](https://github.com/wzq-xzwj/cd-rip-tagger/actions/workflows/ci.yml)
[![Stars](https://img.shields.io/github/stars/wzq-xzwj/cd-rip-tagger?style=flat)](https://github.com/wzq-xzwj/cd-rip-tagger/stargazers)

</div>

抓好的 CD 躺在硬盘里，文件名只有 `TRK1.WAV … TRK12.WAV`：没有歌名、没有专辑、没有封面，播放器里全是一排「未知曲目」。

`cd-rip-tagger` 是一个 [Agent Skill](https://agentskills.io)：对支持 Agent Skills 的客户端（ZCode、Claude Code 等）说一句话，它就会认出这叠文件是哪张专辑、从 MusicBrainz 取回曲目与厂牌信息、找封面、转成 FLAC —— 最后把每个 FLAC 解码回来和源 WAV 逐样本比对，证明一个样本都没变。

```
E:/RIP/                            E:/RIP/周杰伦 - 叶惠美 (2003) [FLAC]/
├── TRK1.WAV                       ├── 01 - 以父之名.flac
├── TRK2.WAV                       ├── 02 - 懦夫.flac
├── …                 ────────▶    ├── …
└── TRK11.WAV                      ├── 11 - 雙刀.flac
                                    └── cover.jpg
  无标签 · 无法按专辑分组             带标签 · 内嵌封面 · 体积约省一半
```

（曲名按 MusicBrainz 上的写法原样写入，这张台湾版是繁体。）

## 终端里长这样

下面是 `fetch_metadata → inspect → convert → verify` 四个步骤的真实输出（曲目与时长来自 MusicBrainz 上的《叶惠美》，音频为合成信号）：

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

## 亮点

- **对话式** // 不用记参数。对 Agent 说「把 E:\RIP 的抓轨转成带专辑信息的 FLAC」，整套流程自动跑完
- **对不上就停** // 每一轨的时长必须和唱片资料对得上，误差超过 3 秒直接拒绝、不写任何文件 —— 宁可停下来问你，也不贴错标签
- **可证明的无损** // 转换后把 FLAC 解码回 PCM，与源 WAV 做逐样本 MD5 比对
- **不需要 ffmpeg** // `soundfile` 自带 libsndfile，直接读写 FLAC
- **懂华语唱片** // 繁简体自动归一（`草東沒有派對` = `草东没有派对`），封面取不到时退到网易云，自动读取系统代理
- **整轨 + CUE 也能切** // 按 `INDEX 01` 样本级切分，切完拼回去与原文件比对
- **源文件一个都不动** // 只读不写：不移动、不重命名、不删除
- **离线自检** // 用合成数据跑完整流程，并确认校验器能抓出被篡改的音频；不需要 CD，也不联网

## 和其他工具的关系

- **EAC / whipper** 是抓轨工具：负责从光盘读数据，并在抓轨时打标签。对已经在硬盘上、没有标签的 WAV 无能为力。
- **Picard / beets** 是音乐库整理工具：按声学指纹或手动挑选来匹配发行版，然后把标签写上去。匹配得对不对由你判断，文件有没有被改动它们不验证。
- **cd-rip-tagger** 专门处理「WAV 已经有了，但什么信息都没有」这一步：用时长锁死曲序，不确定就停；转换完逐样本校验。它不抓轨，也不替代你的音乐库管理器。

| | EAC / whipper | Picard / beets | cd-rip-tagger |
|---|---|---|---|
| 从 CD 抓轨 | ✅ | ❌ | ❌ |
| 给已有文件补元数据 | 仅在抓轨时 | ✅ | ✅ |
| 识别专辑的方式 | 读碟 TOC | 声学指纹 / 手动挑选 | 时长 + 碟序比对 MusicBrainz |
| 匹配存疑时 | — | 显示相似度，由你判断 | **拒绝写入** |
| 转换后逐样本校验 | ❌ | ❌ | ✅ |
| 繁简体归一 | — | — | ✅ |
| 自然语言驱动 | ❌ | ❌ | ✅ |

## 快速开始

```bash
# 1. 安装到 skills 目录
git clone https://github.com/wzq-xzwj/cd-rip-tagger.git ~/.agents/skills/cd-rip-tagger

# 2. 装依赖（Python 3.10+）
python -m pip install soundfile mutagen opencc-python-reimplemented
```

不同客户端读取的 skills 目录不同：ZCode 读 `~/.agents/skills/`，Claude Code 读 `~/.claude/skills/`，把仓库放到对应位置即可。

然后对 Agent 说：

> 把 E:\RIP 下的抓轨转成带专辑信息的 FLAC，是宋冬野的《安和桥北》

Agent 会跑完盘点 → 取元数据 → 转换 → 校验，并在时长对不上的时候停下来问你。

### 手动运行

```bash
cd ~/.agents/skills/cd-rip-tagger

# 1. 盘点：解析 RIFF 头，按「套」分组
python scripts/inspect_wavs.py "E:/RIP" --json inspect.json

# 2. 元数据 + 封面（--proxy auto 读 Windows 系统代理；Cover Art Archive 在国内必须走代理）
python scripts/fetch_metadata.py --artist 宋冬野 --album 安和桥北 \
    --genre 民谣 --track-count 12 --out manifest.json --cover cover.jpg --proxy auto

# 3. 转码 + 打标签：先用 --only 1,12 试两轨，确认无误再跑全量
python scripts/convert_tag.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]" --only 1,12

# 4. 校验：解码回 PCM 与源文件比对 MD5
python scripts/verify.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]"
```

`--track-count` 填第 1 步盘点出的轨数（`[set: base] 12 tracks`）：同一张专辑常有单碟版、双碟版、DVD 版等多个发行版，轨数吻合的会被优先选中。

`opencc` 用于繁简归一，没装也能跑，只是华语专辑的匹配成功率会下降。要处理 `.m4a` / ALAC 输入再加 `pip install av`。

### 整轨 WAV + CUE

```bash
python scripts/split_cue.py --cue "album.cue" --out ".../Artist - Album [FLAC]" \
    --album "叶惠美" --artist 周杰伦 --date 2003-07-31 --genre 流行 --cover cover.jpg
```

只认 `INDEX 01`（`INDEX 00` 是轨前间隙，切进去会把上一轨的尾音带进来）。切完会把所有轨重新拼接、与源文件做整体 MD5 比对，样本数也必须一致。

一个目录里放着多张碟时（manifest 含多碟），文件名自动带上碟号：`1-01 - 曲名.flac`、`2-01 - 曲名.flac`，避免第二碟的 `01` 覆盖第一碟的。

## 它见过哪些「脏数据」

下面每一种都在真实 CD 上遇到过，并且已经处理掉：

| 现象 | 处理 |
|---|---|
| 同一目录里混着新旧两张碟（`TRK1.WAV` 与 `TRK1~0.WAV`） | 按「套」分组，只取最新的那一组 |
| 同一张专辑有单碟版、双碟版、DVD 版，首版标题还带拉丁转写 | `--track-count` 优先选轨数吻合的发行版 |
| 文件名数字和曲序对不上（`TRK2.WAV` 其实是第 4 轨） | 用时长匹配，不信任文件名 |
| 碟面标注的时长几乎每首都比实际音频长 3 秒 | 默认按碟序，只有时长方案明显更优时才推翻 |
| MusicBrainz 存的是繁体（`草東沒有派對`），你输入的是简体 | OpenCC 归一后再比对 |
| MusicBrainz 的轨号字段乱序（`1,2,2,3,3,4,…`） | 按位置编号，不用它的 `number` |
| 日期是 `2021-01-01` 这种「只知道年份」的占位值 | 只写年份，不写假精确的日期 |
| 封面内嵌了，播放器却不显示 | 显式写入图片宽高（mutagen 不会自动推断） |
| 实体版和数字版在同一轨上是不同的曲子 | 时长对不上就停下来，先确认身份再写 |
| MusicBrainz 繁忙时返回 HTTP 200 + `busy` | 按特征识别并退避重试，不会误报「找不到专辑」 |
| macOS 拷过来的 `._TRK1.WAV` 垃圾文件 | 自动忽略 |

完整的踩坑记录（二十多条）写在 [SKILL.md](SKILL.md) 里，Agent 每次执行时都会读到。

## 「转出来的 FLAC 是真无损吗？」

分两层回答：

1. **FLAC 相对于你的 WAV** —— 是，而且可以证明。`verify.py` 把每个 FLAC 解码回 PCM，与源 WAV 做逐样本 MD5 比对，全部输出 `OK` 才算完成。
2. **WAV 相对于 CD 母盘** —— 文件本身证明不了。这取决于当初是怎么抓的：EAC / whipper 配合 AccurateRip 校验的抓轨可以做到比特完美；模拟线路录入的严格来说不算。从频谱断崖、削波和量化痕迹能看出有损来源，详见 [SKILL.md](SKILL.md)。

## 已知限制

- **不抓轨。** 从光盘读取请用 EAC / whipper / XLD。
- **不用声学指纹。** 依赖 MusicBrainz 收录了这张专辑；时长是唯一的锚，整轨缺失或多出附赠曲时需要你来决定怎么处理。
- **没有 CUE 的整轨 WAV** 无法自动切分。
- **MusicBrainz 限速** 1 请求/秒，高峰期会返回 `200 + busy` 或 503，脚本会退避重试，但仍可能需要稍后再试。
- **Cover Art Archive 在国内需要代理。** `--proxy auto` 目前只读 Windows 系统代理；macOS / Linux 请显式传 `--proxy http://127.0.0.1:7890`。取不到封面时退到网易云。
- **需要 `curl`**（Windows 10+ 自带）用于访问 MusicBrainz 与封面源。

## 目录结构

```
cd-rip-tagger/
├── SKILL.md                     Agent Skill 入口：工作流 + 踩坑记录
├── scripts/
│   ├── inspect_wavs.py          解析 WAV 头，按「套」分组
│   ├── fetch_metadata.py        查 MusicBrainz + 取封面，生成 manifest.json
│   ├── convert_tag.py           时长匹配 → 转 FLAC → 写标签 → 嵌封面
│   ├── split_cue.py             按 CUE 切分整轨，切完自校验
│   ├── verify.py                解码回 PCM 与源文件比对 MD5
│   ├── console.py               任何 Windows 区域设置下都能打印中文
│   └── selftest.py              合成数据自检，不联网不插碟
└── references/
    ├── metadata-sources.md      MusicBrainz / 网易云 / Cover Art Archive 接口细节
    └── tagging-schema.md        标签清单与播放器兼容性
```

| 脚本 | 作用 |
|---|---|
| `inspect_wavs.py` | 解析 RIFF 头，报告每轨时长与格式，按「套」分组 |
| `fetch_metadata.py` | 查 MusicBrainz + 取封面，生成 `manifest.json` |
| `convert_tag.py` | 时长匹配 → 转 FLAC → 写标签 → 嵌封面（时长差 > 3 秒拒绝执行） |
| `split_cue.py` | 按 CUE 切分整轨，切完自校验 |
| `verify.py` | 解码回 PCM 与源文件比对 MD5 |
| `selftest.py` | 合成数据自检，不联网不插碟 |

## 自检

改动过任何脚本后先跑：

```bash
python scripts/selftest.py
```

它在临时目录里造一套合成抓轨（乱序文件名、带 `~0` 副本、带 `._` 垃圾文件），跑完 inspect → convert → verify，并确认校验器能识别被篡改的音频。

## 参与贡献

遇到匹配不上的专辑、想接入新的元数据源，或者踩到了新的坑 —— 欢迎提 [Issue](https://github.com/wzq-xzwj/cd-rip-tagger/issues) 或 PR。改过脚本后请先跑 `python scripts/selftest.py`。

## 许可

[MIT](LICENSE)

---

如果它帮你救回了一叠抓轨，欢迎点个 ⭐ 让更多人看到。
