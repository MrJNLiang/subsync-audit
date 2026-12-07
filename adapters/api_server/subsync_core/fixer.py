"""SubSync Audit subtitle auto-fixer and multi-format exporter.

Supports global millisecond shift, linear speed stretch & broadcast FPS presets,
overlap/negative-duration resolution, HTML/ASS tag stripping, smart CN/EN line wrapping,
and export to SRT, WebVTT, ASS, and Markdown transcript.

MIT License — 100% pure Python standard library implementation.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from .auditor import is_cjk_dominant, strip_style_tags
from .parser import (
    SubtitleCue,
    format_timestamp_clock,
    parse_subtitles,
    serialize_ass,
    serialize_srt,
    serialize_vtt,
)

FPS_PRESETS: dict[str, float] = {
    "23.976->25": (24000.0 / 1001.0) / 25.0,
    "25->23.976": 25.0 / (24000.0 / 1001.0),
    "29.97->30": (30000.0 / 1001.0) / 30.0,
    "30->29.97": 30.0 / (30000.0 / 1001.0),
    "24->25": 24.0 / 25.0,
    "25->24": 25.0 / 24.0,
}

_CN_BREAK_PUNCT = set("，。！？、；：）》】」』,.!?;:")
_SPEAKER_PREFIX_RE = re.compile(r"^\s*[-—–]\s*")


@dataclass
class FixResult:
    """Output of fixing and serializing a subtitle payload."""

    cues: list[SubtitleCue]
    output_format: str
    output_text: str
    changes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "output_format": self.output_format,
            "cue_count": len(self.cues),
            "changes": dict(self.changes),
            "output_text": self.output_text,
        }


def resolve_speed_factor(speed_factor: float = 1.0, fps_preset: str | None = None) -> float:
    """Resolve effective linear time multiplier from explicit speed_factor and optional FPS preset."""
    factor = float(speed_factor)
    if factor <= 0:
        raise ValueError(f"speed_factor must be > 0, got {speed_factor!r}")
    if fps_preset:
        key = fps_preset.strip().replace("→", "->").replace(" ", "")
        if key not in FPS_PRESETS:
            supported = ", ".join(sorted(FPS_PRESETS))
            raise ValueError(f"Unknown fps_preset {fps_preset!r}. Supported: {supported}")
        factor *= FPS_PRESETS[key]
    return factor


def _wrap_cjk_text(text: str, max_len: int) -> list[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    if len(clean) <= max_len:
        return [clean]

    # Try balanced 2-line split first when text fits comfortably into 2 lines
    if len(clean) <= max_len * 2:
        min_split = max(1, len(clean) - max_len)
        max_split = min(len(clean) - 1, max_len)
        target = math.ceil(len(clean) / 2)
        best_punct = None
        best_dist = 10**9
        for pos in range(min_split, max_split + 1):
            if clean[pos - 1] in _CN_BREAK_PUNCT:
                dist = abs(pos - target)
                if dist < best_dist:
                    best_dist = dist
                    best_punct = pos
        split_at = best_punct if best_punct is not None else min(max_split, max(min_split, target))
        left = clean[:split_at].strip()
        right = clean[split_at:].strip()
        if left and right and len(left) <= max_len and len(right) <= max_len:
            return [left, right]

    lines: list[str] = []
    rem = clean
    while len(rem) > max_len:
        cut = max_len
        for pos in range(max_len, max(1, max_len // 2), -1):
            if rem[pos - 1] in _CN_BREAK_PUNCT or rem[pos - 1] == " ":
                cut = pos
                break
        piece = rem[:cut].strip()
        if piece:
            lines.append(piece)
        rem = rem[cut:].strip()
    if rem:
        lines.append(rem)
    return lines


def _wrap_en_text(text: str, max_len: int) -> list[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    if len(clean) <= max_len:
        return [clean]

    words = clean.split(" ")
    # Balanced 2-line split when possible
    if len(clean) <= max_len * 2:
        target = len(clean) / 2.0
        best_split = None
        best_score = 10**9
        for idx in range(1, len(words)):
            left = " ".join(words[:idx])
            right = " ".join(words[idx:])
            if len(left) <= max_len and len(right) <= max_len:
                score = abs(len(left) - target)
                if score < best_score:
                    best_score = score
                    best_split = (left, right)
        if best_split is not None:
            return [best_split[0], best_split[1]]

    lines: list[str] = []
    cur = ""
    for word in words:
        if len(word) > max_len:
            if cur:
                lines.append(cur)
                cur = ""
            for i in range(0, len(word), max_len):
                lines.append(word[i : i + max_len])
            continue
        candidate = f"{cur} {word}".strip() if cur else word
        if len(candidate) <= max_len:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def wrap_subtitle_text(
    text: str,
    *,
    max_line_cn: int = 24,
    max_line_en: int = 45,
) -> tuple[str, bool]:
    """Smart-wrap long or overly fragmented subtitle text for CN and EN readability."""
    raw_lines = [ln.strip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if ln.strip()]
    if not raw_lines:
        return text, False

    def _within_limits(lines_to_check: list[str]) -> bool:
        if len(lines_to_check) > 2:
            return False
        for ln in lines_to_check:
            visible = strip_style_tags(ln)
            lim = max_line_cn if is_cjk_dominant(visible) else max_line_en
            if len(visible) > lim:
                return False
        return True

    if _within_limits(raw_lines):
        return "\n".join(raw_lines), False

    # Preserve distinct speaker dialogue turns (e.g. "- Alice\n- Bob")
    if len(raw_lines) >= 2 and all(_SPEAKER_PREFIX_RE.match(ln) for ln in raw_lines):
        wrapped_turns: list[str] = []
        for ln in raw_lines:
            cjk = is_cjk_dominant(ln)
            parts = _wrap_cjk_text(ln, max_line_cn) if cjk else _wrap_en_text(ln, max_line_en)
            wrapped_turns.extend(parts)
        result = "\n".join(wrapped_turns)
        return result, result != "\n".join(raw_lines)

    joined_cjk = is_cjk_dominant(" ".join(raw_lines))
    merged = "".join(raw_lines) if joined_cjk else " ".join(raw_lines)
    wrapped = _wrap_cjk_text(merged, max_line_cn) if joined_cjk else _wrap_en_text(merged, max_line_en)
    result = "\n".join(wrapped)
    return result, result != text


def fix_cues(
    cues: list[SubtitleCue],
    *,
    shift_ms: int = 0,
    speed_factor: float = 1.0,
    fps_preset: str | None = None,
    fix_overlaps: bool = False,
    min_gap_ms: int = 10,
    default_fix_duration_ms: int = 1000,
    strip_tags: bool = False,
    wrap_lines: bool = False,
    max_line_cn: int = 24,
    max_line_en: int = 45,
    drop_empty: bool = False,
) -> tuple[list[SubtitleCue], dict[str, Any]]:
    """Apply timing calibration, overlap repair, tag cleanup, and line wrapping to cues."""
    effective_factor = resolve_speed_factor(speed_factor, fps_preset)
    effective_shift = int(shift_ms)
    gap = max(0, int(min_gap_ms))
    fallback_dur = max(100, int(default_fix_duration_ms))

    work: list[tuple[int, SubtitleCue]] = []
    tags_stripped_count = 0
    lines_wrapped_count = 0
    empty_removed_count = 0
    clamped_to_zero_count = 0

    for orig_pos, cue in enumerate(cues):
        raw_start = int(round(cue.start_ms * effective_factor)) + effective_shift
        raw_end = int(round(cue.end_ms * effective_factor)) + effective_shift
        if raw_start < 0 or raw_end < 0:
            clamped_to_zero_count += 1
        new_start = max(0, raw_start)
        new_end = max(0, raw_end)

        new_text = cue.text
        if strip_tags:
            cleaned = strip_style_tags(new_text)
            if cleaned != new_text:
                tags_stripped_count += 1
            new_text = cleaned

        if drop_empty and not strip_style_tags(new_text).strip():
            empty_removed_count += 1
            continue

        if wrap_lines and strip_style_tags(new_text).strip():
            wrapped, changed = wrap_subtitle_text(
                new_text,
                max_line_cn=max_line_cn,
                max_line_en=max_line_en,
            )
            if changed:
                lines_wrapped_count += 1
            new_text = wrapped

        work.append(
            (
                orig_pos,
                SubtitleCue(
                    index=cue.index,
                    start_ms=new_start,
                    end_ms=new_end,
                    text=new_text,
                ),
            )
        )

    overlaps_fixed = 0
    negative_durations_fixed = 0

    if fix_overlaps and work:
        work.sort(key=lambda item: (item[1].start_ms, item[0]))
        ordered = [item[1] for item in work]

        for cue in ordered:
            if cue.end_ms <= cue.start_ms:
                cue.end_ms = cue.start_ms + fallback_dur
                negative_durations_fixed += 1

        for idx in range(len(ordered) - 1):
            curr = ordered[idx]
            nxt = ordered[idx + 1]
            if curr.end_ms > nxt.start_ms:
                overlaps_fixed += 1
                cut = nxt.start_ms - gap
                if cut > curr.start_ms:
                    curr.end_ms = cut
                else:
                    span = max(0, nxt.end_ms - curr.start_ms)
                    slice_ms = max(200, min(fallback_dur // 2, span // 2 if span >= 400 else 200))
                    curr.end_ms = curr.start_ms + slice_ms
                    nxt.start_ms = curr.end_ms + gap
                    if nxt.end_ms <= nxt.start_ms:
                        nxt.end_ms = nxt.start_ms + min(fallback_dur, 500)

        # Final safeguard ensuring strict monotonicity
        for idx in range(len(ordered)):
            if ordered[idx].end_ms <= ordered[idx].start_ms:
                ordered[idx].end_ms = ordered[idx].start_ms + 200
            if idx + 1 < len(ordered) and ordered[idx].end_ms > ordered[idx + 1].start_ms:
                ordered[idx + 1].start_ms = ordered[idx].end_ms + gap
                if ordered[idx + 1].end_ms <= ordered[idx + 1].start_ms:
                    ordered[idx + 1].end_ms = ordered[idx + 1].start_ms + 200
        fixed_list = ordered
    else:
        fixed_list = [item[1] for item in work]

    renumbered = [
        SubtitleCue(index=i, start_ms=c.start_ms, end_ms=c.end_ms, text=c.text)
        for i, c in enumerate(fixed_list, start=1)
    ]

    changes = {
        "shift_ms": effective_shift,
        "speed_factor": round(effective_factor, 8),
        "fps_preset": fps_preset or "",
        "clamped_to_zero_count": clamped_to_zero_count,
        "negative_durations_fixed": negative_durations_fixed,
        "overlaps_fixed": overlaps_fixed,
        "tags_stripped_count": tags_stripped_count,
        "lines_wrapped_count": lines_wrapped_count,
        "empty_removed_count": empty_removed_count,
    }
    return renumbered, changes


def export_markdown_transcript(
    cues: list[SubtitleCue],
    *,
    title: str = "Subtitle Transcript",
    include_timestamps: bool = True,
) -> str:
    """Export cues as a clean, LLM-ready Markdown transcript."""
    safe_title = title.strip() or "Subtitle Transcript"
    total_ms = max((c.end_ms for c in cues), default=0) if cues else 0
    lines = [
        f"# {safe_title}",
        "",
        f"> Cues: {len(cues)} | Total Duration: `{format_timestamp_clock(total_ms)}`",
        "",
    ]
    for cue in cues:
        clean = strip_style_tags(cue.text)
        parts = [ln.strip() for ln in clean.split("\n") if ln.strip()]
        if not parts:
            continue
        cjk = is_cjk_dominant(clean)
        joined = "".join(parts) if cjk else " ".join(parts)
        if include_timestamps:
            lines.append(f"- **`[{format_timestamp_clock(cue.start_ms)}]`** {joined}")
        else:
            lines.append(f"- {joined}")
    return "\n".join(lines).rstrip() + "\n"


def fix_subtitles(
    source: str | bytes,
    *,
    input_format: str = "auto",
    output_format: str = "srt",
    filename: str = "",
    title: str = "",
    shift_ms: int = 0,
    speed_factor: float = 1.0,
    fps_preset: str | None = None,
    fix_overlaps: bool = False,
    min_gap_ms: int = 10,
    default_fix_duration_ms: int = 1000,
    strip_tags: bool = False,
    wrap_lines: bool = False,
    max_line_cn: int = 24,
    max_line_en: int = 45,
    drop_empty: bool = False,
) -> FixResult:
    """Parse, fix, and serialize subtitles to SRT, WebVTT, ASS, or Markdown transcript."""
    parsed = parse_subtitles(source, fmt=input_format, filename=filename)
    fixed_cues, changes = fix_cues(
        parsed.cues,
        shift_ms=shift_ms,
        speed_factor=speed_factor,
        fps_preset=fps_preset,
        fix_overlaps=fix_overlaps,
        min_gap_ms=min_gap_ms,
        default_fix_duration_ms=default_fix_duration_ms,
        strip_tags=strip_tags,
        wrap_lines=wrap_lines,
        max_line_cn=max_line_cn,
        max_line_en=max_line_en,
        drop_empty=drop_empty,
    )

    out_fmt = output_format.lower().strip()
    doc_title = title or (filename.rsplit(".", 1)[0] if filename else "SubSync Audit Export")
    if out_fmt == "srt":
        output_text = serialize_srt(fixed_cues)
    elif out_fmt == "vtt":
        output_text = serialize_vtt(fixed_cues)
    elif out_fmt in {"ass", "ssa"}:
        out_fmt = "ass"
        output_text = serialize_ass(fixed_cues, title=doc_title)
    elif out_fmt in {"md", "markdown"}:
        out_fmt = "md"
        output_text = export_markdown_transcript(fixed_cues, title=doc_title)
    else:
        raise ValueError(f"Unsupported output_format: {output_format!r}")

    return FixResult(
        cues=fixed_cues,
        output_format=out_fmt,
        output_text=output_text,
        changes=changes,
    )
