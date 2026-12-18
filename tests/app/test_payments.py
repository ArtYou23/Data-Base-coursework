from decimal import Decimal

import pytest

from app.main import app
from app.routers.bookings import get_current_user_id

@pytest.fixture
def paid_booking(created_booking, admin_client):
    response = admin_client.post(
        "/payments",
        json={"booking_id": created_booking["id"]},
    )

    assert response.status_code == 201, response.text

    return {
        "booking": created_booking,
        "payment": response.json(),
    }

def test_confirm_payment(
    created_booking,
    admin_client,
    booking_connection,
):
    response = admin_client.post(
        "/payments",
        json={"booking_id": created_booking["id"]},
    )

    assert response.status_code == 201, response.text

    payment = response.json()

    assert payment["booking_id"] == created_booking["id"]
    assert payment["operation_type"] == "charge"
    assert payment["status"] == "succeeded"

    assert Decimal(payment["amount"]) == Decimal(
        created_booking["total_amount"]
    )

    booking = booking_connection.execute(
        "SELECT status FROM bookings WHERE id = %s",
        (created_booking["id"],),
    ).fetchone()

    assert booking["status"] == "confirmed"


def test_duplicate_payment(
    paid_booking,
    admin_client,
    booking_connection,
):
    booking_id = paid_booking["booking"]["id"]

    response = admin_client.post(
        "/payments",
        json={"booking_id": booking_id},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_NOT_PENDING"

    result = booking_connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM payments
        WHERE booking_id = %s
        """,
        (booking_id,),
    ).fetchone()

    assert result["count"] == 1


def test_payment_by_client(
    created_booking,
    authorized_client,
):
    response = authorized_client.post(
        "/payments",
        json={"booking_id": created_booking["id"]},
    )

    assert response.status_code == 403


def test_payment_booking_not_found(admin_client):
    response = admin_client.post(
        "/payments",
        json={"booking_id": 9223372036854775807},
    )

    assert response.status_code == 404


def test_get_payment_by_id(
    paid_booking,
    admin_client,
):
    payment = paid_booking["payment"]

    response = admin_client.get(
        f"/payments/{payment['id']}"
    )

    assert response.status_code == 200
    assert response.json() == payment


def test_get_payments(
    paid_booking,
    admin_client,
):
    booking_id = paid_booking["booking"]["id"]

    response = admin_client.get(
        "/payments",
        params={"booking_id": booking_id},
    )

    assert response.status_code == 200

    payments = response.json()

    assert len(payments) == 1
    assert payments[0]["operation_type"] == "charge"


def test_payment_not_found(admin_client):
    response = admin_client.get(
        "/payments/9223372036854775807"
    )

    assert response.status_code == 404


def test_cancel_pending_booking(
    created_booking,
    authorized_client,
):
    booking_id = created_booking["id"]

    response = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    payments = authorized_client.get(
        f"/bookings/{booking_id}/payments"
    )

    assert payments.status_code == 200
    assert payments.json() == []


def test_cancel_paid_booking(
    paid_booking,
    admin_client,
):
    booking_id = paid_booking["booking"]["id"]

    response = admin_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    history = admin_client.get(
        f"/bookings/{booking_id}/payments"
    )

    assert history.status_code == 200

    payments = history.json()

    assert len(payments) == 2

    assert payments[0]["operation_type"] == "charge"
    assert payments[1]["operation_type"] == "refund"

    assert payments[0]["status"] == "succeeded"
    assert payments[1]["status"] == "succeeded"

    assert Decimal(payments[0]["amount"]) == Decimal(
        payments[1]["amount"]
    )


def test_duplicate_cancellation(
    created_booking,
    authorized_client,
):
    booking_id = created_booking["id"]

    first_response = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert first_response.status_code == 200

    second_response = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert second_response.status_code == 409

    assert (
        second_response.json()["code"]
        == "BOOKING_CANCEL_CONFLICT"
    )


def test_payment_after_cancellation(
    created_booking,
    admin_client,
):
    booking_id = created_booking["id"]

    cancellation = admin_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert cancellation.status_code == 200

    response = admin_client.post(
        "/payments",
        json={"booking_id": booking_id},
    )

    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_NOT_PENDING"


def test_rebooking_after_cancellation(
    created_booking,
    authorized_client,
    booking_data,
):
    booking_id = created_booking["id"]

    cancellation = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert cancellation.status_code == 200

    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201
    assert response.json()["id"] != booking_id


def test_expired_payment(
    created_booking,
    admin_client,
    booking_connection,
):
    booking_id = created_booking["id"]

    booking_connection.execute(
        """
        UPDATE bookings
        SET created_at = CURRENT_TIMESTAMP - INTERVAL '31 minutes'
        WHERE id = %s
        """,
        (booking_id,),
    )

    response = admin_client.post(
        "/payments",
        json={"booking_id": booking_id},
    )

    assert response.status_code == 409

    result = booking_connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM payments
        WHERE booking_id = %s
        """,
        (booking_id,),
    ).fetchone()

    assert result["count"] == 0


def test_complete_pending_booking(
    created_booking,
    admin_client,
):
    booking_id = created_booking["id"]

    response = admin_client.post(
        f"/bookings/{booking_id}/complete"
    )

    assert response.status_code == 409


def test_complete_booking_before_end(
    paid_booking,
    admin_client,
):
    booking_id = paid_booking["booking"]["id"]

    response = admin_client.post(
        f"/bookings/{booking_id}/complete"
    )

    assert response.status_code == 409


def test_complete_booking(
    paid_booking,
    admin_client,
    booking_connection,
):
    booking_id = paid_booking["booking"]["id"]

    booking_connection.execute(
        """
        UPDATE bookings
        SET
            starts_at = CURRENT_TIMESTAMP - INTERVAL '3 hours',
            ends_at = CURRENT_TIMESTAMP - INTERVAL '1 hour'
        WHERE id = %s
        """,
        (booking_id,),
    )

    response = admin_client.post(
        f"/bookings/{booking_id}/complete"
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "completed"


def test_unauthorized_payments(client):
    response = client.get("/payments")

    assert response.status_code == 401


def test_payment_history_for_owner(
    paid_booking,
    authorized_client,
    booking_dependencies,
):
    app.dependency_overrides[get_current_user_id] = (
        lambda: booking_dependencies["user_id"]
    )

    booking_id = paid_booking["booking"]["id"]

    response = authorized_client.get(
        f"/bookings/{booking_id}/payments"
    )

    assert response.status_code == 200

    payments = response.json()

    assert len(payments) == 1
    assert payments[0]["id"] == paid_booking["payment"]["id"]


def test_filter_refunds(
    paid_booking,
    admin_client,
):
    booking_id = paid_booking["booking"]["id"]

    cancellation = admin_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert cancellation.status_code == 200

    response = admin_client.get(
        "/payments",
        params={
            "booking_id": booking_id,
            "operation_type": "refund",
        },
    )

    assert response.status_code == 200

    payments = response.json()

    assert len(payments) == 1
    assert payments[0]["operation_type"] == "refund"


def test_invalid_payment_amount(
    created_booking,
    admin_client,
):
    response = admin_client.post(
        "/payments",
        json={
            "booking_id": created_booking["id"],
            "amount": 1,
        },
    )

    assert response.status_code == 422