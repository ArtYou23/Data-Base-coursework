from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query, status
from pydantic import BaseModel

from app.services.catalog import CatalogService


def create_catalog_router(
    prefix: str,
    tag: str,
    service: CatalogService,
    create_schema: type[BaseModel],
    update_schema: type[BaseModel],
    response_schema: type[BaseModel],
) -> APIRouter:
    router = APIRouter(
        prefix=prefix,
        tags=[tag],
    )

    @router.post(
        "",
        response_model=response_schema,
        status_code=status.HTTP_201_CREATED,
        summary="Создать запись",
    )
    def create_item(item: create_schema):
        return service.create(item.model_dump())

    @router.get(
        "",
        response_model=list[response_schema],
        summary="Получить список записей",
    )
    def get_items(
        name: str | None = Query(default=None, max_length=120),
        sort_by: Literal["id", "name"] = "id",
        order: Literal["asc", "desc"] = "asc",
        limit: int = Query(default=10, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        return service.get_all(
            name=name,
            sort_by=sort_by,
            order=order,
            limit=limit,
            offset=offset,
        )

    @router.get(
        "/{item_id}",
        response_model=response_schema,
        summary="Получить запись по ID",
    )
    def get_item(item_id: int = Path(gt=0)):
        result = service.get_by_id(item_id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Запись не найдена",
            )

        return result

    @router.patch(
        "/{item_id}",
        response_model=response_schema,
        summary="Изменить запись",
    )
    def update_item(
        item: update_schema,
        item_id: int = Path(gt=0),
    ):
        data = item.model_dump(exclude_unset=True)

        result = service.update(item_id, data)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Запись не найдена",
            )

        return result

    @router.delete(
        "/{item_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        summary="Удалить запись",
    )
    def delete_item(item_id: int = Path(gt=0)):
        result = service.delete(item_id)

        if result is None:
            raise HTTPException(
                status_code=404,
                detail="Запись не найдена",
            )

    return router