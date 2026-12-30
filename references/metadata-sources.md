# 元数据来源

两个来源互补：MusicBrainz 给权威曲目表，网易云给封面。二者都做过实测。

MusicBrainz 要求带 User-Agent，且**每秒最多 1 个请求**，否则会返回 busy 或直接 503。

## MusicBrainz

### 找艺术家

```
GET https://musicbrainz.org/ws/2/artist/?query=artist:<name>&fmt=json&limit=10
```

返回 `{"artists": [{id, name, score, ...}]}`。中文名能直接搜到（`宋冬野` → `08c7741c-1285-4f84-86fe-7afde5cdb82a`），但同名/近似名很多，优先取 `name` 完全相等的那条。

### 列出发行版

```
GET https://musicbrainz.org/ws/2/release?artist=<artist-id>&inc=recordings&limit=100&fmt=json
```

返回 `{"release-count": N, "releases": [...]}`。这一步就能看出同一专辑有多个发行版，例如：

- `安和橋北` 2013-12-03（繁体标题的重发版）
- `安和桥北` 2013-08-26 `摩登天空` / `M-072`（首版，选这个）
- `安河桥` 无日期 `云南音像出版社`（12 轨但曲目完全不同，是另一张拼盘）

选版规则：标题完全相等 > 包含关系；同等条件下 CD 格式优先，然后日期最早优先。

### 发行版详情（曲目 + 厂牌）

```
GET https://musicbrainz.org/ws/2/release/<release-id>?inc=recordings+labels+release-groups+artist-credits&fmt=json
```

要点：

- 注意 include 里必须显式带 `release-groups`。只写 `inc=recordings+labels` 时返回体里**没有** `release-group` 字段，会 `KeyError`。
- 曲目在 `media[].tracks[]`，标题在 `tracks[].recording.title`（不是 `tracks[].title`），时长 `recording.length` 单位是毫秒。
- 厂牌在 `label-info[].label.name`，编号 `label-info[].catalog-number`。
- 中国的碟 `barcode` 常见 `978` 开头（ISBN 形态），不是标准的 EAN-13，属正常。

### 常见错误

服务器繁忙时的响应是 **HTTP 200**，body 为：

```json
{"error": "The MusicBrainz web server is currently busy. Please try again later."}
```

不是 5xx，所以只看状态码会误判成功。`http_json()` 用"body 里有 error 键"来判定失败并退避重试。

### Python urllib 的 SSL 问题（实测）

部分 Windows / Python 3.14 环境下，`urllib.request` 访问 `musicbrainz.org` 会稳定失败：

```
URLError: <urlopen error [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1081)>
```

同一台机器上 `curl` 返回 200。原因不明（TLS 指纹、代理、证书链都有可能），但结论很实用：**用 curl 做传输**。Windows 10 起系统自带 `curl.exe`，`fetch_metadata.py` 里的 `http_get()` 优先调用 curl，只在找不到时才退回 urllib。

另外 User-Agent 要带联系信息，过于简略的 UA（如 `t/1.0`）会被返回 403。

## 封面

优先级：**Cover Art Archive → 网易云**。CAA 的图直接绑定在 MusicBrainz 发行版上，不会张冠李戴；网易云只做兜底。

### Cover Art Archive（需要代理）

```
GET https://coverartarchive.org/release/<release-id>        # 图片清单 JSON
GET https://coverartarchive.org/release/<release-id>/<filename>   # 原图
```

大陆直连不行：`curl` 返回 307 跳转到 `archive.org`，后者超时（实测 `000`）。但**只要本机有本地代理就完全可用** —— 实测 Clash 的 `127.0.0.1:7897` 走通，archive.org 直连返回 200。

`fetch_metadata.py` 的 `--proxy auto` 会去读注册表自动发现：

```
HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings
  ProxyEnable = 1
  ProxyServer = 127.0.0.1:7897
```

也可以显式传 `--proxy http://127.0.0.1:7897`（http 和 socks5h 都能用）。用代理后 CAA 成了首选，网易云只在前者没图时才查。

