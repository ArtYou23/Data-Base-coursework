from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.schemas.users import UserRole
from app.services import auth, users


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/auth/login",
)


def get_current_user_id(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> int:
    return auth.decode_access_token(token)


CurrentUserId = Annotated[int, Depends(get_current_user_id)]


def get_current_user(user_id: CurrentUserId) -> dict:
    user = users.get_user_by_id(user_id)

    if user is None or not user["is_active"]:
        raise auth.unauthorized()

    return user


CurrentUser = Annotated[dict, Depends(get_current_user)]


def require_roles(*roles: UserRole):
    if not roles or not set(roles).issubset(
        {"client", "admin", "manager"}
    ):
        raise ValueError("Укажите допустимые роли")

    def check_role(user: CurrentUser) -> dict:
        if user["role"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Недостаточно прав",
            )

        return user

    return check_role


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