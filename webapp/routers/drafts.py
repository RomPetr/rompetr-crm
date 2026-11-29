from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from webapp.config import get_settings
from webapp.db import get_db
from webapp.deps import csrf_protect, require_user
from webapp.models.content import Asset, Post, Publication
from webapp.models.system import Job
from webapp.models.user import User
from webapp.services import audit, jobs, media, pool_radar, posts, telegram
from webapp.services import publish as publish_service
from webapp.services import usage as usage_service
from webapp.templating import render

router = APIRouter(
    tags=["drafts"], dependencies=[Depends(csrf_protect), Depends(require_user)]
)


LIQUIDITY_PAIRS_LIMIT = 4096
NEWS_PUBLISHED_STATUSES = ("published", "all_published")


def _get_post(db: Session, post_id: int, user: User) -> Post:
    post = db.get(Post, post_id)
    if post is None or not posts.can_view(post, user):
        raise HTTPException(status_code=404)
    return post


def _redirect_draft(post_id: int, **params: str) -> RedirectResponse:
    return RedirectResponse(f"/drafts/{post_id}?{urlencode(params)}", status_code=303)


def _liquidity_pairs_meta(result: pool_radar.SearchPairResult) -> dict:
    meta = result.payload.get("meta") or {}
    source = result.payload.get("source") or {}
    return {
        "generation": result.payload.get("generation"),
        "generated_at": result.payload.get("generated_at"),
        "out_dir": str(result.out_dir),
        "json_path": str(result.json_path),
        "md_path": str(result.md_path),
        "text_path": str(result.text_path),
        "warnings": list(meta.get("warnings") or []),
        "dex": "raydium-clmm",
        "mode": "all",
        "top": 3,
        "source": source.get("name") or "Raydium API v3",
    }


def _values(post: Post) -> dict:
    return {
        "title": post.title,
        "source_title": post.source_title,
        "source_url": post.source_url,
        "source_publisher": post.source_publisher,
        "source_published_at": (
            post.source_published_at.date().isoformat() if post.source_published_at else ""
        ),
        "image_prompt": post.image_prompt,
        "image_enabled": post.image_enabled,
        **(post.platforms or {}),
        **{f"enabled_{name}": value for name, value in posts.enabled_map(post).items()},
    }


def _usage(db: Session, user: User, post: Post) -> dict:
    settings = get_settings()
    if user.role == "guest":
        compose_used = usage_service.user_job_count(db, user.id, "compose_news")
        image_used = usage_service.user_job_count(db, user.id, "generate_image")
        compose_limit, image_limit, publication_limit = usage_service.effective_guest_limits(
            user, settings
        )
        publications = usage_service.user_publication_count(db, user.id)
    else:
        compose_used = usage_service.post_job_count(db, post.id, "compose_news")
        image_used = usage_service.post_job_count(db, post.id, "generate_image")
        compose_limit = 0
        image_limit = 0
        publication_limit = 0
        publications = usage_service.post_publication_count(db, post.id)
    return {
        "compose_used": compose_used,
        "image_used": image_used,
        "compose_limit": compose_limit,
        "image_limit": image_limit,
        "compose_remaining": usage_service.remaining(compose_limit, compose_used),
        "image_remaining": usage_service.remaining(image_limit, image_used),
        "publications": publications,
        "publication_limit": publication_limit,
        "publication_remaining": usage_service.remaining(publication_limit, publications),
    }


def _list_posts(request: Request, db: Session, *, archived: bool):
    user: User = request.state.user
    stmt = (
        select(Post, User)
        .join(User, User.id == Post.author_id)
        .where(Post.status == "archived" if archived else Post.status != "archived")
        .order_by(Post.updated_at.desc())
    )
    if user.role != "admin":
        stmt = stmt.where(Post.author_id == user.id)
    items = db.execute(stmt).all()
    return render(request, "drafts/list.html", items=items, archive=archived)


@router.get("/drafts")
def list_drafts(request: Request, db: Session = Depends(get_db)):
    return _list_posts(request, db, archived=False)


@router.get("/archive")
def list_archive(request: Request, db: Session = Depends(get_db)):
    return _list_posts(request, db, archived=True)


