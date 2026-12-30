---
name: cd-rip-tagger
description: 把 CD 抓轨得到的 WAV 音频补上完整的曲目与专辑信息，并无损转换为带内嵌封面的 FLAC。当用户提到抓轨、CD rip、TRACK01.WAV / TRK1.WAV 之类的原始文件名，说"没有歌曲和专辑信息""帮我补标签""整理音乐库"，或要求 WAV 转 FLAC、给音频文件写元数据时使用。也适用于回答"我的抓轨是无损的吗"这类问题。 / Tag CD-rip WAV files (TRACK01.WAV, TRK1.WAV, ...) with MusicBrainz metadata and cover art, convert them to FLAC, and verify every file bit-for-bit against the source. Use when the user mentions a CD rip, asks to add tags or album info to audio files, wants WAV to FLAC conversion, is organizing a music library, or asks "is my rip lossless?".
license: MIT
compatibility: Requires Python 3.10+, curl, soundfile and mutagen, and network access to musicbrainz.org. Cover Art Archive needs a proxy in mainland China (--proxy auto reads the Windows system proxy). Optional packages - opencc for Chinese normalization, av for ALAC input.
metadata:
  author: wzq-xzwj
  version: "1.0.0"
---

# CD 抓轨 → 带标签的 FLAC

把一坨 `TRK1.WAV …` 变成能被任何播放器正确识别、按专辑分组的 FLAC。

## 适用范围

- 适用：已经存在于磁盘上的抓轨 WAV（每轨一个文件），缺歌名/专辑/封面。
- 不适用：从光盘直接抓轨。那需要 EAC / whipper / CUETools，本技能不负责驱动光驱。

## 前置依赖

```bash
python -m pip install soundfile mutagen opencc-python-reimplemented
```

`soundfile` 的 wheel 内置 libsndfile，可以直接写 FLAC，所以**不需要安装 ffmpeg**。很多人卡在这一步，别去找 ffmpeg。

`opencc` 用来把繁简差异抹平（见下文），没装也能跑，但华语专辑的匹配成功率会明显下降。

如果还要处理 `.m4a` / ALAC 之类的输入，再加 `pip install av`（自带 FFmpeg，可解 ALAC）。

## 工作流

### 1. 盘点文件

```bash
python scripts/inspect_wavs.py "E:/RIP" --json inspect.json
```

直接解析 RIFF 头，拿到每轨的采样率/位深/声道/时长，并按"套"分组。

分组规则很重要，因为抓完一张碟再抓下一张、又不想覆盖时，文件名会变成这样：

| 现象 | 含义 |
|---|---|
| `TRK1.WAV` | 先拷进来的那一张 |
| `TRK1~0.WAV` | 后拷进来的另一张（重名自动加 `~0`） |
| `TRK12.WAV`（没有 `~0`） | 新那张的额外曲目，因为旧的那张没有第 12 轨、没有同名冲突 |
| `._TRK1.WAV` | macOS 的资源分支垃圾，4096 字节，直接忽略 |

识别新专辑的规则是：**带 `~0` 的那一组，加上序号大于该组最大序号的无后缀文件**。脚本按这个规则自动选（`newest_pool()`），多组时不用手动指定。

不要偷懒用"全部文件"做候选池。实际踩过：新旧两张碟混在一起匹配时，旧碟某首 222.2 秒的歌抢走了新碟第 4 轨（221.0 秒）的名额，而真正的那一轨只有 218.6 秒 —— 时长差 1.2 秒对 2.4 秒，贪心算法选了错的，标签就会贴到别的专辑的歌上。

### 2. 取元数据

```bash
python scripts/fetch_metadata.py --artist 宋冬野 --album 安和桥北 \
    --genre 民谣 --track-count 12 --out manifest.json --cover cover.jpg --proxy auto
```

`--track-count` 填第 1 步 inspect 输出里那一套的轨数（`[set: base] 12 tracks` → `--track-count 12`）。同一张专辑在 MB 上常有单碟版、双碟版、DVD 版，轨数吻合的版本会被优先选中，不带的后果见下面的踩坑记录。

MusicBrainz 提供曲目、时长、厂牌、条码、录音 ID；封面优先从 Cover Art Archive 取（绑定发行版，不会错配），取不到再退到网易云。`--proxy auto` 会读系统代理设置 —— CAA 在国内必须走代理才通，但一旦通了它是最可靠的封面来源。

