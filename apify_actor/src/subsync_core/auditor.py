"""SubSync Audit batch subtitle quality-control (QC) engine.

MIT License — 100% pure Python standard library implementation.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any

from .parser import ParsedSubtitle, SubtitleCue, format_timestamp_srt, parse_subtitles

_ASS_TAG_RE = re.compile(r"\{[^}]*\}")
_VTT_INLINE_TS_RE = re.compile(r"<\d{2}:\d{2}(?::\d{2})?\.\d{3}>")
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9._-]*(?:\s[^>]*)?>")

RULE_SEVERITY: dict[str, str] = {
    "negative_duration": "error",
    "overlap": "error",
    "empty_text": "error",
    "high_cps": "warning",
    "too_short": "warning",
    "too_long": "warning",
    "long_line": "warning",
    "too_many_lines": "warning",
    "large_gap": "info",
}

_RULE_WEIGHTS: dict[str, tuple[float, float]] = {
    # rule -> (per-issue weight, max cap deduction)
    "negative_duration": (12.0, 35.0),
    "overlap": (9.0, 30.0),
    "empty_text": (8.0, 25.0),
    "high_cps": (5.0, 20.0),
    "too_short": (4.0, 15.0),
    "too_long": (4.0, 15.0),
    "long_line": (3.5, 15.0),
    "too_many_lines": (4.0, 15.0),
    "large_gap": (1.5, 10.0),
}


@dataclass
class AuditConfig:
    """Thresholds for subtitle timing and readability QC."""

    min_duration_ms: int = 400
    max_duration_ms: int = 7000
    max_cps_cn: float = 20.0
    max_cps_en: float = 22.0
    max_line_cn: int = 24
    max_line_en: int = 45
    max_lines: int = 2
    max_gap_ms: int = 15000


@dataclass
class AuditIssue:
    """Single structured QC finding on a subtitle cue."""

    rule: str
    severity: str
    cue_index: int
    start_ms: int
    end_ms: int
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "cue_index": self.cue_index,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "timecode": f"{format_timestamp_srt(self.start_ms)} --> {format_timestamp_srt(self.end_ms)}",
            "message": self.message,
            "details": dict(self.details),
        }


@dataclass
class AuditReport:
    """Complete subtitle QC report with 0-100 quality score and structured issues."""

    score: float
    total_cues: int
    issue_count: int
    issue_counts: dict[str, int]
    issues: list[AuditIssue]
    stats: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "total_cues": self.total_cues,
            "issue_count": self.issue_count,
            "issue_counts": dict(self.issue_counts),
            "stats": dict(self.stats),
            "issues": [issue.to_dict() for issue in self.issues],
        }


def strip_style_tags(text: str) -> str:
    """Remove ASS override tags, HTML/WebVTT formatting tags, and normalize line endings."""
    clean = text.replace("\r\n", "\n").replace("\r", "\n").replace("\\N", "\n").replace("\\n", "\n")
    clean = _ASS_TAG_RE.sub("", clean)
    clean = _VTT_INLINE_TS_RE.sub("", clean)
    clean = _HTML_TAG_RE.sub("", clean)
    clean = html.unescape(clean)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in clean.split("\n")]
    return "\n".join(lines).strip()


def is_cjk_char(ch: str) -> bool:
    """Return True if character is a CJK ideograph, Kana, or Hangul syllable."""
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3040 <= cp <= 0x30FF
        or 0xAC00 <= cp <= 0xD7AF
        or 0xF900 <= cp <= 0xFAFF
    )


def is_cjk_dominant(text: str) -> bool:
    """Detect whether a subtitle line or cue should use CJK (CN) readability thresholds."""
    non_ws = [ch for ch in text if not ch.isspace()]
    if not non_ws:
        return False
    cjk_count = sum(1 for ch in non_ws if is_cjk_char(ch))
    return (cjk_count / len(non_ws)) >= 0.3


def _count_visible_chars(lines: list[str], cjk_dominant: bool) -> int:
    if cjk_dominant:
        return sum(len(re.sub(r"\s+", "", ln)) for ln in lines)
    joined = " ".join(ln.strip() for ln in lines if ln.strip())
    return len(joined)


def _compute_quality_score(total_cues: int, issue_counts: dict[str, int]) -> float:
    if total_cues <= 0:
        return 0.0
    scale = max(1.0, total_cues / 10.0)
    deduction = 0.0
    for rule, count in issue_counts.items():
        if count <= 0:
            continue
        weight, cap = _RULE_WEIGHTS.get(rule, (3.0, 15.0))
        deduction += min(cap, (weight * count) / scale)
    return round(max(0.0, min(100.0, 100.0 - deduction)), 1)


def audit_subtitles(
    cues: list[SubtitleCue],
    *,
    config: AuditConfig | None = None,
    source_format: str = "",
    encoding: str = "",
    has_bom: bool = False,
    parse_warnings: list[str] | None = None,
) -> AuditReport:
    """Run all subtitle timing, readability, and formatting QC rules on parsed cues."""
    cfg = config or AuditConfig()
    issues: list[AuditIssue] = []
    issue_counts: dict[str, int] = {rule: 0 for rule in RULE_SEVERITY}

    def add_issue(
        rule: str,
        cue: SubtitleCue,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        issue_counts[rule] = issue_counts.get(rule, 0) + 1
        issues.append(
            AuditIssue(
                rule=rule,
                severity=RULE_SEVERITY.get(rule, "warning"),
                cue_index=cue.index,
                start_ms=cue.start_ms,
                end_ms=cue.end_ms,
                message=message,
                details=details or {},
            )
        )

    cps_values: list[float] = []
    durations: list[int] = []
    cjk_cues = 0
    en_cues = 0

    for idx, cue in enumerate(cues):
        duration_ms = cue.end_ms - cue.start_ms
        clean_text = strip_style_tags(cue.text)
        lines = [ln for ln in clean_text.split("\n") if ln.strip()]

        # 1. empty_text
        if not lines:
            add_issue(
                "empty_text",
                cue,
                f"Cue #{cue.index} has empty visible text.",
                {"raw_text": cue.text},
            )
        else:
            cue_is_cjk = is_cjk_dominant(clean_text)
            if cue_is_cjk:
                cjk_cues += 1
            else:
                en_cues += 1

            # 2. too_many_lines
            if len(lines) > cfg.max_lines:
                add_issue(
                    "too_many_lines",
                    cue,
                    f"Cue #{cue.index} has {len(lines)} lines (max {cfg.max_lines}).",
                    {"line_count": len(lines), "max_lines": cfg.max_lines},
                )

            # 3. long_line
            worst_over = 0
            worst_len = 0
            worst_limit = 0
            worst_lang = "en"
            for ln in lines:
                ln_cjk = is_cjk_dominant(ln)
                limit = cfg.max_line_cn if ln_cjk else cfg.max_line_en
                ln_len = len(ln)
                if ln_len > limit and (ln_len - limit) > worst_over:
                    worst_over = ln_len - limit
                    worst_len = ln_len
                    worst_limit = limit
                    worst_lang = "cn" if ln_cjk else "en"
            if worst_over > 0:
                add_issue(
                    "long_line",
                    cue,
                    f"Cue #{cue.index} has a {worst_lang.upper()} line of {worst_len} chars (max {worst_limit}).",
                    {"line_length": worst_len, "max_length": worst_limit, "language": worst_lang},
                )

        # 4. negative_duration / too_short / too_long
        if duration_ms <= 0:
            add_issue(
                "negative_duration",
                cue,
                f"Cue #{cue.index} has non-positive duration ({duration_ms} ms).",
                {"duration_ms": duration_ms},
            )
        else:
            durations.append(duration_ms)
            if duration_ms < cfg.min_duration_ms:
                add_issue(
                    "too_short",
                    cue,
                    f"Cue #{cue.index} duration {duration_ms} ms is shorter than {cfg.min_duration_ms} ms.",
                    {"duration_ms": duration_ms, "min_duration_ms": cfg.min_duration_ms},
                )
            elif duration_ms > cfg.max_duration_ms:
                add_issue(
                    "too_long",
                    cue,
                    f"Cue #{cue.index} duration {duration_ms} ms exceeds {cfg.max_duration_ms} ms.",
                    {"duration_ms": duration_ms, "max_duration_ms": cfg.max_duration_ms},
                )

            # 5. high_cps
            if lines:
                cue_is_cjk = is_cjk_dominant(clean_text)
                char_count = _count_visible_chars(lines, cue_is_cjk)
                cps = char_count / (duration_ms / 1000.0)
                cps_values.append(cps)
                cps_limit = cfg.max_cps_cn if cue_is_cjk else cfg.max_cps_en
                if cps > cps_limit:
                    lang_tag = "CN" if cue_is_cjk else "EN"
                    add_issue(
                        "high_cps",
                        cue,
                        f"Cue #{cue.index} reading speed {cps:.1f} {lang_tag} chars/s exceeds {cps_limit:.1f}.",
                        {
                            "cps": round(cps, 2),
                            "max_cps": cps_limit,
                            "char_count": char_count,
                            "language": lang_tag.lower(),
                        },
                    )

        # 6. overlap & large_gap against previous cue
        if idx > 0:
            prev = cues[idx - 1]
            if prev.end_ms > cue.start_ms:
                overlap_ms = prev.end_ms - cue.start_ms
                add_issue(
                    "overlap",
                    cue,
                    f"Cue #{cue.index} overlaps previous cue #{prev.index} by {overlap_ms} ms.",
                    {
                        "prev_cue_index": prev.index,
                        "prev_end_ms": prev.end_ms,
                        "overlap_ms": overlap_ms,
                    },
                )
            else:
                gap_ms = cue.start_ms - prev.end_ms
                if gap_ms > cfg.max_gap_ms:
                    add_issue(
                        "large_gap",
                        cue,
                        f"Gap of {gap_ms} ms between cue #{prev.index} and #{cue.index} exceeds {cfg.max_gap_ms} ms.",
                        {
                            "prev_cue_index": prev.index,
                            "gap_ms": gap_ms,
                            "max_gap_ms": cfg.max_gap_ms,
                        },
                    )

    score = _compute_quality_score(len(cues), issue_counts)
    total_duration_ms = max((c.end_ms for c in cues), default=0) if cues else 0
    error_count = sum(1 for i in issues if i.severity == "error")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    info_count = sum(1 for i in issues if i.severity == "info")

    if cjk_cues > en_cues:
        detected_lang = "cn"
    elif en_cues > 0:
        detected_lang = "en"
    else:
        detected_lang = "unknown"

    stats: dict[str, Any] = {
        "source_format": source_format or "unknown",
        "encoding": encoding or "unknown",
        "has_bom": has_bom,
        "parse_warnings": list(parse_warnings or []),
        "detected_language": detected_lang,
        "total_duration_ms": total_duration_ms,
        "avg_duration_ms": round(sum(durations) / len(durations), 1) if durations else 0.0,
        "avg_cps": round(sum(cps_values) / len(cps_values), 2) if cps_values else 0.0,
        "max_cps": round(max(cps_values), 2) if cps_values else 0.0,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
    }

    return AuditReport(
        score=score,
        total_cues=len(cues),
        issue_count=len(issues),
        issue_counts=issue_counts,
        issues=issues,
        stats=stats,
    )


def audit_text(
    source: str | bytes,
    *,
    fmt: str = "auto",
    filename: str = "",
    config: AuditConfig | None = None,
) -> tuple[ParsedSubtitle, AuditReport]:
    """Convenience helper to parse and audit a subtitle payload in one call."""
    parsed = parse_subtitles(source, fmt=fmt, filename=filename)
    report = audit_subtitles(
        parsed.cues,
        config=config,
        source_format=parsed.source_format,
        encoding=parsed.encoding,
        has_bom=parsed.has_bom,
        parse_warnings=parsed.warnings,
    )
    return parsed, report


def render_batch_markdown_report(file_reports: list[dict[str, Any]]) -> str:
    """Render a clean Markdown batch QC report across multiple subtitle files."""
    lines = [
        "# SubSync Audit — Batch Subtitle QC Report",
        "",
        f"- **Files Audited**: {len(file_reports)}",
    ]
    if file_reports:
        avg_before = sum(float(r.get("score_before", 0.0)) for r in file_reports) / len(file_reports)
        lines.append(f"- **Average QC Score (Before Fix)**: {avg_before:.1f} / 100")
        if any("score_after" in r and r["score_after"] is not None for r in file_reports):
            after_vals = [
                float(r["score_after"])
                for r in file_reports
                if r.get("score_after") is not None
            ]
            lines.append(f"- **Average QC Score (After Fix)**: {sum(after_vals) / len(after_vals):.1f} / 100")

    lines.extend(
        [
            "",
            "## Per-File Summary",
            "",
            "| File | Format | Encoding | Cues | Score Before | Score After | Issues | Top Issue Rules |",
            "| :--- | :---: | :---: | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for rec in file_reports:
        fname = str(rec.get("filename", "unknown")).replace("|", "\\|")
        fmt = str(rec.get("source_format", "-")).upper()
        enc = str(rec.get("encoding", "-"))
        cues_n = int(rec.get("total_cues", 0))
        sc_before = f"{float(rec.get('score_before', 0.0)):.1f}"
        sc_after = (
            f"{float(rec['score_after']):.1f}"
            if rec.get("score_after") is not None
            else "—"
        )
        issue_n = int(rec.get("issue_count_before", 0))
        counts: dict[str, int] = rec.get("issue_counts_before") or {}
        top_rules = ", ".join(
            f"{k}:{v}"
            for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            if v > 0
        ) or "none"
        lines.append(
            f"| {fname} | {fmt} | {enc} | {cues_n} | {sc_before} | {sc_after} | {issue_n} | {top_rules} |"
        )

    lines.append("")
    for rec in file_reports:
        issues_list = rec.get("issues_before") or []
        if not issues_list:
            continue
        lines.append(f"### {rec.get('filename', 'unknown')} ({len(issues_list)} issues)")
        lines.append("")
        for issue in issues_list[:50]:
            sev = str(issue.get("severity", "warning")).upper()
            rule = issue.get("rule", "")
            tc = issue.get("timecode", "")
            msg = issue.get("message", "")
            lines.append(f"- **[{sev}] `{rule}`** `{tc}` — {msg}")
        if len(issues_list) > 50:
            lines.append(f"- *(... {len(issues_list) - 50} additional issues omitted; see JSON report)*")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
