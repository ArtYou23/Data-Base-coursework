from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import OAuth2PasswordBearer

from app.schemas.users import UserRole
from app.services import auth, users


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


class SensitiveValidationRoute(APIRoute):
    """Не возвращаем исходные значения из ошибочных запросов (в том числе пароли)."""

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request):
            try:
                return await original(request)
            except RequestValidationError as exc:
                details = [
                    {key: error[key] for key in ("loc", "msg", "type") if key in error}
                    for error in exc.errors()
                ]
                return JSONResponse(status_code=422, content={"detail": details})

        return handler


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]) -> dict:
    user_id = auth.decode_access_token(token)
    user = users.get_user_by_id(user_id)
    if user is None or not user["is_active"]:
        raise auth.unauthorized()
    # Роль читается из БД, а не из потенциально устаревшего JWT.
    return user


def get_current_user_id(user: Annotated[dict, Depends(get_current_user)]) -> int:
    return user["id"]


def require_roles(*roles: UserRole):
    if not roles or not set(roles).issubset({"client", "admin", "manager"}):
        raise ValueError("Укажите допустимые роли")

    def check_role(user: Annotated[dict, Depends(get_current_user)]) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Недостаточно прав")
        return user

    return check_role
