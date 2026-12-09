from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from webapp.db import get_db
from webapp.deps import csrf_protect, require_admin, require_user
from webapp.models.content import Post
from webapp.models.support import Ticket
from webapp.models.user import User
from webapp.services import audit, auto_publish
from webapp.templating import render

router = APIRouter(tags=["dashboard"], dependencies=[Depends(require_user), Depends(csrf_protect)])


def _checkbox_value(form) -> bool:  # type: ignore[no-untyped-def]
    return str(form.get("enabled", "")).lower() in {"1", "on", "true", "yes"}


@router.get("/dashboard")
def dashboard(request: Request, db: Session = Depends(get_db)):
    user: User = request.state.user
    post_count = db.execute(
        select(func.count(Post.id)).where(Post.author_id == user.id)
    ).scalar_one()
    ticket_count = db.execute(
        select(func.count(Ticket.id)).where(Ticket.user_id == user.id, Ticket.status != "closed")
    ).scalar_one()
    auto_state = auto_publish.get_state(db)
    auto_next_run = ""
    if user.role == "admin":
        next_run = auto_publish.next_run_at(auto_state)
        auto_next_run = next_run.strftime("%d.%m.%Y %H:%M") + " (UTC+8)"
    return render(
        request,
        "dashboard/index.html",
        user=user,
        post_count=post_count,
        ticket_count=ticket_count,
        auto_state=auto_state,
        auto_next_run=auto_next_run,
    )


@router.post("/dashboard/auto-publish", dependencies=[Depends(require_admin)])
async def save_auto_publish(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    enabled = _checkbox_value(form)
    auto_publish.set_enabled(db, enabled, admin.id)
    audit.log_action(
        db,
        "auto_publish.settings_saved",
        actor_id=admin.id,
        entity_type="setting",
        entity_id=auto_publish.SETTING_KEY,
        meta={"enabled": enabled},
    )
    db.commit()
    return RedirectResponse("/dashboard?ok=auto_saved", status_code=303)


@router.post("/dashboard/auto-publish/run", dependencies=[Depends(require_admin)])
async def run_auto_publish_now(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    form = await request.form()
    enabled = _checkbox_value(form)
    auto_publish.set_enabled(db, enabled, admin.id)
    post, job = auto_publish.enqueue_manual(db, admin.id)
    db.commit()
    return RedirectResponse(f"/drafts/{post.id}?job={job.id}", status_code=303)
