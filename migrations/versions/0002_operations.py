from alembic import op
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Column as C

metadata = MetaData()


def tenant(name, *columns):
    return Table(
        name,
        metadata,
        C("id", String(36), primary_key=True),
        C("org", Uuid, nullable=False, index=True),
        *columns,
    )


def field(key):
    return C(key, String(500), nullable=False)


profiles = tenant(
    "profiles",
    C("user_id", Uuid, nullable=False),
    field("name"),
    UniqueConstraint("org", "user_id"),
)
invites = tenant(
    "invites",
    field("digest"),
    field("role"),
    C("expires", BigInteger),
    UniqueConstraint("digest"),
)
vehicles = tenant(
    "vehicles", field("plate"), field("kind"), UniqueConstraint("org", "plate")
)
loads = tenant(
    "shipments",
    field("reference"),
    field("origin"),
    field("destination"),
    field("eta"),
    field("state"),
    field("driver"),
    field("vehicle"),
    C("version", Integer),
    UniqueConstraint("org", "reference"),
)
issues = tenant(
    "exceptions",
    field("shipment"),
    field("kind"),
    field("note"),
    field("state"),
    field("resolution"),
    field("opened"),
    C("minutes", Integer),
)
events = tenant(
    "events",
    field("actor"),
    field("time"),
    field("action"),
    field("subject"),
    field("message"),
    field("digest"),
    UniqueConstraint("org", "actor", "id"),
)
stock = tenant(
    "inventory",
    field("warehouse"),
    field("sku"),
    C("quantity", Integer),
    UniqueConstraint("org", "warehouse", "sku"),
    CheckConstraint("quantity>=0"),
)
orders = tenant(
    "purchase_orders",
    field("supplier"),
    field("warehouse"),
    field("sku"),
    C("quantity", Integer),
    C("paise", BigInteger),
    field("state"),
)
bookings = tenant(
    "bookings",
    field("warehouse"),
    field("dock"),
    field("shipment"),
    field("start"),
    field("end"),
)


revision = "0002"
down_revision = "0001"


def upgrade():
    bind = op.get_bind()
    metadata.create_all(bind, checkfirst=False)
    for table in metadata.sorted_tables:
        op.execute(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    metadata.drop_all(op.get_bind(), checkfirst=False)
