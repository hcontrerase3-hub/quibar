"""Recuperación local y respuestas compuestas exclusivamente con datos aprobados."""

import math
import re
import unicodedata

CATEGORIES = [
    ("Alojamiento", r"aloj|dorm|caban|camp|acamp|carpa|hosped|estad|hostal|hotel|refug"),
    ("Gastronomía", r"comer|comida|almorz|almuerz|cena|restaur|cafe|desayun|pastel|once|hambre|hamburgues|burger|sandwich|complet|empanad|asado|parrill|pizza|picad|helad|cervez|panader"),
    ("Artesanía", r"artesan|regalo|tejid|recuerdo|souvenir"),
    ("Turismo", r"pase|tour|turis|sender|camin|trek|excurs|aventur|mirador|lago|embalse|playa"),
    ("Comercio", r"tienda|compr|almacen|abarrot|mercad"),
]
SECTORS = [
    ("Huequecura", "huequecura"),
    ("Ralco", "ralco"),
    ("Santa Bárbara", "santa barbara"),
    ("Quilaco", "quilaco"),
]
STOP = {"quiero", "busco", "para", "algo", "donde", "puedo", "hay", "tienen", "tiene", "esta",
        "tomar", "tomarme", "beber", "beberme", "gustaria", "quisiera", "podria",
        "hoy", "aqui", "sobre", "lugar", "lugares", "opciones", "santa", "barbara", "quilaco",
        "comer", "comida", "alojamiento", "artesania", "turismo", "regalo",
        "pasear", "comprar", "horario", "hora", "cuando", "abre", "cierran", "atienden", "ofrece",
        "direccion", "ubicacion", "conocer", "recomienda", "necesito", "dame", "unos", "unas",
        "ideas", "rico", "rica", "alojarme", "hospedarme", "hecho", "mano", "cerca", "quieres",
        "negocio", "empresa", "cuales", "puedes", "opcion", "hacer", "encuentro", "informacion",
        "prefiero", "mejor", "otra", "otro", "camino", "parada", "parar", "pasar", "vez", "cambiar",
        "ir", "irme", "voy", "por", "hacia", "sector", "zona",
        "algun", "alguna", "algunos", "algunas", "buen", "buena", "bueno", "buenos", "buenas",
        "lindo", "linda", "bonito", "bonita", "cercano", "cercana", "sitio", "sitios",
        "parte", "partes", "lado", "lados", "favor", "porfa", "podrias", "sabes", "dime",
        "muestrame", "mostrar", "recomiendas", "recomiendame", "sugieres", "sugerencia",
        "interesante", "interesantes", "ruta", "recorrido", "desvio", "viaje", "como", "estan",
        "tengo", "vamos", "pueda", "genial", "super", "hola", "quibar"}
TOKEN_ALIASES = {
    "acampar": ("acamp", "camp", "carpa"),
    "acampo": ("acamp", "camp", "carpa"),
    "camping": ("camp", "acamp"),
    "cabana": ("caban",),
    "cabanas": ("caban",),
    "hamburgueseria": ("hamburgues", "burger"),
    "hamburguesas": ("hamburgues", "burger"),
    "hamburguesa": ("hamburgues", "burger"),
    "cafeteria": ("cafe", "cafeter"),
    "restaurante": ("restaur", "comedor"),
    "restaurantes": ("restaur", "comedor"),
    "miradores": ("mirador",),
    "empanadas": ("empanad",),
    "sandwiches": ("sandwich",),
    "completos": ("complet",),
    "heladeria": ("helad",),
    "panaderia": ("panader",),
    "cerveceria": ("cervez",),
    "senderismo": ("sender", "trek"),
}
NAMED = re.compile(r"\b(existe|conoces|hablame de|cuentame de|tienen registrado|busco el negocio|busco la empresa)\b")
FOLLOWUP = re.compile(r"\b(y su|y sus|de ese|de esa|ese lugar|esa opcion|su horario|a que hora|que ofrece|donde queda)\b")
REFINEMENT_CUE = re.compile(
    r"\b(prefiero|mejor|en vez|en lugar de|otra opcion|otro restaurante|otra comida|otra parada|cambiar|cambia|de camino|en el camino|parar en|pasar por)\b"
)
PROXIMITY_CUE = re.compile(
    r"\b(mas cerca|mas cercano|mas cercana|algo cercano|algo cerca|por aqui|por aca|al lado|cerquita|sin alejar|menos desvio|lo mas cerca)\b"
)


