"""Интеграционные тесты API: HTTP-коды + фактическое состояние хранилища."""
from datetime import date

from app.dependencies import get_store
from tests.conftest import TEST_EMAIL, TEST_PASSWORD


def _register_and_login(client, email=TEST_EMAIL, password=TEST_PASSWORD):
    client.post("/api/v1/auth/register", json={"email": email, "password": password})
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _store():
    """Прямой доступ к in-memory хранилищу для проверки побочных эффектов."""
    return get_store()


# --- Auth -------------------------------------------------------------


def test_register_returns_201_and_persists_hashed_user(client):
    """FR-01: 201 + пользователь в store, пароль захеширован, в ответе нет пароля."""
    response = client.post(
        "/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"}
    )

    assert response.status_code == 201
    body = response.json()
    assert "password" not in body
    assert body["message"] == "User registered successfully"

    store = _store()
    user = store.get_user_by_email("a@test.com")
    assert user is not None
    assert user["email"] == "a@test.com"
    assert user["password"] != "password123"
    assert user["password"].startswith("$2b$")


def test_register_duplicate_email_returns_400_and_does_not_create_second_user(client):
    """FR-01: дубликат -> 400, в store ровно один пользователь."""
    payload = {"email": "a@test.com", "password": "password123"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201

    response = client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 400
    assert response.json()["detail"] == "Email already exists"
    users = [u for u in _store()._users if u["email"] == "a@test.com"]
    assert len(users) == 1


def test_register_invalid_email_returns_400_and_store_unchanged(client):
    """RLR-01: невалидный email -> 400, пользователей не появилось."""
    before = len(_store()._users)
    response = client.post(
        "/api/v1/auth/register", json={"email": "not-an-email", "password": "password123"}
    )

    assert response.status_code == 400
    assert len(_store()._users) == before


def test_register_short_password_returns_400_and_store_unchanged(client):
    """FR-01 / RLR-02: короткий пароль -> 400, store не изменился."""
    before = len(_store()._users)
    response = client.post(
        "/api/v1/auth/register", json={"email": "a@test.com", "password": "short"}
    )

    assert response.status_code == 400
    assert len(_store()._users) == before


def test_login_returns_token(client):
    client.post("/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"})

    response = client.post(
        "/api/v1/auth/login", json={"email": "a@test.com", "password": "password123"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) > 20


def test_login_wrong_password_returns_401(client):
    client.post("/api/v1/auth/register", json={"email": "a@test.com", "password": "password123"})

    response = client.post(
        "/api/v1/auth/login", json={"email": "a@test.com", "password": "wrong_password"}
    )

    assert response.status_code == 401


def test_me_returns_current_user(client, auth_headers):
    response = client.get("/api/v1/auth/me", headers=auth_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == TEST_EMAIL
    assert "password" not in body
    assert "id" in body


def test_me_without_token_returns_401(client):
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_me_with_garbage_token_returns_401(client):
    response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
    assert response.status_code == 401


def test_logout_revokes_token(client, auth_headers):
    response = client.post("/api/v1/auth/logout", headers=auth_headers)
    assert response.status_code == 200

    after_logout = client.get("/api/v1/auth/me", headers=auth_headers)
    assert after_logout.status_code == 401
    assert after_logout.json()["detail"] == "Token revoked"


# --- Subscriptions ------------------------------------------------------


def test_create_subscription_returns_201_and_persists_in_store(client, auth_headers):
    """FR-03: 201 + запись реально есть в store с нужными полями."""
    response = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month", "start_date": "2026-01-01"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["period"] == "month"
    assert body["title"] == "Netflix"
    assert body["amount"] == 10.0

    stored = _store().get_subscription(body["id"])
    assert stored is not None
    assert stored["title"] == "Netflix"
    assert stored["amount"] == 10.0
    assert stored["status"] == "active"
    assert stored["start_date"] == date(2026, 1, 1)


def test_create_subscription_invalid_period_returns_400_and_store_unchanged(client, auth_headers):
    """FR-03: невалидный period -> 400, подписок не добавилось."""
    before = len(_store()._subscriptions)
    response = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "day"},
    )

    assert response.status_code == 400
    assert "Invalid period" in response.json()["detail"]
    assert len(_store()._subscriptions) == before


def test_create_subscription_invalid_amount_returns_400_and_store_unchanged(client, auth_headers):
    """RLR-02: amount <= 0 -> 400, store без изменений."""
    before = len(_store()._subscriptions)
    response = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 0, "period": "month"},
    )

    assert response.status_code == 400
    assert len(_store()._subscriptions) == before


def test_create_subscription_without_token_returns_401(client):
    response = client.post(
        "/api/v1/subscriptions", json={"title": "Netflix", "amount": 10.0, "period": "month"}
    )
    assert response.status_code == 401


