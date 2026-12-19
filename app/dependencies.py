from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.database import get_connection


def get_current_user_id() -> int:
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Необходима авторизация",
        headers={"WWW-Authenticate": "Bearer"},
    )


CurrentUserId = Annotated[int, Depends(get_current_user_id)]


def get_current_user(user_id: CurrentUserId) -> dict:
    with get_connection() as connection:
        user = connection.execute(
            """
            SELECT id, role
            FROM users
            WHERE id = %s AND is_active = TRUE
            """,
            (user_id,),
        ).fetchone()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Пользователь недоступен",
        )

    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> int:
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Необходимы права администратора",
        )

    return user["id"]


def require_client(user: CurrentUser) -> int:
    if user["role"] != "client":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Операция доступна только клиенту",
        )

    return user["id"]


def require_client_or_admin(user: CurrentUser) -> dict:
    if user["role"] not in {"client", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недостаточно прав",
        )

    return user


def require_report_access(user: CurrentUser) -> dict:
    if user["role"] not in {"manager", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Нет доступа к аналитическим отчётам",
        )

    return user


def require_catalog_access(
    request: Request,
    user: CurrentUser,
) -> None:
    if user["role"] == "admin":
        return

    if request.method == "GET":
        if user["role"] == "client":
            return

        if (
            user["role"] == "manager"
            and request.scope["route"].path == "/rooms"
        ):
            return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Недостаточно прав для выполнения операции",
    )


AdminId = Annotated[int, Depends(require_admin)]

ClientId = Annotated[int, Depends(require_client)]

BookingUser = Annotated[dict, Depends(require_client_or_admin)]

ReportUser = Annotated[dict, Depends(require_report_access)]