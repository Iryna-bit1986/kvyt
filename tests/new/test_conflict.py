import os
import uuid

import httpx
PASSWORD = os.getenv("TEST_PASSWORD")
assert PASSWORD, "Не задано змінну TEST_PASSWORD"
BASE_URL = "http://localhost:8080/api/v1"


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
