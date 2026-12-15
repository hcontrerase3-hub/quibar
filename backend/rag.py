"""Recuperación local y respuestas compuestas exclusivamente con datos aprobados."""

import math
import re
import unicodedata

CATEGORIES = [
    ("Alojamiento", r"aloj|dorm|caban|camp|acamp|carpa|hosped|estad|hostal|hotel|refug|glamping|domo|sueno|cansad|agotad|trasnoch|pasar la noche"),
    ("Gastronomía", r"comer|comida|almorz|almuerz|cena|restaur|cafe|desayun|pastel|once|hambre|hambrient|hamburgues|burger|sandwich|complet|empanad|asado|parrill|pizza|picad|helad|cervez|panader|cordero|quincho|\bsed\b|sedient|picote|tomar algo"),
    ("Artesanía", r"artesan|regalo|tejid|recuerdo|souvenir|ceramica|lana"),
    ("Turismo", r"pase|tour|turis|sender|camin|trek|excurs|aventur|mirador|lago|embalse|playa|rafting|kayak|canopy|cabalgat|cascad|lagun|bosque|parque|aburrid|entret"),
    ("Comercio", r"tienda|compr|almacen|abarrot|mercad|minimarket|supermercad"),
]
SECTORS = [
    ("Huequecura", "huequecura"),
    ("Ralco", "ralco"),
    ("Santa Bárbara", "santa barbara"),
    ("Quilaco", "quilaco"),
]
SHORT_DOMAIN_TOKENS = {"spa", "bar", "pub", "pan", "rio", "sup", "bbq", "4x4", "ski"}
STOP = {"quiero", "busco", "busca", "buscar", "buscame", "buscando", "para", "algo", "donde", "adonde",
        "puedo", "hay", "tienen", "tiene", "esta", "este", "estos", "estas", "aqui", "alla", "ahora",
        "tomar", "tomarme", "beber", "beberme", "gustaria", "quisiera", "podria", "queremos",
        "hoy", "sobre", "lugar", "lugares", "opciones", "santa", "barbara", "quilaco",
        "comer", "comida", "alojamiento", "artesania", "turismo", "regalo", "dormir",
        "pasear", "comprar", "horario", "hora", "cuando", "abre", "cierran", "atienden", "ofrece",
        "direccion", "ubicacion", "conocer", "recomienda", "necesito", "dame", "unos", "unas",
        "ideas", "rico", "rica", "alojarme", "hospedarme", "quedarme", "quedarse", "hecho", "mano",
        "cerca", "quieres", "negocio", "empresa", "cuales", "cual", "puedes", "opcion", "hacer",
        "encuentro", "encuentra", "encontrar", "encuentrame", "informacion",
        "prefiero", "mejor", "otra", "otro", "camino", "parada", "parar", "pasar", "vez", "cambiar",
        "ir", "irme", "voy", "por", "hacia", "sector", "zona",
        "algun", "alguna", "algunos", "algunas", "buen", "buena", "bueno", "buenos", "buenas",
        "lindo", "linda", "bonito", "bonita", "cercano", "cercana", "sitio", "sitios",
        "parte", "partes", "lado", "lados", "favor", "porfa", "podrias", "sabes", "dime",
        "muestra", "muestrame", "mostrar", "recomiendas", "recomiendame", "sugieres", "sugerencia",
        "interesante", "interesantes", "ruta", "recorrido", "desvio", "viaje", "como", "estan",
        "tengo", "vamos", "pueda", "genial", "super", "hola", "quibar",
        "actividad", "actividades", "panorama", "panoramas", "plan", "planes", "experiencia", "experiencias",
        "disfrutar", "practicar", "realizar", "vivir", "probar", "salir", "todo", "todos", "toda", "todas",
        "bien", "mucho", "poco", "tipo", "estilo", "manana", "tarde", "noche", "finde", "semana",
        "conozco", "conoce", "conocemos", "conocido", "conocida", "fuimos", "estuve", "estuvimos", "visto",
        "descarta", "descartar", "saca", "sacar", "quita", "quitar", "cambia",
        "distinto", "distinta", "diferente", "diferentes", "alternativa", "alternativas",
        "alojamientos", "hospedajes", "cercanos", "cercanas", "demas", "pero", "porque", "tampoco",
        "sueno", "cansado", "cansada", "agotado", "agotada", "trasnochado", "trasnochada",
        "hambre", "hambriento", "hambrienta", "sediento", "sedienta",
        "aburrido", "aburrida", "entretenerme", "entretenernos",
        "muero", "estoy", "siento", "ganas"}
