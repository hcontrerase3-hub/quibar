"""Extracción e importación auditable de emprendedores desde angosturadelbiobio.cl."""
from collections import Counter
from datetime import datetime, timezone
import html
import io
import json
from pathlib import Path
import re
import shutil
import unicodedata
import urllib.error
import urllib.request

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select, update

from .admin import media_dir
from .db import session
from .models import Auditoria, Comercio, Comuna, Fotografia, Metrica, PuntoInteres, Rubro, Usuario
from .territory import SECTORS, within

WP_API_URL = (
    "https://angosturadelbiobio.cl/index.php"
    "?rest_route=/wp/v2/posts&categories=13,14,15,16,17,18,19&per_page=100&_embed=wp:featuredmedia"
)
SOURCE_TAG = "angosturadelbiobio.cl · Google Maps"
USER_AGENT = "QuibarImporter/1.0 (+https://angosturadelbiobio.cl)"

WP_CATEGORIES = {
    14: ("Restaurantes", "Gastronomía"),
    15: ("Alojamientos", "Alojamiento"),
    16: ("Productos Artesanales", "Artesanía"),
    17: ("Turismo Aventura", "Turismo"),
    18: ("Viajes y Tours", "Turismo"),
    19: ("Relajo y Salud", "Turismo"),
}

DEFAULT_OFFERINGS = {
    "Restaurantes": ["Gastronomía local", "Atención en local"],
    "Alojamientos": ["Alojamiento", "Estadía turística"],
    "Productos Artesanales": ["Productos artesanales", "Elaboración local"],
    "Turismo Aventura": ["Turismo aventura", "Actividades al aire libre"],
    "Viajes y Tours": ["Tours guiados", "Excursiones locales"],
    "Relajo y Salud": ["Relajo y bienestar", "Servicios de salud"],
}

DEFAULT_RUBROS = [
    ("Alojamiento", "stay"),
    ("Gastronomía", "food"),
    ("Artesanía", "craft"),
    ("Turismo", "outdoors"),
    ("Comercio", "shop"),
]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _slugify(value: str) -> str:
    norm = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return slug[:48] or "emprendedor"


