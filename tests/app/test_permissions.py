import psycopg
import pytest

from app.database import get_connection


def test_application_database_role(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT
                current_user AS username,
                session_user AS login,
                current_database() AS database_name
            """
        ).fetchone()

    assert result["username"] == "coworking_app"
    assert result["login"] == "coworking_app"
    assert result["database_name"] == "coworking_test"


def test_application_is_not_superuser(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT
                rolsuper,
                rolcreatedb,
                rolcreaterole
            FROM pg_roles
            WHERE rolname = current_user
            """
        ).fetchone()

    assert result["rolsuper"] is False
    assert result["rolcreatedb"] is False
    assert result["rolcreaterole"] is False


def test_application_can_read_rooms(client):
    with get_connection() as connection:
        result = connection.execute(
            "SELECT id FROM rooms LIMIT 1"
        ).fetchall()

    assert isinstance(result, list)


def test_application_can_manage_branches(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT
                has_table_privilege(
                    current_user, 'branches', 'INSERT'
                ) AS can_insert,
                has_table_privilege(
                    current_user, 'branches', 'UPDATE'
                ) AS can_update,
                has_table_privilege(
                    current_user, 'branches', 'DELETE'
                ) AS can_delete
            """
        ).fetchone()

    assert result["can_insert"] is True
    assert result["can_update"] is True
    assert result["can_delete"] is True


def test_application_cannot_read_audit_log(client):
    with get_connection() as connection:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with connection.transaction():
                connection.execute(
                    "SELECT * FROM audit_log LIMIT 1"
                )


def test_application_cannot_insert_bookings(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_table_privilege(
                current_user,
                'bookings',
                'INSERT'
            ) AS allowed
            """
        ).fetchone()

    assert result["allowed"] is False


def test_application_cannot_insert_payments(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_table_privilege(
                current_user,
                'payments',
                'INSERT'
            ) AS allowed
            """
        ).fetchone()

    assert result["allowed"] is False


def test_application_cannot_change_booking_amount(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_column_privilege(
                current_user,
                'bookings',
                'total_amount',
                'UPDATE'
            ) AS allowed
            """
        ).fetchone()

    assert result["allowed"] is False


def test_application_can_change_booking_status(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_column_privilege(
                current_user,
                'bookings',
                'status',
                'UPDATE'
            ) AS allowed
            """
        ).fetchone()

    assert result["allowed"] is True


def test_application_cannot_create_tables(client):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_schema_privilege(
                current_user,
                'public',
                'CREATE'
            ) AS allowed
            """
        ).fetchone()

    assert result["allowed"] is False


@pytest.mark.parametrize(
    "function_signature",
    [
        (
            "create_booking(bigint,bigint,bigint,"
            "timestamptz,timestamptz,integer,jsonb)"
        ),
        "confirm_booking_payment(bigint)",
        "cancel_booking(bigint)",
        "reschedule_booking(bigint,timestamptz,timestamptz)",
    ],
)
def test_application_can_execute_business_functions(
    client,
    function_signature,
):
    with get_connection() as connection:
        result = connection.execute(
            """
            SELECT has_function_privilege(
                current_user,
                %s::text,
                'EXECUTE'
            ) AS allowed
            """,
            (function_signature,),
        ).fetchone()

    assert result["allowed"] is True