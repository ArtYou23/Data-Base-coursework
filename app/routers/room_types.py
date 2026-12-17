from app.routers.catalog import create_catalog_router
from app.schemas.room_types import (
    RoomTypeCreate,
    RoomTypeResponse,
    RoomTypeUpdate,
)
from app.services.catalog import CatalogService


service = CatalogService(
    table="room_types",
    fields=("name", "description"),
)

router = create_catalog_router(
    prefix="/room-types",
    tag="Типы помещений",
    service=service,
    create_schema=RoomTypeCreate,
    update_schema=RoomTypeUpdate,
    response_schema=RoomTypeResponse,
)