def _strip_html(raw: str) -> list[str]:
    cleaned = re.sub(r"<script.*?</script>", " ", raw, flags=re.S | re.I)
    cleaned = re.sub(r"<style.*?</style>", " ", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"<(?:br|/p|/div|/li|/h[1-6]|/section|/article)[^>]*>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = []
    for line in cleaned.splitlines():
        compact = re.sub(r"\s+", " ", line).strip()
        if not compact:
            continue
        if lines and lines[-1].lower() == compact.lower():
            continue
        lines.append(compact)
    return lines


def _pick_visual(category: str, name: str, text: str) -> str:
    low = f"{name} {text}".lower()
    if category == "Alojamiento":
        return "camp" if any(k in low for k in ("camping", "domo", "carpa")) else "stay"
    if category == "Gastronomía":
        return "coffee" if any(k in low for k in ("café", "cafe", "pasteler", "reposter")) else "food"
    if category == "Artesanía":
        return "craft"
    if category == "Turismo":
        return "outdoors"
    return "shop"


def _normalize_phone(raw_phone: str) -> str:
    digits = re.sub(r"\D+", "", raw_phone)
    if digits.startswith("569") and len(digits) == 11:
        return f"+{digits}"
    if digits.startswith("9") and len(digits) == 9:
        return f"+56{digits}"
    return ""


def _extract_whatsapp(text: str, raw_html: str) -> str:
    visible = re.findall(r"(?:\+?\s*56\s*9|\b9)[\s\-]?\d{4}[\s\-]?\d{4}", text)
    for candidate in visible:
        normalized = _normalize_phone(candidate)
        if normalized:
            return normalized
    wa_links = re.findall(r"https?://(?:wa\.me|api\.whatsapp\.com/send\?phone=)(\d+)", raw_html)
    for digits in wa_links:
        normalized = _normalize_phone(digits)
        if normalized:
            return normalized
    return ""


def _extract_hours(lines: list[str]) -> str:
    for line in lines:
        if re.search(r"horario|lunes|martes|miércoles|miercoles|jueves|viernes|sábado|sabado|domingo|\d{1,2}:\d{2}", line, re.I):
            if len(line) <= 240:
                return line
            match = re.search(r"[^.]*(?:horario|lunes|martes|miércoles|jueves|viernes|sábado|domingo|\d{1,2}:\d{2})[^.]*\.", line, re.I)
            if match:
                return match.group(0).strip()[:240]
    return "Consultar horario de atención"


def _extract_address(lines: list[str]) -> str:
    for idx, line in enumerate(lines):
        if line.lower() in ("contacto", "dirección", "direccion", "ubicación", "ubicacion"):
            for nxt in lines[idx + 1 : idx + 4]:
                if re.search(r"@|https?://|^\+?\s*56\s*9|^\d[\d\s\-]{7,}$", nxt):
                    continue
                if len(nxt) >= 4:
                    return nxt[:240]
    for line in lines:
        if re.search(r"\b(?:km|ruta|sector|camino|calle|av\.|avenida|costanera|arturo prat|manuel rodr|baquedano|carrera|zentero)\b", line, re.I):
            if len(line) <= 180:
                return line
    return ""


def _detect_commune_and_sector(text: str, address: str, lat: float | None, lon: float | None) -> tuple[str, str]:
    blob = f"{address} {text}".lower()
    if any(k in blob for k in ("quilaco", "loncopangue", "rucalhue", "campamento")):
        commune = "Quilaco"
    elif any(k in blob for k in ("alto biob", "ralco", "callaqui", "pitril")):
        commune = "Alto Biobío"
    else:
        commune = "Santa Bárbara"

    if commune == "Quilaco":
        sector = "Quilaco"
    elif commune == "Alto Biobío" or "ralco" in blob:
        sector = "Ralco"
    elif any(k in blob for k in ("huequecura", "trompelhueno")) or (
        lat is not None and lon is not None and -37.76 <= lat <= -37.70 and -71.88 <= lon <= -71.76
    ):
        sector = "Huequecura"
    else:
        sector = "Santa Bárbara"
    return commune, sector


def _resolve_gmaps_coords(url: str) -> tuple[float | None, float | None, str]:
    opener = urllib.request.build_opener(_NoRedirect)
    current = html.unescape(url)
    for _ in range(6):
        # Ignore broad search viewport URLs (e.g. /maps/search/.../@lat,lon,10z)
        if "/maps/search/" in current:
            z_match = re.search(r",(\d+(?:\.\d+)?)z", current)
            if z_match and float(z_match.group(1)) <= 12:
                return None, None, current
        for pattern in (
            r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)",
            r"@(-?\d+\.\d+),(-?\d+\.\d+)",
            r"[?&]q=(-?\d+\.\d+),(-?\d+\.\d+)",
        ):
            match = re.search(pattern, current)
            if match:
                lat, lon = float(match.group(1)), float(match.group(2))
                if within(lat, lon):
                    return lat, lon, current
                return None, None, current
        try:
            req = urllib.request.Request(current, headers={"User-Agent": USER_AGENT})
            opener.open(req, timeout=12)
            return None, None, current
        except urllib.error.HTTPError as err:
            loc = err.headers.get("Location")
            if loc and err.code in (301, 302, 303, 307, 308):
                current = loc
                continue
            return None, None, current
        except Exception:
            return None, None, current
    return None, None, current


