"""Юнит-тесты бизнес-логики подписок: результат + фактическое состояние store."""
from datetime import date

import pytest

from app.db.memory import InMemoryStore
from app.services import subscriptions_service


@pytest.fixture()
def store():
    return InMemoryStore()


@pytest.fixture()
def user_id(store):
    user = store.add_user({"id": store.next_user_id(), "email": "a@test.com", "password": "hash"})
    return user["id"]


def test_create_subscription_defaults_to_active_and_persists(store, user_id):
    sub = subscriptions_service.create_subscription(
        store, user_id, "Netflix", 10.0, "month", date(2026, 1, 1)
    )

    assert sub["status"] == "active"
    assert sub["user_id"] == user_id
    assert sub["start_date"] == date(2026, 1, 1)

    stored = store.get_subscription(sub["id"])
    assert stored is not None
    assert stored["title"] == "Netflix"
    assert stored["amount"] == 10.0
    assert stored["period"] == "month"


@pytest.mark.parametrize("period", ["week", "month", "year"])
def test_create_subscription_valid_periods(store, user_id, period):
    sub = subscriptions_service.create_subscription(
        store, user_id, "Service", 5.0, period, date(2026, 1, 1)
    )
    assert sub["period"] == period
    assert store.get_subscription(sub["id"])["period"] == period


def test_create_subscription_invalid_period_raises_and_store_unchanged(store, user_id):
    before = len(store._subscriptions)
    with pytest.raises(subscriptions_service.InvalidPeriodError):
        subscriptions_service.create_subscription(
            store, user_id, "Service", 5.0, "day", date(2026, 1, 1)
        )
    assert len(store._subscriptions) == before


def test_list_subscriptions_excludes_deleted(store, user_id):
    first = subscriptions_service.create_subscription(
        store, user_id, "A", 5.0, "month", date(2026, 1, 1)
    )
    second = subscriptions_service.create_subscription(
        store, user_id, "B", 7.0, "week", date(2026, 1, 1)
    )
    subscriptions_service.soft_delete(store, user_id, first["id"])

    visible = subscriptions_service.list_subscriptions(store, user_id)
    assert [s["id"] for s in visible] == [second["id"]]

    # soft-delete: запись остаётся в store
    assert store.get_subscription(first["id"])["status"] == "deleted"


def test_update_status_to_paused_persists(store, user_id):
    sub = subscriptions_service.create_subscription(
        store, user_id, "A", 5.0, "month", date(2026, 1, 1)
    )

    updated = subscriptions_service.update_status(store, user_id, sub["id"], "paused")

    assert updated["status"] == "paused"
    assert store.get_subscription(sub["id"])["status"] == "paused"


def test_update_status_invalid_status_raises_and_store_unchanged(store, user_id):
    sub = subscriptions_service.create_subscription(
        store, user_id, "A", 5.0, "month", date(2026, 1, 1)
    )

    with pytest.raises(subscriptions_service.InvalidStatusError):
        subscriptions_service.update_status(store, user_id, sub["id"], "deleted")

    assert store.get_subscription(sub["id"])["status"] == "active"


def test_update_status_not_found_raises(store, user_id):
    with pytest.raises(subscriptions_service.SubscriptionNotFoundError):
        subscriptions_service.update_status(store, user_id, 999, "paused")


def test_update_status_foreign_user_raises_and_store_unchanged(store, user_id):
    sub = subscriptions_service.create_subscription(
        store, user_id, "A", 5.0, "month", date(2026, 1, 1)
    )
    other = store.add_user({"id": store.next_user_id(), "email": "b@test.com", "password": "h"})

    with pytest.raises(subscriptions_service.SubscriptionNotFoundError):
        subscriptions_service.update_status(store, other["id"], sub["id"], "paused")

    assert store.get_subscription(sub["id"])["status"] == "active"


def test_soft_delete_marks_deleted_but_keeps_record(store, user_id):
    sub = subscriptions_service.create_subscription(
        store, user_id, "A", 5.0, "month", date(2026, 1, 1)
    )

    deleted = subscriptions_service.soft_delete(store, user_id, sub["id"])

    assert deleted["status"] == "deleted"
    assert store.get_subscription(sub["id"]) is not None
    assert store.get_subscription(sub["id"])["status"] == "deleted"
    assert store.get_subscription(sub["id"])["title"] == "A"


def test_soft_delete_not_found_raises(store, user_id):
    with pytest.raises(subscriptions_service.SubscriptionNotFoundError):
        subscriptions_service.soft_delete(store, user_id, 999)
