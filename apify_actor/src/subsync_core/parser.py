"""SubSync Audit core parser & serializer for SRT, WebVTT, and ASS/SSA subtitles.

MIT License — 100% pure Python standard library implementation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_SRT_VTT_TS_RE = re.compile(
    r"^\s*(?:(?P<h>\d{1,3}):)?(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})\s*$"
)
_ASS_TS_RE = re.compile(
    r"^\s*(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<frac>\d{1,3})\s*$"
)
_ARROW_LINE_RE = re.compile(
    r"^\s*(?P<start>(?:\d{1,3}:)?\d{2}:\d{2}[,.]\d{1,3})\s*-->\s*"
    r"(?P<end>(?:\d{1,3}:)?\d{2}:\d{2}[,.]\d{1,3})(?P<settings>\s+.*)?\s*$"
)


@dataclass
class SubtitleCue:
    """Normalized subtitle cue represented in integer milliseconds."""

    index: int
    start_ms: int
    end_ms: int
    text: str

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "duration_ms": self.duration_ms,
            "text": self.text,
        }


@dataclass
class ParsedSubtitle:
    """Result of decoding and parsing a subtitle file or text payload."""

    cues: list[SubtitleCue]
    source_format: str
    encoding: str
    has_bom: bool
    warnings: list[str] = field(default_factory=list)


def decode_subtitle_bytes(data: bytes) -> tuple[str, str, bool]:
    """Decode raw subtitle bytes handling UTF-8-BOM, UTF-8, UTF-16, and GB18030 cleanly."""
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data.decode("utf-8-sig"), "utf-8-sig", True
        except UnicodeDecodeError:
            pass
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), "utf-16", True
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("gb18030"), "gb18030", False
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace"), "utf-8-replace", False


def _normalize_text_input(source: str | bytes) -> tuple[str, str, bool]:
    if isinstance(source, (bytes, bytearray)):
        text, encoding, has_bom = decode_subtitle_bytes(bytes(source))
    else:
        text = str(source)
        has_bom = text.startswith("\ufeff")
        if has_bom:
            text = text.lstrip("\ufeff")
            encoding = "utf-8-sig"
        else:
            encoding = "utf-8"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text, encoding, has_bom


def parse_timestamp_ms(ts: str, *, ass: bool = False) -> int:
    """Convert SRT/VTT or ASS/SSA timestamp string to integer milliseconds."""
    raw = ts.strip()
    if ass:
        m = _ASS_TS_RE.match(raw)
        if not m:
            raise ValueError(f"Invalid ASS/SSA timestamp: {ts!r}")
        h = int(m.group("h"))
        mi = int(m.group("m"))
        s = int(m.group("s"))
        frac = m.group("frac")
        if len(frac) == 1:
            ms = int(frac) * 100
        elif len(frac) == 2:
            ms = int(frac) * 10
        else:
            ms = int(frac[:3])
        return ((h * 3600) + (mi * 60) + s) * 1000 + ms

    m = _SRT_VTT_TS_RE.match(raw)
    if not m:
        raise ValueError(f"Invalid SRT/VTT timestamp: {ts!r}")
    h = int(m.group("h") or 0)
    mi = int(m.group("m"))
    s = int(m.group("s"))
    ms_raw = m.group("ms")
    ms = int(ms_raw.ljust(3, "0")[:3])
    return ((h * 3600) + (mi * 60) + s) * 1000 + ms


def format_timestamp_srt(ms: int) -> str:
    """Format integer milliseconds as SRT timestamp HH:MM:SS,mmm."""
    clamped = max(0, int(round(ms)))
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_timestamp_vtt(ms: int) -> str:
    """Format integer milliseconds as WebVTT timestamp HH:MM:SS.mmm."""
    clamped = max(0, int(round(ms)))
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def format_timestamp_ass(ms: int) -> str:
    """Format integer milliseconds as ASS/SSA timestamp H:MM:SS.cc (centiseconds)."""
    clamped = max(0, int(round(ms)))
    total_cs = int(round(clamped / 10.0))
    hours, rem = divmod(total_cs, 360_000)
    minutes, rem = divmod(rem, 6_000)
    seconds, cs = divmod(rem, 100)
    return f"{hours:d}:{minutes:02d}:{seconds:02d}.{cs:02d}"


def format_timestamp_clock(ms: int) -> str:
    """Format integer milliseconds as human-readable HH:MM:SS clock string."""
    clamped = max(0, int(round(ms)))
    total_s = clamped // 1000
    hours, rem = divmod(total_s, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def detect_format(text: str, filename: str = "") -> str:
    """Auto-detect subtitle format ('srt', 'vtt', or 'ass') from content and optional filename."""
    clean = text.lstrip("\ufeff").lstrip()
    head = clean[:600]
    if head.upper().startswith("WEBVTT"):
        return "vtt"
    if re.search(r"(?im)^\[(?:Script Info|Events|V4\+?\s*Styles)\]", clean) or re.search(
        r"(?im)^Dialogue\s*:", clean
    ):
        return "ass"

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in {"ass", "ssa"}:
        return "ass"
    if ext == "vtt":
        return "vtt"
    if ext == "srt":
        return "srt"

    arrow = re.search(r"(\d{2}:\d{2}(?::\d{2})?)([,.])(\d{1,3})\s*-->", clean)
    if arrow:
        return "vtt" if arrow.group(2) == "." else "srt"
    return "srt"


def parse_srt(text: str) -> list[SubtitleCue]:
    """Parse SubRip (.srt) text into SubtitleCue list."""
    clean = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = clean.split("\n")

    cue_positions: list[tuple[int, int, int, int]] = []
    for idx, line in enumerate(lines):
        m = _ARROW_LINE_RE.match(line)
        if not m:
            continue
        start_ms = parse_timestamp_ms(m.group("start"), ass=False)
        end_ms = parse_timestamp_ms(m.group("end"), ass=False)
        cue_positions.append((idx, start_ms, end_ms, len(cue_positions) + 1))

    cues: list[SubtitleCue] = []
    for pos_i, (ts_line_idx, start_ms, end_ms, seq_idx) in enumerate(cue_positions):
        cue_index = seq_idx
        if ts_line_idx > 0 and lines[ts_line_idx - 1].strip().isdigit():
            prev_is_boundary = ts_line_idx == 1 or lines[ts_line_idx - 2].strip() == ""
            if prev_is_boundary or pos_i == 0:
                cue_index = int(lines[ts_line_idx - 1].strip())

        if pos_i + 1 < len(cue_positions):
            next_ts_idx = cue_positions[pos_i + 1][0]
            end_text_idx = next_ts_idx
            if next_ts_idx > ts_line_idx + 1 and lines[next_ts_idx - 1].strip().isdigit():
                if next_ts_idx - 2 == ts_line_idx or lines[next_ts_idx - 2].strip() == "":
                    end_text_idx = next_ts_idx - 1
        else:
            end_text_idx = len(lines)

        text_lines = lines[ts_line_idx + 1 : end_text_idx]
        while text_lines and text_lines[-1].strip() == "":
            text_lines.pop()
        while text_lines and text_lines[0].strip() == "":
            text_lines.pop(0)

        cues.append(
            SubtitleCue(
                index=cue_index,
                start_ms=start_ms,
                end_ms=end_ms,
                text="\n".join(text_lines),
            )
        )
    return cues


def parse_vtt(text: str) -> list[SubtitleCue]:
    """Parse WebVTT (.vtt) text into SubtitleCue list, skipping header/NOTE/STYLE/REGION blocks."""
    clean = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    raw_blocks = re.split(r"\n{2,}", clean)

    cues: list[SubtitleCue] = []
    for block in raw_blocks:
        block_lines = [ln for ln in block.split("\n") if ln is not None]
        while block_lines and block_lines[0].strip() == "":
            block_lines.pop(0)
        while block_lines and block_lines[-1].strip() == "":
            block_lines.pop()
        if not block_lines:
            continue

        first_upper = block_lines[0].strip().upper()
        if (
            first_upper.startswith("WEBVTT")
            or first_upper.startswith("NOTE")
            or first_upper.startswith("STYLE")
            or first_upper.startswith("REGION")
        ):
            continue

        ts_idx = -1
        ts_match = None
        for i, ln in enumerate(block_lines[:2]):
            m = _ARROW_LINE_RE.match(ln)
            if m:
                ts_idx = i
                ts_match = m
                break
        if ts_match is None:
            continue

        start_ms = parse_timestamp_ms(ts_match.group("start"), ass=False)
        end_ms = parse_timestamp_ms(ts_match.group("end"), ass=False)
        cue_index = len(cues) + 1
        if ts_idx == 1 and block_lines[0].strip().isdigit():
            cue_index = int(block_lines[0].strip())

        payload = "\n".join(block_lines[ts_idx + 1 :])
        cues.append(SubtitleCue(index=cue_index, start_ms=start_ms, end_ms=end_ms, text=payload))

    return cues


def parse_ass(text: str) -> list[SubtitleCue]:
    """Parse ASS / SSA (.ass, .ssa) subtitle text into SubtitleCue list."""
    clean = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    lines = clean.split("\n")

    in_events = False
    format_fields: list[str] = [
        "Layer",
        "Start",
        "End",
        "Style",
        "Name",
        "MarginL",
        "MarginR",
        "MarginV",
        "Effect",
        "Text",
    ]
    start_col, end_col, text_col = 1, 2, 9
    cues: list[SubtitleCue] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_events = line[1:-1].strip().lower() == "events"
            continue

        lower = line.lower()
        if lower.startswith("format:") and (in_events or not cues):
            fields = [f.strip() for f in line.split(":", 1)[1].split(",")]
            if fields:
                format_fields = fields
                lower_fields = [f.lower() for f in format_fields]
                if "start" in lower_fields:
                    start_col = lower_fields.index("start")
                if "end" in lower_fields:
                    end_col = lower_fields.index("end")
                if "text" in lower_fields:
                    text_col = lower_fields.index("text")
            continue

        if lower.startswith("dialogue:"):
            payload = line.split(":", 1)[1].lstrip()
            parts = payload.split(",", maxsplit=max(len(format_fields) - 1, text_col))
            if len(parts) <= max(start_col, end_col):
                continue
            try:
                start_ms = parse_timestamp_ms(parts[start_col], ass=True)
                end_ms = parse_timestamp_ms(parts[end_col], ass=True)
            except ValueError:
                continue
            raw_text = parts[text_col] if len(parts) > text_col else ""
            normalized_text = (
                raw_text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
            )
            cues.append(
                SubtitleCue(
                    index=len(cues) + 1,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    text=normalized_text,
                )
            )
    return cues


def parse_subtitles(
    source: str | bytes,
    *,
    fmt: str = "auto",
    filename: str = "",
) -> ParsedSubtitle:
    """Decode and parse SRT, WebVTT, or ASS/SSA subtitle content."""
    text, encoding, has_bom = _normalize_text_input(source)
    chosen = detect_format(text, filename=filename) if fmt in {"", "auto"} else fmt.lower().strip()
    if chosen == "ssa":
        chosen = "ass"

    warnings: list[str] = []
    if has_bom:
        warnings.append("UTF-8 BOM detected; stripping BOM improves cross-player compatibility.")
    if encoding == "gb18030":
        warnings.append("Legacy GB18030 encoding detected; convert to UTF-8 for web/TV/NAS players.")
    elif encoding == "utf-8-replace":
        warnings.append("Invalid byte sequences encountered and replaced during decoding.")

    if chosen == "vtt":
        cues = parse_vtt(text)
    elif chosen == "ass":
        cues = parse_ass(text)
    elif chosen == "srt":
        cues = parse_srt(text)
    else:
        raise ValueError(f"Unsupported subtitle format: {chosen!r}")

    return ParsedSubtitle(
        cues=cues,
        source_format=chosen,
        encoding=encoding,
        has_bom=has_bom,
        warnings=warnings,
    )


def serialize_srt(cues: list[SubtitleCue]) -> str:
    """Serialize SubtitleCue list to standard SubRip (.srt) format."""
    blocks: list[str] = []
    for idx, cue in enumerate(cues, start=1):
        start_str = format_timestamp_srt(cue.start_ms)
        end_str = format_timestamp_srt(cue.end_ms)
        body = cue.text.replace("\r\n", "\n").replace("\r", "\n")
        blocks.append(f"{idx}\n{start_str} --> {end_str}\n{body}")
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def serialize_vtt(cues: list[SubtitleCue]) -> str:
    """Serialize SubtitleCue list to standard WebVTT (.vtt) format."""
    blocks: list[str] = ["WEBVTT"]
    for idx, cue in enumerate(cues, start=1):
        start_str = format_timestamp_vtt(cue.start_ms)
        end_str = format_timestamp_vtt(cue.end_ms)
        body = cue.text.replace("\r\n", "\n").replace("\r", "\n")
        blocks.append(f"{idx}\n{start_str} --> {end_str}\n{body}")
    return "\n\n".join(blocks) + "\n"


def serialize_ass(cues: list[SubtitleCue], *, title: str = "SubSync Audit Export") -> str:
    """Serialize SubtitleCue list to valid ASS v4+ subtitle format."""
    safe_title = title.replace("\r", " ").replace("\n", " ").strip() or "SubSync Audit Export"
    header = [
        "[Script Info]",
        f"Title: {safe_title}",
        "ScriptType: v4.00+",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "PlayResX: 1920",
        "PlayResY: 1080",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        "Style: Default,Arial,54,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,2,1,2,30,30,30,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for cue in cues:
        start_str = format_timestamp_ass(cue.start_ms)
        end_str = format_timestamp_ass(cue.end_ms)
        ass_text = cue.text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\N")
        header.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{ass_text}")
    return "\n".join(header) + "\n"


def serialize_subtitles(
    cues: list[SubtitleCue],
    fmt: str,
    *,
    title: str = "SubSync Audit Export",
) -> str:
    """Serialize SubtitleCue list into 'srt', 'vtt', or 'ass'."""
    norm = fmt.lower().strip()
    if norm == "srt":
        return serialize_srt(cues)
    if norm == "vtt":
        return serialize_vtt(cues)
    if norm in {"ass", "ssa"}:
        return serialize_ass(cues, title=title)
    raise ValueError(f"Unsupported serialization format: {fmt!r}")
