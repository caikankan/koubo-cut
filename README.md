# koubo-cut · 口播自动粗剪 AI Skill

> **本地零费用、量化可复现的单人口播粗剪工作流**——基于 `faster-whisper` + 自适应底噪静音检测 + 全量气口压缩 + `3.5s / 5.5s` 短分段交错抓隐蔽口吃。支持输出**纯音频（WAV/MP3）**或**音画同步 MP4**，原生适配 **Antigravity / Claude Code / Codex** 等支持 `SKILL.md` 的 AI Agent。

---

## 为什么做这个 Skill？

做 AI 口播剪辑最容易踩两个坑：
1. **换个新对话 AI 就“降智”**：昨天总结的好方法只停留在历史对话笔记里，今天开新对话 AI 凭感觉手切几刀，直接漏掉几十处气口压缩和口吃自查。
2. **Whisper 整段转写会“脑补润色”掉快语速口吃**：人耳一听就有明显嘴瓢，但长音频转写文字看着干干净净。

**`koubo-cut` 把整套量化规则写死成脚本 + 全局 `SKILL.md` 铁律**，装一次永久复用，以后任何新对话只要丢视频说一句「帮我剪口播」，AI 100% 强制执行同一套高标准。

---

## 核心能力与剪辑标准

- **底噪自适应静音检测（免手动调分贝）**：每 10ms 计算一次 RMS 能量，以整段音频第 8 百分位作环境底噪、第 70 百分位作人声基准，自动按 `底噪 + 30% 差值` 判定停顿，换房间/换麦克风无需重调参数。
- **全量气口压缩（三档节奏可配）**：
  - 自然档：`> 0.45s → 0.35s`（播客、聊天）
  - **紧凑档（默认）**：`> 0.30s → 0.22s`（知识口播、评测、教程）
  - 极紧档：`> 0.25s → 0.10s`（高信息密度短视频）
- **零吞字、零爆音拼接**：每一刀边界在前后 `0.35s` 范围内自动吸附到最近一段静音中点，并加 `8ms` 淡入淡出。
- **3.5s / 5.5s 短分段交错抓隐蔽口吃**：按停顿切成两种交错短片段 + 保留口吃提示词二次复查，彻底消灭快语速重复词。
- **音画同步 + 倍速直出**：支持 `--mode audio`（纯音频 WAV/MP3）与 `--mode video`（H.264/AAC 音画同步 MP4），一键同时导出 `1.0x` 原速和 `1.2x` 紧凑倍速版。

---

## 快速安装为全局 Skill

### 1. 准备依赖环境
需要本机已安装 **Python 3.10–3.13** 和 **FFmpeg**（支持 `libx264` / `aac`）：

```bash
git clone https://github.com/caikankan/koubo-cut.git ~/.gemini/config/skills/koubo-cut
cd ~/.gemini/config/skills/koubo-cut

# 推荐使用 uv 或 venv 创建独立环境
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

> **其他 AI Agent 安装路径**：
> - **Antigravity**：`~/.gemini/config/skills/koubo-cut`
> - **Claude Code**：`~/.claude/skills/koubo-cut`
> - **Codex / Cursor**：复制到对应全局或项目 `.agents/skills/koubo-cut` 即可。

### 2. 对话中直接触发
安装后，在任何新对话里直接把原始口播视频拖进去说：
> 「用 `koubo-cut` 帮我剪这个口播，先列删除清单给我确认，再导出 1.0x 和 1.2x 音画版。」

---

## 命令行独立使用（也可脱离 Agent 直接跑）

```bash
# 1. 提取音频
ffmpeg -y -i input.MOV -vn -ac 1 -ar 16000 -c:a pcm_s16le work/audio16k.wav
ffmpeg -y -i input.MOV -vn -ac 2 -ar 48000 -c:a pcm_s16le work/audio_orig.wav

# 2. 词级时间码转写（关闭 VAD 保留停顿）
.venv/bin/python scripts/transcribe.py \
  --audio work/audio16k.wav \
  --out work/transcript.json

# 3. 按确认好的 deletes.json 执行全量压气口 + 删除重说
.venv/bin/python scripts/cut.py \
  --src input.MOV \
  --audio work/audio_orig.wav \
  --deletes work/deletes.json \
  --out-dir work/out \
  --mode video --min-gap 0.30 --gap-keep 0.22 --speeds 1.0,1.2

# 4. 3.5s / 5.5s 短分段交错自查抓隐蔽口吃
ffmpeg -y -i work/out/cut_1.0x.wav -ac 1 -ar 16000 -c:a pcm_s16le work/cut16k.wav
CHUNK=3.5 .venv/bin/python scripts/stutter_chunk.py work/cut16k.wav work/chunks_3.5.json
CHUNK=5.5 .venv/bin/python scripts/stutter_chunk.py work/cut16k.wav work/chunks_5.5.json
```

---

## 目录结构

```text
koubo-cut/
├── SKILL.md                  # AI Agent 全局技能规范与强制执行铁律
├── README.md                 # 使用说明
├── requirements.txt          # Python 依赖（faster-whisper, numpy）
├── LICENSE                   # MIT 开源许可
└── scripts/
    ├── transcribe.py         # 关闭 VAD 的词级时间码转写
    ├── cut.py                # 自适应底噪 + 全量压气口 + 音画/纯音频导出
    └── stutter_chunk.py      # 3.5s/5.5s 短分段交错抓隐蔽口吃扫描器
```

## License

MIT License © 2026 [caikankan](https://github.com/caikankan)