### 3. 用时长锁曲序（不要跳过）

`convert_tag.py` 会用每轨时长与 manifest 做 1:1 最近匹配，再打印一张对照表。

- 差 0–3 秒是正常的（轨边界静音裁剪不同）。
- 超过 3 秒它**直接拒绝执行**（退出码 2，不写任何文件）。这时不要急着加 `--force` —— 先确认是不是抓错了碟、选错了发行版，或者 manifest 里的专辑名对得上但版本不对。硬写下去就是给整张专辑贴错歌名，而这个错误在播放器里几乎不会自己暴露。
- 不要用文件名数字直接对应曲序。看着能对上的时候它是对的，对不上时它会安静地错，这是整个流程里唯一会造成实际损害的环节。

### 4. 确认两个选项

如果用户没说，问这两件事（一次问完）：

1. **输出格式**：转 FLAC（推荐，无损压缩约省一半体积，标签通用性好）／保留 WAV 写 ID3v2（foobar2000、MusicBee 能读，但 iTunes、Windows Media、多数车机读不到 WAV 标签）。
2. **是否重命名**为 `01 - 曲名.flac`。

用户已经明确说过的就别再问。

### 5. 先试一两轨，再全量

```bash
python scripts/convert_tag.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]" --only 1,12
```

确认没问题再跑全量。整套 600 MB 大约需要几分钟。

### 6. 校验，然后才敢说"完成"

```bash
python scripts/verify.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/宋冬野 - 安和桥北 (2013) [FLAC]"
```

它把每个 FLAC 解码回 PCM、与源 WAV 做 MD5 比对，并检查标签和封面是否真的写进去了。

## 输出结构

```
目标目录/
└── 宋冬野 - 安和桥北 (2013) [FLAC]/
    ├── 01 - 给抱着盒子的姑娘.flac
    ├── ...
    └── cover.jpg
```

按专辑分子目录。所有专辑摊平进一个目录会让播放器无法分组，而且每张专辑都想放 `cover.jpg` 时会互相覆盖。封面既然已经内嵌，摊平时干脆别放外部图。

一个 manifest 里有多张碟时（MB 解析到的是多碟版、抓轨目录里也有全部碟的文件），文件名带碟号：`1-01 - 曲名.flac`、`2-01 - 曲名.flac`。轨号每张碟都从 1 重新开始，不带碟号的话第二碟的 `01 - …` 会覆盖第一碟的。只有一张碟的 manifest（即使它是双碟套装里的一张）仍然用 `01 - 曲名.flac`。

## 踩过的坑

