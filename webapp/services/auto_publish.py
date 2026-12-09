from __future__ import annotations

import uuid
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from webapp.models.content import Post
from webapp.models.system import AppSetting, Job
from webapp.models.user import User
from webapp.services import audit, jobs
from webapp.services import posts as posts_service

SETTING_KEY = "auto_publish"
IRKUTSK = timezone(timedelta(hours=8), "UTC+8")
PUBLISH_HOUR = 8
IMAGE_MODEL = "black-forest-labs/flux-3-image-klein"
AUTO_PLATFORMS = {
    "telegram": True,
    "vk": True,
    "x": True,
    "instagram": False,
    "tiktok": False,
}
DEFAULT_STATE = {
    "enabled": False,
    "last_run_date": None,
    "last_post_id": None,
    "last_job_id": None,
    "updated_at": None,
    "updated_by": None,
}


def _now_local(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(IRKUTSK)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_state(db: Session) -> dict:
    row = db.get(AppSetting, SETTING_KEY)
    state = dict(DEFAULT_STATE)
    if row is not None and isinstance(row.value, dict):
        state.update(row.value)
    return state


def _save_state(db: Session, state: dict, actor_id: int | None = None) -> None:
    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        row = AppSetting(key=SETTING_KEY, value=state, updated_by=actor_id)
        db.add(row)
    else:
        row.value = state
        row.updated_by = actor_id
    db.flush()


def set_enabled(
    db: Session,
    enabled: bool,
    actor_id: int | None = None,
    now: datetime | None = None,
) -> dict:
    state = get_state(db)
    moment = _now_local(now)
    state["enabled"] = bool(enabled)
    state["updated_at"] = _now_iso()
    state["updated_by"] = actor_id
    if enabled:
        today = moment.date().isoformat()
        # Включили после 08:00 — сегодняшний запуск пропускаем, первая
        # автопубликация будет завтра в 08:00 по Иркутску.
        if moment.hour >= PUBLISH_HOUR and state.get("last_run_date") != today:
            state["last_run_date"] = today
    _save_state(db, state, actor_id)
    return state


def next_run_at(state: dict, now: datetime | None = None) -> datetime:
    moment = _now_local(now)
    today = moment.date()
    candidate = datetime.combine(today, time(PUBLISH_HOUR, 0), tzinfo=IRKUTSK)
    if moment >= candidate or state.get("last_run_date") == today.isoformat():
        candidate += timedelta(days=1)
    return candidate


def create_auto_post(db: Session, actor_id: int | None = None) -> Post:
    admin = db.get(User, 0)
    if admin is None:
        raise RuntimeError("Администратор ID 0 не найден")
    post = posts_service.create_draft(db, admin, "Автопубликация")
    post.platforms_enabled = dict(AUTO_PLATFORMS)
    post.image_enabled = True
    post.status = "draft"
    db.flush()
    return post


def _enqueue(
    db: Session,
    post: Post,
    actor_id: int | None,
    *,
    source: str,
    idempotency_key: str,
) -> Job:
    job = jobs.enqueue(
        db,
        "auto_publish",
        post,
        created_by=actor_id,
        payload={"model": IMAGE_MODEL, "source": source},
        idempotency_key=idempotency_key,
    )
    audit.log_action(
        db,
        "post.auto_publish_queued",
        actor_id=actor_id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"source": source, "job_id": job.id, "model": IMAGE_MODEL},
    )
    return job


def enqueue_manual(
    db: Session,
    actor_id: int | None,
    now: datetime | None = None,
) -> tuple[Post, Job]:
    post = create_auto_post(db, actor_id)
    job = _enqueue(
        db,
        post,
        actor_id,
        source="manual",
        idempotency_key=f"{post.public_id}:auto_publish:manual:{uuid.uuid4().hex}",
    )
    moment = _now_local(now)
    if moment.hour >= PUBLISH_HOUR:
        state = get_state(db)
        today = moment.date().isoformat()
        state.update(
            {
                "last_run_date": today,
                "last_post_id": post.id,
                "last_job_id": job.id,
                "updated_at": _now_iso(),
            }
        )
        _save_state(db, state, actor_id)
    return post, job


def maybe_enqueue_daily(db: Session, now: datetime | None = None) -> Job | None:
    state = get_state(db)
    if not state.get("enabled"):
        return None
    moment = _now_local(now)
    if moment.hour < PUBLISH_HOUR:
        return None
    today = moment.date().isoformat()
    if state.get("last_run_date") == today:
        return None

    key = f"auto_publish:daily:{today}"
    existing = db.execute(select(Job).where(Job.idempotency_key == key)).scalar_one_or_none()
    if existing is not None:
        state.update(
            {
                "last_run_date": today,
                "last_post_id": existing.post_id,
                "last_job_id": existing.id,
                "updated_at": _now_iso(),
            }
        )
        _save_state(db, state, 0)
        return existing

    post = create_auto_post(db, 0)
    job = _enqueue(
        db,
        post,
        0,
        source="daily",
        idempotency_key=key,
    )
    state.update(
        {
            "last_run_date": today,
            "last_post_id": post.id,
            "last_job_id": job.id,
            "updated_at": _now_iso(),
        }
    )
    _save_state(db, state, 0)
    return job