def _download_webp(image_url: str, destination: Path) -> bool:
    try:
        req = urllib.request.Request(image_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read(10 * 1024 * 1024)
        image = Image.open(io.BytesIO(raw))
        image.load()
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((1200, 900))
        destination.parent.mkdir(parents=True, exist_ok=True)
        image.save(destination, "WEBP", quality=85, method=6)
        return True
    except (OSError, UnidentifiedImageError, urllib.error.URLError, ValueError):
        return False


GENERIC_SLOGANS = {
    "¡una forma única de alojar!",
    "una forma única de alojar",
    "¡ven a degustar exquisitos platos!",
    "ven a degustar exquisitos platos",
    "¡disfruta la aventura en el destino angostura del biobío!",
    "¡productos típicos, de calidad y elaborados por talentosos artesanos!",
    "¡productos típicos, de calidad elaborado por talentosos artesanos!",
    "¡olvídate de la rutina!",
    "restaurante",
    "alojamiento",
    "alojamientos",
    "productos artesanales",
    "turismo aventura",
    "viajes y tours",
    "relajo y salud",
}


def _build_description_and_summary(name: str, source_cat: str, lines: list[str]) -> tuple[str, str]:
    noise = {
        "contacto", "saber más", "conoce más", "como llegar", "cómo llegar",
        "waze", "whatsapp", "instagram", "facebook", *GENERIC_SLOGANS,
    }
    clean_lines = []
    for line in lines:
        low = line.lower().strip()
        if low == name.lower() or low in noise:
            continue
        if re.match(r"^(?:https?://|\+?\s*56\s*9|\d[\d\s\-]{7,}$)", line):
            continue
        if "@" in line and " " not in line:
            continue
        clean_lines.append(line)
    # Remove leading short duplicate titles
    while len(clean_lines) > 1 and len(clean_lines[0]) < 35 and clean_lines[0].lower() in name.lower():
        clean_lines.pop(0)
    if not clean_lines:
        fallback = f"{name}, emprendimiento local de {source_cat.lower()} en el Destino Angostura del Biobío."
        return fallback, fallback
    summary = clean_lines[0]
    if len(summary) < 15 and len(clean_lines) > 1:
        summary = f"{clean_lines[0]} — {clean_lines[1]}"
    summary = summary[:240].rstrip(" ,;:-")
    description = "\n\n".join(clean_lines)[:3500]
    if len(description) < 10:
        description = f"{name}, emprendimiento local de {source_cat.lower()} en el Destino Angostura del Biobío."
    return summary, description


def fetch_manifest(output_path: Path, images_dir: Path, report_path: Path | None = None) -> dict:
    req = urllib.request.Request(WP_API_URL, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        posts = json.loads(resp.read().decode("utf-8"))

    images_dir = Path(images_dir)
    images_dir.mkdir(parents=True, exist_ok=True)

    gmaps_cache: dict[str, tuple[float | None, float | None, str]] = {}
    entries = []
    photos_downloaded = 0

    for post in posts:
        wp_id = int(post["id"])
        name = html.unescape(post["title"]["rendered"]).strip()
        raw_html = post["content"]["rendered"]
        lines = _strip_html(raw_html)
        full_text = " ".join(lines)

        subcats = [WP_CATEGORIES[c] for c in post.get("categories", []) if c in WP_CATEGORIES]
        source_cat, rubro = subcats[0] if subcats else ("Emprendedores", "Comercio")
        visual = _pick_visual(rubro, name, full_text)
        whatsapp = _extract_whatsapp(full_text, raw_html)
        hours = _extract_hours(lines)
        address = _extract_address(lines)

        gmaps_urls = list(dict.fromkeys(
            re.findall(r'https?://(?:www\.)?(?:google\.[a-z.]+/maps|maps\.google\.[a-z.]+|goo\.gl/maps|maps\.app\.goo\.gl)[^\s"\'<>]+', raw_html)
        ))
        lat = lon = None
        resolved_url = ""
        for gurl in gmaps_urls:
            if gurl not in gmaps_cache:
                gmaps_cache[gurl] = _resolve_gmaps_coords(gurl)
            rlat, rlon, rurl = gmaps_cache[gurl]
            if rlat is not None and rlon is not None:
                lat, lon, resolved_url = rlat, rlon, rurl
                break

        commune, sector = _detect_commune_and_sector(full_text, address, lat, lon)
        area = address or f"{sector}, {commune}"
        summary, description = _build_description_and_summary(name, source_cat, lines)
        offerings = list(DEFAULT_OFFERINGS.get(source_cat, ["Servicios locales"]))
        public_id = f"angostura-{wp_id}-{_slugify(name)}"[:80]
        keywords = f"{name} {source_cat} {rubro} {commune} {sector} {area}".lower()

        photo_filename = ""
        embedded_media = post.get("_embedded", {}).get("wp:featuredmedia") or []
        if embedded_media and isinstance(embedded_media[0], dict):
            img_url = embedded_media[0].get("source_url", "")
            if img_url:
                candidate = f"{public_id}.webp"
                if _download_webp(img_url, images_dir / candidate):
                    photo_filename = candidate
                    photos_downloaded += 1

        entries.append({
            "id": public_id,
            "wp_id": wp_id,
            "source_url": post.get("link", f"https://angosturadelbiobio.cl/?p={wp_id}"),
            "source_category": source_cat,
            "name": name,
            "category": rubro,
            "commune": commune,
            "sector": sector,
            "area": area,
            "summary": summary,
            "description": description,
            "offerings": offerings,
            "hours": hours,
            "whatsapp": whatsapp,
            "keywords": keywords[:950],
            "visual": visual,
            "latitude": lat,
            "longitude": lon,
            "location_source": SOURCE_TAG if (lat is not None and lon is not None) else "",
            "location_verified": bool(lat is not None and lon is not None),
            "gmaps_resolved": resolved_url,
            "photo_filename": photo_filename,
        })

    entries.sort(key=lambda item: (item["sector"], item["name"]))
    manifest = {
        "source": "https://angosturadelbiobio.cl/?page_id=652",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "count": len(entries),
        "located_count": sum(1 for e in entries if e["location_verified"]),
        "unlocated_count": sum(1 for e in entries if not e["location_verified"]),
        "photos_downloaded": photos_downloaded,
        "entries": entries,
    }

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if report_path is not None:
        _write_missing_coords_report(entries, Path(report_path))

    return {
        "manifest": str(output_path),
        "count": manifest["count"],
        "located": manifest["located_count"],
        "unlocated": manifest["unlocated_count"],
        "photos": photos_downloaded,
        "report": str(report_path) if report_path else None,
    }


def _write_missing_coords_report(entries: list[dict], report_path: Path) -> None:
    missing = [e for e in entries if not e["location_verified"]]
    coord_counts = Counter(
        (round(e["latitude"], 6), round(e["longitude"], 6))
        for e in entries
        if e["location_verified"]
    )
    shared_coords = {coords for coords, cnt in coord_counts.items() if cnt > 1}
    shared = [
        e for e in entries
        if e["location_verified"] and (round(e["latitude"], 6), round(e["longitude"], 6)) in shared_coords
    ]

    lines = [
        "# Emprendedores de Angostura del Biobío sin coordenadas (y pines compartidos)",
        "",
        f"Fuente: https://angosturadelbiobio.cl/?page_id=652 — Total extraídos: **{len(entries)}** "
        f"(**{len(entries) - len(missing)}** con coordenadas en mapa, **{len(missing)}** sin coordenadas).",
        "",
        "## 1. Emprendedores sin coordenadas en la web (visibles en lista, sin pin en el mapa)",
        "",
        "| ID Quíbar | Nombre | Rubro | Comuna | Dirección registrada | Teléfono / WhatsApp | Enlace web |",
        "|---|---|---|---|---|---|---|",
    ]
    for e in missing:
        lines.append(
            f"| `{e['id']}` | {e['name']} | {e['source_category']} | {e['commune']} | "
            f"{e['area'].replace('|', '/')} | {e['whatsapp'] or '—'} | {e['source_url']} |"
        )

    lines.extend([
        "",
        "## 2. Emprendedores con coordenadas compartidas (posible pin céntrico genérico)",
        "",
        "Estos emprendedores sí aparecen en el mapa con el enlace de Google Maps publicado en la web, "
        "pero comparten exactamente la misma coordenada con al menos otro emprendedor (por ejemplo, el centro de Santa Bárbara). "
        "Puedes actualizarlos en `/admin` si consigues sus pines exactos:",
        "",
        "| ID Quíbar | Nombre | Rubro | Coordenadas actuales | Dirección registrada |",
        "|---|---|---|---|---|",
    ])
    for e in sorted(shared, key=lambda x: (x["latitude"], x["longitude"], x["name"])):
        lines.append(
            f"| `{e['id']}` | {e['name']} | {e['source_category']} | "
            f"`{e['latitude']}, {e['longitude']}` | {e['area'].replace('|', '/')} |"
        )

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def apply_manifest(manifest_path: Path, images_dir: Path | None, admin_id: int) -> dict:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("El manifiesto no contiene emprendedores válidos")

    src_images = Path(images_dir) if images_dir else None
    dst_media = media_dir()

    with session() as db:
        admin = db.get(Usuario, admin_id)
        if not admin or not admin.activo or admin.rol != "Administrador":
            raise ValueError("Indica un administrador activo para registrar la importación en auditoría")

        # Ensure communes and categories exist
        communes = {c.nombre: c for c in db.scalars(select(Comuna))}
        for cname in ("Santa Bárbara", "Quilaco", "Alto Biobío"):
            if cname not in communes:
                row = Comuna(nombre=cname, provincia="Biobío", region="Región del Biobío")
                db.add(row)
                db.flush()
                communes[cname] = row

        rubros = {r.nombre: r for r in db.scalars(select(Rubro))}
        for rname, icon in DEFAULT_RUBROS:
            if rname not in rubros:
                row = Rubro(nombre=rname, icono=icon, descripcion="", activo=True)
                db.add(row)
                db.flush()
                rubros[rname] = row

        # Delete all existing PuntoInteres
        deleted_interests = db.execute(delete(PuntoInteres)).rowcount or 0

        # Identify existing Comercio rows referenced by immutable Auditoria
        audited_ids = set(
            db.scalars(select(Auditoria.id_comercio).where(Auditoria.id_comercio.is_not(None))).all()
        )
        existing_businesses = list(db.scalars(select(Comercio)).unique())

        # Unlink metrics from businesses that will be deleted so telemetry is preserved
        deletable_ids = [c.id for c in existing_businesses if c.id not in audited_ids]
        if deletable_ids:
            db.execute(
                update(Metrica).where(Metrica.id_comercio.in_(deletable_ids)).values(id_comercio=None)
            )

        suspended_businesses = 0
        deleted_businesses = 0
        old_media_files = []

        for row in existing_businesses:
            if row.id in audited_ids:
                row.estado_moderacion = "Suspendido"
                suspended_businesses += 1
            else:
                for photo in row.fotos:
                    old_media_files.append(photo.ruta_archivo)
                if row.logo_archivo:
                    old_media_files.append(row.logo_archivo)
                db.delete(row)
                deleted_businesses += 1
        db.flush()

        # Insert new entrepreneurs
        inserted = 0
        photos_copied = 0
        for entry in entries:
            commune_obj = communes.get(entry["commune"]) or communes["Santa Bárbara"]
            rubro_obj = rubros.get(entry["category"]) or rubros["Comercio"]
            sector = entry.get("sector", "")
            if sector not in SECTORS:
                sector = "Quilaco" if commune_obj.nombre == "Quilaco" else "Santa Bárbara"

            lat = entry.get("latitude")
            lon = entry.get("longitude")
            located = bool(
                entry.get("location_verified")
                and lat is not None
                and lon is not None
                and within(lat, lon)
            )

            business = Comercio(
                public_id=entry["id"],
                id_comuna=commune_obj.id,
                id_rubro=rubro_obj.id,
                nombre_fantasia=entry["name"][:150],
                razon_social="",
                rut_contribuyente="",
                resumen=entry["summary"][:400],
                descripcion=entry["description"][:4000],
                direccion_texto=entry["area"][:255],
                latitud=lat if located else None,
                longitud=lon if located else None,
                telefono_whatsapp=entry.get("whatsapp", "")[:20],
                horario_atencion=(entry.get("hours") or "Consultar horario de atención")[:255],
                estado_moderacion="Aprobado",
                destacado=False,
                demo=False,
                sector=sector,
                location_source=entry.get("location_source", SOURCE_TAG) if located else "",
                location_verified=located,
                ofertas=entry.get("offerings") or ["Servicios locales"],
                keywords=entry.get("keywords", "")[:1000],
                visual=entry.get("visual", "shop"),
                logo_archivo="",
            )
            db.add(business)
            db.flush()

            photo_name = entry.get("photo_filename") or ""
            if photo_name and src_images and (src_images / photo_name).is_file():
                target = dst_media / photo_name
                shutil.copy2(src_images / photo_name, target)
                db.add(Fotografia(
                    id_comercio=business.id,
                    ruta_archivo=photo_name,
                    orden=1,
                    es_portada=True,
                    texto_alt=entry["name"][:150],
                ))
                photos_copied += 1

            inserted += 1

        db.add(Auditoria(
            id_usuario=admin_id,
            tipo_operacion="IMPORTAR_ANGOSTURA",
            detalle_json={
                "source": manifest.get("source", ""),
                "inserted": inserted,
                "photos": photos_copied,
                "deleted_businesses": deleted_businesses,
                "suspended_audited_businesses": suspended_businesses,
                "deleted_interests": deleted_interests,
            },
            ip_origen="CLI local",
        ))
        db.commit()

    # Best-effort cleanup of deleted business media files (only if not reused)
    reused = {e.get("photo_filename") for e in entries if e.get("photo_filename")}
    for fname in old_media_files:
        if fname and fname not in reused:
            path = dst_media / fname
            if path.is_file():
                path.unlink(missing_ok=True)

    return {
        "inserted": inserted,
        "photos": photos_copied,
        "deleted_businesses": deleted_businesses,
        "suspended_audited_businesses": suspended_businesses,
        "deleted_interests": deleted_interests,
    }
