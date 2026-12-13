from typing import Optional

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from backend.core.security import require_admin
from backend.database.session import get_db
from backend.schemas.common import PaginatedResponse
from backend.schemas.feeder import (
    FeederCreate,
    FeederResponse,
    FeederStatus,
    FeederUpdate,
)
from backend.services import feeder_service

router = APIRouter(
    prefix="/api/feeders",
    tags=["Feeders"],
    dependencies=[Depends(require_admin)],
)


@router.get(
    "",
    response_model=PaginatedResponse[FeederResponse],
    summary="List feeders",
    description="Retrieve a paginated list of electrical distribution feeders with optional status and search filters.",
)
def list_feeders(
    status_filter: Optional[FeederStatus] = Query(
        default=None,
        alias="status",
        description="Filter feeders by operational status.",
    ),
    search: Optional[str] = Query(
        default=None,
        min_length=1,
        max_length=100,
        description="Case-insensitive substring match against feeder_code or name.",
    ),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum items to return."),
    offset: int = Query(default=0, ge=0, description="Number of items to skip."),
    db: Session = Depends(get_db),
) -> PaginatedResponse[FeederResponse]:
    items, total = feeder_service.list_feeders(
        db,
        status=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[FeederResponse](
        items=[FeederResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{feeder_id}",
    response_model=FeederResponse,
    summary="Get feeder by ID",
    description="Retrieve metadata for a single feeder by its unique feeder_id.",
)
def get_feeder(
    feeder_id: int = Path(..., gt=0, description="Unique feeder ID."),
    db: Session = Depends(get_db),
) -> FeederResponse:
    feeder = feeder_service.get_feeder_by_id(db, feeder_id)
    return FeederResponse.model_validate(feeder)


@router.post(
    "",
    response_model=FeederResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create feeder",
    description="Register a new electrical distribution feeder.",
)
def create_feeder(
    payload: FeederCreate,
    db: Session = Depends(get_db),
) -> FeederResponse:
    feeder = feeder_service.create_feeder(db, payload)
    return FeederResponse.model_validate(feeder)


@router.patch(
    "/{feeder_id}",
    response_model=FeederResponse,
    summary="Update feeder",
    description="Partially update an existing feeder's metadata or status.",
)
def update_feeder(
    payload: FeederUpdate,
    feeder_id: int = Path(..., gt=0, description="Unique feeder ID."),
    db: Session = Depends(get_db),
) -> FeederResponse:
    feeder = feeder_service.update_feeder(db, feeder_id, payload)
    return FeederResponse.model_validate(feeder)