TOKEN_ALIASES = {
    # Alojamiento
    "acampar": ("acamp", "camp", "carpa"),
    "acampo": ("acamp", "camp", "carpa"),
    "camping": ("camp", "acamp", "carpa"),
    "carpa": ("carpa", "camp", "acamp"),
    "carpas": ("carpa", "camp", "acamp"),
    "cabana": ("caban",),
    "cabanas": ("caban",),
    "domo": ("domo", "glamping", "caban"),
    "domos": ("domo", "glamping", "caban"),
    "glamping": ("glamping", "domo", "camp"),
    "hospedaje": ("hosped", "aloj", "caban", "hostal", "hotel", "refug"),
    "estadia": ("estad", "aloj", "caban", "hostal", "hotel"),
    # Gastronomía
    "hamburgueseria": ("hamburgues", "burger"),
    "hamburguesas": ("hamburgues", "burger"),
    "hamburguesa": ("hamburgues", "burger"),
    "burger": ("burger", "hamburgues"),
    "cafe": ("cafe", "cafeter"),
    "cafecito": ("cafe", "cafeter", "pastel", "once"),
    "cafeteria": ("cafe", "cafeter"),
    "once": ("once", "cafe", "pastel", "reposter", "torta", "kuchen"),
    "desayuno": ("desayun", "cafe", "panader", "pastel"),
    "desayunar": ("desayun", "cafe", "panader", "pastel"),
    "pasteleria": ("pastel", "reposter", "torta", "kuchen"),
    "pasteles": ("pastel", "reposter", "torta", "kuchen"),
    "restaurante": ("restaur", "comedor", "gastronom", "cocin"),
    "restaurantes": ("restaur", "comedor", "gastronom", "cocin"),
    "restaurant": ("restaur", "comedor", "gastronom", "cocin"),
    "almorzar": ("almuerz", "restaur", "comedor", "cocin", "gastronom", "comida"),
    "almuerzo": ("almuerz", "restaur", "comedor", "cocin", "gastronom"),
    "cenar": ("cena", "restaur", "comedor", "cocin", "gastronom", "comida"),
    "cena": ("cena", "restaur", "comedor", "cocin", "gastronom"),
    "asado": ("asado", "parrill", "cordero", "carne", "quincho"),
    "parrilla": ("parrill", "asado", "cordero", "carne", "quincho"),
    "parrillada": ("parrill", "asado", "cordero", "carne", "quincho"),
    "empanadas": ("empanad",),
    "sandwiches": ("sandwich",),
    "completos": ("complet",),
    "heladeria": ("helad",),
    "panaderia": ("panader", "pan"),
    "cerveceria": ("cervez", "bar", "pub"),
    "cerveza": ("cervez", "bar", "pub"),
    "cervezas": ("cervez", "bar", "pub"),
    # Turismo Aventura y Aire Libre
    "aventura": ("aventur", "rafting", "kayak", "canopy", "tirolesa", "cabalgat", "trek", "sender", "excurs", "aire libre", "escalad", "rapel", "rappel", "expedic"),
    "aventuras": ("aventur", "rafting", "kayak", "canopy", "tirolesa", "cabalgat", "trek", "sender", "excurs", "aire libre", "escalad", "rapel", "rappel", "expedic"),
    "adrenalina": ("aventur", "rafting", "kayak", "canopy", "tirolesa", "escalad", "rapel", "rappel", "extremo"),
    "extremo": ("aventur", "rafting", "kayak", "canopy", "tirolesa", "escalad", "rapel"),
    "extrema": ("aventur", "rafting", "kayak", "canopy", "tirolesa", "escalad", "rapel"),
    "deporte": ("aventur", "aire libre", "rafting", "kayak", "trek", "sender", "ciclism", "canopy"),
    "deportes": ("aventur", "aire libre", "rafting", "kayak", "trek", "sender", "ciclism", "canopy"),
    "senderismo": ("sender", "trek", "caminat", "mirador", "aire libre"),
    "trekking": ("trek", "sender", "caminat", "excurs", "aire libre"),
    "caminata": ("caminat", "sender", "trek", "paseo", "mirador"),
    "caminatas": ("caminat", "sender", "trek", "paseo", "mirador"),
    "cabalgata": ("cabalgat", "caball", "aventur", "excurs"),
    "cabalgatas": ("cabalgat", "caball", "aventur", "excurs"),
    "caballo": ("caball", "cabalgat"),
    "caballos": ("caball", "cabalgat"),
    "kayak": ("kayak", "rafting", "naveg", "lago", "embalse", "aventur"),
    "rafting": ("rafting", "kayak", "rio", "aventur"),
    "canopy": ("canopy", "tirolesa", "aventur"),
    "miradores": ("mirador",),
    "excursion": ("excurs", "tour", "paseo", "aventur"),
    "excursiones": ("excurs", "tour", "paseo", "aventur"),
    "tours": ("tour", "excurs", "guiad"),
    "naturaleza": ("naturalez", "bosque", "parque", "mirador", "lago", "embalse", "rio", "aire libre"),
    # Relajo, Spa, Bienestar y Salud
    "relajarme": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "salud", "descans", "piscin"),
    "relajar": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "salud", "descans", "piscin"),
    "relajarse": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "salud", "descans", "piscin"),
    "relajacion": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "salud", "descans"),
    "relajo": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "salud", "descans"),
    "relax": ("relaj", "spa", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar", "descans"),
    "descansar": ("descans", "relaj", "spa", "tinaj", "terma", "bienestar", "caban"),
    "descanso": ("descans", "relaj", "spa", "tinaj", "terma", "bienestar"),
    "desconectar": ("relaj", "descans", "spa", "tinaj", "bienestar", "naturalez"),
    "desconectarme": ("relaj", "descans", "spa", "tinaj", "bienestar", "naturalez"),
    "tranquilo": ("tranquil", "relaj", "descans", "spa", "bienestar"),
    "tranquila": ("tranquil", "relaj", "descans", "spa", "bienestar"),
    "tranquilidad": ("tranquil", "relaj", "descans", "spa", "bienestar"),
    "bienestar": ("bienestar", "relaj", "spa", "salud", "masaj", "tinaj", "terma"),
    "salud": ("salud", "bienestar", "relaj", "spa", "terapi"),
    "spa": ("spa", "relaj", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar"),
    "spas": ("spa", "relaj", "tinaj", "masaj", "terma", "sauna", "jacuzzi", "bienestar"),
    "tinaja": ("tinaj", "jacuzzi", "hidromasaj", "spa", "terma", "relaj"),
    "tinajas": ("tinaj", "jacuzzi", "hidromasaj", "spa", "terma", "relaj"),
    "masaje": ("masaj", "spa", "relaj", "bienestar", "terapi"),
    "masajes": ("masaj", "spa", "relaj", "bienestar", "terapi"),
    "terma": ("terma", "tinaj", "spa", "relaj"),
    "termas": ("terma", "tinaj", "spa", "relaj"),
    "sauna": ("sauna", "spa", "tinaj", "relaj"),
    "jacuzzi": ("jacuzzi", "tinaj", "hidromasaj", "spa", "relaj"),
    "piscina": ("piscin", "playa", "balneari", "tinaj"),
    "piscinas": ("piscin", "playa", "balneari", "tinaj"),
    # Artesanía
    "artesanias": ("artesan", "tejid", "lana", "madera", "recuerd"),
    "recuerdos": ("recuerd", "artesan", "regal", "souvenir"),
    "souvenirs": ("souvenir", "recuerd", "artesan", "regal"),
}
NAMED = re.compile(r"\b(existe|conoces|hablame de|cuentame de|tienen registrado|busco el negocio|busco la empresa)\b")
FOLLOWUP = re.compile(r"\b(y su|y sus|de ese|de esa|ese lugar|esa opcion|su horario|a que hora|que ofrece|donde queda)\b")
REFINEMENT_CUE = re.compile(
    r"\b(prefiero|mejor|en vez|en lugar de|otra opcion|otro restaurante|otra comida|otra parada|"
    r"otro lugar|otra alternativa|otro alojamiento|otra cabana|otro camping|otro hotel|otro cafe|"
    r"dame otro|dame otra|recomiendame otro|recomiendame otra|busco otro|busco otra|quiero otro|quiero otra|"
    r"ya conozco|ya fui|ya estuve|no me gusta|otro distinto|otra distinta|otro diferente|otra diferente|"
    r"cambiar|cambia|de camino|en el camino|parar en|pasar por)\b"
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
    if NAMED.search(q):
        return False
    if REFINEMENT_CUE.search(q) or PROXIMITY_CUE.search(q):
        return True
    if FOLLOWUP.search(q):
        return False
    # Si ya hay destino y solo menciona un rubro de paso sin cambiar de sector ni pedir alojamiento.
    cat = category_of(q)
    if cat in ("Gastronomía", "Artesanía", "Comercio") and not sector_of(q):
        return True
    return False


def _term_in_text(term: str, text: str) -> bool:
    if len(term) <= 3:
        return bool(re.search(rf"\b{re.escape(term)}s?\b", text))
    return term in text


def _token_match_strength(token: str, haystack: str) -> int:
    """Devuelve 2 por coincidencia directa/raíz principal, 1 por sinónimo semántico y 0 si no coincide."""
    if _term_in_text(token, haystack):
        return 2
    if len(token) > 5 and token.endswith("s") and _term_in_text(token[:-1], haystack):
        return 2
    aliases = TOKEN_ALIASES.get(token)
    if aliases:
        if _term_in_text(aliases[0], haystack):
            return 2
        if any(_term_in_text(alias, haystack) for alias in aliases[1:]):
            return 1
    return 0


def _token_matches(token: str, haystack: str) -> bool:
    return _token_match_strength(token, haystack) > 0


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
    if context_ids and FOLLOWUP.search(q) and not REFINEMENT_CUE.search(q):
        by_id = {r["id"]: r for r in rows}
        contextual = [by_id[i] for i in context_ids if i in by_id]
        if contextual:
            return contextual[:limit]

    category = category_of(q) or category_override
    commune = "Santa Bárbara" if "santa barbara" in q else "Quilaco" if "quilaco" in q else None
    sector = sector_of(q)
    sector_tokens = set(re.findall(r"[a-z0-9]+", normalize(sector))) if sector else set()
    tokens = [
        w for w in re.findall(r"[a-z0-9]+", q)
        if (len(w) > 3 or w in SHORT_DOMAIN_TOKENS) and w not in STOP and w not in sector_tokens
    ]
    candidates = []
    for row in rows:
        if commune and row["commune"] != commune and normalize(row.get("sector") or "") != normalize(commune):
            continue
        if sector and sector != "Santa Bárbara":
            row_sector = normalize(" ".join([row.get("sector") or "", row.get("area") or "", row["name"]]))
            if normalize(sector) not in row_sector:
                continue
        if category:
            row_cat_norm = normalize(row["category"])
            cat_norm = normalize(category)
            row_cat_matches = (
                row["category"] == category
                or cat_norm in row_cat_norm
                or (category == "Turismo" and row.get("kind") == "interest")
            )
            if not row_cat_matches:
                continue
        haystack = normalize(" ".join([
            row["name"], row["category"], row.get("sector") or "", row.get("area") or "",
            row["summary"], row["description"], *row.get("offerings", []), row.get("keywords") or "",
        ]))
        strengths = [_token_match_strength(word, haystack) for word in tokens]
        matches = sum(1 for s in strengths if s > 0)
        # Un detalle pedido (p. ej. pizza, cabaña, spa o aventura) debe existir en la ficha; el rubro solo no basta.
        if tokens and matches != len(tokens):
            continue
        key_fields = normalize(" ".join([row["name"], row["category"], *row.get("offerings", [])]))
        title_bonus = sum(_token_match_strength(word, key_fields) for word in tokens)
        score = sum(strengths) * 2 + title_bonus + (4 if category else 0) + (2 if sector else 0) + (1 if commune else 0)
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


NEED_CUES = [
    ("sleep", re.compile(r"\b(sueno|cansad[oa]s?|agotad[oa]s?|trasnochad[oa]s?|dormir|pasar la noche)\b")),
    ("hunger", re.compile(r"\b(hambre|hambrient[oa]s?|picoteo|picotear)\b")),
    ("thirst", re.compile(r"\b(sed|sedient[oa]s?|tomar algo)\b")),
    ("bored", re.compile(r"\b(aburrid[oa]s?|entretener\w*|sin panorama)\b")),
]

OFF_TOPIC_CODING = re.compile(
    r"\b(python|javascript|typescript|java|c\+\+|html|css|sql|codigo|programar|programacion|"
    r"script|algoritmo|calculadora|compilar|debug|react|docker|linux|excel|formula|github|json)\b"
)
OFF_TOPIC_GENERAL = re.compile(
    r"\b(ecuacion|derivada|integral|resuelve|calcula|traduce|traduccion|ensayo|"
    r"poema|chiste|horoscopo|bitcoin|criptomoneda|presidente|politica|tarea escolar|matematicas?)\b"
)


def need_cue_of(query: str) -> str | None:
    """Identifica estados cotidianos del visitante para responder con empatía en modo básico."""
    q = normalize(query)
    return next((cue for cue, pattern in NEED_CUES if pattern.search(q)), None)


def off_topic_intent_of(query: str) -> str | None:
    """Detecta consultas ajenas al circuito turístico cuando no hay rubro ni lugar pedido."""
    q = normalize(query)
    if NAMED.search(q) or category_of(q) or sector_of(q):
        return None
    if OFF_TOPIC_CODING.search(q):
        return "coding"
    if OFF_TOPIC_GENERAL.search(q):
        return "general_offtopic"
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
