from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.database import get_connection


def get_current_user_id() -> int:
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Необходима авторизация",
    )


CurrentUserId = Annotated[int, Depends(get_current_user_id)]


def require_admin(user_id: CurrentUserId) -> int:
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

    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Необходимы права администратора",
        )

    return user["id"]