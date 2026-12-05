"""Add explicit business geography for the isolated global intelligence views."""

from alembic import op
import sqlalchemy as sa

revision = "0099_global_intelligence_geography"
down_revision = "0098_company_trial_eligibility"
branch_labels = depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    op.add_column("companies", sa.Column("city", sa.String(length=120), nullable=True))
    op.add_column("companies", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("companies", sa.Column("longitude", sa.Float(), nullable=True))
    op.add_column("companies", sa.Column("geocoding_source", sa.String(length=80), nullable=True))
    op.add_column("companies", sa.Column("location_precision", sa.String(length=40), nullable=True))
    op.add_column("companies", sa.Column("public_description", sa.String(length=500), nullable=True))
    op.add_column("companies", sa.Column("logo_url", sa.String(length=500), nullable=True))
    op.add_column(
        "companies",
        sa.Column(
            "platform_globe_visible",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column("crm_addresses", sa.Column("latitude", sa.Float(), nullable=True))
    op.add_column("crm_addresses", sa.Column("longitude", sa.Float(), nullable=True))

    if bind.dialect.name == "postgresql":
        bind.execute(sa.text(
            """
            UPDATE companies
            SET city = 'Montréal',
                latitude = 45.5031824,
                longitude = -73.5698065,
                geocoding_source = 'openstreetmap_nominatim',
                location_precision = 'city_center',
                platform_globe_visible = true
            WHERE id = '9c97cb94-e9f9-46fb-afd4-8a1d21019cff'
            """
        ))
        bind.execute(sa.text(
            """
            UPDATE companies
            SET name = 'Arcocim',
                city = 'Brossard',
                latitude = 45.4554579,
                longitude = -73.4678695,
                geocoding_source = 'openstreetmap_nominatim',
                location_precision = 'city_center',
                platform_globe_visible = true
            WHERE id = 'c25f1f6d-16ad-4aa2-91cd-101b42c8addc'
            """
        ))
        op.create_check_constraint(
            "ck_company_latitude",
            "companies",
            "latitude IS NULL OR latitude BETWEEN -90 AND 90",
        )
        op.create_check_constraint(
            "ck_company_longitude",
            "companies",
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
        )
        op.create_check_constraint(
            "ck_crm_address_latitude",
            "crm_addresses",
            "latitude IS NULL OR latitude BETWEEN -90 AND 90",
        )
        op.create_check_constraint(
            "ck_crm_address_longitude",
            "crm_addresses",
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
        )
        bind.execute(sa.text(
            "GRANT SELECT (city, latitude, longitude, geocoding_source, "
            "location_precision, timezone, website, "
            "public_description, logo_url, platform_globe_visible) "
            "ON companies TO avenqo_platform"
        ))
        bind.execute(sa.text(
            "GRANT SELECT (current_period_end, trial_started_at, cancel_at_period_end) "
            "ON billing_accounts TO avenqo_platform"
        ))


def downgrade() -> None:
    # Geography and trial/public profile evidence are retained on rollback.
    pass
