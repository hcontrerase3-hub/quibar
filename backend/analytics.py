"""Telemetría anónima de Quíbar y sincronización con bd_quibar_analytics (MySQL/MariaDB)."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import logging
import os
from typing import Any

from sqlalchemy import select

from .db import session
from .models import (
    Comercio,
    Comuna,
    Metrica,
    PuntoInteres,
    Rubro,
    SesionVisitante,
    Totem,
    now,
)

INTEREST_CATEGORIES = [
    ("Mirador", "outdoors"),
    ("Naturaleza", "outdoors"),
    ("Patrimonio", "craft"),
    ("Plaza", "shop"),
    ("Actividad", "outdoors"),
    ("Cultura", "craft"),
]

SECTOR_COORDS = {
    "Santa Bárbara": ("Santa Bárbara", -37.668200, -72.018500, 1),
    "Huequecura": ("Santa Bárbara", -37.710600, -71.815500, 1),
    "Ralco": ("Alto Biobío", -37.883100, -71.617800, 1),
    "Quilaco Urbano": ("Quilaco", -37.684500, -72.003200, 0),
    "Quilaco Rural": ("Quilaco", -37.725000, -71.945000, 0),
}


def hash_session_key(raw_key: str | None) -> str | None:
    """Convierte un token efímero de kiosco en un hash anónimo irreversible de 32 hex."""
    if not raw_key:
        return None
    cleaned = raw_key.strip()[:120]
    if not cleaned:
        return None
    return hashlib.sha256(f"quibar-kiosk-v1:{cleaned}".encode("utf-8")).hexdigest()[:32]


def _close_reason_for(event_type: str, current_reason: str) -> str:
    if event_type == "QR_MOSTRADO" or event_type == "QR_WHATSAPP":
        return "COMPLETADA_QR"
    if event_type == "RESET_MANUAL" and current_reason != "COMPLETADA_QR":
        return "RESET_MANUAL"
    if event_type == "TIMEOUT_INACTIVIDAD" and current_reason != "COMPLETADA_QR":
        return "TIMEOUT_60S"
    return current_reason


def record_telemetry(
    tipo_evento: str,
    *,
    id_comercio: int | None = None,
    place_key: str | None = None,
    session_key: str | None = None,
    panel: str = "places",
    modo_ia: str | None = None,
    perfil_ruta: str | None = None,
    latencia_ms: int | None = None,
    exito: bool = True,
    detalle_operativo: dict[str, Any] | None = None,
) -> None:
    """Registra telemetría anónima en SQLite WAL y opcionalmente replica a MySQL."""
    session_hash = hash_session_key(session_key)
    timestamp = now()
    payload = detalle_operativo or {}

    with session() as db:
        if session_hash:
            visit = db.scalar(select(SesionVisitante).where(SesionVisitante.session_hash == session_hash))
            if visit is None:
                visit = SesionVisitante(
                    session_hash=session_hash,
                    fecha_inicio=timestamp,
                    fecha_ultimo_evento=timestamp,
                    cantidad_interacciones=1,
                    motivo_cierre=_close_reason_for(tipo_evento, "ACTIVA"),
                    sincronizada_mysql=False,
                )
                db.add(visit)
            else:
                visit.fecha_ultimo_evento = timestamp
                visit.cantidad_interacciones = (visit.cantidad_interacciones or 0) + 1
                visit.motivo_cierre = _close_reason_for(tipo_evento, visit.motivo_cierre)
                visit.sincronizada_mysql = False

        metric = Metrica(
            id_comercio=id_comercio,
            session_hash=session_hash,
            place_key=place_key,
            tipo_evento=tipo_evento,
            panel=panel if panel in ("places", "route", "chat", "map_hud") else "places",
            modo_ia=modo_ia,
            perfil_ruta=perfil_ruta,
            latencia_ms=latencia_ms,
            exito=exito,
            detalle_operativo=payload,
            sincronizada_mysql=False,
            fecha_hora=timestamp,
        )
        db.add(metric)
        db.commit()

    if os.environ.get("QUIBAR_ANALYTICS_MYSQL_ENABLED") == "1":
        try:
            sync_to_mysql(init_schema=False)
        except Exception as exc:
            logging.warning("Quíbar mantuvo la métrica en SQLite local (MySQL no disponible: %s)", exc)


def _naive_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def sync_to_mysql(*, init_schema: bool = False) -> dict[str, int]:
    """Sincroniza dimensiones del catálogo de Quíbar y eventos locales hacia bd_quibar_analytics."""
    from analytics.db_config import apply_schema, connect_mysql

    if init_schema:
        apply_schema()

    with session() as db:
        comunas = list(db.scalars(select(Comuna).order_by(Comuna.id)))
        rubros = list(db.scalars(select(Rubro).order_by(Rubro.id)))
        comercios = list(db.scalars(select(Comercio).order_by(Comercio.id)).unique())
        atractivos = list(db.scalars(select(PuntoInteres).order_by(PuntoInteres.id)))
        totem_row = db.get(Totem, 1)
        pending_sessions = list(
            db.scalars(select(SesionVisitante).where(SesionVisitante.sincronizada_mysql.is_(False)))
        )
        pending_metrics = list(
            db.scalars(select(Metrica).where(Metrica.sincronizada_mysql.is_(False)).order_by(Metrica.id))
        )

    conn = connect_mysql(include_database=True)
    synced_places = 0
    synced_sessions = 0
    synced_events = 0

    try:
        with conn.cursor() as cur:
            # 1. Comunas (incluyendo Alto Biobío del circuito cordillerano)
            comuna_rows = {(c.nombre, c.provincia, c.region) for c in comunas}
            comuna_rows.update({
                ("Santa Bárbara", "Biobío", "Región del Biobío"),
                ("Quilaco", "Biobío", "Región del Biobío"),
                ("Alto Biobío", "Biobío", "Región del Biobío"),
            })
            for nombre, provincia, region in sorted(comuna_rows):
                cur.execute(
                    """
                    INSERT INTO tb_comuna (nombre_comuna, provincia, region)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE provincia = VALUES(provincia), region = VALUES(region)
                    """,
                    (nombre, provincia, region),
                )
            cur.execute("SELECT id_comuna, nombre_comuna FROM tb_comuna")
            comuna_map = {nombre: cid for cid, nombre in cur.fetchall()}

            # 2. Sectores territoriales
            for sector_name, (comuna_name, lat, lon, principal) in SECTOR_COORDS.items():
                cur.execute(
                    """
                    INSERT INTO tb_sector (id_comuna, nombre_sector, latitud_centro, longitud_centro, es_circuito_principal)
                    VALUES (%s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        id_comuna = VALUES(id_comuna),
                        latitud_centro = VALUES(latitud_centro),
                        longitud_centro = VALUES(longitud_centro),
                        es_circuito_principal = VALUES(es_circuito_principal)
                    """,
                    (comuna_map[comuna_name], sector_name, lat, lon, principal),
                )
            cur.execute("SELECT id_sector, nombre_sector FROM tb_sector")
            sector_map = {nombre: sid for sid, nombre in cur.fetchall()}

            # 3. Categorías (Rubros comerciales + Categorías de atractivos)
            for r in rubros:
                cur.execute(
                    """
                    INSERT INTO tb_categoria_lugar (nombre_categoria, tipo_entidad, icono, activo)
                    VALUES (%s, 'COMERCIO', %s, %s)
                    ON DUPLICATE KEY UPDATE icono = VALUES(icono), activo = VALUES(activo)
                    """,
                    (r.nombre, r.icono, 1 if r.activo else 0),
                )
            for cat_name, icon in INTEREST_CATEGORIES:
                cur.execute(
                    """
                    INSERT INTO tb_categoria_lugar (nombre_categoria, tipo_entidad, icono, activo)
                    VALUES (%s, 'ATRACTIVO', %s, 1)
                    ON DUPLICATE KEY UPDATE icono = VALUES(icono)
                    """,
                    (cat_name, icon),
                )
            cur.execute("SELECT id_categoria, nombre_categoria FROM tb_categoria_lugar")
            cat_map = {nombre: cid for cid, nombre in cur.fetchall()}

            # 4. Único Tótem físico de Quíbar (Centro de Visitantes Angostura)
            totem_name = totem_row.name if totem_row else "Tótem Quíbar · Centro de Visitantes Angostura"
            totem_lat = totem_row.latitude if (totem_row and totem_row.latitude is not None) else -37.710600
            totem_lon = totem_row.longitude if (totem_row and totem_row.longitude is not None) else -71.815500
            totem_verified = 1 if (totem_row and totem_row.verified) else 1
            cur.execute(
                """
                INSERT INTO tb_totem (
                    id_totem, id_sector, codigo_totem, nombre_totem, ubicacion_referencia,
                    latitud, longitud, timeout_inactividad_seg, capacidad_rutas_concurrentes,
                    verificado, activo
                )
                VALUES (1, %s, 'TOTEM-ANGOSTURA-UNICO', %s, 'Centro de Visitantes Los Nogales · Huequecura', %s, %s, 60, 3, %s, 1)
                ON DUPLICATE KEY UPDATE
                    nombre_totem = VALUES(nombre_totem),
                    latitud = VALUES(latitud),
                    longitud = VALUES(longitud),
                    verificado = VALUES(verificado)
                """,
                (sector_map["Huequecura"], totem_name, totem_lat, totem_lon, totem_verified),
            )
            default_totem_id = 1

            # 5. Lugares unificados: Comercios y Atractivos
            comercio_id_to_public: dict[int, str] = {}
            for c in comercios:
                pkey = f"business:{c.public_id}"
                comercio_id_to_public[c.id] = pkey
                comuna_id = comuna_map.get(c.comuna.nombre, comuna_map["Santa Bárbara"])
                if c.sector in sector_map:
                    sec_id = sector_map[c.sector]
                elif c.comuna.nombre == "Quilaco":
                    sec_id = sector_map["Quilaco Rural" if "rural" in (c.direccion_texto or "").lower() else "Quilaco Urbano"]
                elif c.comuna.nombre == "Alto Biobío":
                    sec_id = sector_map["Ralco"]
                else:
                    sec_id = sector_map["Santa Bárbara"]

                cur.execute(
                    """
                    INSERT INTO tb_lugar (
                        public_key, id_comuna, id_sector, id_categoria, tipo_lugar,
                        nombre_lugar, latitud, longitud, ubicacion_verificada,
                        tiene_whatsapp, tiene_fotos, destacado, es_demo, estado_moderacion
                    )
                    VALUES (%s, %s, %s, %s, 'COMERCIO', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        id_comuna = VALUES(id_comuna),
                        id_sector = VALUES(id_sector),
                        id_categoria = VALUES(id_categoria),
                        nombre_lugar = VALUES(nombre_lugar),
                        latitud = VALUES(latitud),
                        longitud = VALUES(longitud),
                        ubicacion_verificada = VALUES(ubicacion_verificada),
                        tiene_whatsapp = VALUES(tiene_whatsapp),
                        tiene_fotos = VALUES(tiene_fotos),
                        destacado = VALUES(destacado),
                        es_demo = VALUES(es_demo),
                        estado_moderacion = VALUES(estado_moderacion)
                    """,
                    (
                        pkey,
                        comuna_id,
                        sec_id,
                        cat_map[c.rubro.nombre],
                        c.nombre_fantasia,
                        c.latitud,
                        c.longitud,
                        1 if c.location_verified else 0,
                        1 if bool(c.telefono_whatsapp) else 0,
                        1 if bool(c.fotos) else 0,
                        1 if c.destacado else 0,
                        1 if c.demo else 0,
                        c.estado_moderacion,
                    ),
                )
                synced_places += 1

            for p in atractivos:
                pkey = f"interest:{p.id}"
                comuna_id = comuna_map.get(p.commune, comuna_map["Santa Bárbara"])
                sec_id = sector_map.get(p.sector, sector_map["Santa Bárbara"])
                cat_id = cat_map.get(p.category, cat_map["Naturaleza"])
                cur.execute(
                    """
                    INSERT INTO tb_lugar (
                        public_key, id_comuna, id_sector, id_categoria, tipo_lugar,
                        nombre_lugar, latitud, longitud, ubicacion_verificada,
                        tiene_whatsapp, tiene_fotos, destacado, es_demo, estado_moderacion
                    )
                    VALUES (%s, %s, %s, %s, 'ATRACTIVO', %s, %s, %s, %s, 0, 0, 0, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        id_comuna = VALUES(id_comuna),
                        id_sector = VALUES(id_sector),
                        id_categoria = VALUES(id_categoria),
                        nombre_lugar = VALUES(nombre_lugar),
                        latitud = VALUES(latitud),
                        longitud = VALUES(longitud),
                        ubicacion_verificada = VALUES(ubicacion_verificada),
                        es_demo = VALUES(es_demo),
                        estado_moderacion = VALUES(estado_moderacion)
                    """,
                    (
                        pkey,
                        comuna_id,
                        sec_id,
                        cat_id,
                        p.name,
                        p.latitude,
                        p.longitude,
                        1 if p.access_verified else 0,
                        1 if p.demo else 0,
                        p.status,
                    ),
                )
                synced_places += 1

            cur.execute("SELECT id_lugar, public_key FROM tb_lugar")
            lugar_map = {pk: lid for lid, pk in cur.fetchall()}

            # 6. Sesiones pendientes
            for s in pending_sessions:
                f_ini = _naive_utc(s.fecha_inicio)
                f_fin = _naive_utc(s.fecha_ultimo_evento)
                dur = max(0, min(65535, int((f_fin - f_ini).total_seconds())))
                motivo = s.motivo_cierre if s.motivo_cierre in (
                    "RESET_MANUAL", "TIMEOUT_60S", "COMPLETADA_QR", "ABANDONO_TEMPRANO"
                ) else "TIMEOUT_60S"
                cur.execute(
                    """
                    INSERT INTO tb_sesion_visitante (
                        uuid_sesion_hash, id_totem, fecha_inicio, fecha_fin,
                        duracion_total_seg, cantidad_interacciones, motivo_cierre
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        fecha_fin = VALUES(fecha_fin),
                        duracion_total_seg = VALUES(duracion_total_seg),
                        cantidad_interacciones = VALUES(cantidad_interacciones),
                        motivo_cierre = VALUES(motivo_cierre)
                    """,
                    (s.session_hash, default_totem_id, f_ini, f_fin, dur, s.cantidad_interacciones, motivo),
                )
                synced_sessions += 1

            # 7. Eventos pendientes
            for m in pending_metrics:
                shash = m.session_hash or hashlib.sha256(f"legacy-metric:{m.id}".encode("utf-8")).hexdigest()[:32]
                ev_dt = _naive_utc(m.fecha_hora)
                cur.execute(
                    "SELECT id_sesion FROM tb_sesion_visitante WHERE uuid_sesion_hash = %s",
                    (shash,),
                )
                found = cur.fetchone()
                if found:
                    mysql_sesion_id = found[0]
                else:
                    cur.execute(
                        """
                        INSERT INTO tb_sesion_visitante (
                            uuid_sesion_hash, id_totem, fecha_inicio, fecha_fin,
                            duracion_total_seg, cantidad_interacciones, motivo_cierre
                        )
                        VALUES (%s, %s, %s, %s, 5, 1, 'TIMEOUT_60S')
                        """,
                        (shash, default_totem_id, ev_dt, ev_dt),
                    )
                    mysql_sesion_id = cur.lastrowid

                resolved_pkey = m.place_key or (comercio_id_to_public.get(m.id_comercio) if m.id_comercio else None)
                mysql_lugar_id = lugar_map.get(resolved_pkey) if resolved_pkey else None

                cur.execute(
                    """
                    INSERT INTO tb_evento_interaccion (
                        id_sesion, id_lugar, orden_en_sesion,
                        tipo_evento, panel_activo, latencia_ms, exito_operacion, fecha_hora
                    )
                    VALUES (%s, %s, 1, %s, %s, %s, %s, %s)
                    """,
                    (
                        mysql_sesion_id,
                        mysql_lugar_id,
                        m.tipo_evento,
                        m.panel if m.panel in ("places", "route", "chat", "map_hud") else "places",
                        m.latencia_ms,
                        1 if m.exito else 0,
                        ev_dt,
                    ),
                )
                synced_events += 1

        conn.commit()
    finally:
        conn.close()

    if pending_sessions or pending_metrics:
        session_ids = [s.id for s in pending_sessions]
        metric_ids = [m.id for m in pending_metrics]
        with session() as db:
            if session_ids:
                for row in db.scalars(select(SesionVisitante).where(SesionVisitante.id.in_(session_ids))):
                    row.sincronizada_mysql = True
            if metric_ids:
                for row in db.scalars(select(Metrica).where(Metrica.id.in_(metric_ids))):
                    row.sincronizada_mysql = True
            db.commit()

    return {
        "synced_places": synced_places,
        "synced_sessions": synced_sessions,
        "synced_events": synced_events,
    }
