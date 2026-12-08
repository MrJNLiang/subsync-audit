---
name: subsync-audit-subtitle-qc-fixer
display_name: "SubSync Audit 字幕批量质检与帧率校准"
display_name_en: "SubSync Audit Batch Subtitle QC & FPS Sync"
description: "针对 SRT / WebVTT / ASS 字幕的一键批量质检、时间轴校准与格式互转工具，检测 9 类常见问题并支持毫秒偏移、广播帧率缩放、消除重叠与 Markdown 逐字稿导出。"
description_zh: "纯 Python 标准库零依赖 MIT 开源字幕质检与校轴技能。自动检测时间重叠、负时长、超速 CPS、中英超长行、GB18030 乱码等 9 项问题并输出 0-100 分，支持 23.976↔25/29.97↔30 帧率转换、一键去重叠及同时导出 SRT/VTT/ASS 与 Markdown 逐字稿。"
description_en: "Zero-dependency MIT pure-Python subtitle QC and timing fixer for SRT, WebVTT, and ASS/SSA. Audits 9 timing & readability rules (0-100 score), applies ms shift and broadcast FPS presets (23.976/25/29.97/30), fixes overlaps, and exports SRT/VTT/ASS plus Markdown transcripts."
version: 1.0.1
author: "Liang Studio"
license: MIT
examples_zh:
  - "帮我质检这个文件夹里所有 SRT 字幕，自动修复时间重叠并从 23.976fps 转成 25fps"
  - "把这批 GB18030 编码的 ASS 字幕清理样式标签后转成干净 UTF-8 SRT，并同时导出 Markdown 逐字稿"
  - "帮我检查下面这段粘贴的 SRT 字幕有哪些时间轴问题，整体提前 500ms 并修复重叠"
examples_en:
  - "Audit all SRT files in this folder, auto-fix overlapping cues, and convert 23.976fps to 25fps"
  - "Strip ASS override tags, wrap long lines, and export clean UTF-8 SRT plus a Markdown transcript"
  - "Audit this pasted SRT snippet, shift timestamps earlier by 500ms, and auto-fix overlapping cues"
tags:
  - subtitle
  - srt
  - vtt
  - ass
  - video-editing
  - qc
  - sync
---

# SubSync Audit · 字幕批量质检、时间轴校准与格式互转

零第三方依赖的纯 Python 标准库本地离线字幕质检与校轴技能，兼容 **SRT / WebVTT (.vtt) / ASS / SSA**，自动识别并规范化 **UTF-8 / UTF-8-BOM / GB18030** 编码。

## 核心能力
1. **9 项专业字幕质检 + 0–100 质量分**：自动定位 `overlap`（时间重叠）、`negative_duration`（负/零时长）、`too_short`（`<400ms`）、`too_long`（`>7000ms`）、`high_cps`（中文 `>20 字/秒`、英文 `>22 字符/秒`）、`long_line`（中文 `>24 字`、英文 `>45 字符`）、`too_many_lines`（`>2 行`）、`empty_text`（空字幕）与 `large_gap`（`>15s` 大空档）。
2. **精准时间轴校准**：支持整体毫秒偏移（`--shift-ms 500` 后移 / `--shift-ms -500` 提前）、广播帧率预设（`23.976_to_25`、`25_to_23.976`、`29.97_to_30`、`30_to_29.97`、`24_to_25`、`25_to_24`）以及任意自定义帧率（`--source-fps` + `--target-fps`）。
3. **自动修复与双格式交付**：支持消除时间重叠与负时长（`--fix-overlaps`）、清理 HTML/ASS 样式标签（`--strip-tags`）、中英智能断行（`--wrap-lines`）、删除空字幕（`--drop-empty`），并可**一次命令同时导出修复字幕 + Markdown 逐字稿（`--also-md`）**。

## 执行工作流（Agent 必须严格遵循）

当用户要求检查、修复、偏移、帧率转换或格式化字幕时，**必须直接调用本技能目录下的 `run_subsync.py`**，严禁手动心算时间码或猜测质量分：

1. **准确识别输入来源**：
   - 单个本地字幕文件：使用 `--file "<文件路径>"`
   - 包含多集字幕的目录：使用 `--dir "<目录路径>"`
   - 用户直接在对话中粘贴的字幕片段：使用 `--stdin --filename "pasted.srt"`（通过 heredoc 传入）或先写入临时文件再用 `--file` 调用。
2. **严格遵守安全与 Shell 规范**：
   - **严禁覆盖用户原始字幕文件**：输出必须写入新文件（如 `ep01_fixed.srt`）或新目录（如 `./fixed_subtitles`）；脚本内置防覆写检查。
   - **帧率参数优先使用无 `>` 的 Shell 安全写法**：例如 `--fps-preset 23.976_to_25`（切勿不加引号写 `23.976->25`，以免触发 Shell 重定向）。
   - 如果用户只要求“检查/诊断”而未要求修改，加上 `--audit-only`。
   - 如果用户同时要求“转成 SRT/VTT/ASS 且导出 Markdown 逐字稿”，务必加上 `--also-md`（单文件可配合 `--out-transcript`）。
3. **验证执行结果并完整汇报**：
   - 未指定 `--out-*` 参数时，脚本会直接把完整 Markdown 质检报告与修复结果打印到 stdout；指定 `--out-*` 参数时，脚本会返回含 `written` 路径、`score_before`/`score_after`、`issue_counts_before` 和 `top_issues` 的 JSON 摘要。
   - 最终答复必须严格基于脚本实际输出，包含：
     1. 识别到的**格式、原始编码、字幕总条数、修复前后质量分（0–100）**；
     2. **问题清单**（规则名、涉及条号/时间码、具体原因；若为 0 项问题则明确说明无需修复）；
     3. **已执行的校准/修复操作**（偏移毫秒、帧率倍率、去重叠/清标签/断行计数）；
     4. **交付结果**：本地文件任务列出所有输出文件路径；对话粘贴任务直接以代码块展示修复后的字幕内容（及逐字稿）。

## 常用命令示例

```bash
# 1. 对话直接粘贴的字幕片段：纯质检 + 修复重叠 + 提前 500ms（结果直接输出到 stdout）
python run_subsync.py --stdin --filename "clip.srt" --shift-ms -500 --fix-overlaps <<'EOF'
1
00:00:01,000 --> 00:00:03,500
第一句测试字幕

2
00:00:03,000 --> 00:00:05,000
这句与上一句重叠了 500ms
EOF

# 2. 单文件纯质检（不修改文件，直接输出完整 Markdown 质检明细）
python run_subsync.py --file "ep01.srt" --audit-only

# 3. 单文件帧率 23.976 -> 25 校准 + 清理 ASS 标签 + 同时导出 UTF-8 SRT 与 Markdown 逐字稿
python run_subsync.py --file "movie.ass" \
  --fps-preset 23.976_to_25 --fix-overlaps --strip-tags --wrap-lines \
  --format srt --out-file "movie_fixed.srt" \
  --also-md --out-transcript "movie_transcript.md" \
  --out-json "movie_report.json"

# 4. 目录批量质检与修复，同时输出修复文件、Markdown 逐字稿与汇总报告
python run_subsync.py --dir "./subtitles" \
  --fps-preset 23.976_to_25 --fix-overlaps --strip-tags \
  --format srt --also-md \
  --out-dir "./fixed_subtitles" \
  --out-json "batch_report.json" \
  --out-md-report "batch_report.md"
```
