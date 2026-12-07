"""Apify Actor + MCP entrypoint for SubSync Audit with Pay-Per-Event (PPE) billing."""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import socket
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

# Ensure bundled subsync_core is importable both in Apify cloud container and local workspace
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from subsync_core import (  # noqa: E402
    audit_subtitles,
    export_markdown_transcript,
    fix_cues,
    parse_subtitles,
    serialize_subtitles,
)

PPE_RATES_USD = {
    "apify-actor-start": 0.001,
    "subtitle-file-processed": 0.0005,
}

_MAX_URL_BYTES = 10 * 1024 * 1024  # 10 MB per subtitle file


class _LocalBillingTracker:
    def __init__(self) -> None:
        self.events: dict[str, int] = {}

    async def charge(self, event_name: str, count: int = 1, *, actor_cls: Any = None) -> None:
        if count <= 0:
            return
        self.events[event_name] = self.events.get(event_name, 0) + count
        if actor_cls is not None and hasattr(actor_cls, "charge"):
            try:
                await actor_cls.charge(event_name=event_name, count=count)
            except Exception:
                pass

    def summary(self) -> dict[str, Any]:
        total = sum(self.events.get(k, 0) * v for k, v in PPE_RATES_USD.items())
        return {"events": dict(self.events), "total_estimated_usd": round(total, 6)}


def _validate_public_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Only http(s) URLs are allowed, got scheme {parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL missing hostname")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError(f"Blocked non-public host: {host}")

    def _check_ip(ip_str: str) -> None:
        ip_obj = ipaddress.ip_address(ip_str)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        ):
            raise ValueError(f"Blocked non-public IP address: {ip_str}")

    try:
        _check_ip(host)
    except ValueError as exc:
        if "Blocked non-public" in str(exc):
            raise
        # Hostname, not raw IP literal — resolve DNS and verify all targets are public
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for info in infos:
            _check_ip(info[4][0])
    return url


