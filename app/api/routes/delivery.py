
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies.permissions import require_permission
from app.core.permissions import (
    DELIVERY_VIEW,
    DELIVERY_MANAGE,
    DELIVERY_APPROVE,
)
from app.database.session import get_db
from app.models.user import User

from app.schemas.delivery import (
    DispatchLocationCreate,
    DispatchLocationResponse,
    DeliveryZoneCreate,
    DeliveryZoneUpdate,
    DeliveryZoneResponse,
    PickupPointCreate,
    PickupPointUpdate,
    PickupPointApproval,
    PickupPointResponse,
    DeliveryQuoteCreate,
    DeliveryQuoteResponse,
    CustomerDeliveryQuoteResponse,
    ManualDeliveryQuoteSet,
)

from app.services.delivery_service import (
    list_dispatch_locations,
    create_dispatch_location,
    list_delivery_zones,
    get_delivery_zone,
    create_delivery_zone,
    update_delivery_zone,
    list_pickup_points,
    get_available_pickup_points,
    create_pickup_point,
    update_pickup_point,
    approve_pickup_point,
)

from app.services.delivery_quote_service import (
    create_delivery_quote,
    get_customer_delivery_quote,
    set_manual_delivery_quote,
    list_pending_manual_delivery_quotes,
)


router = APIRouter(
    prefix="/delivery",
    tags=["Delivery"],
)


# ============================================================
# DISPATCH LOCATIONS
# ============================================================

@router.get(
    "/dispatch-locations",
    response_model=list[DispatchLocationResponse],
)
def get_dispatch_locations(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_dispatch_locations(
        db=db,
        include_inactive=True,
    )


@router.post(
    "/dispatch-locations",
    response_model=DispatchLocationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_dispatch_location_endpoint(
    payload: DispatchLocationCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_dispatch_location(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


# ============================================================
# DELIVERY ZONES
# ============================================================

@router.get(
    "/zones",
    response_model=list[DeliveryZoneResponse],
)
def get_delivery_zones(
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return list_delivery_zones(
        db=db,
        include_inactive=False,
    )


@router.get(
    "/zones/{zone_id}",
    response_model=DeliveryZoneResponse,
)
def get_delivery_zone_detail(
    zone_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    zone = get_delivery_zone(db, zone_id)

    if zone is None or not zone.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    return zone


@router.get(
    "/admin/zones",
    response_model=list[DeliveryZoneResponse],
)
def get_all_delivery_zones(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_delivery_zones(
        db=db,
        include_inactive=True,
    )


@router.post(
    "/zones",
    response_model=DeliveryZoneResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_zone_endpoint(
    payload: DeliveryZoneCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_delivery_zone(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/zones/{zone_id}",
    response_model=DeliveryZoneResponse,
)
def update_delivery_zone_endpoint(
    zone_id: int,
    payload: DeliveryZoneUpdate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        zone = update_delivery_zone(
            db=db,
            zone_id=zone_id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if zone is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    return zone


# ============================================================
# CUSTOMER-FACING PICKUP POINTS
# ============================================================

@router.get(
    "/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_public_pickup_points(
    zone_id: int | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    return list_pickup_points(
        db=db,
        include_unapproved=False,
        zone_id=zone_id,
    )


@router.get(
    "/zones/{zone_id}/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_zone_pickup_points(
    zone_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    zone = get_delivery_zone(db, zone_id)

    if zone is None or not zone.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery zone not found.",
        )

    if zone.delivery_method != "park_to_park":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This delivery zone does not use park-to-park delivery.",
        )

    return get_available_pickup_points(
        db=db,
        zone_id=zone_id,
    )


# ============================================================
# PICKUP POINT ADMINISTRATION
# ============================================================

@router.get(
    "/admin/pickup-points",
    response_model=list[PickupPointResponse],
)
def get_all_pickup_points(
    zone_id: int | None = None,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_pickup_points(
        db=db,
        include_unapproved=True,
        zone_id=zone_id,
    )


@router.post(
    "/pickup-points",
    response_model=PickupPointResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pickup_point_endpoint(
    payload: PickupPointCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return create_pickup_point(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.patch(
    "/pickup-points/{pickup_point_id}",
    response_model=PickupPointResponse,
)
def update_pickup_point_endpoint(
    pickup_point_id: int,
    payload: PickupPointUpdate,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        pickup_point = update_pickup_point(
            db=db,
            pickup_point_id=pickup_point_id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if pickup_point is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pickup point not found.",
        )

    return pickup_point


@router.patch(
    "/pickup-points/{pickup_point_id}/approval",
    response_model=PickupPointResponse,
)
def approve_or_reject_pickup_point_endpoint(
    pickup_point_id: int,
    payload: PickupPointApproval,
    current_user: User = Depends(
        require_permission(DELIVERY_APPROVE)
    ),
    db: Session = Depends(get_db),
):
    try:
        pickup_point = approve_pickup_point(
            db=db,
            pickup_point_id=pickup_point_id,
            approved=payload.approved,
            acting_user_id=current_user.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if pickup_point is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pickup point not found.",
        )

    return pickup_point


# ============================================================
# CUSTOMER DELIVERY QUOTATIONS
# ============================================================

@router.post(
    "/quotes",
    response_model=CustomerDeliveryQuoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_quote_endpoint(
    payload: DeliveryQuoteCreate,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        # Road distance is deliberately not accepted from
        # the customer or frontend.
        return create_delivery_quote(
            db=db,
            customer_id=current_user.id,
            data=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/quotes/{quote_id}",
    response_model=CustomerDeliveryQuoteResponse,
)
def get_delivery_quote_endpoint(
    quote_id: int,
    current_user: User = Depends(
        require_permission(DELIVERY_VIEW)
    ),
    db: Session = Depends(get_db),
):
    try:
        return get_customer_delivery_quote(
            db=db,
            quote_id=quote_id,
            customer_id=current_user.id,
        )
    except ValueError as exc:
        message = str(exc)

        error_status = (
            status.HTTP_404_NOT_FOUND
            if message == "Delivery quote not found."
            else status.HTTP_409_CONFLICT
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        ) from exc


# ============================================================
# MANUAL DELIVERY QUOTATIONS
# Manager access only.
# ============================================================

@router.get(
    "/admin/quotes/pending",
    response_model=list[DeliveryQuoteResponse],
)
def get_pending_manual_delivery_quotes_endpoint(
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    return list_pending_manual_delivery_quotes(db)


@router.patch(
    "/admin/quotes/{quote_id}/manual-price",
    response_model=DeliveryQuoteResponse,
)
def set_manual_delivery_price_endpoint(
    quote_id: int,
    payload: ManualDeliveryQuoteSet,
    current_user: User = Depends(
        require_permission(DELIVERY_MANAGE)
    ),
    db: Session = Depends(get_db),
):
    try:
        return set_manual_delivery_quote(
            db=db,
            quote_id=quote_id,
            acting_user_id=current_user.id,
            data=payload,
        )
    except ValueError as exc:
        message = str(exc)

        error_status = (
            status.HTTP_404_NOT_FOUND
            if message == "Delivery quote not found."
            else status.HTTP_409_CONFLICT
        )

        raise HTTPException(
            status_code=error_status,
            detail=message,
        ) from exc
