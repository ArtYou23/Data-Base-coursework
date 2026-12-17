from fastapi import HTTPException, Path, Query, status

from app.routers.catalog import create_catalog_router
from app.schemas.tariffs import (
    TariffCreate,
    TariffRateClose,
    TariffRateCreate,
    TariffRateResponse,
    TariffResponse,
    TariffUpdate,
)
from app.services import tariffs as tariff_service


router = create_catalog_router(
    prefix="/tariffs",
    tag="Тарифы",
    service=tariff_service.tariff_service,
    create_schema=TariffCreate,
    update_schema=TariffUpdate,
    response_schema=TariffResponse,
)


def check_tariff_exists(tariff_id: int):
    tariff = tariff_service.tariff_service.get_by_id(tariff_id)

    if tariff is None:
        raise HTTPException(
            status_code=404,
            detail="Тариф не найден",
        )


@router.post(
    "/{tariff_id}/rates",
    response_model=TariffRateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Добавить тарифную ставку",
)
def create_rate(
    rate: TariffRateCreate,
    tariff_id: int = Path(gt=0),
):
    check_tariff_exists(tariff_id)

    return tariff_service.create_rate(tariff_id, rate)


@router.get(
    "/{tariff_id}/rates",
    response_model=list[TariffRateResponse],
    summary="Получить историю тарифных ставок",
)
def get_rates(
    tariff_id: int = Path(gt=0),
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    check_tariff_exists(tariff_id)

    return tariff_service.get_rates(
        tariff_id=tariff_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{tariff_id}/rates/current",
    response_model=TariffRateResponse,
    summary="Получить действующую ставку",
)
def get_current_rate(tariff_id: int = Path(gt=0)):
    rate = tariff_service.get_current_rate(tariff_id)

    if rate is None:
        raise HTTPException(
            status_code=404,
            detail="Действующая тарифная ставка не найдена",
        )

    return rate


@router.patch(
    "/{tariff_id}/rates/{rate_id}/close",
    response_model=TariffRateResponse,
    summary="Установить дату окончания ставки",
)
def close_rate(
    data: TariffRateClose,
    tariff_id: int = Path(gt=0),
    rate_id: int = Path(gt=0),
):
    rate = tariff_service.close_rate(
        tariff_id=tariff_id,
        rate_id=rate_id,
        data=data,
    )

    if rate is None:
        raise HTTPException(
            status_code=409,
            detail="Ставка отсутствует или её нельзя закрыть указанной датой",
        )

    return rate