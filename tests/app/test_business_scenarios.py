from decimal import Decimal

from app.main import app
from app.routers.bookings import get_current_user_id


def test_full_booking_lifecycle(
    authorized_client,
    booking_data,
    booking_dependencies,
    created_room,
    admin_user,
    monkeypatch,
):
    """Полный жизненный цикл бронирования с оплатой и возвратом."""

    client = authorized_client
    room_id = created_room["id"]

    search_params = {
        "starts_at": booking_data["starts_at"],
        "ends_at": booking_data["ends_at"],
        "guest_count": booking_data["guest_count"],
        "branch_id": created_room["branch_id"],
    }

    # 1. Проверяем доступность помещения
    response = client.get(
        "/rooms/available",
        params=search_params,
    )

    assert response.status_code == 200, response.text

    assert any(
        room["id"] == room_id
        for room in response.json()
    )

    # 2. Создаём бронирование с услугами
    response = client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    booking = response.json()
    booking_id = booking["id"]

    assert booking["status"] == "pending"
    assert booking["room_id"] == room_id

    assert (
        booking["user_id"]
        == booking_dependencies["user_id"]
    )

    # 3. Проверяем стоимость бронирования
    expected_amount = Decimal("3500.00")

    assert Decimal(booking["total_amount"]) == expected_amount

    # 4. Проверяем дополнительные услуги
    response = client.get(
        f"/bookings/{booking_id}/services"
    )

    assert response.status_code == 200

    services = response.json()

    assert len(services) == 1
    assert services[0]["quantity"] == 2

    assert (
        services[0]["service_id"]
        == booking_dependencies["service_id"]
    )

    assert (
        Decimal(services[0]["unit_price_at_booking"])
        == Decimal("500.00")
    )

    # 5. Проверяем, что помещение стало недоступным
    response = client.get(
        "/rooms/available",
        params=search_params,
    )

    assert response.status_code == 200

    assert all(
        room["id"] != room_id
        for room in response.json()
    )

    # 6. Проверяем защиту от двойного бронирования
    response = client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "BOOKING_CONFLICT"

    # 7. Клиент не может самостоятельно подтвердить оплату
    response = client.post(
        "/payments",
        json={"booking_id": booking_id},
    )

    assert response.status_code == 403

    # 8. Подтверждаем оплату от имени администратора
    with monkeypatch.context() as admin:
        admin.setitem(
            app.dependency_overrides,
            get_current_user_id,
            lambda: admin_user["id"],
        )

        response = client.post(
            "/payments",
            json={"booking_id": booking_id},
        )

        assert response.status_code == 201, response.text

        payment = response.json()

        assert payment["operation_type"] == "charge"
        assert payment["status"] == "succeeded"
        assert Decimal(payment["amount"]) == expected_amount

        # 9. Проверяем запрет повторной оплаты
        response = client.post(
            "/payments",
            json={"booking_id": booking_id},
        )

        assert response.status_code == 409

    # 10. Проверяем статус оплаченного бронирования
    response = client.get(
        f"/bookings/{booking_id}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"

    # 11. Отменяем бронирование от имени клиента
    response = client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    # 12. Проверяем историю финансовых операций
    response = client.get(
        f"/bookings/{booking_id}/payments"
    )

    assert response.status_code == 200

    payments = response.json()

    assert len(payments) == 2

    charge = next(
        payment
        for payment in payments
        if payment["operation_type"] == "charge"
    )

    refund = next(
        payment
        for payment in payments
        if payment["operation_type"] == "refund"
    )

    assert charge["status"] == "succeeded"
    assert refund["status"] == "succeeded"

    assert Decimal(charge["amount"]) == expected_amount
    assert Decimal(refund["amount"]) == expected_amount

    # 13. Проверяем финансовый баланс
    balance = (
        Decimal(charge["amount"])
        - Decimal(refund["amount"])
    )

    assert balance == Decimal("0.00")

    # 14. Проверяем повторную доступность помещения
    response = client.get(
        "/rooms/available",
        params=search_params,
    )

    assert response.status_code == 200

    assert any(
        room["id"] == room_id
        for room in response.json()
    )

    # 15. Повторно бронируем освободившееся помещение
    response = client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 201, response.text

    new_booking = response.json()

    assert new_booking["id"] != booking_id
    assert new_booking["status"] == "pending"

    # 16. Проверяем сохранение истории первой брони
    response = client.get(
        f"/bookings/{booking_id}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

def test_booking_price_history(
    authorized_client,
    created_booking,
    booking_connection,
    booking_dependencies,
):
    """Изменение текущих цен не влияет на существующую бронь."""

    booking_id = created_booking["id"]

    original_amount = Decimal(
        created_booking["total_amount"]
    )

    original_hourly_price = Decimal(
        created_booking["base_hourly_price_at_booking"]
    )

    # Изменяем текущую стоимость помещения
    booking_connection.execute(
        """
        UPDATE rooms
        SET base_hourly_price = %s
        WHERE id = %s
        """,
        (
            Decimal("5000.00"),
            booking_dependencies["room_id"],
        ),
    )

    # Изменяем текущую стоимость услуги
    booking_connection.execute(
        """
        UPDATE services
        SET base_price = %s
        WHERE id = %s
        """,
        (
            Decimal("2000.00"),
            booking_dependencies["service_id"],
        ),
    )

    # Проверяем сохранение стоимости бронирования
    response = authorized_client.get(
        f"/bookings/{booking_id}"
    )

    assert response.status_code == 200

    booking = response.json()

    assert (
        Decimal(booking["total_amount"])
        == original_amount
    )

    assert (
        Decimal(booking["base_hourly_price_at_booking"])
        == original_hourly_price
    )

    # Проверяем сохранение стоимости услуги
    response = authorized_client.get(
        f"/bookings/{booking_id}/services"
    )

    assert response.status_code == 200

    services = response.json()

    assert len(services) == 1

    assert (
        Decimal(services[0]["unit_price_at_booking"])
        == Decimal("500.00")
    )

def test_failed_booking_does_not_reserve_room(
    authorized_client,
    booking_data,
    booking_connection,
    booking_dependencies,
    created_room,
):
    """Ошибка создания брони не должна занимать помещение."""

    room_id = created_room["id"]

    # Делаем дополнительную услугу недоступной
    booking_connection.execute(
        """
        UPDATE services
        SET is_active = FALSE
        WHERE id = %s
        """,
        (booking_dependencies["service_id"],),
    )

    # Пытаемся создать бронирование
    response = authorized_client.post(
        "/bookings",
        json=booking_data,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"

    # Проверяем отсутствие частично созданной брони
    result = booking_connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM bookings
        WHERE room_id = %s
        """,
        (room_id,),
    ).fetchone()

    assert result["count"] == 0

    # Проверяем доступность помещения через API
    response = authorized_client.get(
        "/rooms/available",
        params={
            "starts_at": booking_data["starts_at"],
            "ends_at": booking_data["ends_at"],
            "guest_count": booking_data["guest_count"],
            "branch_id": created_room["branch_id"],
        },
    )

    assert response.status_code == 200

    assert any(
        room["id"] == room_id
        for room in response.json()
    )

    # Создаём бронирование без недоступной услуги
    response = authorized_client.post(
        "/bookings",
        json={
            **booking_data,
            "services": [],
        },
    )

    assert response.status_code == 201
    assert response.json()["status"] == "pending"

    assert (
        Decimal(response.json()["total_amount"])
        == Decimal("2500.00")
    )

def test_duplicate_refund_prevention(
    authorized_client,
    created_booking,
    admin_user,
    monkeypatch,
):
    """Повторная отмена не должна создавать второй возврат."""

    booking_id = created_booking["id"]

    with monkeypatch.context() as admin:
        admin.setitem(
            app.dependency_overrides,
            get_current_user_id,
            lambda: admin_user["id"],
        )

        response = authorized_client.post(
            "/payments",
            json={"booking_id": booking_id},
        )

        assert response.status_code == 201

    # Первая отмена
    response = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    # Повторная отмена
    response = authorized_client.post(
        f"/bookings/{booking_id}/cancel"
    )

    assert response.status_code == 409

    assert (
        response.json()["code"]
        == "BOOKING_CANCEL_CONFLICT"
    )

    # Проверяем количество возвратов
    response = authorized_client.get(
        f"/bookings/{booking_id}/payments"
    )

    assert response.status_code == 200

    payments = response.json()

    refunds = [
        payment
        for payment in payments
        if payment["operation_type"] == "refund"
    ]

    assert len(payments) == 2
    assert len(refunds) == 1

    assert (
        Decimal(refunds[0]["amount"])
        == Decimal(created_booking["total_amount"])
    )