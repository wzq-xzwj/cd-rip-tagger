# 标签清单与兼容性

## 写入的标签

FLAC 用 Vorbis Comment，键名大写、UTF-8，中文无需转码。

| 标签 | 来源 | 说明 |
|---|---|---|
| `ALBUM` | MB release.title | 专辑名 |
| `ALBUMARTIST` | 艺术家 | 合辑时与 `ARTIST` 不同 |
| `ARTIST` | 艺术家 | 曲目艺术家 |
| `TITLE` | MB recording.title | 曲名 |
| `TRACKNUMBER` / `TRACKTOTAL` | 位置 | **必须都写**，缺 total 时部分播放器排序会乱 |
| `DISCNUMBER` / `DISCTOTAL` | medium | 单碟也建议写 1/1 |
| `DATE` / `YEAR` | MB release.date | `DATE` 用 `YYYY-MM-DD` |
| `LABEL` | MB label-info | 厂牌 |
| `CATALOGNUMBER` | MB catalog-number | 唱片编号，如 `M-072` |
| `BARCODE` | MB barcode | 条码 |
| `GENRE` | 人工判断 | 中文用「民谣」而非 `Folk`，与国内播放器一致 |
| `MEDIA` | 固定 `CD` | |
| `MUSICBRAINZ_ALBUMID` | MB release.id | |
| `MUSICBRAINZ_RELEASEGROUPID` | MB release-group.id | |
| `MUSICBRAINZ_ALBUMARTISTID` | MB artist.id | |
| `MUSICBRAINZ_TRACKID` | MB recording.id | 每轨不同 |

写 MB ID 的收益：以后用 MusicBrainz Picard 或 beets 扫库时能直接认出来，不会重复匹配或匹配到错误发行版。

## 内嵌封面

- FLAC 的 `PICTURE` 块，`type=3`（front cover）。
- **`Picture.width` / `height` / `depth` 必须显式赋值。** mutagen 不会从图片数据推断；留 0 时，信任头部字段的播放器（部分车载、部分 DLNA 渲染器、少数国产播放器）会认为没有封面。实际踩过这个坑：图嵌进去了，但显示不出来。
- 从 JPEG SOF 段或 PNG IHDR 读真实尺寸后写入。`convert_tag.py` 里的 `img_size()` 做这件事，不依赖 Pillow。
- 800×800 / 约 30–45 KB 是比较平衡的尺寸，嵌进每轨也不会让文件明显变大（11 轨共增加约 350 KB）。

## 播放器兼容性

| 播放器 | 内嵌封面 | FLAC 标签 |
|---|---|---|
| foobar2000 / MusicBee | 是 | 是 |
| 群晖 Audio Station / Roon / Plex | 是 | 是 |
| iTunes / Apple Music | 是 | 是（FLAC 从 2021 年起支持导入） |
| Windows Media Player | 是 | 是 |
| 老式随身听 / 车机 | 取决于机型 | 一般支持 |
| **WAV 文件** | 基本不支持 | 基本不支持 |

最后一行是这个流程选择 FLAC 而非"WAV 写 ID3"的主要原因：WAV 里的 ID3v2 chunk 规范地位尴尬，iTunes、WMP 和多数车机都读不到，标签等于白写。

## 外部封面文件

`cover.jpg` 放在专辑目录里，仅为兼容只读文件夹图的设备。

- 命名惯例因设备而异：`cover.jpg`、`folder.jpg`、`front.jpg`，有些设备只认其中一种。
- **同一目录只能放一张**。多张专辑摊平到一个目录时必然冲突，此时应完全依赖内嵌封面。
- 有内嵌封面时，这个文件是可选的；没有它不影响主流播放器。
