from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.dependencies import SensitiveValidationRoute, get_current_user, require_roles
from app.schemas.users import MAX_USER_ID, UserResponse, UserRole, UserUpdate
from app.services import users as service


router = APIRouter(prefix="/users", tags=["Пользователи"], route_class=SensitiveValidationRoute)
CurrentUser = Annotated[dict, Depends(get_current_user)]
UserId = Annotated[int, Path(gt=0, le=MAX_USER_ID)]


@router.get("", response_model=list[UserResponse], summary="Получить список пользователей")
def get_users(
    user: Annotated[dict, Depends(require_roles("admin", "manager"))],
    search: str | None = Query(default=None, max_length=255),
    role: UserRole | None = None,
    is_active: bool | None = None,
    sort_by: Literal["id", "full_name", "email", "role", "created_at"] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return service.get_users(search=search, role=role, is_active=is_active,
                             sort_by=sort_by, order=order, limit=limit, offset=offset)


@router.get("/{user_id}", response_model=UserResponse, summary="Получить пользователя")
def get_user(user_id: UserId, user: CurrentUser):
    if user["id"] != user_id and user["role"] not in {"admin", "manager"}:
        raise HTTPException(403, "Недостаточно прав")
    target = service.get_user_by_id(user_id)
    if target is None:
        raise HTTPException(404, "Пользователь не найден")
    return target


@router.patch("/{user_id}", response_model=UserResponse, summary="Изменить пользователя")
def update_user(user_id: UserId, data: UserUpdate, user: CurrentUser):
    return service.update_user(user_id, data, user["id"])


@router.patch("/{user_id}/deactivate", response_model=UserResponse,
              summary="Деактивировать пользователя")
def deactivate_user(user_id: UserId,
                    user: Annotated[dict, Depends(require_roles("admin"))]):
    return service.deactivate_user(user_id, user["id"])