def _fetch_url_bytes(url: str, *, timeout: float = 15.0) -> bytes:
    safe_url = _validate_public_url(url)
    req = urllib.request.Request(
        safe_url,
        headers={"User-Agent": "SubSync-Audit-Actor/1.0 (+https://apify.com)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(_MAX_URL_BYTES + 1)
        if len(data) > _MAX_URL_BYTES:
            raise ValueError(f"Subtitle file exceeds maximum size of {_MAX_URL_BYTES} bytes")
        return data


def _process_single_subtitle(
    *,
    source_bytes_or_str: bytes | str,
    filename: str,
    source_label: str,
    shift_ms: int,
    speed_factor: float,
    fps_preset: str,
    fix_overlaps: bool,
    strip_tags: bool,
    wrap_lines: bool,
    drop_empty: bool,
    output_format: str,
    include_markdown_transcript: bool,
) -> dict[str, Any]:
    parsed = parse_subtitles(source_bytes_or_str, filename=filename)
    audit_before = audit_subtitles(
        parsed.cues,
        source_format=parsed.source_format,
        encoding=parsed.encoding,
        has_bom=parsed.has_bom,
        parse_warnings=parsed.warnings,
    )

    should_fix = (
        output_format != "none"
        or shift_ms != 0
        or abs(speed_factor - 1.0) > 1e-9
        or bool(fps_preset)
        or fix_overlaps
        or strip_tags
        or wrap_lines
        or drop_empty
    )

    fixed_content: str | None = None
    audit_after_dict: dict[str, Any] | None = None
    fix_changes: dict[str, Any] | None = None
    score_after: float | None = None
    issue_count_after: int | None = None
    cues_for_md = parsed.cues

    if should_fix:
        fixed_cues, fix_changes = fix_cues(
            parsed.cues,
            shift_ms=shift_ms,
            speed_factor=speed_factor,
            fps_preset=fps_preset or None,
            fix_overlaps=fix_overlaps,
            strip_tags=strip_tags,
            wrap_lines=wrap_lines,
            drop_empty=drop_empty,
        )
        cues_for_md = fixed_cues
        audit_after = audit_subtitles(
            fixed_cues,
            source_format=output_format if output_format != "none" else parsed.source_format,
            encoding="utf-8",
            has_bom=False,
        )
        audit_after_dict = audit_after.to_dict()
        score_after = audit_after.score
        issue_count_after = audit_after.issue_count

        stem = Path(filename).stem or "SubSync Export"
        if output_format in {"srt", "vtt", "ass"}:
            fixed_content = serialize_subtitles(fixed_cues, output_format, title=stem)
        elif output_format == "md":
            fixed_content = export_markdown_transcript(fixed_cues, title=stem)

    item: dict[str, Any] = {
        "filename": filename,
        "source": source_label,
        "status": "ok",
        "source_format": parsed.source_format,
        "encoding": parsed.encoding,
        "has_bom": parsed.has_bom,
        "score_before": audit_before.score,
        "score_after": score_after,
        "issue_count_before": audit_before.issue_count,
        "issue_count_after": issue_count_after,
        "audit_before": audit_before.to_dict(),
        "audit_after": audit_after_dict,
        "fix_changes": fix_changes,
        "output_format": output_format,
        "fixed_content": fixed_content,
    }
    if include_markdown_transcript:
        item["markdown_transcript"] = export_markdown_transcript(
            cues_for_md, title=Path(filename).stem or "Subtitle Transcript"
        )
    return item


async def process_input(
    actor_input: dict[str, Any], *, actor_cls: Any = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    billing = _LocalBillingTracker()
    await billing.charge("apify-actor-start", 1, actor_cls=actor_cls)

    urls = [str(u).strip() for u in (actor_input.get("urls") or []) if str(u).strip()]
    inline_subs = actor_input.get("inlineSubtitles") or []
    shift_ms = int(actor_input.get("shiftMs") or 0)
    speed_factor = float(actor_input.get("speedFactor") or 1.0)
    fps_preset = str(actor_input.get("fpsPreset") or "").strip()
    fix_overlaps = bool(actor_input.get("fixOverlaps", True))
    strip_tags = bool(actor_input.get("stripTags", False))
    wrap_lines = bool(actor_input.get("wrapLines", False))
    drop_empty = bool(actor_input.get("dropEmpty", False))
    output_format = str(actor_input.get("outputFormat") or "srt").lower().strip()
    include_md = bool(actor_input.get("includeMarkdownTranscript", False))

    results: list[dict[str, Any]] = []

    for url in urls:
        fname = Path(urllib.parse.urlparse(url).path).name or "remote.srt"
        try:
            raw_bytes = _fetch_url_bytes(url)
            item = _process_single_subtitle(
                source_bytes_or_str=raw_bytes,
                filename=fname,
                source_label=url,
                shift_ms=shift_ms,
                speed_factor=speed_factor,
                fps_preset=fps_preset,
                fix_overlaps=fix_overlaps,
                strip_tags=strip_tags,
                wrap_lines=wrap_lines,
                drop_empty=drop_empty,
                output_format=output_format,
                include_markdown_transcript=include_md,
            )
            await billing.charge("subtitle-file-processed", 1, actor_cls=actor_cls)
        except Exception as exc:
            item = {
                "filename": fname,
                "source": url,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        results.append(item)

    for idx, entry in enumerate(inline_subs, start=1):
        if not isinstance(entry, dict):
            continue
        fname = str(entry.get("filename") or f"inline_{idx}.srt")
        try:
            if entry.get("base64"):
                payload: bytes | str = base64.b64decode(entry["base64"])
            elif entry.get("content") is not None:
                payload = str(entry["content"])
            else:
                raise ValueError("Inline subtitle entry requires 'content' or 'base64'")
            item = _process_single_subtitle(
                source_bytes_or_str=payload,
                filename=fname,
                source_label=f"inline://{fname}",
                shift_ms=shift_ms,
                speed_factor=speed_factor,
                fps_preset=fps_preset,
                fix_overlaps=fix_overlaps,
                strip_tags=strip_tags,
                wrap_lines=wrap_lines,
                drop_empty=drop_empty,
                output_format=output_format,
                include_markdown_transcript=include_md,
            )
            await billing.charge("subtitle-file-processed", 1, actor_cls=actor_cls)
        except Exception as exc:
            item = {
                "filename": fname,
                "source": f"inline://{fname}",
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
        results.append(item)

    return results, billing.summary()


async def main() -> None:
    local_input = os.environ.get("LOCAL_INPUT_JSON")
    if local_input:
        actor_input = json.loads(local_input)
        results, billing = await process_input(actor_input)
        out_path = os.environ.get("LOCAL_OUTPUT_PATH")
        if out_path:
            Path(out_path).write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in results)
                + ("\n" if results else ""),
                encoding="utf-8",
            )
        print(json.dumps({"items": len(results), "billing": billing}, ensure_ascii=False))
        return

    from apify import Actor

    async with Actor:
        actor_input = await Actor.get_input() or {}
        results, billing = await process_input(actor_input, actor_cls=Actor)
        for item in results:
            await Actor.push_data(item)
        await Actor.set_value("BILLING_SUMMARY", billing)