def _coords(place: dict | None) -> tuple[float, float] | None:
    if not place:
        return None
    lat, lon = place.get("latitude"), place.get("longitude")
    if lat is None or lon is None:
        return None
    return float(lat), float(lon)


def distance_km(a: dict | None, b: dict | None) -> float:
    ca, cb = _coords(a), _coords(b)
    if not ca or not cb:
        return float("inf")
    lat1, lon1 = math.radians(ca[0]), math.radians(ca[1])
    lat2, lon2 = math.radians(cb[0]), math.radians(cb[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 12742.0 * math.asin(min(1.0, math.sqrt(h)))


def route_distance_km(place: dict, origin: dict | None, destination: dict | None = None) -> float:
    """Distancia aproximada en km desde un lugar al segmento origen→destino (o al tótem)."""
    cp = _coords(place)
    co = _coords(origin)
    if not cp or not co:
        return float("inf")
    cd = _coords(destination)
    if not cd:
        return distance_km(place, origin)
    scale = math.cos(math.radians(cp[0]))
    px, py = cp[1] * 111.32 * scale, cp[0] * 111.32
    ax, ay = co[1] * 111.32 * scale, co[0] * 111.32
    bx, by = cd[1] * 111.32 * scale, cd[0] * 111.32
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy))) if (dx or dy) else 0.0
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def is_proximity_refinement(query: str) -> bool:
    return bool(PROXIMITY_CUE.search(normalize(query)))


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFD", value.lower())
    return "".join(c for c in value if unicodedata.category(c) != "Mn")


def category_of(query: str) -> str | None:
    q = normalize(query)
    return next((category for category, pattern in CATEGORIES if re.search(pattern, q)), None)


def sector_of(query: str) -> str | None:
    q = normalize(query)
    return next((label for label, pattern in SECTORS if pattern in q), None)


def is_stop_refinement(query: str, has_destination: bool) -> bool:
    """Detecta si el visitante está refinando la parada sugerida en lugar de cambiar de destino."""
    if not has_destination:
        return False
    q = normalize(query)
    if FOLLOWUP.search(q) or NAMED.search(q):
        return False
    if REFINEMENT_CUE.search(q) or PROXIMITY_CUE.search(q):
        return True
    # Si ya hay destino y solo menciona un rubro de paso sin cambiar de sector ni pedir alojamiento.
    cat = category_of(q)
    if cat in ("Gastronomía", "Artesanía", "Comercio") and not sector_of(q):
        return True
    return False


def _token_matches(token: str, haystack: str) -> bool:
    if token in haystack:
        return True
    aliases = TOKEN_ALIASES.get(token)
    if aliases and any(alias in haystack for alias in aliases):
        return True
    if len(token) > 5 and token.endswith("s") and token[:-1] in haystack:
        return True
    return False


