from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, status

from pydantic import AwareDatetime, Field
from app.database import get_connection
from app.routers.bookings import CurrentUserId
from app.schemas.rooms import (
    AvailableRoomResponse,
    RoomCreate,
    RoomEquipmentCreate,
    RoomEquipmentResponse,
    RoomResponse,
    RoomUpdate,
)

from app.services import rooms as room_service


router = APIRouter(
    prefix="/rooms",
    tags=["Помещения"],
)


@router.post(
    "",
    response_model=RoomResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать помещение",
)
def create_room(room: RoomCreate):
    return room_service.create_room(room)


@router.get(
    "",
    response_model=list[RoomResponse],
    summary="Получить список помещений",
)
def get_rooms(
    name: str | None = Query(default=None, max_length=100),
    branch_id: int | None = Query(default=None, gt=0),
    room_type_id: int | None = Query(default=None, gt=0),
    capacity_min: int | None = Query(default=None, gt=0),
    price_max: Decimal | None = Query(default=None, ge=0),
    room_status: Literal["active", "inactive"] | None = Query(
        default=None,
        alias="status",
    ),
    sort_by: Literal[
        "id",
        "name",
        "capacity",
        "base_hourly_price",
    ] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return room_service.get_rooms(
        name=name,
        branch_id=branch_id,
        room_type_id=room_type_id,
        capacity_min=capacity_min,
        price_max=price_max,
        status=room_status,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/available",
    response_model=list[AvailableRoomResponse],
    summary="Поиск свободных помещений",
)
def get_available_rooms(
    user_id: CurrentUserId,
    starts_at: AwareDatetime,
    ends_at: AwareDatetime,
    guest_count: int = Query(gt=0),
    branch_id: int | None = Query(default=None, gt=0),
    room_type_id: int | None = Query(default=None, gt=0),
    equipment_ids: Annotated[
        list[Annotated[int, Field(gt=0)]] | None,
        Query(description="Все необходимые виды оборудования; параметр можно повторять"),
    ] = None,
    price_max: Decimal | None = Query(default=None, ge=0),
    sort_by: Literal[
        "id",
        "name",
        "capacity",
        "base_hourly_price",
    ] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if starts_at >= ends_at:
        raise HTTPException(
            status_code=422,
            detail="Время окончания должно быть позже времени начала",
        )

    with get_connection() as connection:
        user = connection.execute(
            """
            SELECT role
            FROM users
            WHERE id = %s AND is_active = TRUE
            """,
            (user_id,),
        ).fetchone()

    if user is None or user["role"] not in {"client", "admin"}:
        raise HTTPException(
            status_code=403,
            detail="Недостаточно прав",
        )

    rooms = room_service.get_rooms(
        name=None,
        branch_id=branch_id,
        room_type_id=room_type_id,
        capacity_min=guest_count,
        price_max=price_max,
        status="active",
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
        starts_at=starts_at,
        ends_at=ends_at,
        equipment_ids=equipment_ids,
    )

    return [
        {
            **room,
            "starts_at": starts_at,
            "ends_at": ends_at,
        }
        for room in rooms
    ]

@router.get(
    "/{room_id}",
    response_model=RoomResponse,
    summary="Получить помещение по ID",
)
def get_room_by_id(room_id: int = Path(gt=0)):
    room = room_service.get_room_by_id(room_id)

    if room is None:
        raise HTTPException(
            status_code=404,
            detail="Помещение не найдено",
        )

    return room


@router.patch(
    "/{room_id}",
    response_model=RoomResponse,
    summary="Изменить помещение",
)
def update_room(
    room: RoomUpdate,
    room_id: int = Path(gt=0),
):
    result = room_service.update_room(room_id, room)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Помещение не найдено",
        )

    return result


@router.delete(
    "/{room_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить помещение",
)
def delete_room(room_id: int = Path(gt=0)):
    result = room_service.delete_room(room_id)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Помещение не найдено",
        )


@router.get(
    "/{room_id}/equipment",
    response_model=list[RoomEquipmentResponse],
    summary="Получить оснащение помещения",
)
def get_room_equipment(room_id: int = Path(gt=0)):
    if room_service.get_room_by_id(room_id) is None:
        raise HTTPException(
            status_code=404,
            detail="Помещение не найдено",
        )

    return room_service.get_room_equipment(room_id)


@router.put(
    "/{room_id}/equipment/{equipment_id}",
    response_model=RoomEquipmentResponse,
    summary="Назначить оборудование или изменить количество",
)
def set_room_equipment(
    data: RoomEquipmentCreate,
    room_id: int = Path(gt=0),
    equipment_id: int = Path(gt=0),
):
    return room_service.set_room_equipment(
        room_id=room_id,
        equipment_id=equipment_id,
        quantity=data.quantity,
    )


@router.delete(
    "/{room_id}/equipment/{equipment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Снять оборудование с помещения",
)
def delete_room_equipment(
    room_id: int = Path(gt=0),
    equipment_id: int = Path(gt=0),
):
    result = room_service.delete_room_equipment(
        room_id,
        equipment_id,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Оборудование не назначено помещению",
        )