- **封面尺寸必须自己填**。mutagen 的 `Picture.width/height` 不会从图片数据推断，不显式赋值就写成 0，一些播放器据此判断"没有封面"而不显示。`convert_tag.py` 已从 JPEG/PNG 头解析真实尺寸。
- **Cover Art Archive 在国内基本不可用**。它 307 跳转到 `archive.org`，那域名经常直接超时。用网易云的 `picUrl` 加 `?param=1000y1000` 取图；搜索时先用用户输入的专辑名，再用 MB 的发行版标题（后者可能带拉丁转写，网易云搜不到）。
- **取到封面要真的看一眼**。上面这条搜索路径可能匹配到翻唱或同名专辑（同名专辑满地都是），必须读图确认是这张唱片的封面再嵌入。
- **MusicBrainz 忙时会返回 HTTP 200 + `{"error": "The MusicBrainz web server is currently busy..."}`**，有时也直接 503。它不是标准 5xx 语义，天真的解析只会拿到 `KeyError`。脚本已按这个特征重试。
- **503 会让"找不到专辑"的结论不可信**。实测《魔杰座》第一次查询就因为《周杰倫》的发行版列表请求 503 而失败，脚本却报"没有这张专辑"，差点被当成名字问题去改专辑名。现在区分开了：如果所有候选都因网络失败，会明确提示"MusicBrainz 不稳定，稍后重试或直接给 `--artist-id`/`--release-id`"。遇到这类报错先重试，不要急着改搜索词。
- **同一专辑有多个发行版，"精确标题 + CD + 最早日期"并不总能选中手头那一版。** 实测《叶惠美》：11 轨首版 CD 在 MB 上的标题是 `葉惠美 Yeh Hui-Mei`（带拉丁转写，不算精确匹配），标题精确的 2003 台湾版又没标格式，结果"CD + VCD"的 14 轨版胜出。所以第 2 步要带 `--track-count <轨数>`：轨数不符的版本排到最后，标题"包含"专辑名的版本也进入候选。另外艺术家名下的发行版列表是分页的（带 `inc=recordings` 时每页只有 40 条左右，周杰伦有 280 个版本），脚本会翻完所有页再选。一般仍优先选 CD 格式、日期最早的那版（首版）。中国大陆的碟条码常以 `978` 开头（ISBN 形态），这是正常的。
- **别信 MusicBrainz 的 `number` 字段**。实测遇到过 10 轨的碟给出 `1,2,2,3,3,4,6,7,8,10` 这种乱序编号。要按 `position`（介质上的实际位置）或遍历序号来定轨号，`fetch_metadata.py` 已这么处理。
- **同一专辑在 MB 和网易云的曲序可能不一致**。遇到过两首同长度量级的歌互换位置。以抓轨文件的时长为最终依据，别照抄任一来源的顺序。
- **整轨缺失或多出附赠曲**。时长对照会出现某一首对不上、而末尾多出一个文件。这时不要硬凑，先判定多出来的那个是什么（见下），再问用户怎么处理：按附赠曲收录、补抓缺失曲、还是只处理能对上的部分。
- **识别一段陌生音频**：网易云的 `https://music.163.com/song/media/outer/url?id=<id>.mp3`（带 `Referer: https://music.163.com/`）常能直接下到完整音频。下回来算 100 ms 帧的 RMS 包络、做归一化相关即可判定是否为同一录音 —— 包络与采样率无关，所以 44.1k 的抓轨能直接和 48k 的网络音源比对。同一录音的相关值接近 1（实测 0.9991），不同歌曲基本在 0.7 以下。这比只比时长可靠得多，因为同长度的不同歌曲确实存在。
- **`YYYY-01-01` 通常是"只知道年份"的占位值**。MusicBrainz 上《华北浪革》写的是 `2021-01-01`，网易云标的是 7 月 11 日，两张都拿不出实体碟上的日期。这种时候写 `2021` 比写一个看起来很精确的 `2021-01-01` 诚实，播放器也能正常按年归档。
- **繁简差异会让匹配全线失败**。MusicBrainz 存的是 `草東沒有派對` / `醜奴兒`，用户输入的是 `草东没有派对` / `丑奴儿`。搜索接口能搜到（它做了模糊匹配），但后续的字符串比对会全部落空：艺术家被当成无关候选丢掉，专辑标题对不上，网易云封面也匹配不到。解决方案是比对前统一转成简体（`opencc` 的 `t2s`），`norm()` / `title_matches()` 已内置。
- **碟面时长可能系统性偏长，"最近时长"会把相邻轨对调**。《猎户星座》碟面几乎每首都比实际音频长约 3 秒。实测纯按最近时长匹配时：第 1 轨抢走了第 9 轨的文件、第 9 轨拿到第 1 轨的，第 4/5 轨也互换了 —— 总误差还更低，所以"选总误差最小"并不安全。
  现在的规则是：**默认按碟序**（文件名编号就是轨序），只有当最近时长方案的总误差不到碟序方案的一半时才推翻顺序（那种情况才是文件名真的乱序）。顺序被推翻时会打印提示。另外，《醜奴兒》那种两轨时长几乎相同（218.63 / 218.64）、官方标 221.0 / 219.0 的歧义，也靠这条规则解决。
