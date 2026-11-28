---
name: koubo-cut
description: >
  口播视频/音频自动粗剪标准工作流：基于本地 faster-whisper + 自适应底噪静音检测 +
  全量气口压缩 + 3.5s/5.5s 短分段交错抓口吃。当用户要求“剪口播”、“去气口”、“剪掉重复/卡壳/口吃”、
  “自动粗剪口播视频/音频”或提到 koubo-cut 工作流时必须使用，禁止凭感觉手工跳过气口压缩或短分段自查。
---

# 口播自动粗剪标准工作流（koubo-cut）

本 Skill 固化了一套本地零费用、量化可复现的单人口播粗剪标准，支持输出**纯音频（WAV/MP3）**或**音画同步 MP4**，并支持原速（1.0x）与倍速（1.2x）。

## 强制执行铁律（绝不可省略）

1. **绝不凭直觉手切几刀了事**：必须使用 `scripts/cut.py` 对全片所有超过阈值的停顿做**全量自动压缩**（默认紧凑档：`MIN_GAP=0.30s` → `GAP_KEEP=0.22s`），并自动吸附静音中点 + 8ms 淡入淡出防爆音。
2. **必须先列删除清单给用户确认**：AI 读逐字稿列出所有重说/口误/半截句的时间段与原因，用户确认后再执行正式剪辑（除非用户明确说“直接剪，不用确认”）。
3. **必须执行短分段交错复查抓隐蔽口吃**：Whisper 整段转写会自动“脑补润色”掉快语速口吃，因此剪完后**必须**用 `scripts/stutter_chunk.py` 跑两遍短分段（`CHUNK=3.5` 和 `CHUNK=5.5`）+ 保留口吃提示词，揪出残留口吃并回填补切。
4. **原文件只读不改**：所有中间文件和成品输出到独立工作目录。

## 剪辑判断标准

| 类型 | 处理规则 |
|---|---|
| 同一句重说多遍 | 只保留**最后一遍完整的** |
| 说一半就放弃 | 整段删掉 |
| 读错后马上改口 | 删掉读错的，保留改正后的 |
| 结巴、词重复 | 合并为一次 |
| 跑题半句 | 删掉 |
| 停顿超过 `MIN_GAP` | 压缩至 `GAP_KEEP`（见下方档位） |
| 笑声、带情绪的语气 | **保留**（活人感来源） |
| 意思重复但换了说法 | **标出询问用户**，不擅自删除 |

## 节奏档位参数

| 档位 | `--min-gap` | `--gap-keep` | 适用场景 |
|---|---:|---:|---|
| 自然档 | 0.45 | 0.35 | 聊天、讲故事、播客 |
| **紧凑档（默认）** | **0.30** | **0.22** | **知识类口播、评测、教程** |
| 极紧档 | 0.25 | 0.10 | 高密度短视频 |

## 标准执行步骤

> 设 `<SKILL_DIR>` 为本 Skill 所在目录，`<PYTHON>` 为安装了 `faster-whisper` 和 `numpy` 的 Python 可执行文件（例如 `<SKILL_DIR>/.venv/bin/python`）。

### Step 1：提取音频并跑带词级时间码的转写
```bash
# 提取 16k 单声道（供 Whisper）和 48k 双声道（供静音检测与音频拼接）
ffmpeg -y -i "<SRC>" -vn -ac 1 -ar 16000 -c:a pcm_s16le "<WORKDIR>/audio16k.wav" -loglevel error
ffmpeg -y -i "<SRC>" -vn -ac 2 -ar 48000 -c:a pcm_s16le "<WORKDIR>/audio_orig.wav" -loglevel error

# 跑转写（vad_filter=False 保留停顿，附带口头禅与专有名词提示词）
<PYTHON> "<SKILL_DIR>/scripts/transcribe.py" \
  --audio "<WORKDIR>/audio16k.wav" \
  --out "<WORKDIR>/transcript.json" \
  --prompt "嗯，呃，那个，就是说，然后呢，<补充本期专有名词>"
```

### Step 2：AI 列删除清单 → 用户审核
读取 `<WORKDIR>/transcript.json`，按上述剪辑标准整理出 `<WORKDIR>/deletes.json`：
```json
[
  {"start": 71.26, "end": 74.46, "reason": "重说「如果你是想折腾…」，保留后面「爱折腾」完整版"}
]
```
向用户清晰展示表格（起止时间、删掉内容、原因），确认后再执行 Step 3。

### Step 3：执行全量压气口 + 删除重说剪辑
```bash
# 输出音画同步 MP4（如后续要送视频包装或直接发布）
<PYTHON> "<SKILL_DIR>/scripts/cut.py" \
  --src "<SRC>" \
  --audio "<WORKDIR>/audio_orig.wav" \
  --deletes "<WORKDIR>/deletes.json" \
  --out-dir "<WORKDIR>/out" \
  --mode video \
  --min-gap 0.30 --gap-keep 0.22 --speeds 1.0,1.2

# 如只要纯音频，改 --mode audio（秒级输出 WAV + MP3）
```

### Step 4：短分段交错自查抓隐蔽口吃（3.5s + 5.5s）
```bash
# 对剪后成品提取 16k 音频并跑两轮短分段交错复查
ffmpeg -y -i "<WORKDIR>/out/cut_1.0x.wav" -ac 1 -ar 16000 -c:a pcm_s16le "<WORKDIR>/cut16k.wav" -loglevel error

CHUNK=3.5 <PYTHON> "<SKILL_DIR>/scripts/stutter_chunk.py" "<WORKDIR>/cut16k.wav" "<WORKDIR>/chunks_3.5.json"
CHUNK=5.5 <PYTHON> "<SKILL_DIR>/scripts/stutter_chunk.py" "<WORKDIR>/cut16k.wav" "<WORKDIR>/chunks_5.5.json"
```
若发现残留口吃，根据 `<WORKDIR>/out/cutlist.json` 中的 `map` 映射回原视频时间坐标，补入 `deletes.json` 重新执行 Step 3，直至复查零残留。
