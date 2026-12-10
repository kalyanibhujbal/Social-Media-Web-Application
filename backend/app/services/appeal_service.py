import asyncio
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import HTTPException, status

try:
    from pymongo import ReturnDocument
except ImportError:  # pragma: no cover - pymongo ships with motor
    ReturnDocument = None

from app.core.database import db_manager
from app.services.audit_logger import audit_logger
from app.services.notifications import content_notification_section, create_notification

_APPEAL_CONTENT_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}
_APPEAL_RESOLVE_LOCKS: dict[str, asyncio.Lock] = {}


def _bounded_lock(store: dict, key: Any) -> asyncio.Lock:
    if len(store) > 1024:
        for existing_key, lock in list(store.items()):
            if not lock.locked():
                store.pop(existing_key, None)
            if len(store) <= 512:
                break
    return store.setdefault(key, asyncio.Lock())


def clean_appeal_text(raw: Optional[str]) -> str:
    if not raw or not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", raw)
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_idempotency_key(raw_key: Optional[str]) -> Optional[str]:
    if raw_key is None or not isinstance(raw_key, str):
        return None
    cleaned = raw_key.strip()
    if not cleaned or len(cleaned) > 128 or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Idempotency-Key header.",
        )
    return cleaned


def _fingerprint(kind: str, payload: dict) -> str:
    encoded = json.dumps({"kind": kind, "payload": payload}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def blocking_decision_key(item: dict) -> str:
    human_decision = item.get("human_decision")
    if isinstance(human_decision, dict) and human_decision.get("decision") == "BLOCKED":
        if human_decision.get("decision_id"):
            return str(human_decision["decision_id"])
        if human_decision.get("reviewed_at"):
            return f"human:{human_decision['reviewed_at']}"
    automated_decision = item.get("automated_decision")
    if isinstance(automated_decision, dict) and automated_decision.get("decision") == "BLOCKED":
        if automated_decision.get("decision_id"):
            return str(automated_decision["decision_id"])
        if automated_decision.get("decided_at"):
            return f"auto:{automated_decision['decided_at']}"
    if item.get("updated_at") and item.get("admin_reviewed"):
        return f"reviewed:{item['updated_at']}"
    return f"initial:{item.get('created_at', 'legacy')}"


def is_legacy_appealed_item(item: dict) -> bool:
    if item.get("moderation_status") != "FLAGGED_FOR_REVIEW":
        return False
    if item.get("appeal_status") in {"PENDING", "ACCEPTED", "REJECTED"}:
        return False
    human_decision = item.get("human_decision")
    has_prior_block = isinstance(human_decision, dict) and human_decision.get("decision") == "BLOCKED"
    return bool(item.get("appeal_requested_at") or has_prior_block)


def to_public_appeal_summary(appeal_doc: dict) -> dict:
    return {
        "id": appeal_doc["id"],
        "status": appeal_doc["status"],
        "appeal_reason": appeal_doc.get("appeal_reason"),
        "submitted_at": appeal_doc.get("submitted_at") or appeal_doc.get("created_at"),
        "original_decision": appeal_doc.get("original_decision"),
        "original_rejection_reason": appeal_doc.get("original_rejection_reason"),
        "resolution_reason": appeal_doc.get("resolution_reason"),
        "resolved_at": appeal_doc.get("resolved_at"),
        "resolver_role": appeal_doc.get("resolver_role"),
        "is_legacy_appeal": bool(appeal_doc.get("is_legacy_appeal", False)),
    }


def _collection_for_type(content_type: Literal["post", "comment"]) -> str:
    return "posts" if content_type == "post" else "comments"


async def _find_content(content_type: Literal["post", "comment"], content_id: str) -> Optional[dict]:
    coll = _collection_for_type(content_type)
    if db_manager.use_mongo and db_manager.db is not None:
        return await db_manager.db[coll].find_one({"id": content_id})
    return next((row for row in db_manager._collections.get(coll, []) if row.get("id") == content_id), None)


async def _find_appeal_by_id(appeal_id: str) -> Optional[dict]:
    if db_manager.use_mongo and db_manager.db is not None:
        return await db_manager.db["appeals"].find_one({"id": appeal_id})
    return next((row for row in db_manager._collections.get("appeals", []) if row.get("id") == appeal_id), None)


async def _find_appeal_by_idempotency(
    user_id: str,
    content_type: Literal["post", "comment"],
    content_id: str,
    key: str,
) -> Optional[dict]:
    if db_manager.use_mongo and db_manager.db is not None:
        return await db_manager.db["appeals"].find_one({
            "user_id": user_id,
            "content_type": content_type,
            "content_id": content_id,
            "idempotency_key": key,
        })
    return next(
        (
            row for row in db_manager._collections.get("appeals", [])
            if row.get("user_id") == user_id
            and row.get("content_type") == content_type
            and row.get("content_id") == content_id
            and row.get("idempotency_key") == key
        ),
        None,
    )


async def _sync_moderation_log(
    content_type: Literal["post", "comment"],
    content_id: str,
    update_fields: Dict[str, Any],
) -> None:
    if content_type == "post":
        mongo_query = {"$or": [{"post_id": content_id}, {"content_id": content_id, "content_type": "post"}]}
    else:
        mongo_query = {"content_id": content_id, "content_type": "comment"}

    if db_manager.use_mongo and db_manager.db is not None:
        await db_manager.db["moderation_logs"].update_one(mongo_query, {"$set": update_fields})
        return

    for log in db_manager._collections.get("moderation_logs", []):
        matches = (
            (log.get("post_id") == content_id or (log.get("content_id") == content_id and log.get("content_type", "post") == "post"))
            if content_type == "post"
            else (log.get("content_id") == content_id and log.get("content_type") == "comment")
        )
        if matches:
            log.update(update_fields)
            break


def _sanitize_history_row(log: dict) -> dict:
    hr = log.get("human_review") or {}
    ad = log.get("automated_decision") or {}
    ar = log.get("appeal_resolution") or {}
    return {
        "content_id": log.get("content_id", log.get("post_id")),
        "content_type": log.get("content_type", "post"),
        "ai_label": log.get("ai_label"),
        "confidence": log.get("confidence"),
        "recommendation": log.get("recommendation"),
        "action_taken": log.get("action_taken"),
        "decision_source": log.get("decision_source"),
        "automated_decision": (
            {
                "decision": ad.get("decision"),
                "decision_source": ad.get("decision_source", "AUTOMATIC"),
                "predicted_class": ad.get("predicted_class"),
                "confidence": ad.get("confidence"),
                "reason": ad.get("reason"),
                "decided_at": ad.get("decided_at"),
            }
            if ad else None
        ),
        "timestamp": log.get("timestamp"),
        "appeal_requested_at": log.get("appeal_requested_at"),
        "appeal_status": log.get("appeal_status"),
        "human_review": (
            {
                "reviewer_role": hr.get("reviewer_role"),
                "decision": hr.get("decision"),
                "review_action": hr.get("review_action"),
                "rejection_reason": hr.get("rejection_reason"),
                "reviewed_at": hr.get("reviewed_at"),
            }
            if hr else None
        ),
        "appeal_resolution": (
            {
                "appeal_id": ar.get("appeal_id"),
                "decision": ar.get("decision"),
                "resolution_reason": ar.get("resolution_reason"),
                "resolved_at": ar.get("resolved_at"),
                "reviewer_role": ar.get("reviewer_role"),
            }
            if ar else None
        ),
    }


async def _moderation_history_for_content(content_type: Literal["post", "comment"], content_id: str) -> List[dict]:
    if db_manager.use_mongo and db_manager.db is not None:
        if content_type == "post":
            query = {"$or": [{"post_id": content_id}, {"content_id": content_id}]}
        else:
            query = {"content_id": content_id, "content_type": "comment"}
        rows = await db_manager.db["moderation_logs"].find(query).sort("timestamp", -1).to_list(length=20)
    else:
        rows = [
            row for row in db_manager._collections.get("moderation_logs", [])
            if (
                (row.get("post_id") == content_id or row.get("content_id") == content_id)
                if content_type == "post"
                else (row.get("content_id") == content_id and row.get("content_type") == "comment")
            )
        ]
        rows = sorted(rows, key=lambda r: r.get("timestamp", ""), reverse=True)[:20]
    return [_sanitize_history_row(row) for row in rows]


async def submit_content_appeal(
    content_type: Literal["post", "comment"],
    content_id: str,
    current_user: dict,
    raw_reason: str,
    raw_idempotency_key: Optional[str] = None,
) -> dict:
    cleaned_reason = clean_appeal_text(raw_reason)
    if len(cleaned_reason) < 5 or len(cleaned_reason) > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a clear appeal reason between 5 and 500 characters.",
        )

    idem_key = normalize_idempotency_key(raw_idempotency_key)
    lock = _bounded_lock(_APPEAL_CONTENT_LOCKS, (content_type, content_id))

    async with lock:
        if idem_key is not None:
            existing_idem = await _find_appeal_by_idempotency(current_user["id"], content_type, content_id, idem_key)
            if existing_idem is not None:
                fp = _fingerprint("APPEAL_SUBMIT", {"content_type": content_type, "content_id": content_id, "reason": cleaned_reason})
                if existing_idem.get("idempotency_fingerprint") != fp:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Idempotency-Key has already been used for a different appeal submission.",
                    )
                item = await _find_content(content_type, content_id)
                if item:
                    return item

        item = await _find_content(content_type, content_id)
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"{content_type.title()} not found.",
            )

        if item.get("author_id") != current_user["id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You can only appeal moderation on your own {content_type}s.",
            )

        if is_legacy_appealed_item(item) or item.get("appeal_status") == "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"An appeal for this {content_type} is already pending human review.",
            )

        current_status = item.get("moderation_status")
        if current_status != "BLOCKED":
            if current_status == "APPROVED":
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Approved content does not require an appeal.")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This content is already pending initial human review.")

        block_key = blocking_decision_key(item)
        if block_key in (item.get("appealed_decision_keys") or []):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This moderation decision has already been appealed.",
            )

        # Double-check appeals collection for any existing pending/resolved appeal on this blocking decision
        if db_manager.use_mongo and db_manager.db is not None:
            existing_for_decision = await db_manager.db["appeals"].find_one({
                "content_type": content_type,
                "content_id": content_id,
                "$or": [{"status": "PENDING"}, {"blocking_decision_key": block_key}],
            })
        else:
            existing_for_decision = next(
                (
                    a for a in db_manager._collections.get("appeals", [])
                    if a.get("content_type") == content_type
                    and a.get("content_id") == content_id
                    and (a.get("status") == "PENDING" or a.get("blocking_decision_key") == block_key)
                ),
                None,
            )
        if existing_for_decision is not None:
            if existing_for_decision.get("status") == "PENDING":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"An appeal for this {content_type} is already pending human review.",
                )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This moderation decision has already been appealed and resolved.",
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        appeal_id = str(uuid.uuid4())
        human_decision = item.get("human_decision") if isinstance(item.get("human_decision"), dict) else {}
        automated_decision = item.get("automated_decision") if isinstance(item.get("automated_decision"), dict) else {}
        is_human_block = human_decision.get("decision") == "BLOCKED"
        original_rejection_reason = (
            item.get("rejection_reason")
            or (human_decision.get("rejection_reason") if is_human_block else None)
            or automated_decision.get("reason")
        )
        appeal_doc = {
            "id": appeal_id,
            "content_id": content_id,
            "content_type": content_type,
            "user_id": current_user["id"],
            "appeal_reason": cleaned_reason,
            "submitted_at": now_iso,
            "created_at": now_iso,
            "status": "PENDING",
            "blocking_decision_key": block_key,
            "original_decision": (
                human_decision.get("decision")
                if is_human_block
                else (automated_decision.get("decision") or current_status)
            ),
            "original_review_action": (
                human_decision.get("review_action")
                if is_human_block
                else ("AUTOMATIC_BLOCK" if automated_decision.get("decision") == "BLOCKED" or item.get("decision_source") == "AUTOMATIC" else None)
            ),
            "original_reviewer_role": (
                human_decision.get("reviewer_role")
                if is_human_block
                else ("AUTOMATIC_SYSTEM" if automated_decision.get("decision") == "BLOCKED" or item.get("decision_source") == "AUTOMATIC" else None)
            ),
            "original_reviewed_at": (
                human_decision.get("reviewed_at")
                if is_human_block
                else (automated_decision.get("decided_at") or item.get("created_at"))
            ),
            "original_rejection_reason": original_rejection_reason,
            "resolution_reason": None,
            "resolved_at": None,
            "resolved_by_id": None,
            "resolver_role": None,
            "is_legacy_appeal": False,
        }
        if idem_key is not None:
            appeal_doc["idempotency_key"] = idem_key
            appeal_doc["idempotency_fingerprint"] = _fingerprint(
                "APPEAL_SUBMIT",
                {"content_type": content_type, "content_id": content_id, "reason": cleaned_reason},
            )

        summary = to_public_appeal_summary(appeal_doc)
        coll = _collection_for_type(content_type)
        content_updates = {
            "appeal_status": "PENDING",
            "active_appeal_id": appeal_id,
            "appeal": summary,
            "appeal_requested_at": now_iso,
            "updated_at": now_iso,
        }

        prev_snapshot = {
            "appeal_status": item.get("appeal_status"),
            "active_appeal_id": item.get("active_appeal_id"),
            "appeal": item.get("appeal"),
            "appeal_requested_at": item.get("appeal_requested_at"),
            "updated_at": item.get("updated_at"),
        }

        if db_manager.use_mongo and db_manager.db is not None:
            updated_doc = await db_manager.db[coll].find_one_and_update(
                {
                    "id": content_id,
                    "author_id": current_user["id"],
                    "moderation_status": "BLOCKED",
                    "appeal_status": {"$ne": "PENDING"},
                    "appealed_decision_keys": {"$ne": block_key},
                },
                {"$set": content_updates},
                return_document=ReturnDocument.AFTER if ReturnDocument is not None else True,
            )
            if not updated_doc:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This content cannot accept a duplicate appeal right now.",
                )
            try:
                await db_manager.db["appeals"].insert_one(appeal_doc)
            except Exception as exc:
                await db_manager.db[coll].update_one(
                    {"id": content_id, "active_appeal_id": appeal_id},
                    {"$set": prev_snapshot},
                )
                if "duplicate key" in str(exc).lower() or "E11000" in str(exc):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"An appeal for this {content_type} is already pending human review.",
                    ) from None
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Appeal could not be saved. Please try again.",
                ) from None
            item = updated_doc
        else:
            item.update(content_updates)
            db_manager._collections["appeals"].append(appeal_doc)

        await _sync_moderation_log(
            content_type,
            content_id,
            {
                "appeal_status": "PENDING",
                "appeal_id": appeal_id,
                "appeal_requested_at": now_iso,
            },
        )

        await audit_logger.log_event(
            actor_id=current_user["id"],
            actor_role=current_user.get("role", "USER"),
            event_type="USER_MODERATION_APPEAL",
            resource_id=content_id,
            details=f"User submitted a moderation appeal for {content_type} ({appeal_id}).",
        )
        return item


