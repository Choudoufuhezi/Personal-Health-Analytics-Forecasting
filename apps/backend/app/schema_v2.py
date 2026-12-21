"""Typed daily totals for migration 0002."""

from sqlalchemy import UUID, Column, Date, MetaData, Numeric, Table

# Separate metadata keeps migration 0001's create_all() frozen.
nutrition = Table(
    "nutrition_daily",
    MetaData(),
    Column("record_id", UUID, primary_key=True),
    Column("user_id", UUID),
    Column("local_date", Date),
    Column("energy_intake_kcal", Numeric(10, 2)),
    Column("protein_g", Numeric(10, 2)),
    Column("carbohydrate_g", Numeric(10, 2)),
    Column("fat_g", Numeric(10, 2)),
    Column("reported_expenditure_kcal", Numeric(10, 2)),
    schema="app",
)