注意：`-x` 要作用在**整条重定向链**上，否则 307 之后的那一跳会走回直连再超时。

### 网易云（兜底，国内直连）

搜索专辑：

```
GET https://music.163.com/api/search/get/web?csrf_token=&hlpretag=&hlposttag=
    &s=<artist>%20<album>&type=10&offset=0&total=true&limit=10
```

- `type=10` 是专辑；`type=1` 是单曲。
- 返回 `result.albums[]`，字段 `id`、`name`、`artist.name`、`picUrl`。
- 同名专辑极多，必须同时匹配专辑名和艺术家名，再人工看图确认。
- `picUrl` 去掉查询串后加 `?param=1000y1000` 可拿到 1000×1000 的版本（实测返回 800×800，足够）。

`/api/album/<id>` 和 `/api/v1/album/<id>` 有时返回空/不含曲目，但**曲名和顺序**偶尔能拿到，可作为交叉验证；不要依赖它取时长（`duration` 常为 0）。

## 交叉验证的做法

MusicBrainz 和网易云的曲目顺序通常一致，但**以时长匹配为准**。实际遇到过的情况：

- 网易云缺某首（如《安和桥北》的《梦遗少年》在网易云不可见），MusicBrainz 有 —— 以 MusicBrainz 为准。
- 同一首在 CD 与数字发行版的时长差 2–3 秒（尾部静音不同）—— 不影响识别，容差设 3 秒。
- 两个来源的曲序互相矛盾（《椿》的《阿发》与《寿》位置互换）—— 以抓轨文件的实际时长为最终依据。
- MusicBrainz 的 `number` 字段可能是乱的（10 轨碟给出 `1,2,2,3,3,4,6,7,8,10`）—— 用 `position` 定轨号。

## 识别一段来源不明的音频

抓轨里出现对不上任何曲目的文件时（整轨缺失、或多出附赠曲），只比时长不够用：确实存在长度完全相同的不同歌曲。可靠的判定是比对音频内容本身。

### 1. 取参考音频

网易云的外链接口经常能直接下到完整 mp3：

```
GET https://music.163.com/song/media/outer/url?id=<song_id>.mp3
Referer: https://music.163.com/
User-Agent: Mozilla/5.0
```

- 加 `-L` 跟随跳转；返回 200 且文件几 MB 就是完整音频，返回几百字节通常是错误页。
- 免费曲目可以直接拿到全曲，不需要登录；付费曲目拿不到。
- 歌曲 ID 从 `type=1` 的搜索接口拿。

### 2. 比对包络

把两边都降到单声道，按 100 ms 分帧算 RMS，取对数后去均值，再算归一化相关系数：

```python
def env(path, frame=0.1):
    x, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = x.mean(axis=1)
    n = int(frame * sr)
    m = len(mono) // n
    e = np.sqrt((mono[: m * n].reshape(m, n) ** 2).mean(axis=1))
    e = np.log(e + 1e-6)
    return e - e.mean()

corr = (a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-12)
```

用包络而不是波形，是因为包络与采样率、编码方式无关：44.1 kHz 的 CD 抓轨可以直接与 48 kHz 的 mp3 比对，不需要重采样。

判据（实测）：

| 相关值 | 结论 |
|---|---|
| > 0.95 | 同一录音，可以确定 |
| 0.6 – 0.9 | 同曲目的不同编曲/现场版，需要人工判断 |
| < 0.5 | 不同歌曲 |

实测案例：《椿》抓轨第 10 轨与《晚风（完整版）》相关 0.9991，与同样 277.2 秒的《天地玄黄》只有 0.6415 —— 仅凭时长两者无法区分，包络可以。

### 3. 处理后向用户确认

即使已经识别出来，也要告诉用户发现了什么、并说明各选项（当附赠曲收录 / 补抓 / 丢弃）。这一轨的归属是用户的决定，不是脚本能替他做的。
