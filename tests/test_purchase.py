import os
import uuid

import httpx
from dotenv import load_dotenv

load_dotenv()

PASSWORD = os.getenv("TEST_PASSWORD")
assert PASSWORD, "Не знайдено TEST_PASSWORD у файлі .env"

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


def test_purchase_one_seat():
    """Повний цикл купівлі одного місця."""

    client = new_customer()
    booking_id = None

    try:
        # 1. Знаходимо вільне місце
        session_id, seat = free_seat(client)
        seat_id = seat["id"]
        seat_price = seat["price_uah"]

        assert seat["state"] == "available"

        # 2. Створюємо бронювання
        r = client.post(
            "/bookings",
            json={
                "session_id": session_id,
                "seat_ids": [seat_id]
            }
        )

        assert r.status_code == 201, r.text

        booking = r.json()
        booking_id = booking["id"]

        # 3. Перевіряємо бронювання HELD
        assert booking["status"] == "HELD"

        # 4. Перевіряємо ціну місця
        assert booking["total_uah"] == seat_price
        assert len(booking["items"]) == 1
        assert booking["items"][0]["seat_id"] == seat_id
        assert booking["items"][0]["price_uah"] == seat_price

        # 5. Підтверджуємо бронювання
        r = client.post(
            f"/bookings/{booking_id}/confirm"
        )

        assert r.status_code == 200, r.text
        assert r.json()["status"] == "CONFIRMED"

        # 6. Перевіряємо бронювання у списку
        my_bookings = client.get("/bookings").json()

        assert any(
            item["id"] == booking_id
            and item["status"] == "CONFIRMED"
            for item in my_bookings
        )

        # 7. Перевіряємо, що місце стало sold
        assert seat_state(
            client, session_id, seat_id
        ) == "sold"

    finally:
        # 8. Прибираємо тестове бронювання
        try:
            if booking_id:
                r = client.post(
                    f"/bookings/{booking_id}/cancel"
                )

                assert r.status_code == 200, r.text
                assert r.json()["status"] == "CANCELLED"

                # Перевіряємо, що місце знову вільне
                assert seat_state(
                    client, session_id, seat_id
                ) == "available"

        finally:
            client.close()





def  test_booking_conflict():
    """Другий покупець не може забронювати вже заброньоване місце."""

    buyer1 = new_customer()
    buyer2 = new_customer()

    booking_id = None
    second_booking_id = None 
    try:
        # 1. Знаходимо вільне місце
        session_id, seat = free_seat(buyer1)
        seat_id = seat["id"]

        # 2. Перший покупець бронює місце
        r1 = buyer1.post(
            "/bookings",
            json={
                "session_id": session_id,
                "seat_ids": [seat_id]
            }
        )

        assert r1.status_code == 201, r1.text

        booking_id = r1.json()["id"]
        assert r1.json()["status"] == "HELD"

         # 3. Другий покупець намагається забронювати те саме місце
        r2 = buyer2.post(
            "/bookings",
            json={
                "session_id": session_id,
                "seat_ids": [seat_id]
            }
        )

        if r2.status_code == 201:
            second_booking_id = r2.json()["id"]

        assert r2.status_code == 409, r2.text
        assert r2.json()["error"]["code"] == "seat_already_held"

    finally:
        try:
            # 4. Скасовуємо перше бронювання
            if booking_id:
                r = buyer1.post(
                    f"/bookings/{booking_id}/cancel"
                )
                assert r.status_code == 200, r.text

            # 5. Скасовуємо друге бронювання, якщо воно існує
            if second_booking_id:
                r = buyer2.post(
                    f"/bookings/{second_booking_id}/cancel"
                )
                assert r.status_code == 200, r.text

            # 6. Перевіряємо, що після обох скасувань місце вільне
            if booking_id:
                assert seat_state(
                    buyer1, session_id, seat_id
                ) == "available"

        finally:
            buyer1.close()
            buyer2.close()



def test_cannot_cancel_foreign_booking():
    """Покупець не може скасувати чужу бронь: для нього її не існує (404)."""

    owner = new_customer()
    stranger = new_customer()

    booking_id = None
    session_id = None
    seat_id = None

    try:
        # 1. Власник бронює вільне місце
        session_id, seat = free_seat(owner)
        seat_id = seat["id"]

        r = owner.post(
            "/bookings",
            json={
                "session_id": session_id,
                "seat_ids": [seat_id]
            }
        )

        assert r.status_code == 201, r.text

        booking_id = r.json()["id"]
        assert r.json()["status"] == "HELD"

        # 2. Чужий користувач намагається скасувати цю бронь
        r = stranger.post(
            f"/bookings/{booking_id}/cancel"
        )

        # 3. Бронь для нього "не існує": 404, а не 403
        assert r.status_code == 404, r.text

        error = r.json()["error"]
        assert error["code"] == "booking_not_found"
        assert error["trace_id"] == r.headers["X-Trace-Id"]

        # 4. Чужа бронь не видна ані за id, ані у списку
        r = stranger.get(f"/bookings/{booking_id}")
        assert r.status_code == 404, r.text

        stranger_bookings = stranger.get("/bookings").json()
        assert all(
            item["id"] != booking_id
            for item in stranger_bookings
        )

        # 5. У власника бронь не змінилась: усе ще HELD
        r = owner.get(f"/bookings/{booking_id}")

        assert r.status_code == 200, r.text
        assert r.json()["id"] == booking_id
        assert r.json()["status"] == "HELD"

        # 6. Місце далі утримується
        assert seat_state(
            owner, session_id, seat_id
        ) == "held"

    finally:
        try:
            # 7. Прибираємо: бронь скасовує власник
            if booking_id:
                r = owner.post(
                    f"/bookings/{booking_id}/cancel"
                )

                assert r.status_code == 200, r.text
                assert r.json()["status"] == "CANCELLED"

                # Перевіряємо, що місце знову вільне
                assert seat_state(
                    owner, session_id, seat_id
                ) == "available"

        finally:
            owner.close()
            stranger.close()
