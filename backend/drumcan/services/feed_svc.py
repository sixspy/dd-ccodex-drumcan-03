"""投喂与预览的入口。预览不落库，投喂才写册或写匣。"""

from __future__ import annotations

from drumcan.services.decode_svc import judge
from drumcan.services.guard_svc import EsiRefusal, bump_retry, commit_folio
from drumcan.services.scrap_svc import write_scrap


def _slim(report: dict, keep_stream: bool) -> dict:
    data = dict(report)
    wire = dict(data.get("wire") or {}) if data.get("wire") else None
    if wire is not None and not keep_stream:
        wire.pop("dynamic_stuffed", None)
        wire.pop("fields", None)
    data["wire"] = wire
    if not keep_stream:
        data.pop("cut_watch", None)
    return data


def ingest(conn, body: dict, operator_name: str, persist: bool) -> dict:
    report = judge(conn, body)
    if not persist:
        return {
            "ok": True,
            "disposition": "preview",
            "would": report["disposition"],
            "persisted": False,
            "folio_id": None,
            "scrap_id": None,
            "report": _slim(report, True),
        }
    if report["disposition"] == "retry":
        bumped = bump_retry(conn, int(report["retry_folio_id"]))
        return {
            "ok": True,
            "disposition": "retry",
            "would": "retry",
            "persisted": True,
            "folio_id": bumped["folio_id"],
            "scrap_id": None,
            "retry_count": bumped["retry_count"],
            "received_ms": bumped["received_ms"],
            "report": _slim(report, False),
        }
    if report["disposition"] != "folio":
        scrap_id = write_scrap(conn, report, operator_name)
        return {
            "ok": True,
            "disposition": "scrap",
            "would": "scrap",
            "persisted": True,
            "folio_id": None,
            "scrap_id": scrap_id,
            "report": _slim(report, False),
        }
    try:
        folio_id = commit_folio(conn, report, operator_name)
    except EsiRefusal as refusal:
        # 乙路径：写入口最后一道闸拦下故障帧，补可读拒写原因后整笔进废帧匣。
        # 此刻正式册尚未开出任何册页（事务未开启），正式册保持零增。
        existing = {item.get("code") for item in report.get("reasons") or []}
        if refusal.code not in existing:
            report.setdefault("reasons", []).append(refusal.reason)
        report["disposition"] = "scrap"
        report["clean"] = False
        scrap_id = write_scrap(conn, report, operator_name)
        return {
            "ok": True,
            "disposition": "scrap",
            "would": "scrap",
            "persisted": True,
            "folio_id": None,
            "scrap_id": scrap_id,
            "guarded": "esi",
            "report": _slim(report, False),
        }
    return {
        "ok": True,
        "disposition": "folio",
        "would": "folio",
        "persisted": True,
        "folio_id": folio_id,
        "scrap_id": None,
        "report": _slim(report, False),
    }
