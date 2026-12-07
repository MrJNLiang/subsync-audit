#!/usr/bin/env python3
"""SubSync Audit Offline Batch CLI — ready for Gumroad ($0+ / $2) & Afdian (¥3) delivery.

Generates:
  - qc_report.json : structured batch audit & fix manifest
  - qc_report.md   : human-readable Markdown batch QC report
  - fixed subtitle outputs (.srt / .vtt / .ass / .md) + optional Markdown transcripts
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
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


def _collect_subtitle_files(inputs: list[Path]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for p in inputs:
        if p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in SUPPORTED_EXTS:
                    res = child.resolve()
                    if res not in seen:
                        seen.add(res)
                        files.append(child)
        elif p.is_file():
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                files.append(p)
    return files


def run_batch(
    inputs: list[Path],
    out_dir: Path,
    *,
    shift_ms: int = 0,
    speed_factor: float = 1.0,
    fps_preset: str = "",
    fix_overlaps: bool = True,
    strip_tags: bool = False,
    wrap_lines: bool = False,
    drop_empty: bool = False,
    output_format: str = "srt",
    export_md: bool = False,
    make_zip: bool = False,
) -> dict[str, Any]:
    files = _collect_subtitle_files(inputs)
    if not files:
        raise FileNotFoundError("No supported subtitle files found (.srt, .vtt, .ass, .ssa).")

    out_dir.mkdir(parents=True, exist_ok=True)
    fixed_dir = out_dir / "fixed"
    fixed_dir.mkdir(parents=True, exist_ok=True)

    fmt = output_format.lower().strip()
    if fmt not in {"srt", "vtt", "ass", "md"}:
        raise ValueError(f"Unsupported output_format: {output_format!r}")

    records: list[dict[str, Any]] = []
    written_files: list[Path] = []
    used_stems: dict[str, int] = {}

    for fpath in files:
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
            source_format=fmt if fmt in {"srt", "vtt", "ass"} else parsed.source_format,
            encoding="utf-8",
            has_bom=False,
        )

        base_stem = fpath.stem
        used_stems[base_stem] = used_stems.get(base_stem, 0) + 1
        unique_stem = base_stem if used_stems[base_stem] == 1 else f"{base_stem}_{used_stems[base_stem]}"

        if fmt == "md":
            fixed_text = export_markdown_transcript(fixed_cues, title=base_stem)
        else:
            fixed_text = serialize_subtitles(fixed_cues, fmt, title=base_stem)

        fixed_path = fixed_dir / f"{unique_stem}.{fmt}"
        fixed_path.write_text(fixed_text, encoding="utf-8")
        written_files.append(fixed_path)

        md_transcript_path: str | None = None
        if export_md and fmt != "md":
            md_path = fixed_dir / f"{unique_stem}.md"
            md_path.write_text(export_markdown_transcript(fixed_cues, title=base_stem), encoding="utf-8")
            written_files.append(md_path)
            md_transcript_path = str(md_path)

        records.append(
            {
                "filename": fpath.name,
                "source_path": str(fpath),
                "fixed_path": str(fixed_path),
                "transcript_path": md_transcript_path,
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
            }
        )

    json_report_path = out_dir / "qc_report.json"
    md_report_path = out_dir / "qc_report.md"

    avg_before = round(sum(r["score_before"] for r in records) / len(records), 1)
    avg_after = round(sum(r["score_after"] for r in records) / len(records), 1)
    total_issues_before = sum(r["issue_count_before"] for r in records)
    total_issues_after = sum(r["issue_count_after"] for r in records)

    summary: dict[str, Any] = {
        "tool": "SubSync Audit Offline Batch CLI",
        "version": "1.0.0",
        "processed_files": len(records),
        "avg_score_before": avg_before,
        "avg_score_after": avg_after,
        "total_issues_before": total_issues_before,
        "total_issues_after": total_issues_after,
        "json_report_path": str(json_report_path),
        "markdown_report_path": str(md_report_path),
        "files": records,
    }

    json_report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md_report_path.write_text(render_batch_markdown_report(records), encoding="utf-8")
    written_files.extend([json_report_path, md_report_path])

    if make_zip:
        zip_path = out_dir / "subsync_audit_bundle.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for wf in written_files:
                zf.write(wf, arcname=str(wf.relative_to(out_dir)))
        summary["zip_path"] = str(zip_path)

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="subsync-audit",
        description="SubSync Audit Offline Batch Subtitle QC, Sync & Format Converter (MIT)",
    )
    parser.add_argument("inputs", nargs="+", help="Subtitle files or directories (.srt/.vtt/.ass/.ssa)")
    parser.add_argument("--out", default="subsync_output", help="Output directory")
    parser.add_argument("--shift-ms", type=int, default=0, help="Global millisecond shift (+/-)")
    parser.add_argument("--speed-factor", type=float, default=1.0, help="Linear speed factor")
    parser.add_argument(
        "--fps-preset",
        default="",
        choices=[""] + sorted(FPS_PRESETS.keys()),
        help="Broadcast FPS conversion preset",
    )
    parser.add_argument("--no-fix-overlaps", action="store_true", help="Disable overlap/negative-duration repair")
    parser.add_argument("--strip-tags", action="store_true", help="Strip HTML & ASS style tags")
    parser.add_argument("--wrap-lines", action="store_true", help="Smart wrap long CN/EN lines")
    parser.add_argument("--drop-empty", action="store_true", help="Drop cues with empty text")
    parser.add_argument(
        "--format",
        dest="output_format",
        default="srt",
        choices=["srt", "vtt", "ass", "md"],
        help="Fixed subtitle output format",
    )
    parser.add_argument("--export-md", action="store_true", help="Also export .md transcripts alongside fixed subtitles")
    parser.add_argument("--zip", action="store_true", help="Package fixed subtitles & reports into ZIP")
    args = parser.parse_args(argv)

    summary = run_batch(
        [Path(p) for p in args.inputs],
        Path(args.out),
        shift_ms=args.shift_ms,
        speed_factor=args.speed_factor,
        fps_preset=args.fps_preset,
        fix_overlaps=not args.no_fix_overlaps,
        strip_tags=args.strip_tags,
        wrap_lines=args.wrap_lines,
        drop_empty=args.drop_empty,
        output_format=args.output_format,
        export_md=args.export_md,
        make_zip=args.zip,
    )
    print(
        json.dumps(
            {
                "processed_files": summary["processed_files"],
                "avg_score_before": summary["avg_score_before"],
                "avg_score_after": summary["avg_score_after"],
                "json_report_path": summary["json_report_path"],
                "markdown_report_path": summary["markdown_report_path"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
