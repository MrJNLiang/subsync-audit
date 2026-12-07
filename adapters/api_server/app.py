"""SubSync Audit HTTP API Server — RapidAPI / Coze / Dify / Alibaba FC / Fly.io adapter.

MIT License — zero-dependency pure-Python subsync_core wrapped with FastAPI.
"""

import os
import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

_HERE = Path(__file__).resolve().parent
if (_HERE / "subsync_core").is_dir():
    sys.path.insert(0, str(_HERE))
else:
    sys.path.insert(0, str(_HERE.parent.parent / "core"))

from subsync_core import (  # noqa: E402
    __version__,
    audit_subtitles,
    audit_text,
    fix_subtitles,
    render_batch_markdown_report,
)

app = FastAPI(
    title="SubSync Audit — Batch Subtitle QC, Sync & Format Conversion API",
    version=__version__,
    description=(
        "MIT-licensed SRT, WebVTT, and ASS/SSA subtitle QC auditor, timing calibrator "
        "(ms shift & broadcast FPS presets), overlap auto-fixer, and Markdown transcript exporter."
    ),
)

_RAPIDAPI_PROXY_SECRET = os.environ.get("RAPIDAPI_PROXY_SECRET", "").strip()


def _check_proxy_secret(request: Request) -> None:
    if _RAPIDAPI_PROXY_SECRET:
        provided = request.headers.get("X-RapidAPI-Proxy-Secret", "").strip()
        if provided != _RAPIDAPI_PROXY_SECRET:
            raise HTTPException(status_code=403, detail="Invalid RapidAPI proxy secret.")


class AuditRequest(BaseModel):
    filename: str = Field(default="episode_01.srt")
    content: str = Field(..., min_length=1)
    format: Literal["auto", "srt", "vtt", "ass"] = Field(default="auto")


class FixRequest(BaseModel):
    filename: str = Field(default="episode_01.srt")
    content: str = Field(..., min_length=1)
    shift_ms: int = Field(default=0)
    speed_factor: float = Field(default=1.0, ge=0.1, le=10.0)
    fps_preset: str = Field(default="")
    fix_overlaps: bool = Field(default=True)
    strip_tags: bool = Field(default=False)
    wrap_lines: bool = Field(default=False)
    drop_empty: bool = Field(default=False)
    output_format: Literal["srt", "vtt", "ass", "md"] = Field(default="srt")


class BatchFileItem(BaseModel):
    filename: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)


class BatchRequest(BaseModel):
    files: list[BatchFileItem] = Field(..., min_length=1, max_length=100)
    shift_ms: int = Field(default=0)
    fps_preset: str = Field(default="")
    fix_overlaps: bool = Field(default=True)
    strip_tags: bool = Field(default=False)
    wrap_lines: bool = Field(default=False)
    output_format: Literal["srt", "vtt", "ass", "md"] = Field(default="srt")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/v1/subtitles/audit")
def api_audit(payload: AuditRequest, request: Request) -> dict[str, Any]:
    _check_proxy_secret(request)
    try:
        parsed, report = audit_text(
            payload.content,
            fmt=payload.format,
            filename=payload.filename,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "filename": payload.filename,
        "source_format": parsed.source_format,
        "encoding": parsed.encoding,
        **report.to_dict(),
    }


@app.post("/v1/subtitles/fix")
def api_fix(payload: FixRequest, request: Request) -> dict[str, Any]:
    _check_proxy_secret(request)
    try:
        parsed, report_before = audit_text(payload.content, filename=payload.filename)
        fixed = fix_subtitles(
            payload.content,
            output_format=payload.output_format,
            filename=payload.filename,
            shift_ms=payload.shift_ms,
            speed_factor=payload.speed_factor,
            fps_preset=payload.fps_preset or None,
            fix_overlaps=payload.fix_overlaps,
            strip_tags=payload.strip_tags,
            wrap_lines=payload.wrap_lines,
            drop_empty=payload.drop_empty,
        )
        report_after = audit_subtitles(
            fixed.cues,
            source_format=fixed.output_format,
            encoding=parsed.encoding,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "filename": payload.filename,
        "output_format": fixed.output_format,
        "score_before": report_before.score,
        "score_after": report_after.score,
        "issue_count_before": report_before.issue_count,
        "issue_count_after": report_after.issue_count,
        "changes": fixed.changes,
        "output_text": fixed.output_text,
    }


@app.post("/v1/subtitles/batch")
def api_batch(payload: BatchRequest, request: Request) -> dict[str, Any]:
    _check_proxy_secret(request)
    results: list[dict[str, Any]] = []
    report_rows: list[dict[str, Any]] = []

    for item in payload.files:
        try:
            parsed, report_before = audit_text(item.content, filename=item.filename)
            fixed = fix_subtitles(
                item.content,
                output_format=payload.output_format,
                filename=item.filename,
                shift_ms=payload.shift_ms,
                fps_preset=payload.fps_preset or None,
                fix_overlaps=payload.fix_overlaps,
                strip_tags=payload.strip_tags,
                wrap_lines=payload.wrap_lines,
            )
            report_after = audit_subtitles(
                fixed.cues,
                source_format=fixed.output_format,
                encoding=parsed.encoding,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{item.filename}: {exc}") from exc

        results.append(
            {
                "filename": item.filename,
                "output_format": fixed.output_format,
                "score_before": report_before.score,
                "score_after": report_after.score,
                "issue_count_before": report_before.issue_count,
                "issue_count_after": report_after.issue_count,
                "changes": fixed.changes,
                "output_text": fixed.output_text,
            }
        )
        report_rows.append(
            {
                "filename": item.filename,
                "source_format": parsed.source_format,
                "encoding": parsed.encoding,
                "total_cues": report_before.total_cues,
                "score_before": report_before.score,
                "score_after": report_after.score,
                "issue_count_before": report_before.issue_count,
                "issue_counts_before": report_before.issue_counts,
                "issues_before": [i.to_dict() for i in report_before.issues],
            }
        )

    avg_before = round(sum(r["score_before"] for r in results) / len(results), 2)
    avg_after = round(sum(r["score_after"] for r in results) / len(results), 2)
    return {
        "processed_files": len(results),
        "avg_score_before": avg_before,
        "avg_score_after": avg_after,
        "markdown_report": render_batch_markdown_report(report_rows),
        "files": results,
    }