async def _hydrate_admin_appeal(appeal_doc: dict, item: Optional[dict]) -> Optional[dict]:
    if not item:
        return None
    content_type = appeal_doc["content_type"]
    content_id = appeal_doc["content_id"]
    human_decision = item.get("human_decision") if isinstance(item.get("human_decision"), dict) else {}
    history = await _moderation_history_for_content(content_type, content_id)
    return {
        "id": appeal_doc["id"],
        "content_id": content_id,
        "content_type": content_type,
        "content": item.get("content") or "",
        "content_moderation_status": item.get("moderation_status", "UNKNOWN"),
        "ai_prediction": item.get("ai_prediction"),
        "moderation_recommendation": item.get("moderation_recommendation"),
        "original_decision": appeal_doc.get("original_decision") or human_decision.get("decision") or item.get("moderation_status"),
        "original_review_action": appeal_doc.get("original_review_action") or human_decision.get("review_action"),
        "original_reviewer_role": appeal_doc.get("original_reviewer_role") or human_decision.get("reviewer_role"),
        "original_reviewed_at": appeal_doc.get("original_reviewed_at") or human_decision.get("reviewed_at"),
        "original_rejection_reason": appeal_doc.get("original_rejection_reason") or item.get("rejection_reason") or human_decision.get("rejection_reason"),
        "appeal_reason": appeal_doc.get("appeal_reason"),
        "submitted_at": appeal_doc.get("submitted_at") or appeal_doc.get("created_at") or "",
        "status": appeal_doc["status"],
        "resolution_reason": appeal_doc.get("resolution_reason"),
        "resolved_at": appeal_doc.get("resolved_at"),
        "resolver_role": appeal_doc.get("resolver_role"),
        "is_legacy_appeal": bool(appeal_doc.get("is_legacy_appeal", False)),
        "moderation_history": history,
    }


