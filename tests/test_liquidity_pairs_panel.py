from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from webapp.config import get_settings
from webapp.db import SessionLocal
from webapp.models.content import Post
from webapp.models.user import User
from webapp.services import pool_radar, posts
from webapp.services.security import hash_password

PAIR_TEXT = """🟢 Низкий риск: SOL/USDC; TVL $20.00M; APR 5.00%; https://www.geckoterminal.com/solana/pools/low-1
🟢 Низкий риск: SOL/USDT; TVL $19.00M; APR 4.00%; https://www.geckoterminal.com/solana/pools/low-2
🟢 Низкий риск: SOL/USD1; TVL $18.00M; APR 3.00%; https://www.geckoterminal.com/solana/pools/low-3
🟡 Средний риск: M1/USDC; TVL $17.00M; APR 9.00%; https://www.geckoterminal.com/solana/pools/med-1
🟡 Средний риск: M2/USDC; TVL $16.00M; APR 8.00%; https://www.geckoterminal.com/solana/pools/med-2
🟡 Средний риск: M3/USDC; TVL $15.00M; APR 7.00%; https://www.geckoterminal.com/solana/pools/med-3
🔴 Высокий риск: H1/H2; TVL $14.00M; APR 60.00%; https://www.geckoterminal.com/solana/pools/high-1
🔴 Высокий риск: H3/H4; TVL $13.00M; APR 55.00%; https://www.geckoterminal.com/solana/pools/high-2
🔴 Высокий риск: H5/H6; TVL $12.00M; APR 50.00%; https://www.geckoterminal.com/solana/pools/high-3
Источник: Raydium API v3"""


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
    assert response.status_code == 303, response.text


def create_draft(client, token: str, title: str) -> int:
    created = client.post(
        "/drafts/new",
        data={"csrf_token": token, "title": title},
        follow_redirects=False,
    )
    assert created.status_code == 303
    return int(created.headers["location"].rstrip("/").split("/")[-1])


def ensure_guest(login_name: str, password: str) -> None:
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.login == login_name).first():
            db.add(
                User(
                    login=login_name,
                    email=f"{login_name}@example.com",
                    password_hash=hash_password(password),
                    role="guest",
                    status="active",
                )
            )
            db.commit()
    finally:
        db.close()


def fake_result(tmp_path: Path) -> SimpleNamespace:
    out_dir = tmp_path / "2026-11-29-120000-search-pair"
    return SimpleNamespace(
        out_dir=out_dir,
        json_path=out_dir / "pool-radar.json",
        md_path=out_dir / "pool-radar.md",
        text_path=out_dir / "liquidity-pairs.txt",
        payload={
            "generation": 7,
            "generated_at": "2026-11-29T12:00:00Z",
            "telegram_text": PAIR_TEXT,
            "source": {"name": "Raydium API v3"},
            "meta": {"warnings": ["med_risk: кулдаун ослаблен"]},
        },
    )


def test_action_panel_order(client):
    login(client, "admin", "test-admin-password-12345")
    token = csrf(client)
    post_id = create_draft(client, token, "Порядок панелей")

    page = client.get(f"/drafts/{post_id}")
    titles = [
        "Проверка",
        "Сгенерировать новость",
        "Сгенерировать пары ликвидности",
        "Сгенерировать PNG",
        "Изображение",
        "AI-перевод",
        "Архив",
    ]
    positions = [page.text.index(f"<h2>{title}</h2>") for title in titles]
    assert positions == sorted(positions)


def test_generate_pairs_works_for_published_empty_post(client, monkeypatch, tmp_path):
    login(client, "admin", "test-admin-password-12345")
    token = csrf(client)
    post_id = create_draft(client, token, "Пустой опубликованный черновик")

    db = SessionLocal()
    try:
        post = db.get(Post, post_id)
        post.status = "published"
        db.commit()
        assert posts.validate_post(post)
    finally:
        db.close()

    calls: dict = {}

    def fake_search(**kwargs):
        calls.update(kwargs)
        return fake_result(tmp_path)

    monkeypatch.setattr(pool_radar, "search_pairs", fake_search)

    page = client.get(f"/drafts/{post_id}")
    assert "Сгенерировать пары ликвидности" in page.text
    assert 'id="pair-search-banner"' in page.text
    assert 'id="pair-generate-form"' in page.text
    assert 'name="liquidity_pairs"' in page.text

    response = client.post(
        f"/drafts/{post_id}/liquidity-pairs/generate",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"].endswith("?ok=liquidity_pairs")
    assert calls["top"] == 3
    assert calls["mode"] == "all"
    assert calls["dex"] == "raydium-clmm"
    assert calls["out_root"] == get_settings().pool_radar_path

    db = SessionLocal()
    try:
        post = db.get(Post, post_id)
        assert post.status == "published"
        assert post.liquidity_pairs == PAIR_TEXT
        assert post.liquidity_pairs_meta["generation"] == 7
        assert post.liquidity_pairs_meta["generated_at"] == "2026-11-29T12:00:00Z"
        assert post.liquidity_pairs_meta["warnings"] == ["med_risk: кулдаун ослаблен"]
    finally:
        db.close()

    page = client.get(response.headers["location"])
    assert "Пары ликвидности сгенерированы" in page.text
    assert "Источник: Raydium API v3" in page.text


def test_liquidity_pairs_text_can_be_saved_and_limited(client):
    login(client, "admin", "test-admin-password-12345")
    token = csrf(client)
    post_id = create_draft(client, token, "Ручной текст пар")

    saved = client.post(
        f"/drafts/{post_id}/liquidity-pairs",
        data={"csrf_token": token, "liquidity_pairs": PAIR_TEXT},
        follow_redirects=False,
    )
    assert saved.status_code == 303
    assert saved.headers["location"].endswith("?ok=liquidity_pairs_saved")

    db = SessionLocal()
    try:
        assert db.get(Post, post_id).liquidity_pairs == PAIR_TEXT
    finally:
        db.close()

    too_long = "x" * 4097
    rejected = client.post(
        f"/drafts/{post_id}/liquidity-pairs",
        data={"csrf_token": token, "liquidity_pairs": too_long},
        follow_redirects=False,
    )
    assert rejected.status_code == 303
    assert "error=" in rejected.headers["location"]

    error_page = client.get(rejected.headers["location"])
    assert "4096" in error_page.text

    db = SessionLocal()
    try:
        assert db.get(Post, post_id).liquidity_pairs == PAIR_TEXT
    finally:
        db.close()


def test_liquidity_pairs_panel_is_admin_only(client):
    ensure_guest("pairs_guest", "pairs-guest-password-123")
    login(client, "pairs_guest", "pairs-guest-password-123")
    token = csrf(client)
    post_id = create_draft(client, token, "Гостевой черновик без пар")

    page = client.get(f"/drafts/{post_id}")
    assert "Сгенерировать пары ликвидности" not in page.text
    assert 'id="pair-search-banner"' not in page.text
    assert 'name="liquidity_pairs"' not in page.text

    generate = client.post(
        f"/drafts/{post_id}/liquidity-pairs/generate",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert generate.status_code == 403

    save = client.post(
        f"/drafts/{post_id}/liquidity-pairs",
        data={"csrf_token": token, "liquidity_pairs": PAIR_TEXT},
        follow_redirects=False,
    )
    assert save.status_code == 403
