from typing import Literal
from app.schemas.errors import ErrorResponse
from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import AwareDatetime

from app.schemas.maintenance import (
    MaintenanceCreate,
    MaintenanceResponse,
    MaintenanceUpdate,
)
from app.services import maintenance as maintenance_service
from app.dependencies import require_admin

router = APIRouter(
    prefix="/maintenance-blocks",
    tags=["Техническое обслуживание"],
)


@router.post(
    "",
    dependencies=[Depends(require_admin)],
    response_model=MaintenanceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать техническую блокировку",
    responses={
    409: {
        "model": ErrorResponse,
        "description": "Конфликт с бронью или обслуживанием",
    },
},
)
def create_maintenance_block(data: MaintenanceCreate):
    return maintenance_service.create_maintenance_block(data)


@router.get(
    "",
    response_model=list[MaintenanceResponse],
    summary="Получить список технических блокировок",
)
def get_maintenance_blocks(
    room_id: int | None = Query(default=None, gt=0),
    starts_at: AwareDatetime | None = None,
    ends_at: AwareDatetime | None = None,
    sort_by: Literal["id", "starts_at", "ends_at"] = "starts_at",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if (
        starts_at is not None
        and ends_at is not None
        and starts_at >= ends_at
    ):
        raise HTTPException(
            status_code=422,
            detail="Некорректный интервал времени",
        )

    return maintenance_service.get_maintenance_blocks(
        room_id=room_id,
        starts_at=starts_at,
        ends_at=ends_at,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{block_id}",
    response_model=MaintenanceResponse,
    summary="Получить техническую блокировку по ID",
    responses={
        404: {
            "model": ErrorResponse,
            "description": "Техническая блокировка не найдена",
        },
    },
)

def get_maintenance_block_by_id(block_id: int = Path(gt=0)):
    block = maintenance_service.get_maintenance_block_by_id(
        block_id
    )

    if block is None:
        raise HTTPException(
            status_code=404,
            detail="Техническая блокировка не найдена",
        )

    return block


@router.patch(
    "/{block_id}",
    dependencies=[Depends(require_admin)],
    response_model=MaintenanceResponse,
    summary="Изменить техническую блокировку",
    responses={
        404: {
            "model": ErrorResponse,
            "description": "Техническая блокировка не найдена",
        },
        409: {
            "model": ErrorResponse,
            "description": "Конфликт с бронью или обслуживанием",
        },
    },
)
def update_maintenance_block(
    data: MaintenanceUpdate,
    block_id: int = Path(gt=0),
):
    block = maintenance_service.update_maintenance_block(
        block_id,
        data,
    )

    if block is None:
        raise HTTPException(
            status_code=404,
            detail="Техническая блокировка не найдена",
        )

    return block