async def list_admin_appeals(
    status_filter: str = "PENDING",
    content_type_filter: str = "all",
) -> List[dict]:
    normalized_status = (status_filter or "PENDING").strip().upper()
    if normalized_status not in {"PENDING", "ACCEPTED", "REJECTED", "ALL"}:
        raise HTTPException(status_code=400, detail="Status filter must be PENDING, ACCEPTED, REJECTED, or ALL.")
    normalized_type = (content_type_filter or "all").strip().lower()
    if normalized_type not in {"all", "post", "comment"}:
        raise HTTPException(status_code=400, detail="Content type filter must be all, post, or comment.")

    if db_manager.use_mongo and db_manager.db is not None:
        query: Dict[str, Any] = {}
        if normalized_status != "ALL":
            query["status"] = normalized_status
        if normalized_type != "all":
            query["content_type"] = normalized_type
        appeals = await db_manager.db["appeals"].find(query).sort("submitted_at", -1).to_list(length=200)
    else:
        appeals = [
            row for row in db_manager._collections.get("appeals", [])
            if (normalized_status == "ALL" or row.get("status") == normalized_status)
            and (normalized_type == "all" or row.get("content_type") == normalized_type)
        ]
        appeals = sorted(appeals, key=lambda r: r.get("submitted_at", r.get("created_at", "")), reverse=True)[:200]

    hydrated: List[dict] = []
    seen_pending_keys = {
        (row.get("content_type"), row.get("content_id"))
        for row in appeals
        if row.get("status") == "PENDING"
    }

    for row in appeals:
        item = await _find_content(row["content_type"], row["content_id"])
        entry = await _hydrate_admin_appeal(row, item)
        if entry:
            hydrated.append(entry)

    # Conservatively include legacy appealed records (FLAGGED_FOR_REVIEW with prior BLOCKED or appeal_requested_at)
    if normalized_status in {"PENDING", "ALL"}:
        types_to_scan: tuple[Literal["post", "comment"], ...] = (
            ("post", "comment") if normalized_type == "all" else (normalized_type,)  # type: ignore[assignment]
        )
        for ctype in types_to_scan:
            coll = _collection_for_type(ctype)
            if db_manager.use_mongo and db_manager.db is not None:
                candidates = await db_manager.db[coll].find({
                    "moderation_status": "FLAGGED_FOR_REVIEW",
                    "appeal_status": {"$nin": ["PENDING", "ACCEPTED", "REJECTED"]},
                    "$or": [
                        {"appeal_requested_at": {"$exists": True, "$ne": None}},
                        {"human_decision.decision": "BLOCKED"},
                    ],
                }).to_list(length=100)
            else:
                candidates = [
                    row for row in db_manager._collections.get(coll, [])
                    if is_legacy_appealed_item(row)
                ]
            for item in candidates:
                if (ctype, item["id"]) in seen_pending_keys:
                    continue
                human_decision = item.get("human_decision") if isinstance(item.get("human_decision"), dict) else {}
                synthetic = {
                    "id": f"legacy:{ctype}:{item['id']}",
                    "content_id": item["id"],
                    "content_type": ctype,
                    "appeal_reason": None,
                    "submitted_at": item.get("appeal_requested_at") or item.get("updated_at") or item.get("created_at") or "",
                    "status": "PENDING",
                    "original_decision": human_decision.get("decision") or "BLOCKED",
                    "original_review_action": human_decision.get("review_action"),
                    "original_reviewer_role": human_decision.get("reviewer_role"),
                    "original_reviewed_at": human_decision.get("reviewed_at"),
                    "original_rejection_reason": item.get("rejection_reason") or human_decision.get("rejection_reason"),
                    "is_legacy_appeal": True,
                }
                entry = await _hydrate_admin_appeal(synthetic, item)
                if entry:
                    hydrated.append(entry)

    hydrated.sort(key=lambda r: r.get("submitted_at", ""), reverse=True)
    return hydrated


