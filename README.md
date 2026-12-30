# cd-rip-tagger

把 CD 抓轨得到的 WAV 变成**带完整元数据的无损 FLAC** —— 自动匹配曲目、抓取封面、补齐厂牌/条码/录音 ID，并逐样本校验转换前后完全一致。

这是一个 [Agent Skill](https://agentskills.io)（兼容 ZCode / Claude Code 等支持 `.agents/skills` 的客户端），可以直接在对话里让你的 Agent 完成整套抓轨整理工作。

```
TRK1.WAV … TRK12.WAV   →   周杰伦 - 叶惠美 (2003) [FLAC]/
                             ├── 01 - 以父之名.flac
                             ├── 02 - 懦夫.flac
                             ├── …
                             └── cover.jpg
```

## 它能做什么

- **识别抓轨文件**：解析 RIFF 头，拿到每轨时长/采样率/位深，自动区分「同一张碟」和「重名复制出来的另一张」（`~0` 后缀、无后缀的额外轨、macOS 的 `._` 垃圾文件）
- **自动补全元数据**：从 MusicBrainz 取曲目、厂牌、条码、发行日期、录音 ID；封面优先 Cover Art Archive（绑定发行版，不会配错），取不到再退网易云
- **无损转 FLAC**：`soundfile` 内置 libsndfile，**不需要装 ffmpeg**
- **逐样本校验**：转换后的 FLAC 解码回 PCM 与源 WAV 做 MD5 比对，证明转换前后一个样本都没变
- **整轨 + CUE 也能处理**：`split_cue.py` 按 `INDEX 01` 做样本级切分，切完自动把各轨拼回去与源文件整体比对
- **处理各种真实世界的脏数据**：繁体/简体、MB 的乱码轨号、英译曲名、实体版与流媒体版曲目不一致、唱片标注时长与实物不符、多碟 `DISCTOTAL`……

## 安装

```bash
# 1. 把本仓库放进你的 skills 目录
git clone https://github.com/wzq-xzwj/cd-rip-tagger.git \
  ~/.agents/skills/cd-rip-tagger

# 2. 装依赖（Python 3.10+）
python -m pip install soundfile mutagen opencc-python-reimplemented
```

`opencc` 用于繁简归一（华语专辑的艺术家名经常是繁体），没装也能跑，只是匹配成功率会下降。

## 使用

装好后直接对 Agent 说「把 E:\RIP 下的抓轨转成带专辑信息的 FLAC」即可。如果想手动跑脚本，标准流程是四步：

```bash
cd ~/.agents/skills/cd-rip-tagger

# 1. 盘点
python scripts/inspect_wavs.py "E:/RIP" --json inspect.json

# 2. 取元数据（--proxy auto 会读系统代理，CAA 在国内必须走代理）
python scripts/fetch_metadata.py --artist 周杰伦 --album 叶惠美 \
    --genre 流行 --out manifest.json --cover cover.jpg --proxy auto

# 3. 转码 + 打标签（先 --only 1,2 试两首，确认再跑全量）
python scripts/convert_tag.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/周杰伦 - 叶惠美 (2003) [FLAC]" --only 1,2

# 4. 校验
python scripts/verify.py --manifest manifest.json --inspect inspect.json \
    --src "E:/RIP" --out "E:/RIP/周杰伦 - 叶惠美 (2003) [FLAC]"
```

整轨 WAV + CUE：

```bash
python scripts/split_cue.py --cue "album.cue" --out ".../Artist - Album [FLAC]" \
    --album "叶惠美" --artist 周杰伦 --date 2003-07-31 --genre 流行 --cover cover.jpg
```

### 脚本一览

| 脚本 | 作用 |
|---|---|
| `inspect_wavs.py` | 解析 WAV 头，按「套」分组，报告时长与格式 |
| `fetch_metadata.py` | 查 MusicBrainz + 取封面，生成 `manifest.json` |
| `convert_tag.py` | 时长匹配 → 转 FLAC → 写标签 → 嵌封面（拒绝时长差 > 3 秒的匹配）|
| `split_cue.py` | 按 CUE 切分整轨，切完自校验 |
| `verify.py` | 解码回 PCM 与源文件比对 MD5 |
| `selftest.py` | 合成数据自检，不联网不插碟 |

## 校验

改动过任何脚本后先跑自检：

```bash
python scripts/selftest.py
```

它在临时目录里造一套合成抓轨（乱序文件名、带 `~0` 副本、带 `._` 垃圾），跑完 inspect → convert → verify，并确认校验器能识别被篡改的音频。

## 已知限制

- **不能只凭文件证明比特完美**。本工具能证明「FLAC 与 WAV 逐样本一致」，但 WAV 本身是否与 CD 母盘比特一致取决于抓轨方式 —— 那需要 EAC / whipper 的 AccurateRip 校验。文档里讲了怎么判断（频谱断崖、削波、量化痕迹）。
- **MusicBrainz 有速率限制**（1 req/s）且高峰期会返回 200 + busy，脚本已做退避重试。
- **Cover Art Archive 在国内需要代理**；网易云可直连但可能匹配到同名专辑，所以 CAA 是首选。
- 抓轨文件若是整轨且**没有 CUE**，无法自动切分。

## 许可

MIT —— 见 [LICENSE](LICENSE)。