def retrieve(
    query: str,
    rows: list[dict],
    context_ids: list[str] | None = None,
    text_scores: dict[str, float] | None = None,
    *,
    limit: int = 3,
    exclude_ids: set[str] | None = None,
    origin: dict | None = None,
    destination: dict | None = None,
    category_override: str | None = None,
) -> list[dict]:
    """No recupera negocios suspendidos, ni inventa candidatos ante nombres desconocidos."""
    excluded = exclude_ids or set()
    rows = [r for r in rows if r["status"] == "Aprobado" and r["id"] not in excluded]
    q = normalize(query)
    named = [r for r in rows if normalize(r["name"]) in q]
    if named:
        return named[:limit]
    if NAMED.search(q):
        return []
    if context_ids and FOLLOWUP.search(q):
        by_id = {r["id"]: r for r in rows}
        contextual = [by_id[i] for i in context_ids if i in by_id]
        if contextual:
            return contextual[:limit]

    category = category_of(q) or category_override
    commune = "Santa Bárbara" if "santa barbara" in q else "Quilaco" if "quilaco" in q else None
    sector = sector_of(q)
    sector_tokens = set(re.findall(r"[a-z0-9]+", normalize(sector))) if sector else set()
    tokens = [w for w in re.findall(r"[a-z0-9]+", q) if len(w) > 3 and w not in STOP and w not in sector_tokens]
    candidates = []
    for row in rows:
        if commune and row["commune"] != commune and normalize(row.get("sector") or "") != normalize(commune):
            continue
        if sector and sector != "Santa Bárbara":
            row_sector = normalize(" ".join([row.get("sector") or "", row.get("area") or "", row["name"]]))
            if normalize(sector) not in row_sector:
                continue
        if category:
            row_cat_matches = row["category"] == category or (category == "Turismo" and row.get("kind") == "interest")
            if not row_cat_matches:
                continue
        haystack = normalize(" ".join([
            row["name"], row["category"], row.get("sector") or "", row.get("area") or "",
            row["summary"], row["description"], *row.get("offerings", []), row.get("keywords") or "",
        ]))
        matches = sum(_token_matches(word, haystack) for word in tokens)
        # Un detalle pedido (p. ej. pizza, cabaña o hamburguesa) debe existir en la ficha; el rubro solo no basta.
        if tokens and matches != len(tokens):
            continue
        name_norm = normalize(row["name"])
        title_bonus = sum(2 for word in tokens if _token_matches(word, name_norm))
        score = matches * 3 + title_bonus + (4 if category else 0) + (2 if sector else 0) + (1 if commune else 0)
        if score or (commune and not tokens) or (sector and not tokens):
            candidates.append((score, row))

    use_proximity = _coords(origin) is not None and not commune and not sector

    def sort_key(pair):
        score, row = pair
        dist = route_distance_km(row, origin, destination) if use_proximity else 0.0
        fts = (text_scores or {}).get(row["id"], 0)
        if use_proximity:
            return (-score, round(dist, 3), fts, row["name"])
        return (-score, fts, row["name"])

    return [row for _, row in sorted(candidates, key=sort_key)[:limit]]


def intent_of(query: str) -> str:
    q = normalize(query)
    if re.search(r"horario|a que hora|cuando abre|cuando cierra|atiende", q):
        return "hours"
    if re.search(r"direccion|ubicacion|queda|donde esta|como llegar", q):
        return "location"
    if re.search(r"ofrece|servicio|producto|que tiene", q):
        return "offerings"
    return "recommend"


SOCIAL_GREETING = re.compile(
    r"^(hola|holi|hey|buenas|buenos dias|buenas tardes|buenas noches|como estas|como te va|como andas|que tal|todo bien)(\s+(quibar|amigo|zorro|zorrito))?(\s+(como estas|que tal|todo bien))?$"
)
SOCIAL_HELP = re.compile(
    r"\b(quien eres|que eres|que haces|que puedes hacer|como funcionas|ayuda|ayudame|que me recomiendas hacer)\b"
)
SOCIAL_THANKS = re.compile(
    r"^(gracias|muchas gracias|mil gracias|te pasaste|genial|perfecto|excelente|super|buenisimo|chao|chau|adios|hasta luego|nos vemos)(\s+(quibar|amigo))?$"
)


def social_intent_of(query: str) -> str | None:
    """Detecta saludos, charla amistosa, ayuda o despedidas sin petición comercial."""
    q = normalize(query).strip(" ¿?¡!.,")
    if not q:
        return None
    if SOCIAL_GREETING.fullmatch(q):
        return "greeting"
    if SOCIAL_THANKS.fullmatch(q):
        return "thanks"
    if SOCIAL_HELP.search(q) and not category_of(q) and not sector_of(q):
        return "help"
    return None


