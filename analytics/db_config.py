"""Configuración centralizada de conexión MySQL/MariaDB y JDBC para Quíbar Analytics."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

QUIBAR_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_SQL_PATH = Path(__file__).resolve().parent / "sql" / "01_schema_bd_quibar_analytics.sql"


def _load_env_file(env_path: Path) -> None:
    """Carga pares KEY=VALUE desde .env usando librería estándar sin requerir python-dotenv."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


_load_env_file(QUIBAR_ROOT / ".env")


def mysql_settings(include_database: bool = True) -> dict[str, Any]:
    """Obtiene parámetros PyMySQL desde variables de entorno seguras."""
    cfg: dict[str, Any] = {
        "host": os.environ.get("QUIBAR_MYSQL_HOST", "127.0.0.1"),
        "port": int(os.environ.get("QUIBAR_MYSQL_PORT", "3306")),
        "user": os.environ.get("QUIBAR_MYSQL_USER", "nicolas"),
        "password": os.environ.get("QUIBAR_MYSQL_PASSWORD", ""),
        "charset": "utf8mb4",
        "autocommit": False,
        "local_infile": True,
    }
    if include_database:
        cfg["database"] = os.environ.get("QUIBAR_MYSQL_DB", "bd_quibar_analytics")
    return cfg


def database_name() -> str:
    return os.environ.get("QUIBAR_MYSQL_DB", "bd_quibar_analytics")


def jdbc_url() -> str:
    host = os.environ.get("QUIBAR_MYSQL_HOST", "127.0.0.1")
    port = os.environ.get("QUIBAR_MYSQL_PORT", "3306")
    db = database_name()
    return (
        f"jdbc:mysql://{host}:{port}/{db}"
        "?useUnicode=true&characterEncoding=UTF-8"
        "&useCursorFetch=true&rewriteBatchedStatements=true"
    )


def connect_mysql(include_database: bool = True):
    import pymysql

    return pymysql.connect(**mysql_settings(include_database=include_database))


def apply_schema(sql_path: Path = SCHEMA_SQL_PATH) -> None:
    """Ejecuta el script DDL completo creando bd_quibar_analytics y sus tablas 3FN."""
    raw_sql = sql_path.read_text(encoding="utf-8")
    db_target = database_name()
    if db_target != "bd_quibar_analytics":
        raw_sql = raw_sql.replace("`bd_quibar_analytics`", f"`{db_target}`")

    statements: list[str] = []
    current: list[str] = []
    for line in raw_sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        current.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(current).strip()
            if stmt[:-1].strip():
                statements.append(stmt)
            current = []

    conn = connect_mysql(include_database=False)
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()
