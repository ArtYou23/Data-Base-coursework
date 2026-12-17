from app.routers.catalog import create_catalog_router
from app.schemas.services import (
    ServiceCreate,
    ServiceResponse,
    ServiceUpdate,
)
from app.services.catalog import CatalogService


service = CatalogService(
    table="services",
    fields=("name", "base_price", "is_active"),
)

router = create_catalog_router(
    prefix="/services",
    tag="Дополнительные услуги",
    service=service,
    create_schema=ServiceCreate,
    update_schema=ServiceUpdate,
    response_schema=ServiceResponse,
)