def retrieve_with_fallback(
    query: str,
    rows: list[dict],
    context_ids: list[str] | None = None,
    text_scores: dict[str, float] | None = None,
    *,
    limit: int = 3,
    exclude_ids: set[str] | None = None,
    origin: dict | None = None,
    destination: dict | None = None,
    category_override: str | None = None,
) -> tuple[list[dict], bool]:
    """Busca en el sector pedido; si no hay coincidencia allí, relaja el sector transparentemente."""
    direct = retrieve(
        query, rows, context_ids, text_scores,
        limit=limit, exclude_ids=exclude_ids,
        origin=origin, destination=destination, category_override=category_override,
    )
    if direct:
        return direct, False
    sector = sector_of(query)
    if not sector or NAMED.search(normalize(query)):
        return [], False
    # Reintenta sin el filtro duro de sector, manteniendo intactos categoría y tokens pedidos.
    relaxed_query = re.sub(re.escape(normalize(sector)), "", normalize(query)).strip()
    if not relaxed_query:
        return [], False
    relaxed = retrieve(
        relaxed_query, rows, context_ids, text_scores,
        limit=limit, exclude_ids=exclude_ids,
        origin=origin, destination=destination, category_override=category_override,
    )
    return relaxed, bool(relaxed)


def build_rag_context(
    query: str,
    rows: list[dict],
    text_scores: dict[str, float] | None = None,
    *,
    active_dest_key: str | None = None,
    origin: dict | None = None,
    category_hint: str | None = None,
    limit: int = 15,
) -> list[dict]:
    """Arma un paquete compacto de lugares aprobados priorizando cercanía para grounding con Ollama."""
    approved_rows = [r for r in rows if r["status"] == "Aprobado"]
    if len(approved_rows) <= limit:
        return approved_rows
    picked: list[dict] = []
    seen: set[str] = set()

    def add(row: dict):
        if row["id"] not in seen and len(picked) < limit:
            seen.add(row["id"])
            picked.append(row)

    by_id = {r["id"]: r for r in approved_rows}
    active_dest = by_id.get(active_dest_key) if active_dest_key else None
    if active_dest:
        add(active_dest)
    matched, _ = retrieve_with_fallback(
        query, approved_rows, [], text_scores,
        limit=8, origin=origin, destination=active_dest, category_override=category_hint,
    )
    for row in matched:
        add(row)
    cat = category_of(query) or category_hint
    ordered = (
        sorted(approved_rows, key=lambda r: (route_distance_km(r, origin, active_dest), r["name"]))
        if _coords(origin)
        else approved_rows
    )
    if cat:
        for row in ordered:
            if row["category"] == cat or (cat == "Turismo" and row.get("kind") == "interest"):
                add(row)
    if text_scores:
        for key, _ in sorted(text_scores.items(), key=lambda pair: pair[1]):
            if key in by_id:
                add(by_id[key])
    for row in ordered:
        add(row)
    return picked


def compose(rows: list[dict], intent: str, *, unknown: bool = False) -> str:
    if unknown or not rows:
        return "No cuento con ese registro en el catálogo aprobado. Puedes probar otra búsqueda o explorar las fichas disponibles."
    if len(rows) == 1:
        row = rows[0]
        prefix = f"En este catálogo de ejemplo, {row['name']}" if row["demo"] else row["name"]
        if intent == "hours":
            return f"{prefix} indica este horario: {row['hours']}. Abre la ficha para revisar el dato completo."
        if intent == "location":
            return f"{prefix} figura en {row['area']}, {row['commune']}."
        if intent == "offerings":
            return f"{prefix} ofrece: {', '.join(row['offerings'])}."
        return f"{prefix} aparece en {row['commune']}: {row['summary']}"
    names = ", ".join(r["name"] for r in rows)
    label = "catálogo de ejemplo" if any(r["demo"] for r in rows) else "catálogo"
    return f"Encontré estas opciones aprobadas en el {label}: {names}. Toca una ficha para ver sus datos."