@router.get("/drafts/new")
def new_draft_form(request: Request):
    return render(request, "drafts/new.html")


@router.post("/drafts/new")
async def create_draft(request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    form = await request.form()
    title = str(form.get("title", "")).strip()
    if not title:
        return render(request, "drafts/new.html", error="Укажите название черновика", title=title)
    post = posts.create_draft(db, user, title)
    audit.log_action(db, "post.created", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse(f"/drafts/{post.id}", status_code=303)


@router.get("/drafts/{post_id}")
def edit_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    asset = media.primary_asset(db, post)
    moderator = db.get(User, post.approved_by) if post.approved_by is not None else None
    check_ok = False
    if user.role == "admin" and post.status not in NEWS_PUBLISHED_STATUSES:
        check_ok = not posts.validate_post(post)
    latest_ai = db.execute(
        select(Job)
        .where(Job.post_id == post.id, Job.type == "ai_check", Job.status == "succeeded")
        .order_by(Job.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    ai_changes = {}
    if latest_ai is not None and latest_ai.post_version == post.version - 1:
        ai_changes = (latest_ai.payload or {}).get("result", {}).get("changes", {}) or {}
    active_job = None
    completed_job = None
    raw_job = request.query_params.get("job", "")
    if raw_job.isdigit():
        job = db.get(Job, int(raw_job))
        if job is not None and job.post_id == post.id:
            if job.status in {"queued", "running"}:
                active_job = job
            else:
                completed_job = job
    publications = db.execute(
        select(Publication).where(Publication.post_id == post.id).order_by(Publication.platform)
    ).scalars().all()
    return render(
        request,
        "drafts/edit.html",
        post=post,
        values=_values(post),
        asset=asset,
        publications=publications,
        moderator=moderator,
        check_ok=check_ok,
        active_job=active_job,
        completed_job=completed_job,
        ai_changes=ai_changes,
        usage=_usage(db, user, post),
        editable=posts.can_edit(post, user),
        message=request.query_params.get("ok"),
        error=request.query_params.get("error"),
    )


@router.post("/drafts/{post_id}")
async def save_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403, detail="Редактирование недоступно")
    form = await request.form()
    data = {key: str(value) for key, value in form.items() if isinstance(value, str)}
    try:
        posts.apply_form(post, data, int(data.get("version", "0")))
    except (posts.ConflictError, ValueError) as exc:
        db.rollback()
        return RedirectResponse(f"/drafts/{post_id}?error={str(exc)}", status_code=303)
    audit.log_action(db, "post.saved", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=saved", status_code=303)


@router.post("/drafts/{post_id}/liquidity-pairs/generate")
def generate_liquidity_pairs(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Генерация пар доступна только администратору")
    try:
        result = pool_radar.search_pairs(
            out_root=get_settings().pool_radar_path,
            top=3,
            mode="all",
            dex="raydium-clmm",
        )
    except (pool_radar.PoolRadarError, OSError) as exc:
        return _redirect_draft(post_id, error=f"Не удалось получить пары: {exc}")

    text = str(result.payload.get("telegram_text") or "").strip()
    if not text:
        return _redirect_draft(post_id, error="Raydium API вернул пустой текст пар")
    if len(text) > LIQUIDITY_PAIRS_LIMIT:
        return _redirect_draft(
            post_id,
            error=f"Текст пар длиннее {LIQUIDITY_PAIRS_LIMIT} символов",
        )

    post.liquidity_pairs = text
    post.liquidity_pairs_meta = _liquidity_pairs_meta(result)
    audit.log_action(
        db,
        "post.liquidity_pairs_generated",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={
            "generation": post.liquidity_pairs_meta.get("generation"),
            "out_dir": post.liquidity_pairs_meta.get("out_dir"),
        },
    )
    db.commit()
    return _redirect_draft(post_id, ok="liquidity_pairs")


@router.post("/drafts/{post_id}/liquidity-pairs")
async def save_liquidity_pairs(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Редактирование пар доступно только администратору")
    form = await request.form()
    text = str(form.get("liquidity_pairs", "")).strip()
    if len(text) > LIQUIDITY_PAIRS_LIMIT:
        return _redirect_draft(
            post_id,
            error=f"Текст пар длиннее {LIQUIDITY_PAIRS_LIMIT} символов",
        )
    post.liquidity_pairs = text
    audit.log_action(
        db,
        "post.liquidity_pairs_saved",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"chars": len(text)},
    )
    db.commit()
    return _redirect_draft(post_id, ok="liquidity_pairs_saved")


@router.post("/drafts/{post_id}/liquidity-pairs/publish")
def publish_liquidity_pairs(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Публикация пар доступна только администратору")
    text = (post.liquidity_pairs or "").strip()
    if not text:
        return _redirect_draft(
            post_id, error="Сначала сгенерируйте или сохраните текст пар ликвидности"
        )
    if post.liquidity_pairs_published_at is not None:
        return _redirect_draft(
            post_id, error="Пары ликвидности уже опубликованы из этого черновика"
        )

    html_text = pool_radar.build_telegram_html(text)
    parse_mode = "HTML"
    if len(html_text) > telegram.MESSAGE_LIMIT:
        # Слишком длинный ручной текст: отправляем без разметки, чтобы
        # не разорвать HTML-теги при делении на части.
        html_text = text
        parse_mode = None
    result = telegram.publish(html_text, None, parse_mode=parse_mode)
    if not result.ok:
        audit.log_action(
            db,
            "post.liquidity_pairs_publish_failed",
            actor_id=user.id,
            entity_type="post",
            entity_id=str(post.id),
            meta={"error": (result.error or "")[:500], "unknown": result.unknown},
        )
        db.commit()
        return _redirect_draft(
            post_id,
            error=f"Telegram не опубликовал пары: {result.error or 'неизвестная ошибка'}",
        )

    post.liquidity_pairs_published_at = datetime.now(timezone.utc)
    post.status = (
        "all_published" if post.status in NEWS_PUBLISHED_STATUSES else "pairs_published"
    )
    audit.log_action(
        db,
        "post.liquidity_pairs_published",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"external_id": result.external_id, "url": result.url},
    )
    db.commit()
    return _redirect_draft(post_id, ok="liquidity_pairs_published")


@router.post("/drafts/{post_id}/check")
@router.post("/drafts/{post_id}/check")
async def check_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    form = await request.form()
    data = {key: str(value) for key, value in form.items() if isinstance(value, str)}

    merged = _values(post)
    for key in (
        "title",
        "source_title",
        "source_url",
        "source_publisher",
        "source_published_at",
        "image_prompt",
        *posts.PLATFORMS,
    ):
        if key in data:
            merged[key] = data[key]
    for name in posts.PLATFORMS:
        merged[f"enabled_{name}"] = f"enabled_{name}" in data
    merged["image_enabled"] = "image_enabled" in data

    enabled_before = posts.enabled_map(post)
    changed = False
    for key, attr in (
        ("title", "title"),
        ("source_title", "source_title"),
        ("source_url", "source_url"),
        ("source_publisher", "source_publisher"),
    ):
        if key in data and data[key] != (getattr(post, attr) or ""):
            changed = True
    current_date = (
        post.source_published_at.date().isoformat() if post.source_published_at else ""
    )
    if "source_published_at" in data and data["source_published_at"] != current_date:
        changed = True
    has_toggles = any(key.startswith("enabled_") for key in data) or "image_enabled" in data
    if has_toggles:
        for name in posts.PLATFORMS:
            enabled = f"enabled_{name}" in data
            if enabled != enabled_before[name]:
                changed = True
            if enabled and data.get(name, "") != (post.platforms or {}).get(name, ""):
                changed = True
        if ("image_enabled" in data) != post.image_enabled:
            changed = True
        if "image_enabled" in data and data.get("image_prompt", "") != (post.image_prompt or ""):
            changed = True

    if changed:
        return render(
            request,
            "drafts/edit.html",
            post=post,
            values=merged,
            asset=media.primary_asset(db, post),
            usage=_usage(db, user, post),
            editable=posts.can_edit(post, user),
            error="Сначала сохраните черновик, затем проверьте.",
            check_ok=False,
        )

    errors = posts.validate_post(post)
    if errors:
        return render(
            request,
            "drafts/edit.html",
            post=post,
            values=merged,
            asset=media.primary_asset(db, post),
            usage=_usage(db, user, post),
            editable=posts.can_edit(post, user),
            check_errors=errors,
            check_ok=False,
        )
    return RedirectResponse(f"/drafts/{post_id}?ok=check", status_code=303)


@router.post("/drafts/{post_id}/submit")
def submit_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    errors = posts.submit_for_review(db, post)
    if errors:
        return render(
            request,
            "drafts/edit.html",
            post=post,
            values=_values(post),
            asset=media.primary_asset(db, post),
            usage=_usage(db, user, post),
            editable=True,
            check_errors=errors,
        )
    audit.log_action(db, "post.submitted", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=submitted", status_code=303)


@router.post("/drafts/{post_id}/approve")
def approve_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Модерация доступна только администратору")
    post = _get_post(db, post_id, user)
    if post.status in NEWS_PUBLISHED_STATUSES:
        raise HTTPException(status_code=400, detail="Опубликованный пост нельзя модерировать")
    posts.approve(db, post, user)
    audit.log_action(
        db, "admin.post_approved", actor_id=user.id, entity_type="post", entity_id=str(post.id)
    )
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=approved", status_code=303)


@router.post("/drafts/{post_id}/reject")
def reject_draft(
    post_id: int,
    request: Request,
    reason: str = Form(""),
    db: Session = Depends(get_db),
):
    user: User = request.state.user
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Модерация доступна только администратору")
    post = _get_post(db, post_id, user)
    if post.status in NEWS_PUBLISHED_STATUSES:
        raise HTTPException(status_code=400, detail="Опубликованный пост нельзя модерировать")
    if not reason.strip():
        return RedirectResponse(
            f"/drafts/{post_id}?error=Укажите+причину+отклонения", status_code=303
        )
    posts.reject(db, post, user, reason)
    audit.log_action(
        db,
        "admin.post_rejected",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"reason": reason[:500]},
    )
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=rejected", status_code=303)


@router.post("/drafts/{post_id}/assets")
async def upload_asset(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    form = await request.form()
    upload = form.get("image")
    if upload is None or not hasattr(upload, "file"):
        return RedirectResponse(f"/drafts/{post_id}?error=Файл не выбран", status_code=303)
    try:
        asset = media.save_image(db, post, upload, user.id)
    except HTTPException as exc:
        db.rollback()
        return RedirectResponse(f"/drafts/{post_id}?error={exc.detail}", status_code=303)
    audit.log_action(
        db,
        "post.asset_uploaded",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"asset_id": asset.id},
    )
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=image", status_code=303)


@router.post("/drafts/{post_id}/assets/{asset_id}/delete")
def delete_asset(post_id: int, asset_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    asset = db.get(Asset, asset_id)
    if asset is None or asset.post_id != post.id:
        raise HTTPException(status_code=404)
    db.delete(asset)
    audit.log_action(db, "post.asset_deleted", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=image_deleted", status_code=303)


@router.post("/drafts/{post_id}/publish")
def publish_now(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if post.status in NEWS_PUBLISHED_STATUSES:
        raise HTTPException(status_code=400, detail="Пост уже опубликован")
    if user.role == "guest":
        if post.status != "approved":
            raise HTTPException(
                status_code=400,
                detail="Публикация возможна только после одобрения администратором",
            )
        settings = get_settings()
        _, _, publication_limit = usage_service.effective_guest_limits(user, settings)
        used = usage_service.user_publication_count(db, user.id)
        if used >= publication_limit:
            raise HTTPException(
                status_code=400,
                detail=f"Гостевой лимит публикаций исчерпан ({publication_limit}).",
            )
    elif post.status not in {"approved", "published"}:
        if user.role != "admin":
            raise HTTPException(status_code=400, detail="Публикация доступна только для одобренного поста")
        errors = posts.validate_post(post)
        if errors:
            raise HTTPException(status_code=400, detail="; ".join(errors[:5]))
        posts.approve(db, post, user)
        db.flush()
    try:
        outcomes = publish_service.publish_post(db, post, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    audit.log_action(
        db,
        "post.published",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={item.platform: item.status for item in outcomes},
    )
    db.commit()
    failed = [item.platform for item in outcomes if item.status in {"failed", "unknown"}]
    if failed:
        return RedirectResponse(
            f"/drafts/{post_id}?error=Не удалось опубликовать: {', '.join(failed)}",
            status_code=303,
        )
    return RedirectResponse(f"/drafts/{post_id}?ok=published", status_code=303)


@router.post("/drafts/{post_id}/archive")
def archive_draft(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    post.status = "archived"
    audit.log_action(db, "post.archived", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse("/archive", status_code=303)


@router.post("/drafts/{post_id}/ai-check")
def enqueue_ai_check(post_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    job = jobs.enqueue(db, "ai_check", post, created_by=user.id)
    audit.log_action(db, "post.ai_check_queued", actor_id=user.id, entity_type="post", entity_id=str(post.id))
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=queued_ai&job={job.id}", status_code=303)


@router.post("/drafts/{post_id}/generate-image")
def enqueue_generate_image(
    post_id: int,
    request: Request,
    model: str = Form(""),
    db: Session = Depends(get_db),
):
    from webapp.services.images import IMAGE_MODELS

    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    if not post.image_enabled:
        raise HTTPException(status_code=400, detail="Сначала включите image_prompt")
    if user.role == "guest":
        settings = get_settings()
        _, image_limit, _ = usage_service.effective_guest_limits(user, settings)
        used = usage_service.user_job_count(db, user.id, "generate_image")
        if used >= image_limit:
            raise HTTPException(
                status_code=400,
                detail=f"Гостевой лимит генерации изображений исчерпан ({image_limit}).",
            )
    selected = model if model in IMAGE_MODELS else IMAGE_MODELS[0]
    job = jobs.enqueue(
        db, "generate_image", post, created_by=user.id, payload={"model": selected}
    )
    audit.log_action(
        db,
        "post.image_queued",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"model": selected},
    )
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=queued_image&job={job.id}", status_code=303)


@router.get("/drafts/{post_id}/jobs/{job_id}/status")
def job_status(post_id: int, job_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    job = db.get(Job, job_id)
    if job is None or job.post_id != post.id:
        raise HTTPException(status_code=404)
    return JSONResponse({"id": job.id, "type": job.type, "status": job.status})


@router.get("/drafts/{post_id}/assets/{asset_id}/download")
def download_asset(post_id: int, asset_id: int, request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post = _get_post(db, post_id, user)
    asset = db.get(Asset, asset_id)
    if asset is None or asset.post_id != post.id:
        raise HTTPException(status_code=404)
    path = media.asset_path(asset)
    filename = f"{post.base_slug}-image-{asset.id}.png"
    return FileResponse(path, media_type=asset.mime, filename=filename)


@router.post("/drafts/{post_id}/generate-news")
def enqueue_compose_news(
    post_id: int,
    request: Request,
    model: str = Form(""),
    db: Session = Depends(get_db),
):
    from webapp.services.images import IMAGE_MODELS

    user: User = request.state.user
    post = _get_post(db, post_id, user)
    if user.role not in {"admin", "guest"}:
        raise HTTPException(status_code=403, detail="Генерация новости доступна админу или гостю")
    if not posts.can_edit(post, user):
        raise HTTPException(status_code=403)
    if user.role == "guest":
        settings = get_settings()
        compose_limit, _, _ = usage_service.effective_guest_limits(user, settings)
        used = usage_service.user_job_count(db, user.id, "compose_news")
        if used >= compose_limit:
            raise HTTPException(
                status_code=400,
                detail=f"Гостевой лимит поиска информации исчерпан ({compose_limit}).",
            )
    selected = model if model in IMAGE_MODELS else IMAGE_MODELS[0]
    job = jobs.enqueue(
        db, "compose_news", post, created_by=user.id, payload={"model": selected}
    )
    audit.log_action(
        db,
        "post.compose_queued",
        actor_id=user.id,
        entity_type="post",
        entity_id=str(post.id),
        meta={"model": selected},
    )
    db.commit()
    return RedirectResponse(f"/drafts/{post_id}?ok=queued_news&job={job.id}", status_code=303)