def test_list_subscriptions_only_own(client, auth_headers):
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    )
    other_headers = _register_and_login(client, email="b@test.com")

    own = client.get("/api/v1/subscriptions", headers=auth_headers)
    foreign = client.get("/api/v1/subscriptions", headers=other_headers)

    assert own.status_code == 200
    assert len(own.json()) == 1
    assert own.json()[0]["title"] == "Netflix"
    assert foreign.json() == []


def test_patch_subscription_status_updates_store(client, auth_headers):
    """FR-04: смена статуса отражается и в ответе, и в store."""
    created = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    ).json()

    response = client.patch(
        f"/api/v1/subscriptions/{created['id']}",
        headers=auth_headers,
        json={"status": "paused"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paused"
    assert _store().get_subscription(created["id"])["status"] == "paused"


def test_patch_missing_subscription_returns_404_and_store_unchanged(client, auth_headers):
    before = [dict(s) for s in _store()._subscriptions]
    response = client.patch(
        "/api/v1/subscriptions/999", headers=auth_headers, json={"status": "paused"}
    )

    assert response.status_code == 404
    assert [dict(s) for s in _store()._subscriptions] == before


def test_delete_subscription_is_soft_and_record_remains_in_store(client, auth_headers):
    """FR-04: soft-delete — в списке API пусто, но в store запись со status=deleted."""
    created = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Netflix", "amount": 10.0, "period": "month"},
    ).json()
    sub_id = created["id"]

    response = client.delete(f"/api/v1/subscriptions/{sub_id}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["status"] == "deleted"

    visible = client.get("/api/v1/subscriptions", headers=auth_headers)
    assert visible.json() == []

    # Ключевая проверка: запись не уничтожена, а помечена deleted
    stored = _store().get_subscription(sub_id)
    assert stored is not None
    assert stored["status"] == "deleted"
    assert stored["title"] == "Netflix"


def test_delete_missing_subscription_returns_404(client, auth_headers):
    response = client.delete("/api/v1/subscriptions/999", headers=auth_headers)
    assert response.status_code == 404


def test_cannot_patch_foreign_subscription(client, auth_headers):
    """NFR-04: чужую подписку нельзя менять; store не меняется."""
    created = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Mine", "amount": 10.0, "period": "month"},
    ).json()
    other = _register_and_login(client, email="other@test.com")

    response = client.patch(
        f"/api/v1/subscriptions/{created['id']}",
        headers=other,
        json={"status": "paused"},
    )

    assert response.status_code == 404
    assert _store().get_subscription(created["id"])["status"] == "active"


# --- Analytics ----------------------------------------------------------


def test_expenses_for_period(client, auth_headers):
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "A", "amount": 100.0, "period": "week", "start_date": "2026-01-01"},
    )
    client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "B", "amount": 300.0, "period": "month", "start_date": "2026-01-01"},
    )

    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "2026-01-01", "date_to": "2026-01-31"},
    )

    assert response.status_code == 200
    body = response.json()
    # A: 1,8,15,22,29 января = 500; B: 1 января = 300
    assert body["total_expenses"] == 800.0
    assert body["date_from"] == "2026-01-01"
    assert body["date_to"] == "2026-01-31"


def test_expenses_excludes_paused_and_deleted(client, auth_headers):
    """FR-05: paused/deleted не участвуют в расчёте."""
    active = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Active", "amount": 100.0, "period": "month", "start_date": "2026-01-01"},
    ).json()
    paused = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Paused", "amount": 500.0, "period": "month", "start_date": "2026-01-01"},
    ).json()
    deleted = client.post(
        "/api/v1/subscriptions",
        headers=auth_headers,
        json={"title": "Deleted", "amount": 700.0, "period": "month", "start_date": "2026-01-01"},
    ).json()

    client.patch(
        f"/api/v1/subscriptions/{paused['id']}",
        headers=auth_headers,
        json={"status": "paused"},
    )
    client.delete(f"/api/v1/subscriptions/{deleted['id']}", headers=auth_headers)

    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "2026-01-01", "date_to": "2026-01-31"},
    )

    assert response.status_code == 200
    assert response.json()["total_expenses"] == 100.0  # только active
    # store подтверждает статусы
    assert _store().get_subscription(active["id"])["status"] == "active"
    assert _store().get_subscription(paused["id"])["status"] == "paused"
    assert _store().get_subscription(deleted["id"])["status"] == "deleted"


def test_expenses_invalid_range_returns_400(client, auth_headers):
    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "2026-02-01", "date_to": "2026-01-01"},
    )
    assert response.status_code == 400


def test_expenses_without_token_returns_401(client):
    response = client.get(
        "/api/v1/analytics/expenses", params={"date_from": "2026-01-01", "date_to": "2026-01-31"}
    )
    assert response.status_code == 401


def test_expenses_wrong_date_format_returns_400(client, auth_headers):
    response = client.get(
        "/api/v1/analytics/expenses",
        headers=auth_headers,
        params={"date_from": "not-a-date", "date_to": "2026-01-31"},
    )
    assert response.status_code == 400
