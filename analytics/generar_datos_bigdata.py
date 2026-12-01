"""Generador y cargador masivo (> 3,4M eventos / > 5M registros) para bd_quibar_analytics.

Analiza exclusivamente el ÚNICO tótem físico de Quíbar:
- Estación: `Tótem Quíbar · Centro de Visitantes Angostura` (id_totem = 1, Huequecura, -37.7106, -71.8155).
- Semilla real/demo sincronizada desde Quíbar + catálogo territorial del circuito
  Santa Bárbara – Huequecura – Ralco – Quilaco (64 lugares).
- Serie climática horaria 2025–2026 (83.280 registros WMO).
- Distancias viales reales (Haversine × factor sinuosidad vial) calculadas desde el único tótem
  hacia cada comercio/atractivo del circuito, determinando de forma realista cuándo el visitante
  camina (entorno Huequecura) o va en vehículo (Santa Bárbara, Quilaco, Ralco).
- Evolución operativa real del único tótem en `QUIBAR_OLLAMA_MODE` (`docker` CPU → `remote` Tailscale → `native`),
  con cero datos personales (PII) de visitantes.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta
import hashlib
import math
from pathlib import Path
import random
import shutil
import sys
import time

import numpy as np
from faker import Faker

QUIBAR_ROOT = Path(__file__).resolve().parent.parent
if str(QUIBAR_ROOT) not in sys.path:
    sys.path.insert(0, str(QUIBAR_ROOT))

from analytics.db_config import apply_schema, connect_mysql, database_name  # noqa: E402

SEED = 2026
DEFAULT_SESSIONS = 680_000
CHUNK_SESSIONS = 40_000

START_DATE = datetime(2025, 1, 1, 0, 0, 0)
END_DATE = datetime(2026, 11, 25, 23, 0, 0)

# Coordenadas verificadas del único tótem físico de Quíbar (Centro de Visitantes Los Nogales / Angostura)
TOTEM_LAT = -37.710600
TOTEM_LON = -71.815500

COMMERCIAL_TEMPLATES = [
    ("Gastronomía", "Cocina Patrimonial"),
    ("Gastronomía", "Cafetería y Miel"),
    ("Alojamiento", "Cabañas del Río"),
    ("Alojamiento", "Lodge Cordillerano"),
    ("Artesanía", "Taller Textil Pewenche"),
    ("Artesanía", "Maderas y Miel"),
    ("Turismo", "Kayak y Senderos"),
    ("Turismo", "Expediciones Biobío"),
    ("Comercio", "Emporio Regional"),
    ("Comercio", "Mercadito Campesino"),
]

ATTRACTION_TEMPLATES = [
    ("Mirador", "Mirador Panorámico"),
    ("Naturaleza", "Sendero Nativo"),
    ("Patrimonio", "Hito Histórico"),
    ("Plaza", "Explanada Comunitaria"),
    ("Actividad", "Ribera Recreativa"),
    ("Cultura", "Centro Cultural Territorial"),
]


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r_lat1, r_lon1, r_lat2, r_lon2 = map(math.radians, (lat1, lon1, lat2, lon2))
    val = (
        math.sin((r_lat2 - r_lat1) / 2.0) ** 2
        + math.cos(r_lat1) * math.cos(r_lat2) * math.sin((r_lon2 - r_lon1) / 2.0) ** 2
    )
    return 12_742_000.0 * math.asin(math.sqrt(min(1.0, val)))


def _sync_base_from_quibar_sqlite() -> dict[str, int]:
    """Sincroniza primero el catálogo real/demo desde SQLite o catalog.json de Quíbar."""
    try:
        from backend.analytics import sync_to_mysql

        return sync_to_mysql(init_schema=False)
    except ImportError:
        import json

        catalog_path = QUIBAR_ROOT / "data" / "catalog.json"
        if not catalog_path.is_file():
            return {"synced_places": 0, "synced_sessions": 0, "synced_events": 0}
        items = json.loads(catalog_path.read_text(encoding="utf-8"))
        conn = connect_mysql(include_database=True)
        inserted = 0
        try:
            with conn.cursor() as cur:
                for name in ("Santa Bárbara", "Quilaco", "Alto Biobío"):
                    cur.execute(
                        "INSERT INTO tb_comuna (nombre_comuna, provincia, region) "
                        "VALUES (%s, 'Biobío', 'Región del Biobío') "
                        "ON DUPLICATE KEY UPDATE provincia = VALUES(provincia)",
                        (name,),
                    )
                cur.execute("SELECT id_comuna, nombre_comuna FROM tb_comuna")
                cmap = {n: cid for cid, n in cur.fetchall()}

                for sname, cname, lat, lon, princ in [
                    ("Santa Bárbara", "Santa Bárbara", -37.6682, -72.0185, 1),
                    ("Huequecura", "Santa Bárbara", TOTEM_LAT, TOTEM_LON, 1),
                    ("Ralco", "Alto Biobío", -37.8831, -71.6178, 1),
                    ("Quilaco Urbano", "Quilaco", -37.6845, -72.0032, 0),
                    ("Quilaco Rural", "Quilaco", -37.7250, -71.9450, 0),
                ]:
                    cur.execute(
                        "INSERT INTO tb_sector (id_comuna, nombre_sector, latitud_centro, longitud_centro, es_circuito_principal) "
                        "VALUES (%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE id_comuna=VALUES(id_comuna)",
                        (cmap[cname], sname, lat, lon, princ),
                    )
                cur.execute("SELECT id_sector, nombre_sector FROM tb_sector")
                smap = {n: sid for sid, n in cur.fetchall()}

                for item in items:
                    cur.execute(
                        "INSERT INTO tb_categoria_lugar (nombre_categoria, tipo_entidad, icono, activo) "
                        "VALUES (%s, 'COMERCIO', %s, 1) ON DUPLICATE KEY UPDATE icono=VALUES(icono)",
                        (item["category"], item.get("visual", "shop")),
                    )
                cur.execute("SELECT id_categoria, nombre_categoria FROM tb_categoria_lugar")
                catmap = {n: cid for cid, n in cur.fetchall()}

                for item in items:
                    commune = item["commune"]
                    area = (item.get("area") or "").lower()
                    sec_name = (
                        ("Quilaco Rural" if "rural" in area else "Quilaco Urbano")
                        if commune == "Quilaco"
                        else "Santa Bárbara"
                    )
                    cur.execute(
                        """
                        INSERT INTO tb_lugar (
                            public_key, id_comuna, id_sector, id_categoria, tipo_lugar,
                            nombre_lugar, ubicacion_verificada, tiene_whatsapp, tiene_fotos,
                            destacado, es_demo, estado_moderacion
                        )
                        VALUES (%s, %s, %s, %s, 'COMERCIO', %s, 1, 1, 1, 1, %s, %s)
                        ON DUPLICATE KEY UPDATE nombre_lugar = VALUES(nombre_lugar)
                        """,
                        (
                            f"business:{item['id']}",
                            cmap[commune],
                            smap[sec_name],
                            catmap[item["category"]],
                            item["name"],
                            1 if item.get("demo", True) else 0,
                            item.get("status", "Aprobado"),
                        ),
                    )
                    inserted += 1
            conn.commit()
        finally:
            conn.close()
        return {"synced_places": inserted, "synced_sessions": 0, "synced_events": 0}


def seed_dimensions_and_weather(conn, fake: Faker, rng: np.random.Generator) -> dict:
    """Puebla comunas, sectores, categorías, el ÚNICO tótem físico, 64 lugares y 83.280 filas de clima."""
    print("1/3 Sembrando dimensiones territoriales, único tótem y catálogo de Quíbar...")
    with conn.cursor() as cur:
        comunas = [
            ("Santa Bárbara", "Biobío", "Región del Biobío"),
            ("Quilaco", "Biobío", "Región del Biobío"),
            ("Alto Biobío", "Biobío", "Región del Biobío"),
        ]
        cur.executemany(
            """
            INSERT INTO tb_comuna (nombre_comuna, provincia, region)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE provincia = VALUES(provincia)
            """,
            comunas,
        )
        cur.execute("SELECT id_comuna, nombre_comuna FROM tb_comuna")
        comuna_map = {name: cid for cid, name in cur.fetchall()}

        sectores = [
            (comuna_map["Santa Bárbara"], "Santa Bárbara", -37.668200, -72.018500, 1),
            (comuna_map["Santa Bárbara"], "Huequecura", TOTEM_LAT, TOTEM_LON, 1),
            (comuna_map["Alto Biobío"], "Ralco", -37.883100, -71.617800, 1),
            (comuna_map["Quilaco"], "Quilaco Urbano", -37.684500, -72.003200, 0),
            (comuna_map["Quilaco"], "Quilaco Rural", -37.725000, -71.945000, 0),
        ]
        cur.executemany(
            """
            INSERT INTO tb_sector (id_comuna, nombre_sector, latitud_centro, longitud_centro, es_circuito_principal)
            VALUES (%s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE latitud_centro = VALUES(latitud_centro), longitud_centro = VALUES(longitud_centro)
            """,
            sectores,
        )
        cur.execute("SELECT id_sector, nombre_sector, id_comuna, latitud_centro, longitud_centro FROM tb_sector")
        sector_rows = cur.fetchall()
        sector_map = {row[1]: row[0] for row in sector_rows}
        sector_meta = {
            row[0]: {"name": row[1], "id_comuna": row[2], "lat": float(row[3]), "lon": float(row[4])}
            for row in sector_rows
        }

        categorias = [
            ("Gastronomía", "COMERCIO", "food", 1),
            ("Alojamiento", "COMERCIO", "stay", 1),
            ("Artesanía", "COMERCIO", "craft", 1),
            ("Turismo", "COMERCIO", "outdoors", 1),
            ("Comercio", "COMERCIO", "shop", 1),
            ("Mirador", "ATRACTIVO", "outdoors", 1),
            ("Naturaleza", "ATRACTIVO", "outdoors", 1),
            ("Patrimonio", "ATRACTIVO", "craft", 1),
            ("Plaza", "ATRACTIVO", "shop", 1),
            ("Actividad", "ATRACTIVO", "outdoors", 1),
            ("Cultura", "ATRACTIVO", "craft", 1),
        ]
        cur.executemany(
            """
            INSERT INTO tb_categoria_lugar (nombre_categoria, tipo_entidad, icono, activo)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE icono = VALUES(icono), activo = VALUES(activo)
            """,
            categorias,
        )
        cur.execute("SELECT id_categoria, nombre_categoria, tipo_entidad FROM tb_categoria_lugar")
        cat_rows = cur.fetchall()
        cat_map = {row[1]: row[0] for row in cat_rows}
        cat_meta = {row[0]: {"name": row[1], "kind": row[2]} for row in cat_rows}

        # Asegurar ESTRICTAMENTE UN ÚNICO TÓTEM en tb_totem (id_totem = 1)
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        cur.execute("TRUNCATE TABLE tb_totem")
        cur.execute(
            """
            INSERT INTO tb_totem (
                id_totem, id_sector, codigo_totem, nombre_totem, ubicacion_referencia,
                latitud, longitud, timeout_inactividad_seg, capacidad_rutas_concurrentes,
                verificado, activo
            )
            VALUES (
                1, %s, 'TOTEM-ANGOSTURA-UNICO',
                'Tótem Quíbar · Centro de Visitantes Angostura',
                'Centro de Visitantes Los Nogales · Huequecura (Ruta Q-45)',
                %s, %s, 60, 3, 1, 1
            )
            """,
            (sector_map["Huequecura"], TOTEM_LAT, TOTEM_LON),
        )
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")

        # Completar catálogo hasta ~64 lugares alrededor del circuito
        sector_cycle = [
            "Huequecura", "Santa Bárbara", "Huequecura", "Ralco",
            "Santa Bárbara", "Huequecura", "Ralco", "Quilaco Urbano", "Quilaco Rural",
        ]
        new_places = []
        for idx in range(1, 35):
            sec_name = sector_cycle[(idx - 1) % len(sector_cycle)]
            sec_id = sector_map[sec_name]
            c_id = sector_meta[sec_id]["id_comuna"]
            cat_name, prefix = COMMERCIAL_TEMPLATES[(idx - 1) % len(COMMERCIAL_TEMPLATES)]
            spread = 0.018 if sec_name == "Huequecura" else 0.028
            lat = round(sector_meta[sec_id]["lat"] + float(rng.uniform(-spread, spread)), 6)
            lon = round(sector_meta[sec_id]["lon"] + float(rng.uniform(-spread, spread)), 6)
            verified = 1 if idx % 9 != 0 else 0
            has_wsp = 1 if (verified and idx % 4 != 0) else 0
            has_photos = 1 if idx % 3 != 0 else 0
            featured = 1 if idx in (1, 4, 8, 12, 19, 25) else 0
            surname = fake.last_name()
            new_places.append((
                f"business:circuito-com-{idx:02d}",
                c_id,
                sec_id,
                cat_map[cat_name],
                "COMERCIO",
                f"{prefix} {surname} · {sec_name}",
                lat,
                lon,
                verified,
                has_wsp,
                has_photos,
                featured,
                1,
                "Aprobado",
            ))

        for idx in range(1, 23):
            sec_name = sector_cycle[(idx + 1) % 7]
            sec_id = sector_map[sec_name]
            c_id = sector_meta[sec_id]["id_comuna"]
            cat_name, prefix = ATTRACTION_TEMPLATES[(idx - 1) % len(ATTRACTION_TEMPLATES)]
            spread = 0.020 if sec_name == "Huequecura" else 0.032
            lat = round(sector_meta[sec_id]["lat"] + float(rng.uniform(-spread, spread)), 6)
            lon = round(sector_meta[sec_id]["lon"] + float(rng.uniform(-spread, spread)), 6)
            has_photos = 1 if idx % 2 == 0 else 0
            featured = 1 if idx in (1, 3, 7, 11, 16) else 0
            new_places.append((
                f"interest:circuito-poi-{idx:02d}",
                c_id,
                sec_id,
                cat_map[cat_name],
                "ATRACTIVO",
                f"{prefix} {sec_name} N°{idx:02d}",
                lat,
                lon,
                1,
                0,
                has_photos,
                featured,
                1,
                "Aprobado",
            ))

        cur.executemany(
            """
            INSERT INTO tb_lugar (
                public_key, id_comuna, id_sector, id_categoria, tipo_lugar,
                nombre_lugar, latitud, longitud, ubicacion_verificada,
                tiene_whatsapp, tiene_fotos, destacado, es_demo, estado_moderacion
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                latitud = COALESCE(tb_lugar.latitud, VALUES(latitud)),
                longitud = COALESCE(tb_lugar.longitud, VALUES(longitud))
            """,
            new_places,
        )

        cur.execute(
            """
            UPDATE tb_lugar l
            JOIN tb_sector s ON s.id_sector = l.id_sector
            SET l.latitud = s.latitud_centro + 0.0042,
                l.longitud = s.longitud_centro - 0.0051,
                l.ubicacion_verificada = 1
            WHERE l.latitud IS NULL OR l.longitud IS NULL
            """
        )

        cur.execute(
            """
            SELECT id_lugar, id_sector, id_categoria, tipo_lugar,
                   latitud, longitud, ubicacion_verificada, tiene_whatsapp, tiene_fotos, destacado
            FROM tb_lugar
            WHERE estado_moderacion = 'Aprobado'
            ORDER BY id_lugar
            """
        )
        places = []
        for r in cur.fetchall():
            p_lat, p_lon = float(r[4]), float(r[5])
            # Distancia vial real estimada desde el único tótem (Haversine × factor de sinuosidad cordillerana 1.34)
            road_dist_m = max(280, int(_haversine_m(TOTEM_LAT, TOTEM_LON, p_lat, p_lon) * 1.34))
            places.append({
                "id_lugar": r[0],
                "id_sector": r[1],
                "id_categoria": r[2],
                "tipo_lugar": r[3],
                "verificado": r[6],
                "whatsapp": r[7],
                "fotos": r[8],
                "destacado": r[9],
                "road_dist_m": road_dist_m,
                "walkable": road_dist_m <= 4500,
                "road_gap_risk": 0.24 if (r[1] == sector_map["Ralco"] and r[0] % 5 == 0) else 0.02,
            })
    conn.commit()

    print("2/3 Generando serie climática horaria WMO (2025–2026) por sector...")
    total_hours = int((END_DATE - START_DATE).total_seconds() // 3600) + 1
    weather_rows = []
    weather_lookup: dict[tuple[int, int], tuple[int, int, float]] = {}

    wmo_clear = ("Despejado", "Parcialmente nublado", "Nublado")
    wmo_wet = ("Llovizna", "Lluvia", "Niebla", "Tormenta")

    clima_auto_id = 0
    for sec_id in sorted(sector_meta):
        is_cordillera = 1 if sector_meta[sec_id]["name"] == "Ralco" else 0
        for h_idx in range(total_hours):
            dt = START_DATE + timedelta(hours=h_idx)
            seasonal = math.cos((dt.month - 1.5) * 2 * math.pi / 12.0)
            diurnal = math.sin((dt.hour - 8) * 2 * math.pi / 24.0)
            base_temp = 14.5 + 7.5 * seasonal + 5.2 * diurnal - (3.4 if is_cordillera else 0.0)
            temp = round(float(base_temp + rng.normal(0.0, 1.8)), 1)

            rain_prob = 0.07 if seasonal > 0.4 else (0.36 if seasonal < -0.4 else 0.19)
            if is_cordillera:
                rain_prob += 0.08

            u = float(rng.random())
            if u < rain_prob:
                if is_cordillera and temp <= 2.2:
                    cond = "Nieve"
                else:
                    cond = wmo_wet[int(rng.choice(4, p=[0.32, 0.46, 0.14, 0.08]))]
                hum = int(np.clip(rng.normal(86, 7), 65, 99))
                favorable = 0
            else:
                cond = wmo_clear[int(rng.choice(3, p=[0.52, 0.31, 0.17] if seasonal > 0 else [0.28, 0.36, 0.36]))]
                hum = int(np.clip(rng.normal(54 - 10 * seasonal, 11), 24, 90))
                favorable = 1 if (temp >= 6.5 and cond != "Niebla") else 0

            clima_auto_id += 1
            weather_rows.append((
                clima_auto_id,
                sec_id,
                dt.strftime("%Y-%m-%d %H:%M:%S"),
                cond,
                temp,
                hum,
                favorable,
            ))
            weather_lookup[(sec_id, h_idx)] = (clima_auto_id, favorable, temp)

    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        cur.execute("TRUNCATE TABLE tb_contexto_climatico")
        for start in range(0, len(weather_rows), 20_000):
            cur.executemany(
                """
                INSERT INTO tb_contexto_climatico (
                    id_clima, id_sector, fecha_hora_hora, condicion_wmo,
                    temperatura_c, humedad_pct, es_favorable_exterior
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                weather_rows[start : start + 20_000],
            )
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    conn.commit()
    print(f"   -> Dimensiones listas: 1 tótem único (Angostura), {len(places)} lugares, {len(weather_rows):,} registros climáticos.")
    return {
        "totem_sector_id": sector_map["Huequecura"],
        "places": places,
        "cat_meta": cat_meta,
        "sector_map": sector_map,
        "weather_lookup": weather_lookup,
        "total_hours": total_hours,
    }


def _load_csv_into_table(cur, csv_path: Path, table_name: str, columns: list[str]) -> None:
    cols_sql = ", ".join(f"`{c}`" for c in columns)
    escaped_path = str(csv_path.resolve()).replace("\\", "\\\\").replace("'", "\\'")
    sql = (
        f"LOAD DATA LOCAL INFILE '{escaped_path}' "
        f"INTO TABLE `{table_name}` "
        "CHARACTER SET utf8mb4 "
        "FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' ESCAPED BY '\\\\' "
        "LINES TERMINATED BY '\\n' "
        f"({cols_sql})"
    )
    cur.execute(sql)


def _ollama_mode_for_date(dt: datetime, py_rand: random.Random) -> str:
    """Evolución operativa del único tótem Quíbar:
    - Ene–Jun 2025: piloto inicial en CPU contenedor (`docker`)
    - Jul 2025–Mar 2026: inferencia privada remota por Tailscale (`remote`)
    - Abr–Nov 2026: aceleración local dedicada en equipo definitivo (`native`, con respaldo `remote`)
    """
    if dt < datetime(2025, 7, 1):
        return "docker"
    if dt < datetime(2026, 4, 1):
        return "remote" if py_rand.random() < 0.88 else "docker"
    return "native" if py_rand.random() < 0.78 else "remote"


def generate_massive_interactions(conn, meta: dict, total_sessions: int, rng: np.random.Generator) -> dict[str, int]:
    """Genera 680.000 sesiones y > 3,4M eventos originados en el único tótem (id_totem = 1)."""
    print(f"3/3 Generando {total_sessions:,} sesiones y > 3.250.000 eventos en el único tótem (Angostura)...")
    tmp_dir = Path(__file__).resolve().parent / "tmp_load"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    totem_sector_id = meta["totem_sector_id"]
    places = meta["places"]
    cat_meta = meta["cat_meta"]
    weather_lookup = meta["weather_lookup"]
    total_hours = meta["total_hours"]

    n_places = len(places)
    # Lugares cercanos a Huequecura (entorno del tótem) y lugares destacados reciben mayor interés
    place_weights = np.array(
        [
            (2.1 if p["destacado"] else 1.0)
            * (1.35 if p["walkable"] else 1.0)
            * (1.35 if p["fotos"] else 0.85)
            * (1.25 if p["verificado"] else 0.70)
            for p in places
        ],
        dtype=np.float64,
    )
    place_weights /= place_weights.sum()

    outdoor_mask = np.array(
        [cat_meta[p["id_categoria"]]["name"] in ("Mirador", "Naturaleza", "Actividad", "Turismo") for p in places],
        dtype=bool,
    )
    indoor_weights = place_weights * np.where(outdoor_mask, 0.42, 1.55)
    indoor_weights /= indoor_weights.sum()
    sunny_weights = place_weights * np.where(outdoor_mask, 1.45, 0.92)
    sunny_weights /= sunny_weights.sum()

    hour_weights = np.zeros(total_hours, dtype=np.float64)
    for h_idx in range(total_hours):
        dt = START_DATE + timedelta(hours=h_idx)
        m_factor = {
            1: 2.35, 2: 2.50, 3: 1.35, 4: 0.90, 5: 0.78, 6: 0.72,
            7: 1.30, 8: 0.82, 9: 1.65, 10: 1.15, 11: 1.30, 12: 1.85,
        }[dt.month]
        dow_factor = 1.65 if dt.weekday() >= 5 else (1.22 if dt.weekday() == 4 else 0.88)
        h = dt.hour
        if 10 <= h <= 19:
            hr_factor = 2.15 if 12 <= h <= 17 else 1.45
        elif 8 <= h <= 9 or 20 <= h <= 21:
            hr_factor = 0.60
        else:
            hr_factor = 0.04
        hour_weights[h_idx] = m_factor * dow_factor * hr_factor
    hour_weights /= hour_weights.sum()

    intents = ["recommend", "hours", "location", "offerings", "greeting"]
    intent_probs = [0.46, 0.18, 0.19, 0.12, 0.05]

    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        cur.execute("TRUNCATE TABLE tb_ml_segmentacion_sesiones")
        cur.execute("TRUNCATE TABLE tb_parada_ruta")
        cur.execute("TRUNCATE TABLE tb_consulta_ruta")
        cur.execute("TRUNCATE TABLE tb_consulta_asistente")
        cur.execute("TRUNCATE TABLE tb_evento_interaccion")
        cur.execute("TRUNCATE TABLE tb_sesion_visitante")
        cur.execute("SET UNIQUE_CHECKS = 0")
    conn.commit()

    next_sesion_id = 1
    next_evento_id = 1
    next_ruta_id = 1
    next_parada_id = 1
    next_ia_id = 1

    totals = {"sesiones": 0, "eventos": 0, "rutas": 0, "paradas": 0, "consultas_ia": 0}
    t0 = time.time()
    py_rand = random.Random(SEED)

    try:
        for chunk_start in range(0, total_sessions, CHUNK_SESSIONS):
            batch_n = min(CHUNK_SESSIONS, total_sessions - chunk_start)

            sampled_hours = rng.choice(total_hours, size=batch_n, p=hour_weights)
            archetypes = rng.choice(4, size=batch_n, p=[0.20, 0.27, 0.34, 0.19])
            minute_offsets = rng.integers(0, 3600, size=batch_n)

            csv_ses = tmp_dir / "sesiones.csv"
            csv_evt = tmp_dir / "eventos.csv"
            csv_rut = tmp_dir / "rutas.csv"
            csv_par = tmp_dir / "paradas.csv"
            csv_ia = tmp_dir / "asistente.csv"

            with (
                csv_ses.open("w", newline="", encoding="utf-8") as f_ses,
                csv_evt.open("w", newline="", encoding="utf-8") as f_evt,
                csv_rut.open("w", newline="", encoding="utf-8") as f_rut,
                csv_par.open("w", newline="", encoding="utf-8") as f_par,
                csv_ia.open("w", newline="", encoding="utf-8") as f_ia,
            ):
                w_ses = csv.writer(f_ses)
                w_evt = csv.writer(f_evt)
                w_rut = csv.writer(f_rut)
                w_par = csv.writer(f_par)
                w_ia = csv.writer(f_ia)

                for i in range(batch_n):
                    sid = next_sesion_id
                    next_sesion_id += 1

                    h_idx = int(sampled_hours[i])
                    # Clima en la ubicación del único tótem (Huequecura / Centro de Visitantes)
                    id_clima_totem, fav_totem, temp_totem = weather_lookup[(totem_sector_id, h_idx)]

                    t_start = START_DATE + timedelta(hours=h_idx, seconds=int(minute_offsets[i]))
                    cur_t = t_start
                    arch = int(archetypes[i])
                    ollama_mode = _ollama_mode_for_date(t_start, py_rand)

                    shash = hashlib.md5(f"quibar-totem1-2026-{sid}".encode("ascii")).hexdigest()

                    uso_busqueda = 0
                    uso_ia = 0
                    calc_ruta = 0
                    conf_parada = 0
                    rep_voz = 0
                    gen_qr = 0
                    abandoned_by_latency = False
                    ev_order = 0

                    def emit_event(ev_type: str, panel: str, id_lugar_val, lat_ms, ok_flag: int = 1, step_sec: int = 4):
                        nonlocal ev_order, next_evento_id, cur_t
                        ev_order += 1
                        cur_t = cur_t + timedelta(seconds=step_sec)
                        w_evt.writerow([
                            next_evento_id,
                            sid,
                            "\\N" if id_lugar_val is None else id_lugar_val,
                            ev_order,
                            ev_type,
                            panel,
                            "\\N" if lat_ms is None else lat_ms,
                            ok_flag,
                            cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                        ])
                        next_evento_id += 1
                        totals["eventos"] += 1

                    emit_event("INICIO_SESION", "map_hud", None, py_rand.randint(35, 115), 1, 0)

                    p_weights = sunny_weights if fav_totem == 1 else indoor_weights
                    dest_idx = int(rng.choice(n_places, p=p_weights))
                    dest_place = places[dest_idx]
                    dest_id = dest_place["id_lugar"]
                    # También evaluamos el clima del sector destino (ej. nieve/lluvia en Ralco)
                    _, fav_dest, temp_dest = weather_lookup[(dest_place["id_sector"], h_idx)]
                    good_weather = 1 if (fav_totem == 1 and fav_dest == 1) else 0

                    def choose_profile(place_obj) -> str:
                        """Desde el único tótem en Angostura:
                        - Destinos caminables en Huequecura (<= 4,5 km): walking frecuente con buen clima.
                        - Destinos lejanos en Santa Bárbara, Quilaco o Ralco (17–36 km): casi siempre driving.
                        """
                        if place_obj["walkable"]:
                            walk_p = 0.66 if (good_weather == 1 and temp_totem >= 11.0) else 0.17
                        else:
                            walk_p = 0.05 if good_weather == 1 else 0.01
                        return "walking" if py_rand.random() < walk_p else "driving"

                    if arch == 0:
                        if py_rand.random() < 0.65:
                            uso_busqueda = 1
                            emit_event(
                                "FILTRO_SECTOR" if py_rand.random() < 0.6 else "BUSQUEDA_MAPA",
                                "map_hud", None, py_rand.randint(25, 95), 1, py_rand.randint(4, 11),
                            )
                        if py_rand.random() < 0.45:
                            emit_event("CLICK_FICHA", "places", dest_id, py_rand.randint(40, 130), 1, py_rand.randint(5, 14))
                        close_evt = "TIMEOUT_INACTIVIDAD" if py_rand.random() < 0.72 else "RESET_MANUAL"
                        emit_event(close_evt, "map_hud", None, None, 1, 60 if close_evt == "TIMEOUT_INACTIVIDAD" else py_rand.randint(6, 18))
                        motivo_cierre = "ABANDONO_TEMPRANO" if close_evt == "TIMEOUT_INACTIVIDAD" else "RESET_MANUAL"

                    elif arch == 1:
                        uso_busqueda = 1
                        emit_event("FILTRO_SECTOR", "map_hud", None, py_rand.randint(20, 80), 1, py_rand.randint(3, 9))
                        if py_rand.random() < 0.68:
                            emit_event("FILTRO_TIPO", "places", None, py_rand.randint(20, 75), 1, py_rand.randint(3, 8))
                        emit_event("CLICK_FICHA", "places", dest_id, py_rand.randint(45, 140), 1, py_rand.randint(6, 16))

                        if py_rand.random() < 0.52:
                            second_id = places[(dest_idx + py_rand.randint(1, 15)) % n_places]["id_lugar"]
                            emit_event("CLICK_FICHA", "places", second_id, py_rand.randint(40, 130), 1, py_rand.randint(7, 18))

                        qr_prob = (
                            0.18
                            + (0.24 if dest_place["fotos"] else 0.0)
                            + (0.22 if dest_place["whatsapp"] else 0.0)
                            + (0.14 if dest_place["verificado"] else -0.08)
                        )
                        if py_rand.random() < qr_prob:
                            gen_qr = 1
                            qr_kind = "QR_WHATSAPP" if (dest_place["whatsapp"] and py_rand.random() < 0.44) else "QR_MOSTRADO"
                            emit_event(qr_kind, "places", dest_id, py_rand.randint(30, 90), 1, py_rand.randint(5, 14))
                            motivo_cierre = "COMPLETADA_QR"
                        else:
                            close_evt = "RESET_MANUAL" if py_rand.random() < 0.58 else "TIMEOUT_INACTIVIDAD"
                            emit_event(close_evt, "map_hud", None, None, 1, 60 if close_evt == "TIMEOUT_INACTIVIDAD" else py_rand.randint(8, 20))
                            motivo_cierre = "RESET_MANUAL" if close_evt == "RESET_MANUAL" else "TIMEOUT_60S"

                    elif arch == 2:
                        if py_rand.random() < 0.78:
                            uso_busqueda = 1
                            emit_event(
                                "BUSQUEDA_MAPA" if py_rand.random() < 0.45 else "FILTRO_SECTOR",
                                "map_hud", None, py_rand.randint(25, 95), 1, py_rand.randint(3, 9),
                            )
                        emit_event("CLICK_FICHA", "places", dest_id, py_rand.randint(45, 135), 1, py_rand.randint(5, 14))

                        perfil = choose_profile(dest_place)
                        calc_ruta = 1

                        u_err = py_rand.random()
                        if u_err < dest_place["road_gap_risk"]:
                            estado_ruta = "SIN_CAMINO_171"
                            lat_valhalla = py_rand.randint(90, 290)
                            emit_event("CALCULO_RUTA", "route", dest_id, lat_valhalla, 0, py_rand.randint(4, 10))
                            w_rut.writerow([
                                next_ruta_id, sid, dest_id, perfil, 0, 0, 0, 0, 0,
                                lat_valhalla, "sin_narracion", 0, "\\N", 0,
                                estado_ruta, cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                            ])
                            next_ruta_id += 1
                            totals["rutas"] += 1
                            emit_event("TIMEOUT_INACTIVIDAD", "route", None, None, 1, 60)
                            motivo_cierre = "ABANDONO_TEMPRANO"
                        elif u_err < dest_place["road_gap_risk"] + 0.015:
                            estado_ruta = "TIMEOUT_VALHALLA"
                            lat_valhalla = py_rand.randint(3800, 4200)
                            emit_event("CALCULO_RUTA", "route", dest_id, lat_valhalla, 0, 5)
                            w_rut.writerow([
                                next_ruta_id, sid, dest_id, perfil, 0, 0, 0, 0, 0,
                                lat_valhalla, "sin_narracion", 0, "\\N", 0,
                                estado_ruta, cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                            ])
                            next_ruta_id += 1
                            totals["rutas"] += 1
                            emit_event("RESET_MANUAL", "map_hud", None, None, 1, py_rand.randint(6, 14))
                            motivo_cierre = "ABANDONO_TEMPRANO"
                        else:
                            estado_ruta = "OK"
                            dist_m = int(dest_place["road_dist_m"] * py_rand.uniform(0.93, 1.09))
                            speed_mps = 1.28 if perfil == "walking" else 14.2
                            dur_s = max(90, int(dist_m / speed_mps))
                            lat_valhalla = py_rand.randint(65, 310) if dist_m < 8000 else py_rand.randint(120, 460)
                            emit_event("CALCULO_RUTA", "route", dest_id, lat_valhalla, 1, py_rand.randint(3, 8))

                            n_sug = py_rand.choices([0, 1, 2, 3], weights=[0.12, 0.28, 0.36, 0.24])[0]
                            n_conf = 0
                            extra_total = 0
                            ruta_id_actual = next_ruta_id
                            next_ruta_id += 1
                            totals["rutas"] += 1

                            if n_sug > 0:
                                emit_event("SUGERENCIA_MOSTRADA", "route", dest_id, py_rand.randint(120, 560), 1, 2)
                                chosen_stops: list[int] = []
                                cand_offset = py_rand.randint(1, n_places - 1)
                                for s_ord in range(1, n_sug + 1):
                                    stop_place = places[(dest_idx + cand_offset + s_ord * 3) % n_places]
                                    if stop_place["id_lugar"] == dest_id or stop_place["id_lugar"] in chosen_stops:
                                        continue
                                    chosen_stops.append(stop_place["id_lugar"])
                                    max_detour = 300 if perfil == "walking" else 600
                                    detour_s = py_rand.randint(35, max_detour)
                                    p_confirm = (
                                        0.56
                                        - 0.38 * (detour_s / max_detour)
                                        + (0.12 if stop_place["fotos"] else -0.05)
                                        + (0.08 if good_weather == 1 else -0.06)
                                    )
                                    confirmed_flag = 1 if (n_conf < 2 and py_rand.random() < p_confirm) else 0
                                    if confirmed_flag:
                                        n_conf += 1
                                        conf_parada = 1
                                        extra_total += detour_s
                                        emit_event("PARADA_CONFIRMADA", "route", stop_place["id_lugar"], py_rand.randint(70, 280), 1, py_rand.randint(4, 11))
                                        if py_rand.random() < 0.08:
                                            emit_event("PARADA_REMOVIDA", "route", stop_place["id_lugar"], py_rand.randint(60, 210), 1, py_rand.randint(3, 7))
                                    w_par.writerow([
                                        next_parada_id,
                                        ruta_id_actual,
                                        stop_place["id_lugar"],
                                        s_ord,
                                        detour_s,
                                        confirmed_flag,
                                    ])
                                    next_parada_id += 1
                                    totals["paradas"] += 1

                            modo_narr = (
                                "ia_local"
                                if (ollama_mode != "docker" and py_rand.random() < 0.85)
                                or (ollama_mode == "docker" and py_rand.random() < 0.45)
                                else "basico"
                            )
                            lat_piper = None
                            if py_rand.random() < 0.34:
                                rep_voz = 1
                                lat_piper = py_rand.randint(380, 1450)
                                emit_event("AUDIO_REPRODUCIDO", "route", dest_id, lat_piper, 1, py_rand.randint(6, 16))

                            qr_route_prob = (
                                0.49
                                + (0.21 if conf_parada else 0.0)
                                + (0.11 if dest_place["fotos"] else -0.04)
                                + (0.08 if modo_narr == "ia_local" else -0.05)
                            )
                            if py_rand.random() < qr_route_prob:
                                gen_qr = 1
                                emit_event("QR_MOSTRADO", "route", dest_id, py_rand.randint(30, 85), 1, py_rand.randint(5, 14))
                                motivo_cierre = "COMPLETADA_QR"
                            else:
                                close_evt = "RESET_MANUAL" if py_rand.random() < 0.62 else "TIMEOUT_INACTIVIDAD"
                                emit_event(close_evt, "route", None, None, 1, 60 if close_evt == "TIMEOUT_INACTIVIDAD" else py_rand.randint(8, 19))
                                motivo_cierre = "RESET_MANUAL" if close_evt == "RESET_MANUAL" else "TIMEOUT_60S"

                            w_rut.writerow([
                                ruta_id_actual,
                                sid,
                                dest_id,
                                perfil,
                                dist_m,
                                dur_s + extra_total,
                                n_sug,
                                n_conf,
                                extra_total,
                                lat_valhalla,
                                modo_narr,
                                rep_voz,
                                "\\N" if lat_piper is None else lat_piper,
                                gen_qr,
                                estado_ruta,
                                cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                            ])

                    else:
                        uso_ia = 1
                        n_turns = 2 if py_rand.random() < 0.42 else 1
                        clicked_from_ia = False

                        for _ in range(n_turns):
                            intent = py_rand.choices(intents, weights=intent_probs)[0]
                            q_chars = py_rand.randint(5, 18) if intent == "greeting" else py_rand.randint(16, 98)
                            is_peak = 12 <= cur_t.hour <= 17

                            if intent == "greeting":
                                cand_fts = 0
                                modo_resp = "ia_local" if ollama_mode != "docker" else "basico"
                                causa_fb = "NINGUNA"
                                lat_ia = py_rand.randint(420, 1250)
                            elif py_rand.random() < 0.09:
                                cand_fts = 0
                                modo_resp = "basico"
                                causa_fb = "SIN_COINCIDENCIAS"
                                lat_ia = py_rand.randint(45, 160)
                            else:
                                cand_fts = py_rand.choices([1, 2, 3], weights=[0.25, 0.35, 0.40])[0]
                                if ollama_mode == "native":
                                    timeout_p = 0.03 if is_peak else 0.01
                                    lat_ok = py_rand.randint(680, 1950)
                                elif ollama_mode == "remote":
                                    timeout_p = 0.06 if is_peak else 0.025
                                    lat_ok = py_rand.randint(920, 2450)
                                else:  # docker CPU en el tótem durante etapa inicial
                                    timeout_p = 0.38 if is_peak else 0.19
                                    lat_ok = py_rand.randint(2900, 5600)

                                u_ia = py_rand.random()
                                if u_ia < timeout_p:
                                    modo_resp = "basico"
                                    causa_fb = "TIMEOUT_MODELO"
                                    lat_ia = py_rand.randint(5950, 6350)
                                    abandoned_by_latency = py_rand.random() < 0.58
                                elif u_ia < timeout_p + 0.04:
                                    modo_resp = "basico"
                                    causa_fb = "VALIDACION_RECHAZADA"
                                    lat_ia = lat_ok + py_rand.randint(150, 500)
                                elif ollama_mode == "remote" and u_ia < timeout_p + 0.068:
                                    modo_resp = "basico"
                                    causa_fb = "ERROR_CONEXION"
                                    lat_ia = py_rand.randint(1200, 3100)
                                else:
                                    modo_resp = "ia_local"
                                    causa_fb = "NINGUNA"
                                    lat_ia = lat_ok

                            emit_event(
                                "CHAT_QUIBAR",
                                "chat",
                                None,
                                lat_ia,
                                1 if causa_fb in ("NINGUNA", "SIN_COINCIDENCIAS") else 0,
                                max(3, int(lat_ia / 1000) + py_rand.randint(3, 9)),
                            )

                            sel_ficha = 0
                            if cand_fts > 0 and not abandoned_by_latency:
                                p_sel = 0.74 if modo_resp == "ia_local" else 0.41
                                if py_rand.random() < p_sel:
                                    sel_ficha = 1
                                    clicked_from_ia = True

                            w_ia.writerow([
                                next_ia_id,
                                sid,
                                "\\N" if intent == "greeting" else dest_place["id_categoria"],
                                dest_place["id_sector"],
                                "circuit",
                                ollama_mode,
                                intent,
                                q_chars,
                                cand_fts,
                                modo_resp,
                                causa_fb,
                                lat_ia,
                                sel_ficha,
                                cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                            ])
                            next_ia_id += 1
                            totals["consultas_ia"] += 1

                            if abandoned_by_latency:
                                break

                        if clicked_from_ia and not abandoned_by_latency:
                            emit_event("CLICK_FICHA", "places", dest_id, py_rand.randint(45, 130), 1, py_rand.randint(4, 10))
                            if py_rand.random() < 0.56 and dest_place["road_gap_risk"] < 0.15:
                                calc_ruta = 1
                                perfil = choose_profile(dest_place)
                                dist_m = int(dest_place["road_dist_m"] * py_rand.uniform(0.94, 1.08))
                                dur_s = max(120, int(dist_m / (1.28 if perfil == "walking" else 14.2)))
                                lat_val = py_rand.randint(80, 360)
                                emit_event("CALCULO_RUTA", "route", dest_id, lat_val, 1, py_rand.randint(4, 9))
                                if py_rand.random() < (0.62 if dest_place["fotos"] else 0.38):
                                    gen_qr = 1
                                    emit_event("QR_MOSTRADO", "route", dest_id, py_rand.randint(30, 85), 1, py_rand.randint(4, 12))
                                w_rut.writerow([
                                    next_ruta_id, sid, dest_id, perfil, dist_m, dur_s, 1, 0, 0,
                                    lat_val, "ia_local" if ollama_mode != "docker" else "basico",
                                    0, "\\N", gen_qr, "OK", cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                                ])
                                next_ruta_id += 1
                                totals["rutas"] += 1
                            elif py_rand.random() < (0.48 if dest_place["whatsapp"] else 0.25):
                                gen_qr = 1
                                emit_event("QR_MOSTRADO", "places", dest_id, py_rand.randint(35, 90), 1, py_rand.randint(4, 11))

                            if gen_qr:
                                motivo_cierre = "COMPLETADA_QR"
                            else:
                                emit_event("RESET_MANUAL", "map_hud", None, None, 1, py_rand.randint(7, 16))
                                motivo_cierre = "RESET_MANUAL"
                        else:
                            emit_event("TIMEOUT_INACTIVIDAD", "chat", None, None, 1, 60)
                            motivo_cierre = "ABANDONO_TEMPRANO" if abandoned_by_latency else "TIMEOUT_60S"

                    dur_total = max(1, min(65535, int((cur_t - t_start).total_seconds())))
                    # Todas las sesiones ocurren en el único tótem id_totem = 1
                    w_ses.writerow([
                        sid,
                        shash,
                        1,
                        id_clima_totem,
                        t_start.strftime("%Y-%m-%d %H:%M:%S"),
                        cur_t.strftime("%Y-%m-%d %H:%M:%S"),
                        dur_total,
                        ev_order,
                        uso_busqueda,
                        uso_ia,
                        calc_ruta,
                        conf_parada,
                        rep_voz,
                        gen_qr,
                        motivo_cierre,
                    ])
                    totals["sesiones"] += 1

            with conn.cursor() as cur:
                _load_csv_into_table(
                    cur,
                    csv_ses,
                    "tb_sesion_visitante",
                    [
                        "id_sesion", "uuid_sesion_hash", "id_totem", "id_clima",
                        "fecha_inicio", "fecha_fin", "duracion_total_seg",
                        "cantidad_interacciones", "uso_busqueda", "uso_asistente_ia",
                        "calculo_ruta", "confirmo_parada", "reprodujo_voz",
                        "genero_qr", "motivo_cierre",
                    ],
                )
                _load_csv_into_table(
                    cur,
                    csv_evt,
                    "tb_evento_interaccion",
                    [
                        "id_evento", "id_sesion", "id_lugar",
                        "orden_en_sesion", "tipo_evento", "panel_activo",
                        "latencia_ms", "exito_operacion", "fecha_hora",
                    ],
                )
                if csv_rut.stat().st_size > 0:
                    _load_csv_into_table(
                        cur,
                        csv_rut,
                        "tb_consulta_ruta",
                        [
                            "id_consulta_ruta", "id_sesion", "id_lugar_destino",
                            "perfil_transporte", "distancia_metros", "duracion_estimada_seg",
                            "paradas_sugeridas", "paradas_confirmadas", "desvio_extra_seg",
                            "latencia_valhalla_ms", "modo_narracion", "reprodujo_audio_piper",
                            "latencia_piper_ms", "genero_qr_ruta", "estado_calculo", "fecha_hora",
                        ],
                    )
                if csv_par.stat().st_size > 0:
                    _load_csv_into_table(
                        cur,
                        csv_par,
                        "tb_parada_ruta",
                        [
                            "id_parada_ruta", "id_consulta_ruta", "id_lugar_parada",
                            "orden_sugerencia", "desvio_segundos", "fue_confirmada",
                        ],
                    )
                if csv_ia.stat().st_size > 0:
                    _load_csv_into_table(
                        cur,
                        csv_ia,
                        "tb_consulta_asistente",
                        [
                            "id_consulta_ia", "id_sesion", "id_categoria_detectada",
                            "id_sector_consulta", "ambito", "modo_ollama",
                            "intencion_detectada", "largo_consulta_chars", "candidatos_fts5",
                            "modo_respuesta", "causa_fallback", "latencia_total_ms",
                            "selecciono_ficha_sugerida", "fecha_hora",
                        ],
                    )
            conn.commit()

            elapsed = time.time() - t0
            pct = (totals["sesiones"] / total_sessions) * 100
            print(
                f"   [Bloque {totals['sesiones']:,}/{total_sessions:,} ({pct:5.1f}%)] "
                f"Eventos={totals['eventos']:,} | Rutas={totals['rutas']:,} | "
                f"Paradas={totals['paradas']:,} | IA={totals['consultas_ia']:,} | {elapsed:.1f}s",
                flush=True,
            )
    finally:
        with conn.cursor() as cur:
            cur.execute("SET UNIQUE_CHECKS = 1")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return totals


def verify_database(conn) -> dict[str, int]:
    """Ejecuta conteo exacto por tabla, verifica 1 único tótem y audita integridad referencial."""
    tables = [
        "tb_comuna",
        "tb_sector",
        "tb_categoria_lugar",
        "tb_totem",
        "tb_lugar",
        "tb_contexto_climatico",
        "tb_sesion_visitante",
        "tb_evento_interaccion",
        "tb_consulta_ruta",
        "tb_parada_ruta",
        "tb_consulta_asistente",
        "tb_ml_segmentacion_sesiones",
    ]
    counts: dict[str, int] = {}
    with conn.cursor() as cur:
        for tbl in tables:
            cur.execute(f"SELECT COUNT(*) FROM `{tbl}`")
            counts[tbl] = int(cur.fetchone()[0])

        if counts["tb_totem"] != 1:
            raise RuntimeError(f"Debe existir exactamente 1 tótem único en tb_totem, se encontraron {counts['tb_totem']}")

        cur.execute("SELECT COUNT(DISTINCT id_totem) FROM tb_sesion_visitante")
        distinct_totems = int(cur.fetchone()[0])
        if distinct_totems != 1:
            raise RuntimeError(f"Las sesiones deben pertenecer al único tótem, se encontraron {distinct_totems}")

        integrity_checks = [
            (
                "eventos_sin_sesion",
                "SELECT COUNT(*) FROM tb_evento_interaccion e LEFT JOIN tb_sesion_visitante s ON s.id_sesion = e.id_sesion WHERE s.id_sesion IS NULL",
            ),
            (
                "rutas_sin_destino",
                "SELECT COUNT(*) FROM tb_consulta_ruta r LEFT JOIN tb_lugar l ON l.id_lugar = r.id_lugar_destino WHERE l.id_lugar IS NULL",
            ),
            (
                "paradas_sin_ruta",
                "SELECT COUNT(*) FROM tb_parada_ruta p LEFT JOIN tb_consulta_ruta r ON r.id_consulta_ruta = p.id_consulta_ruta WHERE r.id_consulta_ruta IS NULL",
            ),
            (
                "sesiones_sin_totem",
                "SELECT COUNT(*) FROM tb_sesion_visitante s LEFT JOIN tb_totem t ON t.id_totem = s.id_totem WHERE t.id_totem IS NULL",
            ),
        ]
        for label, sql in integrity_checks:
            cur.execute(sql)
            orphans = int(cur.fetchone()[0])
            if orphans != 0:
                raise RuntimeError(f"Fallo de integridad referencial ({label}): {orphans} filas huérfanas")

    total_rows = sum(counts.values())
    print("\n======================================================================")
    print(f"RESUMEN VERIFICADO EN {database_name()} (3FN · 1 Único Tótem · Integridad 100% OK)")
    print("======================================================================")
    for tbl, cnt in counts.items():
        print(f"  {tbl:<30} : {cnt:>12,} filas")
    print("----------------------------------------------------------------------")
    print(f"  {'TOTAL REGISTROS EN BD':<30} : {total_rows:>12,} filas")
    print("======================================================================")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Generador masivo Big Data para el único tótem Quíbar (MySQL 3FN)")
    parser.add_argument("--sessions", type=int, default=DEFAULT_SESSIONS, help="Cantidad de sesiones a simular (default: 680.000)")
    parser.add_argument("--verify-only", action="store_true", help="Solo auditar conteos e integridad sin regenerar")
    args = parser.parse_args()

    if args.verify_only:
        conn = connect_mysql(include_database=True)
        try:
            verify_database(conn)
        finally:
            conn.close()
        return

    start_all = time.time()
    print(f"Aplicando esquema 3FN en MariaDB/MySQL ({database_name()})...")
    apply_schema()

    sync_info = _sync_base_from_quibar_sqlite()
    print(f"Sincronización base desde Quíbar SQLite: {sync_info}")

    fake = Faker("es_CL")
    Faker.seed(SEED)
    rng = np.random.default_rng(SEED)

    conn = connect_mysql(include_database=True)
    try:
        meta = seed_dimensions_and_weather(conn, fake, rng)
        generate_massive_interactions(conn, meta, args.sessions, rng)
        counts = verify_database(conn)
    finally:
        conn.close()

    if counts["tb_evento_interaccion"] < 3_000_000:
        raise RuntimeError(
            f"Se esperaban > 3.000.000 de eventos y se generaron {counts['tb_evento_interaccion']:,}"
        )

    print(f"\nProceso completado exitosamente en {(time.time() - start_all):.1f} segundos.")


if __name__ == "__main__":
    main()
