from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.dependencies import SensitiveValidationRoute, get_current_user
from app.schemas.users import TokenResponse, UserRegister, UserResponse
from app.services import auth


router = APIRouter(prefix="/auth", tags=["Авторизация"], route_class=SensitiveValidationRoute)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED,
             summary="Зарегистрировать клиента")
def register(data: UserRegister):
    return auth.register_user(data)


@router.post("/login", response_model=TokenResponse, summary="Получить JWT",
             description="В поле username укажите email. Используется OAuth2 Password Form.")
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], response: Response):
    user = auth.authenticate(form.username, form.password)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return TokenResponse(access_token=auth.create_access_token(user["id"]))


@router.get("/me", response_model=UserResponse, summary="Текущий пользователь")
def me(user: Annotated[dict, Depends(get_current_user)]):
    return user
