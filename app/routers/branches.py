from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.schemas.branches import (
    BranchCreate,
    BranchResponse,
    BranchUpdate,
)
from app.services import branches as branch_service


router = APIRouter(
    prefix="/branches",
    tags=["Филиалы"],
)


@router.post(
    "",
    response_model=BranchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Создать филиал",
)
def create_branch(branch: BranchCreate):
    return branch_service.create_branch(branch)


@router.get(
    "",
    response_model=list[BranchResponse],
    summary="Получить список филиалов",
)
def get_branches(
    name: str | None = Query(default=None, max_length=120),
    sort_by: Literal["id", "name", "address"] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: int = Query(default=10, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return branch_service.get_branches(
        name=name,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{branch_id}",
    response_model=BranchResponse,
    summary="Получить филиал по ID",
)
def get_branch_by_id(branch_id: int = Path(gt=0)):
    branch = branch_service.get_branch_by_id(branch_id)

    if branch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Филиал не найден",
        )

    return branch


@router.patch(
    "/{branch_id}",
    response_model=BranchResponse,
    summary="Изменить филиал",
)
def update_branch(
    branch: BranchUpdate,
    branch_id: int = Path(gt=0),
):
    updated_branch = branch_service.update_branch(branch_id, branch)

    if updated_branch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Филиал не найден",
        )

    return updated_branch


@router.delete(
    "/{branch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить филиал",
)
def delete_branch(branch_id: int = Path(gt=0)):
    deleted_branch = branch_service.delete_branch(branch_id)

    if deleted_branch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Филиал не найден",
        )