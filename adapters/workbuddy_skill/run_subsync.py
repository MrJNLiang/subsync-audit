#!/usr/bin/env python3
"""WorkBuddy Skill entrypoint for SubSync Audit."""

from __future__ import annotations

import argparse
import json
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


def _process_file(
    fpath: Path,
    *,
    shift_ms: int,
    speed_factor: float,
    fps_preset: str,
    fix_overlaps: bool,
    strip_tags: bool,
    wrap_lines: bool,
    drop_empty: bool,
    out_format: str,
) -> tuple[dict[str, Any], str]:
    parsed = parse_subtitles(fpath.read_bytes(), filename=fpath.name)
    before = audit_subtitles(
        parsed.cues,
        source_format=parsed.source_format,
        encoding=parsed.encoding,
        has_bom=parsed.has_bom,
        parse_warnings=parsed.warnings,
    )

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
        output_text = export_markdown_transcript(fixed_cues, title=fpath.stem)
    else:
        output_text = serialize_subtitles(fixed_cues, out_format, title=fpath.stem)

    record = {
        "filename": fpath.name,
        "source_path": str(fpath),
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
        "output_format": out_format,
    }
    return record, output_text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SubSync Audit WorkBuddy Skill")
    ap.add_argument("--file", help="Single subtitle file (.srt/.vtt/.ass/.ssa)")
    ap.add_argument("--dir", help="Directory containing subtitle files for batch audit/fix")
    ap.add_argument("--shift-ms", type=int, default=0, help="Global millisecond shift (+/-)")
    ap.add_argument("--speed-factor", type=float, default=1.0, help="Linear speed multiplier")
    ap.add_argument(
        "--fps-preset",
        default="",
        choices=[""] + sorted(FPS_PRESETS.keys()),
        help="Broadcast FPS conversion preset",
    )
    ap.add_argument("--fix-overlaps", action="store_true", help="Auto-fix overlaps and negative durations")
    ap.add_argument("--strip-tags", action="store_true", help="Strip HTML and ASS style tags")
    ap.add_argument("--wrap-lines", action="store_true", help="Smart wrap long CN/EN subtitle lines")
    ap.add_argument("--drop-empty", action="store_true", help="Drop cues with empty visible text")
    ap.add_argument(
        "--format",
        dest="out_format",
        default="srt",
        choices=["srt", "vtt", "ass", "md"],
        help="Output subtitle/transcript format",
    )
    ap.add_argument("--out-file", help="Write single fixed subtitle/transcript to path")
    ap.add_argument("--out-dir", help="Write batch fixed files into directory")
    ap.add_argument("--out-json", help="Write structured audit/fix JSON report to path")
    ap.add_argument("--out-md-report", help="Write Markdown batch QC report to path")
    args = ap.parse_args(argv)

    if not args.file and not args.dir:
        ap.error("Provide --file or --dir")

    targets: list[Path] = []
    if args.file:
        targets.append(Path(args.file))
    if args.dir:
        d = Path(args.dir)
        targets.extend(
            sorted(p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
        )
    if not targets:
        ap.error("No supported subtitle files found (.srt, .vtt, .ass, .ssa)")

    records: list[dict[str, Any]] = []
    last_output = ""
    out_dir = Path(args.out_dir) if args.out_dir else None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    for fpath in targets:
        rec, out_text = _process_file(
            fpath,
            shift_ms=args.shift_ms,
            speed_factor=args.speed_factor,
            fps_preset=args.fps_preset,
            fix_overlaps=args.fix_overlaps,
            strip_tags=args.strip_tags,
            wrap_lines=args.wrap_lines,
            drop_empty=args.drop_empty,
            out_format=args.out_format,
        )
        last_output = out_text
        if out_dir:
            ext = "md" if args.out_format == "md" else args.out_format
            dest = out_dir / f"{fpath.stem}_fixed.{ext}"
            dest.write_text(out_text, encoding="utf-8")
            rec["output_path"] = str(dest)
        records.append(rec)

    if args.out_file and len(records) == 1:
        Path(args.out_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_file).write_text(last_output, encoding="utf-8")
        records[0]["output_path"] = args.out_file

    payload: dict[str, Any] = {
        "status": "ok",
        "file_count": len(records),
        "files": records,
    }
    if args.out_json:
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    if args.out_md_report:
        Path(args.out_md_report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_md_report).write_text(
            render_batch_markdown_report(records), encoding="utf-8"
        )

    print(
        json.dumps(
            {
                "status": "ok",
                "file_count": len(records),
                "scores": [
                    {
                        "filename": r["filename"],
                        "score_before": r["score_before"],
                        "score_after": r["score_after"],
                        "issues_before": r["issue_count_before"],
                        "issues_after": r["issue_count_after"],
                    }
                    for r in records
                ],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
