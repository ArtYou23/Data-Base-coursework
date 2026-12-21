import os
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash

from app.schemas.users import MAX_USER_ID, UserRegister
from app.services import users


ALGORITHM = "HS256"
ISSUER = "coworking-api"
AUDIENCE = "coworking-api"
PASSWORD_HASH = PasswordHash.recommended()
# Проверка фиктивного хеша уменьшает разницу во времени ответа при неизвестном email.
DUMMY_HASH = PASSWORD_HASH.hash(secrets.token_urlsafe(32))


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Не удалось подтвердить подлинность пользователя",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _jwt_secret() -> str:
    # Намеренно нет секретного ключа по умолчанию.
    key = os.getenv("JWT_SECRET_KEY", "")
    if len(key.encode("utf-8")) < 32:
        raise HTTPException(503, "JWT_SECRET_KEY не настроен")
    return key


def _token_minutes() -> int:
    try:
        minutes = int(os.getenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
        if not 1 <= minutes <= 1440:
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Некорректное время жизни JWT") from None
    return minutes


def hash_password(password: str) -> str:
    return PASSWORD_HASH.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return PASSWORD_HASH.verify(password, stored_hash)
    except Exception:
        # Старые тестовые данные могут содержать невалидные хеши.
        # Никогда не отдаём хеш или внутреннюю ошибку клиенту.
        return False


def register_user(data: UserRegister) -> dict:
    return users.create_user(data, hash_password(data.password.get_secret_value()))


def authenticate(email: str, password: str) -> dict:
    if not email.strip() or len(email) > 255 or len(password) > 128 or not password:
        raise unauthorized()
    user = users.get_user_for_login(email)
    stored_hash = user["password_hash"] if user is not None else DUMMY_HASH
    # Неизвестный/старый формат тоже проверяем с фиктивным Argon2-хешем.
    if not stored_hash.startswith("$argon2id$"):
        PASSWORD_HASH.verify(password, DUMMY_HASH)
        raise unauthorized()

    valid = verify_password(password, stored_hash)
    if user is None or not valid or not user["is_active"]:
        raise unauthorized()
    # Не возвращаем password_hash из слоя аутентификации.
    return {"id": user["id"]}


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=_token_minutes()),
        "type": "access",
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> int:
    key = _jwt_secret()
    try:
        if len(token) > 8192:
            raise ValueError
        payload = jwt.decode(
            token, key, algorithms=[ALGORITHM],
            issuer=ISSUER, audience=AUDIENCE,
            options={"require": ["sub", "iss", "aud", "iat", "exp", "type"]},
        )
        sub = payload["sub"]
        if (
            payload["type"] != "access" or not isinstance(sub, str)
            or not sub.isascii() or not sub.isdecimal() or len(sub) > 19
        ):
            raise ValueError
        user_id = int(sub)
        if not 1 <= user_id <= MAX_USER_ID:
            raise ValueError
        return user_id
    except (InvalidTokenError, ValueError, TypeError, KeyError):
        raise unauthorized() from None
