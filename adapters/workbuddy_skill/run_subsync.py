#!/usr/bin/env python3
"""WorkBuddy Skill entrypoint for SubSync Audit (v1.0.1).

Zero-dependency pure-Python subtitle QC auditor, timing calibrator, auto-fixer,
and multi-format exporter for SRT, WebVTT (.vtt), and ASS/SSA subtitles.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
for _p in (_HERE, _HERE.parent.parent / "core"):
    if (_p / "subsync_core").is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from subsync_core import (  # noqa: E402
    FPS_PRESETS,
    audit_subtitles,
    export_markdown_transcript,
    fix_cues,
    parse_subtitles,
    render_batch_markdown_report,
    serialize_subtitles,
)

SUPPORTED_EXTS = {".srt", ".vtt", ".ass", ".ssa"}

_FPS_ALIAS_MAP: dict[str, str] = {}
for _canonical in FPS_PRESETS:
    _src, _dst = _canonical.split("->")
    for _sep in ("->", "_to_", "-to-", "to", "-", "_"):
        _FPS_ALIAS_MAP[f"{_src}{_sep}{_dst}".lower()] = _canonical


def normalize_fps_preset(raw: str) -> str:
    """Accept shell-safe aliases like '23.976_to_25' or '23.976-25' as well as '23.976->25'."""
    cleaned = re.sub(r"\s+", "", (raw or "").strip()).lower()
    if not cleaned:
        return ""
    if cleaned in _FPS_ALIAS_MAP:
        return _FPS_ALIAS_MAP[cleaned]
    valid_safe = ", ".join(k.replace("->", "_to_") for k in sorted(FPS_PRESETS))
    raise ValueError(
        f"Unsupported fps_preset {raw!r}. Supported presets: {valid_safe} "
        f"(or pass --source-fps and --target-fps)."
    )


def _process_payload(
    raw_bytes: bytes,
    *,
    filename: str,
    source_path: str,
    shift_ms: int,
    speed_factor: float,
    fps_preset: str,
    fix_overlaps: bool,
    strip_tags: bool,
    wrap_lines: bool,
    drop_empty: bool,
    out_format: str,
    audit_only: bool,
    also_md: bool,
) -> tuple[dict[str, Any], str, str]:
    parsed = parse_subtitles(raw_bytes, filename=filename)
    before = audit_subtitles(
        parsed.cues,
        source_format=parsed.source_format,
        encoding=parsed.encoding,
        has_bom=parsed.has_bom,
        parse_warnings=parsed.warnings,
    )

    stem = Path(filename).stem or "subtitles"
    if audit_only:
        after = before
        changes: dict[str, Any] = {"audit_only": True}
        output_text = ""
        md_transcript = export_markdown_transcript(parsed.cues, title=stem) if also_md else ""
    else:
        fixed_cues, changes = fix_cues(
            parsed.cues,
            shift_ms=shift_ms,
            speed_factor=speed_factor,
            fps_preset=fps_preset or None,
            fix_overlaps=fix_overlaps,
            strip_tags=strip_tags,
            wrap_lines=wrap_lines,
            drop_empty=drop_empty,
        )
        after = audit_subtitles(
            fixed_cues,
            source_format=out_format if out_format in {"srt", "vtt", "ass"} else parsed.source_format,
            encoding="utf-8",
            has_bom=False,
        )
        if out_format == "md":
            output_text = export_markdown_transcript(fixed_cues, title=stem)
            md_transcript = output_text
        else:
            output_text = serialize_subtitles(fixed_cues, out_format, title=stem)
            md_transcript = export_markdown_transcript(fixed_cues, title=stem) if also_md else ""

    record: dict[str, Any] = {
        "filename": filename,
        "source_path": source_path,
        "source_format": parsed.source_format,
        "encoding": parsed.encoding,
        "has_bom": parsed.has_bom,
        "total_cues": before.total_cues,
        "score_before": before.score,
        "score_after": after.score,
        "issue_count_before": before.issue_count,
        "issue_count_after": after.issue_count,
        "issue_counts_before": before.issue_counts,
        "issue_counts_after": after.issue_counts,
        "issues_before": [i.to_dict() for i in before.issues],
        "issues_after": [i.to_dict() for i in after.issues],
        "fix_changes": changes,
        "output_format": "audit_only" if audit_only else out_format,
    }
    return record, output_text, md_transcript


def _render_stdout_markdown(
    records: list[dict[str, Any]],
    outputs: list[tuple[str, str, str]],
    *,
    audit_only: bool,
    out_format: str,
    also_md: bool,
) -> str:
    parts = [render_batch_markdown_report(records).rstrip()]
    if not audit_only and len(outputs) == 1:
        fname, out_text, md_text = outputs[0]
        lang = {"srt": "srt", "vtt": "vtt", "ass": "ass", "md": "markdown"}.get(out_format, "text")
        preview_lines = out_text.splitlines()
        truncated = len(preview_lines) > 200
        body = "\n".join(preview_lines[:200])
        parts.append(f"\n## Repaired Output (`{fname}` → `.{out_format}`)\n\n```{lang}\n{body}\n```")
        if truncated:
            parts.append(
                f"\n*(Truncated to first 200 lines; pass `--out-file` to save all {len(preview_lines)} lines.)*"
            )
        if also_md and out_format != "md" and md_text:
            parts.append(f"\n## Markdown Transcript (`{Path(fname).stem}.md`)\n\n```markdown\n{md_text.rstrip()}\n```")
    return "\n".join(parts).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="subsync-audit-skill",
        description="SubSync Audit WorkBuddy Skill — Batch SRT/WebVTT/ASS QC, Sync & Format Converter",
    )
    ap.add_argument("--file", help="Single subtitle file (.srt/.vtt/.ass/.ssa)")
    ap.add_argument("--dir", help="Directory containing subtitle files for batch audit/fix")
    ap.add_argument("--text", help="Inline subtitle content pasted directly as a string")
    ap.add_argument("--stdin", action="store_true", help="Read subtitle content from standard input")
    ap.add_argument("--filename", default="inline.srt", help="Filename hint when using --text or --stdin (e.g. ep01.vtt)")
    ap.add_argument("--audit-only", action="store_true", help="Audit only without modifying or exporting subtitles")
    ap.add_argument("--shift-ms", type=int, default=0, help="Global millisecond shift (+ forward, - backward)")
    ap.add_argument("--speed-factor", type=float, default=1.0, help="Linear speed multiplier (default: 1.0)")
    ap.add_argument(
        "--fps-preset",
        default="",
        help="Broadcast FPS preset, shell-safe format recommended: 23.976_to_25, 25_to_23.976, 29.97_to_30, 30_to_29.97, 24_to_25, 25_to_24",
    )
    ap.add_argument("--source-fps", type=float, default=0.0, help="Optional custom source FPS (use with --target-fps)")
    ap.add_argument("--target-fps", type=float, default=0.0, help="Optional custom target FPS (use with --source-fps)")
    ap.add_argument("--fix-overlaps", action="store_true", help="Auto-fix overlaps and negative durations")
    ap.add_argument("--strip-tags", action="store_true", help="Strip HTML and ASS override style tags")
    ap.add_argument("--wrap-lines", action="store_true", help="Smart wrap long CN (<=24) / EN (<=45) subtitle lines")
    ap.add_argument("--drop-empty", action="store_true", help="Drop cues with empty visible text")
    ap.add_argument(
        "--format",
        dest="out_format",
        default="srt",
        choices=["srt", "vtt", "ass", "md"],
        help="Primary output subtitle/transcript format (default: srt)",
    )
    ap.add_argument("--also-md", action="store_true", help="Also export a clean timestamped Markdown transcript alongside --format")
    ap.add_argument("--out-file", help="Write single fixed subtitle/transcript to path (must differ from input file)")
    ap.add_argument("--out-transcript", help="Write single Markdown transcript to path (implies --also-md)")
    ap.add_argument("--out-dir", help="Write batch fixed files (and transcripts if --also-md) into directory")
    ap.add_argument("--out-json", help="Write structured audit/fix JSON report to path")
    ap.add_argument("--out-md-report", help="Write Markdown batch QC report to path")
    ap.add_argument("--stdout-format", choices=["auto", "markdown", "json"], default="auto", help="Stdout summary format")
    args = ap.parse_args(argv)

    if not any([args.file, args.dir, args.text, args.stdin]):
        ap.error("Provide one of --file, --dir, --text, or --stdin")

    try:
        canonical_fps = normalize_fps_preset(args.fps_preset)
    except ValueError as exc:
        ap.error(str(exc))

    effective_speed = float(args.speed_factor)
    if args.source_fps > 0 or args.target_fps > 0:
        if args.source_fps <= 0 or args.target_fps <= 0:
            ap.error("Provide both --source-fps and --target-fps (> 0)")
        effective_speed *= args.source_fps / args.target_fps

    also_md = bool(args.also_md or args.out_transcript)

    # Collect (filename, source_path, raw_bytes)
    inputs: list[tuple[str, str, bytes]] = []
    if args.file:
        p = Path(args.file)
        if not p.is_file():
            ap.error(f"Subtitle file not found: {p}")
        if args.out_file and p.resolve() == Path(args.out_file).resolve():
            ap.error(
                f"Safety guard: --out-file ({args.out_file}) must not overwrite original input file ({p}). "
                f"Use a new filename such as {p.stem}_fixed.{args.out_format}."
            )
        inputs.append((p.name, str(p), p.read_bytes()))
    if args.dir:
        d = Path(args.dir)
        if not d.is_dir():
            ap.error(f"Directory not found: {d}")
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                inputs.append((p.name, str(p), p.read_bytes()))
    if args.text is not None:
        inputs.append((args.filename, "<inline-text>", args.text.encode("utf-8")))
    if args.stdin:
        stdin_text = sys.stdin.read()
        if not stdin_text.strip():
            ap.error("--stdin received empty input")
        inputs.append((args.filename, "<stdin>", stdin_text.encode("utf-8")))

    if not inputs:
        ap.error("No supported subtitle files found (.srt, .vtt, .ass, .ssa)")

    records: list[dict[str, Any]] = []
    outputs: list[tuple[str, str, str]] = []
    written: dict[str, Any] = {}

    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir and not args.audit_only:
        out_dir.mkdir(parents=True, exist_ok=True)
        written["out_dir"] = str(out_dir)
        written["files"] = []

    for fname, src_path, raw_bytes in inputs:
        rec, out_text, md_text = _process_payload(
            raw_bytes,
            filename=fname,
            source_path=src_path,
            shift_ms=args.shift_ms,
            speed_factor=effective_speed,
            fps_preset=canonical_fps,
            fix_overlaps=args.fix_overlaps,
            strip_tags=args.strip_tags,
            wrap_lines=args.wrap_lines,
            drop_empty=args.drop_empty,
            out_format=args.out_format,
            audit_only=args.audit_only,
            also_md=also_md,
        )
        if out_dir and not args.audit_only:
            stem = Path(fname).stem or "subtitle"
            dest = out_dir / f"{stem}_fixed.{args.out_format}"
            dest.write_text(out_text, encoding="utf-8")
            rec["output_path"] = str(dest)
            written["files"].append(str(dest))
            if also_md and args.out_format != "md" and md_text:
                md_dest = out_dir / f"{stem}_transcript.md"
                md_dest.write_text(md_text, encoding="utf-8")
                rec["transcript_path"] = str(md_dest)
                written["files"].append(str(md_dest))
        records.append(rec)
        outputs.append((fname, out_text, md_text))

    if args.out_file and not args.audit_only and len(records) == 1:
        out_p = Path(args.out_file)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(outputs[0][1], encoding="utf-8")
        records[0]["output_path"] = str(out_p)
        written["out_file"] = str(out_p)

    if args.out_transcript and len(records) == 1 and outputs[0][2]:
        tr_p = Path(args.out_transcript)
        tr_p.parent.mkdir(parents=True, exist_ok=True)
        tr_p.write_text(outputs[0][2], encoding="utf-8")
        records[0]["transcript_path"] = str(tr_p)
        written["out_transcript"] = str(tr_p)

    payload: dict[str, Any] = {
        "status": "ok",
        "file_count": len(records),
        "files": records,
    }
    if args.out_json:
        jp = Path(args.out_json)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        written["out_json"] = str(jp)
    if args.out_md_report:
        mp = Path(args.out_md_report)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(render_batch_markdown_report(records), encoding="utf-8")
        written["out_md_report"] = str(mp)

    use_markdown_stdout = (
        args.stdout_format == "markdown"
        or (args.stdout_format == "auto" and not written)
    )
    if use_markdown_stdout:
        print(
            _render_stdout_markdown(
                records,
                outputs,
                audit_only=args.audit_only,
                out_format=args.out_format,
                also_md=also_md,
            ),
            end="",
        )
    else:
        print(
            json.dumps(
                {
                    "status": "ok",
                    "file_count": len(records),
                    "written": written,
                    "scores": [
                        {
                            "filename": r["filename"],
                            "source_format": r["source_format"],
                            "encoding": r["encoding"],
                            "total_cues": r["total_cues"],
                            "score_before": r["score_before"],
                            "score_after": r["score_after"],
                            "issues_before": r["issue_count_before"],
                            "issues_after": r["issue_count_after"],
                            "issue_counts_before": r["issue_counts_before"],
                            "top_issues": r["issues_before"][:20],
                            "fix_changes": r["fix_changes"],
                        }
                        for r in records
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
