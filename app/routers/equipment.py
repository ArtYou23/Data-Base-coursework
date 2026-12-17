from app.routers.catalog import create_catalog_router
from app.schemas.equipment import (
    EquipmentCreate,
    EquipmentResponse,
    EquipmentUpdate,
)
from app.services.catalog import CatalogService


service = CatalogService(
    table="equipment",
    fields=("name", "unit"),
)

router = create_catalog_router(
    prefix="/equipment",
    tag="Оборудование",
    service=service,
    create_schema=EquipmentCreate,
    update_schema=EquipmentUpdate,
    response_schema=EquipmentResponse,
)