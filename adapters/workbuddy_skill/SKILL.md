---
name: subsync-audit-subtitle-qc-fixer
display_name: "SubSync Audit 字幕批量质检与帧率校准"
display_name_en: "SubSync Audit Batch Subtitle QC & FPS Sync"
description: "针对 SRT / WebVTT / ASS 字幕的一键批量质检、时间轴校准与格式互转工具，检测 9 类常见问题并支持毫秒偏移、广播帧率缩放、消除重叠与 Markdown 逐字稿导出。"
description_zh: "纯 Python 标准库零依赖 MIT 开源字幕质检与校轴技能。自动检测时间重叠、负时长、超速 CPS、中英超长行、GB18030 乱码等 9 项问题并输出 0-100 分，支持 23.976↔25/29.97↔30 帧率转换、一键去重叠及导出 SRT/VTT/ASS/Markdown。"
description_en: "Zero-dependency MIT pure-Python subtitle QC and timing fixer for SRT, WebVTT, and ASS/SSA. Audits 9 timing & readability rules (0-100 score), applies ms shift and broadcast FPS presets (23.976/25/29.97/30), fixes overlaps, and exports SRT/VTT/ASS/Markdown."
version: 1.0.0
author: "Liang Studio"
license: MIT
examples_zh:
  - "帮我质检这个文件夹里所有 SRT 字幕，自动修复时间重叠并从 23.976fps 转成 25fps"
  - "把这批 GB18030 编码的 ASS 字幕清理样式标签后转成干净 UTF-8 SRT 和 Markdown 逐字稿"
examples_en:
  - "Audit all SRT files in this folder, auto-fix overlapping cues, and convert 23.976fps to 25fps"
  - "Strip ASS override tags, wrap long lines, and export clean WebVTT plus a Markdown transcript"
tags:
  - subtitle
  - srt
  - vtt
  - ass
  - video-editing
  - qc
  - sync
---

# SubSync Audit · 字幕批量质检、时间轴校准与格式互转（冷启动免费 / ¥3.9 破冰版）

面向视频创作者、字幕组、NAS 影视玩家与多集课程后期团队的本地离线字幕质检与自动校轴技能。零第三方依赖、纯本地秒跑，兼容 **SRT / WebVTT (.vtt) / ASS / SSA**，自动处理 **UTF-8 / UTF-8-BOM / GB18030** 乱码与播放器兼容性问题。

## 核心能力
1. **9 项专业字幕质检 + 0–100 质量分**：一次性定位 `overlap`（时间重叠）、`negative_duration`（负/零时长）、`too_short`（`<400ms`）、`too_long`（`>7000ms`）、`high_cps`（中文 `>20 字/秒`、英文 `>22 字符/秒`）、`long_line`（中文 `>24 字`、英文 `>45 字符`）、`too_many_lines`（`>2 行`）、`empty_text`（空字幕）与 `large_gap`（`>15s` 大空档）；
2. **一键时间轴校准**：支持整体毫秒偏移（如 `+500ms` / `-650ms`）与影视常见帧率线性缩放预设（`23.976->25`、`25->23.976`、`29.97->30`、`30->29.97`）；
3. **自动修复与格式化**：消除时间重叠、修正负时长、清理 HTML/ASS 样式标签、按中英文阅读习惯智能断行；
4. **多格式一键互转**：无损导出干净 UTF-8 的 `.srt`、`.vtt`、`.ass` 或带时间戳的 `.md` 逐字稿（可直接喂给大模型总结）。

## 使用方式

当用户提供单个字幕文件或字幕文件夹并要求“检查字幕时间轴 / 修复字幕重叠 / 整体偏移字幕 / 帧率转换 / 转 VTT 或 Markdown 逐字稿”时，运行：

```bash
# 单文件质检 + 修复重叠 + 整体后移 500ms 并导出新 SRT 与 JSON 报告
python run_subsync.py --file "ep01.srt" --shift-ms 500 --fix-overlaps --strip-tags --wrap-lines \
  --format srt --out-file "ep01_fixed.srt" --out-json "ep01_report.json"

# 帧率 23.976 -> 25 转换并导出 Markdown 逐字稿
python run_subsync.py --file "movie.ass" --fps-preset "23.976->25" --format md --out-file "movie_transcript.md"

# 多集目录批量质检与修复，同时生成汇总 Markdown 报告
python run_subsync.py --dir "./subtitles" --fix-overlaps --format srt \
  --out-dir "./fixed_subtitles" --out-json "batch_report.json" --out-md-report "batch_report.md"
```

## 输出说明
- `--out-file` / `--out-dir`：修复或转换后的 UTF-8 字幕文件（`.srt` / `.vtt` / `.ass` / `.md`）；
- `--out-json`：包含修复前后 0–100 质量评分、每条异常的时间码与详情的结构化 JSON；
- `--out-md-report`：可直接发给剪辑师或审校人员的 Markdown 批量质检清单。
