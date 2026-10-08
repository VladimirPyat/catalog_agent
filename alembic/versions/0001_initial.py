"""initial schema: categories, attributes, products, product_attributes

Revision ID: 0001
Revises:
Create Date: 2026-10-08 22:04:19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=32), nullable=False),
        sa.Column("slug_alt", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.UniqueConstraint("slug", name=op.f("uq_categories_slug")),
    )
    op.create_table(
        "attributes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=50), nullable=False),
        sa.Column("key_alt", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("type", sa.String(length=8), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=True),
        sa.Column("agent_filterable", sa.Boolean(), nullable=False),
        sa.Column("applies_when", sa.JSON(), nullable=True),
        sa.CheckConstraint("type IN ('enum', 'num', 'str', 'bool')", name=op.f("ck_attributes_type")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_attributes_category_id_categories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attributes")),
        sa.UniqueConstraint("category_id", "key", name=op.f("uq_attributes_category_id_key")),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("source_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=500), nullable=False),
        sa.Column("name_raw", sa.Text(), nullable=False),
        sa.Column("model_code", sa.String(length=200), nullable=True),
        sa.Column("price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("availability", sa.String(length=16), nullable=False),
        sa.Column("section_path", sa.String(length=300), nullable=False),
        sa.Column("price_list_date", sa.Date(), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "availability IN ('in_stock', 'out_of_stock', 'on_order')", name=op.f("ck_products_availability")
        ),
        sa.ForeignKeyConstraint(
            ["category_id"], ["categories.id"], name=op.f("fk_products_category_id_categories")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint("source_id", name=op.f("uq_products_source_id")),
    )
    with op.batch_alter_table("products", schema=None) as batch_op:
        batch_op.create_index(
            "ix_products_cat_deleted_avail", ["category_id", "is_deleted", "availability"], unique=False
        )
        batch_op.create_index("ix_products_cat_price", ["category_id", "price"], unique=False)

    op.create_table(
        "product_attributes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.Column("value_str", sa.String(length=200), nullable=True),
        sa.Column("value_num", sa.Float(), nullable=True),
        sa.Column("unit", sa.String(length=16), nullable=True),
        sa.Column("origin", sa.String(length=8), nullable=False),
        sa.CheckConstraint("origin IN ('rule', 'llm', 'manual')", name=op.f("ck_product_attributes_origin")),
        sa.ForeignKeyConstraint(
            ["attribute_id"],
            ["attributes.id"],
            name=op.f("fk_product_attributes_attribute_id_attributes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_product_attributes_product_id_products"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_product_attributes")),
        sa.UniqueConstraint(
            "product_id", "attribute_id", name=op.f("uq_product_attributes_product_id_attribute_id")
        ),
    )
    with op.batch_alter_table("product_attributes", schema=None) as batch_op:
        batch_op.create_index("ix_pa_attr_num", ["attribute_id", "value_num"], unique=False)
        batch_op.create_index("ix_pa_attr_str", ["attribute_id", "value_str"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("product_attributes", schema=None) as batch_op:
        batch_op.drop_index("ix_pa_attr_str")
        batch_op.drop_index("ix_pa_attr_num")
    op.drop_table("product_attributes")

    with op.batch_alter_table("products", schema=None) as batch_op:
        batch_op.drop_index("ix_products_cat_price")
        batch_op.drop_index("ix_products_cat_deleted_avail")
    op.drop_table("products")

    op.drop_table("attributes")
    op.drop_table("categories")
