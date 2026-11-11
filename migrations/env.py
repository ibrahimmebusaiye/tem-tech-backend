

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import URL

from app.core.config import settings
from app.database.session import Base
from app.models.user import User
from app.models.role import Role, UserRole
from app.models.permission import Permission, RolePermission
from app.models.email_verification import EmailVerification


from app.models.engineer_application import (
    EngineerApplication,
    EngineerApplicationEvidence,
    EngineerApplicationReview,
)
from app.models.product import Product
from app.models.inventory_batch import InventoryBatch
from app.models.order import Order, OrderItem, OrderItemBatchAllocation
from app.models.inventory_reservation import InventoryReservation
from app.models.system_setting import SystemSetting
from app.models.delivery import (
    DispatchLocation,
    DeliveryZone,
    PickupPoint,
    DeliveryQuote,
    OrderDelivery,
    DeliveryTrackingEvent,
)
from app.models.enquiry import Enquiry, EnquiryMessage
from app.models.staff_invitation import StaffInvitation
from app.models.user_session import UserSession


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Register all imported models for Alembic migrations.
target_metadata = Base.metadata


# Load the database URL from the private .env configuration.
database_url = URL.create(
    drivername="postgresql+psycopg",
    username=settings.DB_USER,
    password=settings.DB_PASSWORD,
    host=settings.DB_HOST,
    port=settings.DB_PORT,
    database=settings.DB_NAME,
)

config.set_main_option(
    "sqlalchemy.url",
    database_url.render_as_string(hide_password=False).replace("%", "%%"),
)

def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
