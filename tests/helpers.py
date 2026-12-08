import os
import uuid

import httpx
PASSWORD = os.getenv("TEST_PASSWORD")
assert PASSWORD, "Не задано змінну TEST_PASSWORD"
BASE_URL = "http://localhost:8080/api/v1"



def new_customer():
    """Новий користувач на кожен тест."""
    email = f"test-{uuid.uuid4().hex[:8]}@example.com"
    password = PASSWORD

    r = httpx.post(
        f"{BASE_URL}/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Тест Покупець"
        }
    )
    assert r.status_code == 201, r.text

    token = httpx.post(
        f"{BASE_URL}/auth/login",
        json={"email": email, "password": password}
    ).json()["access_token"]

    return httpx.Client(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {token}"}
    )


def free_seat(client):
    """Знаходимо вільне місце."""
    event_id = client.get("/events").json()["items"][0]["id"]
    session_id = client.get(
        f"/events/{event_id}/sessions"
    ).json()[0]["id"]

    seats = client.get(
        f"/sessions/{session_id}/seats"
    ).json()["seats"]

    return session_id, next(
        place for place in seats
        if place["state"] == "available"
    )


def seat_state(client, session_id, seat_id):
    """Отримуємо поточний стан місця."""
    seats = client.get(
        f"/sessions/{session_id}/seats"
    ).json()["seats"]

    return next(
        place for place in seats
        if place["id"] == seat_id
    )["state"]
