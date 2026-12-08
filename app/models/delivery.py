
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base


class DispatchLocation(Base):
    """TEM-TECH branches approved to dispatch online orders."""

    __tablename__ = "dispatch_locations"

    __table_args__ = (
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL)",
            name="ck_dispatch_locations_coordinate_pair",
        ),
        Index(
            "uq_dispatch_locations_single_default",
            "is_default",
            unique=True,
            postgresql_where=text("is_default = true"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(
        String(100), default="Nigeria", server_default="Nigeria"
    )
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    is_default: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class DeliveryZone(Base):
    """Configured delivery areas and their delivery rules."""

    __tablename__ = "delivery_zones"

    __table_args__ = (
        CheckConstraint(
            "delivery_method IN ('home_delivery', 'park_to_park')",
            name="ck_delivery_zones_delivery_method",
        ),
        CheckConstraint(
            "default_pricing_method IN "
            "('distance_based', 'fixed_rate', 'manual_quote')",
            name="ck_delivery_zones_pricing_method",
        ),
        Index(
            "ix_delivery_zones_destination",
            "country",
            "state",
            "lga",
            "city",
            "is_active",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    delivery_method: Mapped[str] = mapped_column(String(30), nullable=False)
    default_pricing_method: Mapped[str] = mapped_column(
        String(30),
        default="distance_based",
        server_default="distance_based",
    )
    country: Mapped[str] = mapped_column(
        String(100), default="Nigeria", server_default="Nigeria"
    )
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    lga: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    area: Mapped[str | None] = mapped_column(String(150))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    fixed_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    base_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    per_km_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    minimum_fee: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    currency: Mapped[str] = mapped_column(
        String(3), default="NGN", server_default="NGN"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class PickupPoint(Base):
    """A transport park approved by TEM-TECH."""

    __tablename__ = "pickup_points"

    __table_args__ = (
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL)",
            name="ck_pickup_points_coordinate_pair",
        ),
        Index(
            "ix_pickup_points_zone_approval",
            "delivery_zone_id",
            "is_approved",
            "is_active",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    delivery_zone_id: Mapped[int] = mapped_column(
        ForeignKey("delivery_zones.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    operator_name: Mapped[str | None] = mapped_column(String(180))
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str | None] = mapped_column(String(150))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    lga: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(
        String(100), default="Nigeria", server_default="Nigeria"
    )
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    google_place_id: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(30))
    is_approved: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class DeliveryQuote(Base):
    """A delivery price calculated by the backend or approved by staff."""

    __tablename__ = "delivery_quotes"

    __table_args__ = (
        CheckConstraint(
            "delivery_method IN ('home_delivery', 'park_to_park')",
            name="ck_delivery_quotes_delivery_method",
        ),
        CheckConstraint(
            "pricing_method IN "
            "('distance_based', 'fixed_rate', 'manual_quote')",
            name="ck_delivery_quotes_pricing_method",
        ),
        CheckConstraint(
            "status IN ('draft', 'manual_review', 'quoted', "
            "'expired', 'used', 'cancelled')",
            name="ck_delivery_quotes_status",
        ),
        CheckConstraint(
            "delivery_fee IS NULL OR delivery_fee >= 0",
            name="ck_delivery_quotes_fee_nonnegative",
        ),
        CheckConstraint(
            "status NOT IN ('quoted', 'used') OR delivery_fee IS NOT NULL",
            name="ck_delivery_quotes_fee_required",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    quote_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )
    dispatch_location_id: Mapped[int] = mapped_column(
        ForeignKey("dispatch_locations.id"), nullable=False
    )
    delivery_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("delivery_zones.id")
    )
    pickup_point_id: Mapped[int | None] = mapped_column(
        ForeignKey("pickup_points.id")
    )

    dispatch_location_name: Mapped[str] = mapped_column(
        String(150), nullable=False
    )
    dispatch_address_line: Mapped[str] = mapped_column(
        String(255), nullable=False
    )
    dispatch_city: Mapped[str] = mapped_column(String(100), nullable=False)
    dispatch_state: Mapped[str] = mapped_column(String(100), nullable=False)

    pickup_point_name: Mapped[str | None] = mapped_column(String(180))
    pickup_point_address: Mapped[str | None] = mapped_column(String(255))
    pickup_point_city: Mapped[str | None] = mapped_column(String(100))
    pickup_point_state: Mapped[str | None] = mapped_column(String(100))

    delivery_method: Mapped[str] = mapped_column(String(30), nullable=False)
    pricing_method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="draft", server_default="draft"
    )

    recipient_name: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str | None] = mapped_column(String(150))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    lga: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(
        String(100), default="Nigeria", server_default="Nigeria"
    )
    delivery_instructions: Mapped[str | None] = mapped_column(Text)

    destination_latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    destination_longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    route_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    delivery_fee: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(
        String(3), default="NGN", server_default="NGN"
    )

    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    internal_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class OrderDelivery(Base):
    """Delivery details and fee preserved against an order."""

    __tablename__ = "order_deliveries"

    __table_args__ = (
        CheckConstraint(
            "delivery_method IN ('home_delivery', 'park_to_park')",
            name="ck_order_deliveries_delivery_method",
        ),
        CheckConstraint(
            "pricing_method IN "
            "('distance_based', 'fixed_rate', 'manual_quote')",
            name="ck_order_deliveries_pricing_method",
        ),
        CheckConstraint(
            "status IN ('pending', 'preparing', 'ready_for_dispatch', "
            "'dispatched', 'in_transit', 'arrived_at_pickup_point', "
            "'delivered', 'failed', 'returned', 'cancelled')",
            name="ck_order_deliveries_status",
        ),
        CheckConstraint(
            "delivery_fee >= 0",
            name="ck_order_deliveries_fee_nonnegative",
        ),
        UniqueConstraint(
            "delivery_quote_id",
            name="uq_order_deliveries_delivery_quote",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id"), unique=True, nullable=False, index=True
    )
    delivery_quote_id: Mapped[int | None] = mapped_column(
        ForeignKey("delivery_quotes.id")
    )
    dispatch_location_id: Mapped[int] = mapped_column(
        ForeignKey("dispatch_locations.id"), nullable=False
    )
    delivery_zone_id: Mapped[int | None] = mapped_column(
        ForeignKey("delivery_zones.id")
    )
    pickup_point_id: Mapped[int | None] = mapped_column(
        ForeignKey("pickup_points.id")
    )

    dispatch_location_name: Mapped[str] = mapped_column(
        String(150), nullable=False
    )
    dispatch_address_line: Mapped[str] = mapped_column(
        String(255), nullable=False
    )
    dispatch_city: Mapped[str] = mapped_column(String(100), nullable=False)
    dispatch_state: Mapped[str] = mapped_column(String(100), nullable=False)

    pickup_point_name: Mapped[str | None] = mapped_column(String(180))
    pickup_point_address: Mapped[str | None] = mapped_column(String(255))
    pickup_point_city: Mapped[str | None] = mapped_column(String(100))
    pickup_point_state: Mapped[str | None] = mapped_column(String(100))

    delivery_method: Mapped[str] = mapped_column(String(30), nullable=False)
    pricing_method: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(
        String(40), default="pending", server_default="pending"
    )

    recipient_name: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(30), nullable=False)
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    area: Mapped[str | None] = mapped_column(String(150))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    lga: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(
        String(100), default="Nigeria", server_default="Nigeria"
    )
    delivery_instructions: Mapped[str | None] = mapped_column(Text)

    destination_latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    destination_longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    route_distance_km: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    delivery_fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), default="NGN", server_default="NGN"
    )

    tracking_reference: Mapped[str | None] = mapped_column(
        String(60), unique=True
    )
    transport_operator: Mapped[str | None] = mapped_column(String(180))
    transport_contact_phone: Mapped[str | None] = mapped_column(String(30))
    transport_consignment_reference: Mapped[str | None] = mapped_column(
        String(100)
    )
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class DeliveryTrackingEvent(Base):
    """Historical delivery status and location updates."""

    __tablename__ = "delivery_tracking_events"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'preparing', 'ready_for_dispatch', "
            "'dispatched', 'in_transit', 'arrived_at_pickup_point', "
            "'delivered', 'failed', 'returned', 'cancelled')",
            name="ck_delivery_tracking_events_status",
        ),
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL)",
            name="ck_delivery_tracking_events_coordinate_pair",
        ),
        Index(
            "ix_delivery_tracking_events_delivery_created",
            "order_delivery_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    order_delivery_id: Mapped[int] = mapped_column(
        ForeignKey("order_deliveries.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    location_label: Mapped[str | None] = mapped_column(String(255))
    latitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    longitude: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    is_customer_visible: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DeliveryCity(Base):
    """Admin-managed Nigerian cities and their reference coordinates."""

    __tablename__ = "delivery_cities"

    __table_args__ = (
        UniqueConstraint(
            "country",
            "state",
            "lga",
            "city",
            name="uq_delivery_cities_country_state_lga_city",
        ),
        CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL)",
            name="ck_delivery_cities_coordinate_pair",
        ),
        Index(
            "ix_delivery_cities_state_lga_active",
            "state",
            "lga",
            "is_active",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    country: Mapped[str] = mapped_column(
        String(100),
        default="Nigeria",
        server_default="Nigeria",
        nullable=False,
    )

    state: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    lga: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    city: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    latitude: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    longitude: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default="true",
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