async def resolve_content_appeal(
    appeal_id: str,
    raw_action: str,
    confirm_action: bool,
    raw_decision_reason: Optional[str],
    admin: dict,
    raw_idempotency_key: Optional[str] = None,
) -> dict:
    action_upper = (raw_action or "").strip().upper()
    action_map = {
        "ACCEPT": "ACCEPTED",
        "ACCEPTED": "ACCEPTED",
        "REJECT": "REJECTED",
        "REJECTED": "REJECTED",
    }
    target_status = action_map.get(action_upper)
    if not target_status:
        raise HTTPException(status_code=400, detail="Appeal resolution action must be ACCEPT or REJECT.")
    if not confirm_action:
        raise HTTPException(status_code=400, detail="Confirm this appeal decision before applying it.")

    cleaned_reason = clean_appeal_text(raw_decision_reason)
    if len(cleaned_reason) < 5 or len(cleaned_reason) > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A clear decision reason (5 to 500 characters) is required when resolving an appeal.",
        )

    idem_key = normalize_idempotency_key(raw_idempotency_key)
    lock = _bounded_lock(_APPEAL_RESOLVE_LOCKS, appeal_id)

    async with lock:
        is_legacy = appeal_id.startswith("legacy:")
        now_iso = datetime.now(timezone.utc).isoformat()
        admin_role = admin.get("role", "ADMIN")

        if is_legacy:
            parts = appeal_id.split(":", 2)
            if len(parts) != 3 or parts[1] not in {"post", "comment"} or not parts[2]:
                raise HTTPException(status_code=404, detail="Appeal not found.")
            content_type: Literal["post", "comment"] = parts[1]  # type: ignore[assignment]
            content_id = parts[2]
            existing_legacy_appeal = await _find_appeal_by_id(appeal_id)
            if existing_legacy_appeal is not None:
                if (
                    idem_key
                    and existing_legacy_appeal.get("resolve_idempotency_key") == idem_key
                    and existing_legacy_appeal.get("resolve_idempotency_fingerprint") == _fingerprint("APPEAL_RESOLVE", {"appeal_id": appeal_id, "action": target_status, "reason": cleaned_reason})
                ):
                    item = await _find_content(content_type, content_id)
                    hydrated = await _hydrate_admin_appeal(existing_legacy_appeal, item)
                    if hydrated:
                        return hydrated
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This appeal has already been resolved.")

            item = await _find_content(content_type, content_id)
            if not item:
                raise HTTPException(status_code=404, detail="Appealed content not found.")
            if not is_legacy_appealed_item(item):
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This appeal has already been resolved.")

            human_decision = item.get("human_decision") if isinstance(item.get("human_decision"), dict) else {}
            appeal_doc = {
                "id": appeal_id,
                "content_id": content_id,
                "content_type": content_type,
                "user_id": item.get("author_id"),
                "appeal_reason": None,
                "submitted_at": item.get("appeal_requested_at") or item.get("updated_at") or item.get("created_at") or now_iso,
                "created_at": item.get("appeal_requested_at") or now_iso,
                "status": "PENDING",
                "blocking_decision_key": blocking_decision_key(item),
                "original_decision": human_decision.get("decision") or "BLOCKED",
                "original_review_action": human_decision.get("review_action"),
                "original_reviewer_role": human_decision.get("reviewer_role"),
                "original_reviewed_at": human_decision.get("reviewed_at"),
                "original_rejection_reason": item.get("rejection_reason") or human_decision.get("rejection_reason"),
                "resolution_reason": None,
                "resolved_at": None,
                "resolved_by_id": None,
                "resolver_role": None,
                "is_legacy_appeal": True,
            }
        else:
            existing_appeal = await _find_appeal_by_id(appeal_id)
            if not existing_appeal:
                raise HTTPException(status_code=404, detail="Appeal not found.")
            if existing_appeal.get("status") != "PENDING":
                if (
                    idem_key
                    and existing_appeal.get("resolve_idempotency_key") == idem_key
                    and existing_appeal.get("resolve_idempotency_fingerprint") == _fingerprint("APPEAL_RESOLVE", {"appeal_id": appeal_id, "action": target_status, "reason": cleaned_reason})
                ):
                    item = await _find_content(existing_appeal["content_type"], existing_appeal["content_id"])
                    hydrated = await _hydrate_admin_appeal(existing_appeal, item)
                    if hydrated:
                        return hydrated
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This appeal has already been resolved.",
                )
            appeal_doc = existing_appeal
            content_type = appeal_doc["content_type"]
            content_id = appeal_doc["content_id"]
            item = await _find_content(content_type, content_id)
            if not item:
                raise HTTPException(status_code=404, detail="Appealed content not found.")

        # Comment publication safety check when accepting a comment appeal
        parent_post = None
        if content_type == "comment":
            parent_post = await _find_content("post", item.get("post_id", ""))
            if target_status == "ACCEPTED" and not parent_post:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="The parent post no longer exists; this comment cannot be published.",
                )

        resolve_fields: Dict[str, Any] = {
            "status": target_status,
            "resolution_reason": cleaned_reason,
            "resolved_at": now_iso,
            "resolved_by_id": admin["id"],
            "resolver_role": admin_role,
        }
        if idem_key is not None:
            resolve_fields["resolve_idempotency_key"] = idem_key
            resolve_fields["resolve_idempotency_fingerprint"] = _fingerprint(
                "APPEAL_RESOLVE",
                {"appeal_id": appeal_id, "action": target_status, "reason": cleaned_reason},
            )

        # Atomically claim & resolve the PENDING appeal
        if db_manager.use_mongo and db_manager.db is not None:
            if is_legacy:
                doc_to_insert = {**appeal_doc, **resolve_fields}
                try:
                    await db_manager.db["appeals"].insert_one(doc_to_insert)
                    resolved_appeal = doc_to_insert
                except Exception as exc:
                    if "duplicate key" in str(exc).lower() or "E11000" in str(exc):
                        raise HTTPException(status_code=409, detail="This appeal has already been resolved.") from None
                    raise
            else:
                resolved_appeal = await db_manager.db["appeals"].find_one_and_update(
                    {"id": appeal_id, "status": "PENDING"},
                    {"$set": resolve_fields},
                    return_document=ReturnDocument.AFTER if ReturnDocument is not None else True,
                )
                if not resolved_appeal:
                    raise HTTPException(status_code=409, detail="This appeal has already been resolved.")
        else:
            if is_legacy:
                resolved_appeal = {**appeal_doc, **resolve_fields}
                db_manager._collections["appeals"].append(resolved_appeal)
            else:
                if appeal_doc.get("status") != "PENDING":
                    raise HTTPException(status_code=409, detail="This appeal has already been resolved.")
                appeal_doc.update(resolve_fields)
                resolved_appeal = appeal_doc

        summary = to_public_appeal_summary(resolved_appeal)
        new_mod_status = "APPROVED" if target_status == "ACCEPTED" else "BLOCKED"
        block_key = resolved_appeal.get("blocking_decision_key") or blocking_decision_key(item)
        existing_keys = list(item.get("appealed_decision_keys") or [])
        if block_key not in existing_keys:
            existing_keys.append(block_key)

        content_updates: Dict[str, Any] = {
            "moderation_status": new_mod_status,
            "admin_reviewed": True,
            "appeal_status": target_status,
            "active_appeal_id": resolved_appeal["id"],
            "appeal": summary,
            "appealed_decision_keys": existing_keys,
            "updated_at": now_iso,
        }
        if target_status == "ACCEPTED":
            content_updates["moderation_explanation"] = f"Appeal accepted by moderator: {cleaned_reason}"
            content_updates["decision_source"] = "HUMAN_APPEAL"
        else:
            content_updates["decision_source"] = "HUMAN_APPEAL"
            # Preserve existing rejection explanation/reason cleanly on rejected appeals
            if not item.get("rejection_reason") and resolved_appeal.get("original_rejection_reason"):
                content_updates["rejection_reason"] = resolved_appeal["original_rejection_reason"]

        coll = _collection_for_type(content_type)
        try:
            if db_manager.use_mongo and db_manager.db is not None:
                await db_manager.db[coll].update_one({"id": content_id}, {"$set": content_updates})
            item.update(content_updates)

            await _sync_moderation_log(
                content_type,
                content_id,
                {
                    "action_taken": new_mod_status,
                    "appeal_status": target_status,
                    "appeal_resolution": {
                        "appeal_id": resolved_appeal["id"],
                        "decision": target_status,
                        "resolution_reason": cleaned_reason,
                        "resolved_at": now_iso,
                        "reviewer_role": admin_role,
                        "reviewed_by": admin["id"],
                    },
                },
            )
        except Exception:
            if db_manager.use_mongo and db_manager.db is not None:
                if is_legacy:
                    await db_manager.db["appeals"].delete_one({"id": appeal_id})
                else:
                    await db_manager.db["appeals"].update_one(
                        {"id": appeal_id, "status": target_status},
                        {"$set": {
                            "status": "PENDING",
                            "resolution_reason": None,
                            "resolved_at": None,
                            "resolved_by_id": None,
                            "resolver_role": None,
                        }},
                    )
            elif not is_legacy:
                appeal_doc.update({
                    "status": "PENDING",
                    "resolution_reason": None,
                    "resolved_at": None,
                    "resolved_by_id": None,
                    "resolver_role": None,
                })
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to apply appeal resolution consistently. Please retry.",
            ) from None

        owner_id = resolved_appeal.get("user_id") or item.get("author_id")
        notif_section = (
            content_notification_section(item.get("content_type"))
            if content_type == "post"
            else content_notification_section((parent_post or {}).get("content_type"))
        )
        if owner_id:
            await create_notification(
                recipient_id=owner_id,
                kind=f"APPEAL_{target_status}",
                resource_type=content_type,
                resource_id=content_id,
                deduplicate=True,
                section=notif_section,
                appeal_id=resolved_appeal["id"],
                appeal_status=target_status,
                decision_reason=cleaned_reason,
            )

        await audit_logger.log_event(
            actor_id=admin["id"],
            actor_role=admin_role,
            event_type=f"ADMIN_APPEAL_{target_status}",
            resource_id=resolved_appeal["id"],
            details=f"Moderator {target_status.lower()} {content_type} appeal for content {content_id}.",
        )

        hydrated = await _hydrate_admin_appeal(resolved_appeal, item)
        assert hydrated is not None
        return hydrated
