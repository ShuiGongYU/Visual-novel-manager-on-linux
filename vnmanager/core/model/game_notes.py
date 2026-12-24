from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
import uuid

_NAMESPACE_LEGACY_NOTE = uuid.UUID("7f3d9a1c-4e2b-4d8a-9c5f-1a2b3c4d5e6f")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def legacy_note_id(key: str = "") -> str:
    """为旧版单条 comment 生成稳定 ID，避免重复读取时 ID 漂移。"""
    return uuid.uuid5(_NAMESPACE_LEGACY_NOTE, f"legacy-comment:{key or ''}").hex


def format_local_note_time(iso_str: str) -> str:
    """将 UTC ISO 时间转为本地时区 'yyyy-MM-dd HH:mm' 文本。"""
    raw = str(iso_str or "").strip()
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def _normalize_note_entry(raw: Any) -> Optional[dict[str, str]]:
    if not isinstance(raw, dict):
        return None
    nid = str(raw.get("id") or "").strip() or uuid.uuid4().hex
    text = str(raw.get("text") if raw.get("text") is not None else "")
    created_at = str(raw.get("created_at") or "").strip() or utc_now_iso()
    updated_at = str(raw.get("updated_at") or "").strip() or created_at
    return {
        "id": nid,
        "text": text,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def normalize_notes(raw: Any) -> list[dict[str, str]]:
    """清洗短评列表，去重 ID 并过滤非法项。"""
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    result: list[dict[str, str]] = []
    for entry in raw:
        item = _normalize_note_entry(entry)
        if item is None or item["id"] in seen:
            continue
        seen.add(item["id"])
        result.append(item)
    return result


def sync_notes_and_comment(
    raw_notes: Any,
    raw_public_note_id: Any,
    raw_comment: Any,
    *,
    legacy_key: str = "",
    prefer_comment: bool = False,
    preserve_previous: bool = False,
) -> tuple[list[dict[str, str]], str, str]:
    """集中维护 (notes, public_note_id, comment) 三者一致性。

    规则：最多一条公开短评，comment 始终等于公开条目文本（无公开条目时为空）。
    prefer_comment=True 用于外部同步拉取等直接改写 comment 的路径；
    preserve_previous=True 时不覆盖原公开短评文本，将其保留为仅本地短评。
    """
    notes = normalize_notes(raw_notes)
    public_id = str(raw_public_note_id or "").strip()
    comment = str(raw_comment or "")

    id_index = {n["id"]: idx for idx, n in enumerate(notes)}

    # 旧数据只有 comment 无 notes 时迁移为首条公开短评（ID 稳定）
    if not notes and comment:
        now = utc_now_iso()
        migrated_id = legacy_note_id(legacy_key)
        notes = [
            {
                "id": migrated_id,
                "text": comment,
                "created_at": now,
                "updated_at": now,
            }
        ]
        return notes, migrated_id, comment

    if prefer_comment:
        if comment:
            if preserve_previous:
                if public_id in id_index and notes[id_index[public_id]]["text"] == comment:
                    return notes, public_id, comment
                # 文本相同已存在时直接切换公开标记，不重复保留
                for existing in notes:
                    if existing["text"] == comment:
                        return notes, existing["id"], comment
                now = utc_now_iso()
                new_id = uuid.uuid4().hex
                notes.append(
                    {
                        "id": new_id,
                        "text": comment,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
                return notes, new_id, comment
            if public_id in id_index:
                idx = id_index[public_id]
                if notes[idx]["text"] != comment:
                    notes[idx]["text"] = comment
                    notes[idx]["updated_at"] = utc_now_iso()
                return notes, public_id, comment
            now = utc_now_iso()
            new_id = uuid.uuid4().hex
            notes.append(
                {
                    "id": new_id,
                    "text": comment,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            return notes, new_id, comment
        # 外部将 comment 置空时仅取消公开标记，保留原短评文本在本地
        return notes, "", ""

    if public_id and public_id in id_index:
        return notes, public_id, notes[id_index[public_id]]["text"]

    return notes, "", ""


def add_note(
    notes: list[dict[str, str]],
    public_note_id: str,
    text: str,
    is_public: bool = False,
) -> tuple[bool, list[dict[str, str]], str, str]:
    clean = str(text or "").strip()
    if not clean:
        return False, list(notes), public_note_id, ""
    now = utc_now_iso()
    new_id = uuid.uuid4().hex
    next_notes = [dict(n) for n in notes]
    next_notes.append(
        {
            "id": new_id,
            "text": clean,
            "created_at": now,
            "updated_at": now,
        }
    )
    next_public = new_id if is_public else public_note_id
    return (True, *sync_notes_and_comment(next_notes, next_public, "", prefer_comment=False))


def update_note(
    notes: list[dict[str, str]],
    public_note_id: str,
    note_id: str,
    text: str,
) -> tuple[bool, list[dict[str, str]], str, str]:
    clean = str(text or "").strip()
    target = str(note_id or "").strip()
    if not clean or not target:
        return False, list(notes), public_note_id, ""
    next_notes = [dict(n) for n in notes]
    for item in next_notes:
        if item["id"] == target:
            item["text"] = clean
            item["updated_at"] = utc_now_iso()
            return (True, *sync_notes_and_comment(next_notes, public_note_id, "", prefer_comment=False))
    return False, list(notes), public_note_id, ""


def delete_note(
    notes: list[dict[str, str]],
    public_note_id: str,
    note_id: str,
) -> tuple[bool, list[dict[str, str]], str, str]:
    target = str(note_id or "").strip()
    if not target:
        return False, list(notes), public_note_id, ""
    next_notes = [dict(n) for n in notes if n["id"] != target]
    if len(next_notes) == len(notes):
        return False, list(notes), public_note_id, ""
    next_public = "" if public_note_id == target else public_note_id
    return (True, *sync_notes_and_comment(next_notes, next_public, "", prefer_comment=False))


def set_note_public(
    notes: list[dict[str, str]],
    public_note_id: str,
    note_id: str,
    is_public: bool,
) -> tuple[bool, list[dict[str, str]], str, str]:
    target = str(note_id or "").strip()
    if not target or not any(n["id"] == target for n in notes):
        return False, list(notes), public_note_id, ""
    next_notes = [dict(n) for n in notes]
    if is_public:
        next_public = target
    else:
        next_public = "" if public_note_id == target else public_note_id
    return (True, *sync_notes_and_comment(next_notes, next_public, "", prefer_comment=False))


def format_notes_for_display(
    notes: list[dict[str, str]],
    public_note_id: str,
) -> list[dict[str, Any]]:
    """按创建时间倒序输出供 QML 展示的短评列表。"""
    sorted_notes = sorted(
        notes,
        key=lambda n: str(n.get("created_at") or ""),
        reverse=True,
    )
    return [
        {
            "id": n["id"],
            "text": n["text"],
            "createdAt": format_local_note_time(n.get("created_at", "")),
            "updatedAt": format_local_note_time(n.get("updated_at", "")),
            "isPublic": n["id"] == public_note_id,
        }
        for n in sorted_notes
    ]
