"""Telemetría anónima enriquecida y sesiones efímeras para analítica Big Data."""
from alembic import op
import sqlalchemy as sa

revision = "0006_analytics_telemetry"
down_revision = "0005_business_logo"
branch_labels = depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "sesion_visitante" not in tables:
        op.create_table(
            "sesion_visitante",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("session_hash", sa.String(32), nullable=False, unique=True),
            sa.Column("fecha_inicio", sa.DateTime(timezone=True), nullable=False),
            sa.Column("fecha_ultimo_evento", sa.DateTime(timezone=True), nullable=False),
            sa.Column("cantidad_interacciones", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("motivo_cierre", sa.String(30), nullable=False, server_default="ACTIVA"),
            sa.Column("sincronizada_mysql", sa.Boolean(), nullable=False, server_default="0"),
        )
        op.create_index("ix_sesion_visitante_session_hash", "sesion_visitante", ["session_hash"], unique=True)
        op.create_index("ix_sesion_visitante_fecha_inicio", "sesion_visitante", ["fecha_inicio"])

    existing_cols = {col["name"] for col in inspector.get_columns("metrica_evento")}
    additions = [
        ("session_hash", sa.Column("session_hash", sa.String(32), nullable=True)),
        ("place_key", sa.Column("place_key", sa.String(100), nullable=True)),
        ("panel", sa.Column("panel", sa.String(20), nullable=False, server_default="places")),
        ("modo_ia", sa.Column("modo_ia", sa.String(20), nullable=True)),
        ("perfil_ruta", sa.Column("perfil_ruta", sa.String(20), nullable=True)),
        ("exito", sa.Column("exito", sa.Boolean(), nullable=False, server_default="1")),
        ("detalle_operativo", sa.Column("detalle_operativo", sa.JSON(), nullable=False, server_default="{}")),
        ("sincronizada_mysql", sa.Column("sincronizada_mysql", sa.Boolean(), nullable=False, server_default="0")),
    ]
    for name, column in additions:
        if name not in existing_cols:
            op.add_column("metrica_evento", column)

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("metrica_evento")}
    if "ix_metrica_evento_session_hash" not in existing_indexes:
        op.create_index("ix_metrica_evento_session_hash", "metrica_evento", ["session_hash"])
    if "ix_metrica_evento_place_key" not in existing_indexes:
        op.create_index("ix_metrica_evento_place_key", "metrica_evento", ["place_key"])


def downgrade():
    raise RuntimeError("Recupera el respaldo previo para conservar las métricas operativas")
