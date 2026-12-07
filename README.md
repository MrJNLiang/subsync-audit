# SubSync Audit — Batch SRT, WebVTT & ASS Subtitle QC, FPS Sync & Converter

> **100% Pure Python Standard Library + Vanilla JS (MIT License · Zero Dependencies · Offline-capable)**
>
> - **Live Zero-Install Browser WebApp**: https://mrjnliang.github.io/subsync-audit/
> - **Live Cloud Batch API (Apify Store)**: https://apify.com/linberingo2233/subsync-audit-subtitle-qc-fixer
> - **Coze AI Agent**: https://www.coze.com/store/agent/7716606928989847605?bot_id=true
> - **Full Bundle ZIP**: https://github.com/MrJNLiang/subsync-audit/archive/refs/heads/main.zip

Audit and batch-repair `.srt`, `.vtt`, and `.ass`/`.ssa` subtitles across 9 timing & readability QC rules with a 0–100 health score, millisecond shifting, broadcast FPS drift conversion (`23.976↔25`, `29.97↔30`), overlap auto-repair, tag stripping, CN/EN smart line wrapping, UTF-8/BOM/GB18030 normalization, and clean Markdown transcript export.

---

# SubSync Audit —「1 核多端」字幕批量质检、时间轴校准与格式互转

基于 100% 原创 **MIT 许可零第三方依赖纯 Python 标准库 + 纯前端 Vanilla JS** 打造的 **SRT / WebVTT / ASS(SSA) 批量质检（9 项规则 + 0–100 质量分）、毫秒偏移、广播帧率线性缩放（`23.976↔25↔29.97↔30`）、重叠修复、UTF-8/BOM/GB18030 编码规范化与 Markdown 逐字稿导出** 交付包。

完整商业论证、竞品软肋分析与许可审计见 [specs/subsync-audit.md](./specs/subsync-audit.md)。

## 目录结构与冷启动多平台定价（1 Core → 6 Platform Adapters）

| 层级 | 目录 / 文件 | 目标平台 | 冷启动定价策略 |
| :--- | :--- | :--- | :--- |
| **Core 核心** | `core/subsync_core/` | 全平台唯一事实源（`parser.py` / `auditor.py` / `fixer.py`） | MIT 开源核心 |
| **Adapter 1** | `apify_actor/ # subsync-audit-actor/` | **Apify Store + Paid MCP Server** | PPE `$0.001` 启动 + `$0.0005/文件`（抢占 0 竞品蓝海） |
| **Adapter 2** | `adapters/workbuddy_skill/` | **WorkBuddy 开放平台 Skill #2** | 免费冲量 / 过审后 `¥3.9` 超低破冰价 |
| **Adapter 3** | `adapters/vibex_webapp/index.html` | **RunningHub / VibeX 创作者单页应用** | 免费零后端离线工具 + 导流 Pro 批处理与 Apify |
| **Adapter 4** | `adapters/cli_bundle/cli_subsync.py` | **Gumroad & 爱发电** | Gumroad `$0+` 随喜 / `$2` 早鸟；爱发电 `¥3` 离线批量版 |
| **Adapter 5** | `adapters/openapi/openapi.yaml` | **RapidAPI Hub & Coze（扣子）插件** | OpenAPI 3.0.3 规范，按次/月订阅接入 |
| **Adapter 6** | `adapters/miniprogram_wechat/`, `adapters/miniprogram_douyin/` | **微信小程序 & 抖音小程序** | 免费工具 + 流量主 Banner / 激励视频广告 |

## 核心功能速览

- **格式与编码兼容**：解析与序列化 `SRT` / `WebVTT` / `ASS(SSA)`，自动识别并规范化 `UTF-8`、`UTF-8-BOM` 与 `GB18030`。
- **9 项批量 QC 规则**：`overlap`、`negative_duration`、`too_short` (`<400ms`)、`too_long` (`>7000ms`)、`high_cps` (`>20 CN` / `>22 EN` chars/s)、`long_line` (`>24 CN` / `>45 EN`)、`too_many_lines` (`>2`)、`empty_text`、`large_gap` (`>15000ms`)，输出 0–100 质量评分与明细。
- **自动修复与导出**：整体 `shift_ms`、线性 `speed_factor` 与帧率预设（`23.976->25`、`25->23.976`、`29.97->30`、`30->29.97`）、`fix_overlaps`、`strip_tags`、`wrap_lines`，支持导出 `.srt` / `.vtt` / `.ass` / `.md` 逐字稿。

## 核心同步与一键验证

```bash
# 1. 将 core/subsync_core 同步到自包含发布壳（Apify Actor + WorkBuddy Skill）并校验一致性
.venv/bin/python products/subsync-audit/sync_core.py
.venv/bin/python products/subsync-audit/sync_core.py --check

# 2. 运行全套单元与端到端测试
NO_PROXY=127.0.0.1,localhost PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/pytest -v tests/test_subsync_audit.py

# 3. 本地干跑 Apify Actor + PPE 计费验证
cd apify_actors/subsync-audit-actor
LOCAL_INPUT_JSON='{"inlineSubtitles":[{"filename":"ep01.srt","content":"1\n00:00:01,000 --> 00:00:03,500\nHello\n\n2\n00:00:03,000 --> 00:00:05,000\nOverlap\n"}],"fixOverlaps":true,"outputFormat":"vtt"}' \
../../.venv/bin/python -m src

# 4. 离线批量 CLI（生成 qc_report.json + qc_report.md + 修复后字幕）
.venv/bin/python products/subsync-audit/adapters/cli_bundle/cli_subsync.py ./subtitles --out ./out --fix-overlaps --strip-tags --wrap-lines --format srt --export-md
```
