# SubSync Audit — Batch SRT, WebVTT & ASS Subtitle QC, Sync & Converter API

Audit, calibrate, repair, and convert multi-episode **SRT**, **WebVTT (.vtt)**, and **ASS/SSA** subtitle files in milliseconds — with **9 automated timing & readability QC rules**, **0–100 quality scoring**, **millisecond shifting**, **broadcast FPS stretch (`23.976 ↔ 25 ↔ 29.97 ↔ 30`)**, **overlap & negative-duration repair**, **UTF-8 / UTF-8-BOM / GB18030 encoding normalization**, and **clean Markdown transcript export**.

100% pure-Python **MIT-licensed** engine with zero GPU overhead, zero external subtitle dependencies, and native **Apify MCP Server** compatibility for Claude, Cursor, n8n, and automated media pipelines.

---

## Why Choose SubSync Audit?

| Capability | Manual Desktop QA / Freelance | GPL / AGPL CLI Scripts | **SubSync Audit Actor** |
| :--- | :---: | :---: | :---: |
| Multi-episode batch QC (9 rules + 0–100 score) | Hours of manual review (`$4–$15/ep`) | Single-file manual flags | **Batch JSON audit report in milliseconds** |
| Timing drift & FPS stretch (`23.976↔25↔29.97↔30`) | Per-file clicking | Manual math | **1-click broadcast FPS presets + ms shift** |
| Overlap & negative duration auto-repair | Error-prone | Often breaks ordering | **Guaranteed monotonic zero-overlap output** |
| Bilingual CN/EN CPS & line-length checks | English-only rules | Rare | **Native CN (20 CPS / 24 ch) & EN (22 CPS / 45 ch)** |
| Encoding repair (UTF-8-BOM & GB18030 → UTF-8) | Garbled on TV/Web | Fails with UnicodeError | **Automatic BOM & GB18030 detection + clean UTF-8** |
| Commercial license safety | N/A | GPL / AGPL copyleft risk | **100% MIT open core** |
| Transparent Pay-Per-Event Pricing | High fixed cost | Self-host maintenance | **`$0.001` start + `$0.0005/file` (Launch Promo)** |

---

## 9 Built-in Subtitle QC Rules

1. **`overlap`** *(error)* — Cue overlaps previous cue's end timestamp
2. **`negative_duration`** *(error)* — End timestamp `<=` start timestamp
3. **`empty_text`** *(error)* — Cue contains no visible text after stripping tags
4. **`high_cps`** *(warning)* — Reading speed exceeds `20 chars/s` (CN/CJK) or `22 chars/s` (EN)
5. **`too_short`** *(warning)* — Cue displayed for `< 400 ms`
6. **`too_long`** *(warning)* — Cue displayed for `> 7000 ms`
7. **`long_line`** *(warning)* — Line exceeds `24 chars` (CN/CJK) or `45 chars` (EN)
8. **`too_many_lines`** *(warning)* — Cue exceeds `2` simultaneous lines
9. **`large_gap`** *(info)* — Silence gap between cues exceeds `15,000 ms`

---

## Input Example

```json
{
  "inlineSubtitles": [
    {
      "filename": "episode_01.srt",
      "content": "1\n00:00:01,000 --> 00:00:03,500\n<i>Welcome back everyone!</i>\n\n2\n00:00:03,000 --> 00:00:05,200\nThis subtitle overlaps the previous line by 500ms.\n"
    }
  ],
  "shiftMs": 500,
  "fpsPreset": "23.976->25",
  "fixOverlaps": true,
  "stripTags": true,
  "wrapLines": true,
  "outputFormat": "vtt",
  "includeMarkdownTranscript": true
}
```

## Output Example

```json
{
  "filename": "episode_01.srt",
  "source": "inline://episode_01.srt",
  "status": "ok",
  "source_format": "srt",
  "encoding": "utf-8",
  "has_bom": false,
  "score_before": 87.5,
  "score_after": 100.0,
  "issue_count_before": 2,
  "issue_count_after": 0,
  "audit_before": {
    "score": 87.5,
    "total_cues": 2,
    "issue_count": 2,
    "issue_counts": { "overlap": 1, "long_line": 1 }
  },
  "fix_changes": {
    "shift_ms": 500,
    "speed_factor": 0.95904096,
    "fps_preset": "23.976->25",
    "overlaps_fixed": 1,
    "tags_stripped_count": 1,
    "lines_wrapped_count": 1
  },
  "output_format": "vtt",
  "fixed_content": "WEBVTT\n\n1\n00:00:01.459 --> 00:00:03.367\nWelcome back everyone!\n...",
  "markdown_transcript": "# episode_01\n\n> Cues: 2 | Total Duration: `00:00:05`\n..."
}
```

---

## Use with n8n, Make, Zapier & Apify MCP

- **Apify MCP Server**: Connect this Actor to Claude Desktop, Cursor, or LangGraph to audit Whisper / ASR subtitle outputs automatically before publishing to YouTube, Bilibili, or Netflix-style VOD pipelines.
- **n8n / Make**: Call the Apify Run Sync API after Whisper transcription to catch overlapping timestamps, wrap long lines, fix `23.976↔25` drift, and store both the clean `.vtt`/`.srt` and the Markdown transcript in Notion or S3.
- **Local Dry Run**:
  ```bash
  LOCAL_INPUT_JSON='{"inlineSubtitles":[{"filename":"demo.srt","content":"1\n00:00:01,000 --> 00:00:03,000\nHello\n\n2\n00:00:02,500 --> 00:00:04,000\nOverlap\n"}],"fixOverlaps":true,"outputFormat":"srt"}' \
  python -m src
  ```
