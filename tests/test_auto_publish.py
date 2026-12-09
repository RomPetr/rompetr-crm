from __future__ import annotations

from datetime import datetime, timezone

import webapp.worker as worker
from webapp.db import SessionLocal
from webapp.models.content import Post
from webapp.models.system import AppSetting
from webapp.models.user import User
from webapp.services import auto_publish, jobs
from webapp.services import publish as publish_service
from webapp.services.security import hash_password

ADMIN_PASSWORD = "test-admin-password-12345"


def csrf(client) -> str:
    client.get("/login")
    return client.cookies.get("csrf_token")


def login(client, username: str, password: str) -> None:
    token = csrf(client)
    response = client.post(
        "/login",
        data={"csrf_token": token, "username": username, "password": password},
        follow_redirects=False,
    )
    assert response.status_code == 303


def reset_auto_state() -> None:
    db = SessionLocal()
    try:
        row = db.get(AppSetting, auto_publish.SETTING_KEY)
        if row is not None:
            db.delete(row)
            db.commit()
    finally:
        db.close()


def test_admin_dashboard_has_auto_mode_card(client):
    reset_auto_state()
    login(client, "admin", ADMIN_PASSWORD)
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "Автоматический режим" in page.text
    assert "Сделать публикацию" in page.text
    assert "Flux-3-image-klein" in page.text


def test_guest_does_not_see_auto_mode_card(client):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.login == "autoguest").first()
        if user is None:
            db.add(
                User(
                    login="autoguest",
                    email="autoguest@example.com",
                    password_hash=hash_password("autoguest-password-123"),
                    role="guest",
                    status="active",
                )
            )
            db.commit()
    finally:
        db.close()

    login(client, "autoguest", "autoguest-password-123")
    page = client.get("/dashboard")
    assert page.status_code == 200
    assert "Сделать публикацию" not in page.text

    token = csrf(client)
    denied = client.post(
        "/dashboard/auto-publish",
        data={"csrf_token": token, "enabled": "1"},
        follow_redirects=False,
    )
    assert denied.status_code == 403


def test_auto_mode_toggle_persists(client):
    reset_auto_state()
    login(client, "admin", ADMIN_PASSWORD)
    token = csrf(client)

    saved = client.post(
        "/dashboard/auto-publish",
        data={"csrf_token": token, "enabled": "1"},
        follow_redirects=False,
    )
    assert saved.status_code == 303

    db = SessionLocal()
    try:
        state = auto_publish.get_state(db)
        assert state["enabled"] is True
    finally:
        db.close()

    cleared = client.post(
        "/dashboard/auto-publish",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert cleared.status_code == 303
    db = SessionLocal()
    try:
        assert auto_publish.get_state(db)["enabled"] is False
    finally:
        db.close()


def test_run_button_enqueues_auto_publish(client):
    reset_auto_state()
    login(client, "admin", ADMIN_PASSWORD)
    token = csrf(client)

    response = client.post(
        "/dashboard/auto-publish/run",
        data={"csrf_token": token, "enabled": "1"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/drafts/")
    post_id = int(location.split("/drafts/")[1].split("?")[0])
    job_id = int(location.rsplit("job=", 1)[1])

    db = SessionLocal()
    try:
        post = db.get(Post, post_id)
        assert post is not None
        assert post.platforms_enabled == auto_publish.AUTO_PLATFORMS
        assert post.image_enabled is True

        job = db.get(jobs.Job, job_id)
        assert job is not None
        assert job.type == "auto_publish"
        assert job.status == "queued"
        assert job.max_attempts == 1
        assert job.payload["model"] == auto_publish.IMAGE_MODEL
        assert auto_publish.get_state(db)["enabled"] is True
    finally:
        db.close()


def test_daily_schedule_runs_once_after_eight_irkutsk(client):
    reset_auto_state()
    db = SessionLocal()
    try:
        before = datetime(2026, 12, 8, 23, 0, tzinfo=timezone.utc)  # 07:00 UTC+8
        auto_publish.set_enabled(db, True, 0, now=before)
        assert auto_publish.maybe_enqueue_daily(db, now=before) is None

        after = datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc)  # 08:00 UTC+8
        job = auto_publish.maybe_enqueue_daily(db, now=after)
        assert job is not None
        assert job.type == "auto_publish"
        assert job.payload["model"] == auto_publish.IMAGE_MODEL
        assert auto_publish.get_state(db)["last_run_date"] == "2026-12-09"

        assert auto_publish.maybe_enqueue_daily(db, now=after) is None
    finally:
        db.close()


def test_auto_publish_chains_compose_check_and_publish(client, monkeypatch):
    db = SessionLocal()
    try:
        post = auto_publish.create_auto_post(db, 0)
        job = jobs.enqueue(
            db,
            "auto_publish",
            post,
            created_by=0,
            payload={"model": auto_publish.IMAGE_MODEL, "source": "test"},
            idempotency_key=f"{post.public_id}:auto_publish:test",
        )
        db.commit()

        calls: list[str] = []

        def fake_compose(_db, _job):
            calls.append("compose")
            post.title = "Тестовая новость"
            post.platforms = {"telegram": "Т" * 850, "vk": "В" * 700, "x": "English text" * 6}
            post.version += 1
            return {"title": post.title}

        def fake_check(_db, current, log_id):
            calls.append("check")
            assert current.id == post.id
            return {"changes": {}}

        def fake_publish(_db, current, actor):
            calls.append("publish")
            current.status = "published"
            return [
                publish_service.Outcome("vk", "published", url="https://vk.com/wall-1_1"),
                publish_service.Outcome("telegram", "published", url="https://t.me/test/1"),
                publish_service.Outcome("x", "manual_pending", url="https://x.com/intent/post?text=test"),
            ]

        monkeypatch.setattr(worker, "run_compose_news", fake_compose)
        monkeypatch.setattr(worker, "_ai_check_post", fake_check)
        monkeypatch.setattr(worker.posts_service, "validate_post", lambda _post: [])
        monkeypatch.setattr(worker.publish_service, "publish_post", fake_publish)

        result = worker.run_auto_publish(db, job)
        db.commit()

        assert calls == ["compose", "check", "publish"]
        assert post.platforms_enabled == auto_publish.AUTO_PLATFORMS
        assert post.image_enabled is True
        assert post.status == "published"
        assert result["failures"] == []
        assert {item["platform"] for item in result["outcomes"]} == {"vk", "telegram", "x"}
    finally:
        db.close()