- **个别轨可能差得特别多**。《猎户星座》第 5 轨碟面标 4:45、实际 4:54，差 9 秒。先看第 4/5 轨交界：是干净的淡出接淡入，说明不是抓轨切错，只是标注与实物有出入，可以 `--force`。
- **MusicBrainz 的曲名可能是英译，不是碟上的名字**。《瓦合》在 MB 上写的是 `Intro / Pool / Space / The Human, the Hole and the Mountain …`，而碟上印的是 `苦難精算師 / 缸 / 空 / 人洞山 …`。用 MB 的时长和录音 ID，但曲名要和网易云的曲目表对一遍；两边顺序和时长一致时，按位置替换标题即可。
- **繁简转换要用对地区变体**。`opencc` 的 `s2t` 会把「床」转成古字「牀」，而台湾标准写法是「床」。台湾/香港发行用 `s2tw`（或 `s2hk`），不要用裸的 `s2t`。
- **单轨时长严重不符可能是"换了曲目"，不是数据错误**。《黑神话：悟空》交响音乐会纪念专辑第 16 轨，MusicBrainz 记的是《历代驰名第一妖》301 秒，而抓轨实际是 177.6 秒、结尾有正常的淡出和静音。当时判断成"MB 标注有误"，后来用户指出实体碟这一轨是《众圣降凡尘》—— 实体版和数字版在这一轨上用了不同的曲子。所以遇到单轨大幅不符：先用包络比对确认抓轨文件的真实身份（见 references），别急着 `--force` 套用那个对不上的标题。
- **`--force` 会写错标题**。它只解决"时长差超过门槛"这个执行障碍，不解决"这轨到底是不是这首"这个问题。用之前务必先确认身份。
- **文件名里的尾部点号**。曲名叫 `Intro..` 时拼出来是 `Intro...flac`；Windows 还会悄悄吞掉尾部空格和点号。`safe_name()` 会把文件名部分的尾部点号去掉，但 `TITLE` 标签保留原样。
- **封面过大时先缩一下再内嵌**。网易云 `?param=1000y1000` 有时返回 1.8 MB 的 1000×1000 图，嵌进十轨就白占 18 MB。超过约 500 KB 用 Pillow 缩到 800×800、quality 88（实测 1.8 MB → 170 KB），原图仍可作为目录下的 `cover.jpg` 单独保留。
- **原文件一个都不要动**。转换只读源文件，不移动、不删除、不重命名 WAV，也不清理 `~0` 和 `._` 文件。要删让用户自己删。

## 整轨 WAV + CUE 的情况

有些分享的碟是"一个整轨 WAV + 一个 cue"，没有分轨。用 `scripts/split_cue.py`：

```bash
python scripts/split_cue.py --cue "李志 - 1701.cue" --out ".../李志 - 1701 (2014) [FLAC]" \
    --album 1701 --artist 李志 --date 2014 --genre 民谣 \
    --label "北京电视艺术中心音像出版社有限公司" --barcode 9787883257196 --cover cover.jpg
```

- 只认 CUE 的 `INDEX 01`；`INDEX 00`（轨前间隙）不切，避免把上一轨的尾音带进来。
- CUE 时间是 `mm:ss:ff`，75 帧/秒；44.1 kHz 下一帧正好 588 个样本，所以切点是样本级精确的。
- 脚本切完会**把 8 轨重新拼接、与源文件做整体 MD5 比对**，样本数也要对得上。这是判断"有没有丢样本、有没有切重"的唯一可靠办法，不要跳过。
- CUE 编码可能是 UTF-8 也可能是 GBK，脚本按 utf-8-sig → utf-8 → gbk → big5 依次尝试。

## 回答"这是无损的吗"

用户问这个时，先区分两件事，别混在一起答：

1. **FLAC 相对 WAV** —— 可以给出确定答案。无损编码 + 解码后逐样本 MD5 一致 = 是。
2. **WAV 相对 CD 母盘** —— 无法仅凭文件证明。取决于抓轨链路：
   - 数字链路（CD 机数字输出 → 数字录音）：可以做到比特完美。
   - 模拟链路（line out → 声卡 ADC）：多了一代 D/A→A/D，严格意义上不算无损抓轨，但听感无差。

能从文件里查、值得查的：

| 检查 | 无损的样子 | 有损/重采样的痕迹 |
|---|---|---|
| 采样率/位深 | 44100 / 16 | 48k、96k 说明被重采样 |
| 频谱上端 | 平滑延伸到 22.05k | 16k 或 20k 处断崖 = MP3/AAC 来源 |
| 削波 | 满幅样本 0 个 | 大面积满幅 = 录制过载 |
| 量化 | 安静段有多个离散电平 | 全偶数 = 被截断到 15 bit |

唯一能证明"比特完美"的办法是用电脑光驱 + EAC/whipper 重抓一遍，跑 AccurateRip / CUETools DB 校验并比对 MD5。不要暗示文件本身能证明这件事。

## 更多细节

- API 端点、参数和返回结构：`references/metadata-sources.md`
- 标签清单与播放器兼容性：`references/tagging-schema.md`
- 改动过任何脚本后，先跑 `python scripts/selftest.py`。它在临时目录里造一套合成抓轨（乱序、带 `~0` 副本、带 `._` 垃圾），跑完 inspect → convert → verify，并确认校验器能识别被篡改的音频。不需要真碟也不需要联网。
