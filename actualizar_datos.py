import os
import json
import re
import time
import html
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from google import genai
from google.genai import types

# =============================================================================
# 1. CONFIGURACIÓN GENERAL
# =============================================================================
uy_tz = timezone(timedelta(hours=-3))
ahora = datetime.now(uy_tz)
hoy_date = ahora.date()

MESES_ES = [
    "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic"
]
MESES_LARGOS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]
MESES_MAP = {
    "ene": 1, "enero": 1, "jan": 1, "january": 1,
    "feb": 2, "febrero": 2, "february": 2,
    "mar": 3, "marzo": 3, "march": 3,
    "abr": 4, "abril": 4, "apr": 4, "april": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "junio": 6, "june": 6,
    "jul": 7, "julio": 7, "july": 7,
    "ago": 8, "agosto": 8, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "septiembre": 9, "september": 9,
    "oct": 10, "octubre": 10, "october": 10,
    "nov": 11, "noviembre": 11, "november": 11,
    "dic": 12, "diciembre": 12, "dec": 12, "december": 12,
}
MESES_PATTERN = "|".join(sorted(MESES_MAP.keys(), key=len, reverse=True))

fecha_str = ahora.strftime("%d/%m/%Y")
hoy_iso = ahora.strftime("%Y-%m-%d")
hace_7_date = hoy_date - timedelta(days=7)
en_7_date = hoy_date + timedelta(days=7)
dia_mes = f"{ahora.day} de {MESES_LARGOS[ahora.month - 1]}"

RAWG_KEY = os.environ.get("RAWG_API_KEY", "518340c3338e47c1a830558884f57453")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

TAGS_PROHIBIDOS = {"nsfw", "nudity", "sexual-content", "hentai", "erotic", "porn", "adult"}
STEAM_DESCRIPTORES_PROHIBIDOS = {3, 4}  # Contenido sexual explícito / solo adultos

PLATAFORMAS_RAWG = [
    ("PC", "4"),
    ("PS5", "187"),
    ("Switch", "7"),
    ("Xbox", "186"),
]

GENEROS_ES = {
    "Action": "Acción",
    "Adventure": "Aventura",
    "RPG": "RPG",
    "Strategy": "Estrategia",
    "Shooter": "Shooter",
    "Casual": "Casual",
    "Simulation": "Simulación",
    "Puzzle": "Puzles",
    "Arcade": "Arcade",
    "Platformer": "Plataformas",
    "Racing": "Conducción",
    "Sports": "Deportes",
    "Fighting": "Pelea",
    "Family": "Familiar",
    "Board Games": "Juegos de mesa",
    "Card": "Cartas",
    "Indie": "Indie",
    "Early Access": "Acceso Anticipado",
}

RSS_FEEDS = [
    # Español
    ("Vandal", "https://vandal.elespanol.com/noticias.xml"),
    ("3DJuegos", "https://www.3djuegos.com/index.xml"),
    ("Eurogamer ES", "https://www.eurogamer.es/feed"),
    ("AnaitGames", "https://www.anaitgames.com/feed"),
    ("VidaExtra", "https://www.vidaextra.com/index.xml"),
    ("MeriStation", "https://as.com/meristation/rss/"),
    ("HobbyConsolas", "https://www.hobbyconsolas.com/rss"),
    ("IGN Latam", "https://latam.ign.com/feed.xml"),
    ("Nintenderos", "https://www.nintenderos.com/feed/"),
    ("PlayStation Blog ES", "https://blog.es.playstation.com/feed/"),
    ("Xbox Wire ES", "https://news.xbox.com/es-latam/feed/"),
    # Consolas e industria global
    ("Push Square", "https://www.pushsquare.com/feeds/latest"),
    ("Nintendo Life", "https://www.nintendolife.com/feeds/latest"),
    ("Pure Xbox", "https://www.purexbox.com/feeds/latest"),
    ("GamesIndustry.biz", "https://www.gamesindustry.biz/feed"),
    ("VGC", "https://www.videogameschronicle.com/feed/"),
    ("Insider Gaming", "https://insider-gaming.com/feed/"),
    ("Gematsu", "https://www.gematsu.com/feed"),
    ("GameSpot", "https://www.gamespot.com/feeds/game-news/"),
    ("Eurogamer", "https://www.eurogamer.net/feed"),
    ("Polygon", "https://www.polygon.com/rss/index.xml"),
    ("Kotaku", "https://kotaku.com/rss"),
    ("Rock Paper Shotgun", "https://www.rockpapershotgun.com/feed"),
    ("PC Gamer", "https://www.pcgamer.com/rss/"),
]

CONSULTAS_EVENTOS_GNEWS = [
    (
        "Eventos Globales",
        '("The Game Awards" OR "Nintendo Direct" OR "State of Play" OR "Xbox Showcase" OR "Day of the Devs") (schedule OR date OR watch) when:14d',
        "en-US", "US", "US:en"
    ),
    (
        "Showcases Indies y Latam",
        '("Latin American Games Showcase" OR "LAGS Awards" OR "Women-Led Games" OR "Wholesome Snack" OR "Indie World" OR "PC Gaming Show") when:14d',
        "en-US", "US", "US:en"
    ),
    (
        "Eventos en Español",
        '("Latin American Games Showcase" OR "LAGS Awards" OR "The Game Awards" OR "Nintendo Direct" OR "State of Play") (fecha OR horario OR ver) when:14d',
        "es-419", "UY", "UY:es-419"
    ),
]

# Tuplas estrictas de 3 elementos: (slug, nombre_limpio, palabras_clave)
EVENTOS_CONOCIDOS = [
    ("the-game-awards", "The Game Awards", ("the game awards", "tga 202")),
    ("lags", "LAGS / Latin American Games Showcase", ("latin american games showcase", "lags awards", "lags 202")),
    ("women-led", "Women-Led Games Showcase", ("women-led games", "women led games")),
    ("wholesome", "Wholesome Snack / Direct", ("wholesome snack", "wholesome direct", "wholesome games")),
    ("day-of-the-devs", "Day of the Devs", ("day of the devs",)),
    ("nintendo-direct", "Nintendo Direct", ("nintendo direct", "indie world", "partner showcase")),
    ("state-of-play", "PlayStation State of Play", ("state of play", "playstation showcase")),
    ("xbox-showcase", "Xbox Showcase / Direct", ("xbox games showcase", "xbox partner preview", "developer_direct", "developer direct")),
    ("pc-gaming-show", "PC Gaming Show", ("pc gaming show",)),
    ("future-games-show", "Future Games Show", ("future games show",)),
    ("summer-game-fest", "Summer Game Fest", ("summer game fest",)),
    ("triple-i", "The Triple-i Initiative", ("triple-i", "triple i initiative")),
    ("devolver", "Devolver Direct", ("devolver direct",)),
    ("gamescom", "Gamescom / Opening Night Live", ("gamescom", "opening night live")),
    ("tgs", "Tokyo Game Show", ("tokyo game show",)),
    ("mix-showcase", "The MIX Showcase", ("mix showcase", "the mix")),
    ("guerrilla", "Guerrilla Collective", ("guerrilla collective",)),
]

PALABRAS_EVENTO = (
    "showcase", "game awards", "lags awards", "latin american games", "women-led",
    "wholesome snack", "wholesome direct", "day of the devs", "nintendo direct",
    "indie world", "state of play", "developer direct", "pc gaming show",
    "future games show", "summer game fest", "gamescom", "tokyo game show",
    "triple-i", "devolver direct", "livestream", "horario", "cómo ver", "how to watch"
)

PALABRAS_RUMOR = (
    "rumor", "rumour", "filtrac", "filtra", "leak", "leaked", "leaker",
    "supuesto", "supuesta", "insider", "reportedly", "datamine", "datamining",
    "especulac", "speculation", "unannounced", "sin anunciar", "podría anunciarse",
    "podria anunciarse", "podría llegar", "podria llegar", "hints at",
    "pista sobre", "clasificado por", "rated for", "age rating", "se habría filtrado"
)

STOPWORDS_SIMILITUD = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al",
    "en", "por", "para", "con", "sin", "y", "o", "a", "su", "sus", "que",
    "the", "a", "an", "of", "in", "on", "for", "to", "with", "and", "or",
    "is", "are", "was", "were", "new", "game", "juegos", "juego", "tras", "se"
}


# =============================================================================
# 2. UTILIDADES HTTP, FECHAS, LIMPIEZA Y JSON
# =============================================================================
def http_get(url, timeout=12, retries=2):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(1.0 * (attempt + 1))
                continue
            raise
    raise last_err


def extraer_json_robusto(texto):
    """Extrae el primer objeto JSON válido incluso si hay texto/citas antes o después."""
    limpio = (texto or "").strip()
    limpio = re.sub(r"^```(?:json)?\s*", "", limpio, flags=re.IGNORECASE)
    limpio = re.sub(r"\s*```$", "", limpio)
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", limpio):
        try:
            obj, _ = decoder.raw_decode(limpio[match.start():])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    raise ValueError("No se encontró un objeto JSON válido en la respuesta")


def parsear_fecha_iso(iso_date):
    if not iso_date:
        return None
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", str(iso_date))
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
    except ValueError:
        return None


def formatear_fecha_corta(fecha_o_iso):
    if isinstance(fecha_o_iso, str):
        d = parsear_fecha_iso(fecha_o_iso)
    else:
        d = fecha_o_iso
    if not d:
        return "Por confirmar"
    return f"{d.day} {MESES_ES[d.month - 1]}"


def clasificar_por_fecha_real(fecha_obj, max_dias=7):
    """Clasifica contra hoy_date: 'hoy', 'reciente' (1..max_dias), 'semana' (-max_dias..-1) o None."""
    if not fecha_obj:
        return None
    diff = (hoy_date - fecha_obj).days
    if diff == 0:
        return "hoy"
    if 1 <= diff <= max_dias:
        return "reciente"
    if -max_dias <= diff <= -1:
        return "semana"
    return None


def parsear_fecha_publicacion(pub_str):
    if not pub_str:
        return None
    s = pub_str.strip()
    try:
        dt = parsedate_to_datetime(s)
        return dt.astimezone(uy_tz).date() if dt.tzinfo else dt.date()
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.astimezone(uy_tz).date() if dt.tzinfo else dt.date()
    except Exception:
        return None


def es_noticia_vigente(pub_str, max_dias_atras=14):
    f_pub = parsear_fecha_publicacion(pub_str)
    if not f_pub:
        return True
    return (hoy_date - f_pub).days <= max_dias_atras


def parsear_campo_fecha(texto_fecha):
    """
    Parsea SOLO un campo dedicado de fecha (nunca prosa libre):
    acepta '2026-12-11', '11 dic', '11 de diciembre', 'Dec 11', '11/12', etc.
    Devuelve (date_obj, '11 dic') o (None, None).
    """
    t = (texto_fecha or "").strip()
    if not t:
        return None, None

    d_iso = parsear_fecha_iso(t)
    if d_iso:
        return d_iso, formatear_fecha_corta(d_iso)

    def construir(dia, mes, anio=None):
        if not (mes and 1 <= dia <= 31):
            return None, None
        if anio is None:
            anio = hoy_date.year
            if mes == 1 and hoy_date.month == 12:
                anio += 1
            elif mes == 12 and hoy_date.month == 1:
                anio -= 1
        try:
            d_obj = datetime(anio, mes, dia).date()
            return d_obj, formatear_fecha_corta(d_obj)
        except ValueError:
            return None, None

    m_dm = re.search(rf"\b(\d{{1,2}})\s*(?:de\s+)?({MESES_PATTERN})\.?\b", t, re.IGNORECASE)
    if m_dm:
        res = construir(int(m_dm.group(1)), MESES_MAP.get(m_dm.group(2).lower()))
        if res[0]:
            return res

    m_md = re.search(rf"\b({MESES_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", t, re.IGNORECASE)
    if m_md:
        res = construir(int(m_md.group(2)), MESES_MAP.get(m_md.group(1).lower()))
        if res[0]:
            return res

    m_slash = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b", t)
    if m_slash:
        anio_opt = int(m_slash.group(3)) if m_slash.group(3) else None
        res = construir(int(m_slash.group(1)), int(m_slash.group(2)), anio_opt)
        if res[0]:
            return res

    return None, None


def normalizar_clave(titulo):
    return re.sub(r"\W+", "", (titulo or "").lower())


def tokens_relevantes(titulo):
    palabras = re.findall(r"[a-z0-9áéíóúñ]{3,}", (titulo or "").lower())
    return {p for p in palabras if p not in STOPWORDS_SIMILITUD}


def es_duplicado_por_similitud(titulo, vistos_claves, vistos_tokens):
    clave = normalizar_clave(titulo)
    if not clave:
        return True
    if clave in vistos_claves:
        return True
    toks = tokens_relevantes(titulo)
    if len(toks) >= 3:
        for prev in vistos_tokens:
            if len(prev) >= 3:
                inter = len(toks & prev)
                union = len(toks | prev)
                if union > 0 and (inter / union) >= 0.65:
                    return True
    vistos_claves.add(clave)
    if toks:
        vistos_tokens.append(toks)
    return False


def limpiar_html(texto):
    t = html.unescape(texto or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def limpiar_titulo_gnews(titulo):
    if " - " in (titulo or ""):
        return titulo.rsplit(" - ", 1)[0].strip()
    return (titulo or "").strip()


def normalizar_plataformas_lista(raw_plats):
    if isinstance(raw_plats, str):
        raw_plats = [p.strip() for p in raw_plats.split(",") if p.strip()]
    if not isinstance(raw_plats, list):
        return ["PC"]
    out = []
    for p in raw_plats:
        s = str(p).strip()
        sl = s.lower()
        if not s:
            continue
        if "switch 2" in sl:
            et = "Switch 2"
        elif "switch" in sl or "nintendo" in sl:
            et = "Switch"
        elif "ps5" in sl or "playstation 5" in sl:
            et = "PS5"
        elif "ps4" in sl or "playstation 4" in sl:
            et = "PS4"
        elif "xbox series" in sl or sl == "xbox":
            et = "Xbox"
        elif "xbox one" in sl:
            et = "Xbox One"
        elif "pc" in sl or "steam" in sl:
            et = "PC"
        else:
            et = s
        if et not in out:
            out.append(et)
    return out or ["PC"]


def mapear_plataformas_rawg(item, plat_forzada=None):
    nombres = []
    for p in (item.get("platforms") or []):
        n = (p.get("platform") or {}).get("name", "")
        nl = n.lower()
        if "pc" in nl:
            et = "PC"
        elif "playstation 5" in nl:
            et = "PS5"
        elif "playstation 4" in nl:
            et = "PS4"
        elif "nintendo switch" in nl:
            et = "Switch"
        elif "xbox series" in nl:
            et = "Xbox"
        elif "xbox one" in nl:
            et = "Xbox One"
        else:
            continue
        if et not in nombres:
            nombres.append(et)
    if plat_forzada and plat_forzada not in ("Global", "Indie") and plat_forzada not in nombres:
        nombres.insert(0, plat_forzada)
    return nombres or ([plat_forzada] if plat_forzada and plat_forzada not in ("Global", "Indie") else ["PC"])


def es_limpio_nsfw(item):
    tags = item.get("tags") or []
    return not any((t.get("slug") or "").lower() in TAGS_PROHIBIDOS for t in tags)


def es_limpio_steam(info):
    desc_ids = set((info.get("content_descriptors") or {}).get("ids") or [])
    return not bool(desc_ids & STEAM_DESCRIPTORES_PROHIBIDOS)


# =============================================================================
# 3. CAPA BASE: RAWG (GLOBAL + 4 CONSOLAS + INDIES) + STEAM
# =============================================================================
def consultar_rawg_plataforma(plat_nombre, plat_id, categoria, fecha_inicio, fecha_fin, limite=15, genre_id=None):
    plat_param = f"&platforms={plat_id}" if plat_id else ""
    genre_param = f"&genres={genre_id}" if genre_id else ""
    page_size = min(40, limite + 8)
    url = (
        f"https://api.rawg.io/api/games?key={RAWG_KEY}"
        f"{plat_param}{genre_param}&dates={fecha_inicio},{fecha_fin}"
        f"&ordering=-added&page_size={page_size}"
    )
    try:
        data = json.loads(http_get(url, timeout=14, retries=2))
        limpios = [g for g in (data.get("results") or []) if es_limpio_nsfw(g)]
        return plat_nombre, categoria, limpios[:limite]
    except Exception as e:
        print(f"[RAWG] Error {plat_nombre}/{categoria}: {e}")
        return plat_nombre, categoria, []


def parsear_fecha_steam(texto_fecha):
    if not texto_fecha:
        return None
    limpio = texto_fecha.strip()
    for fmt in ("%d %b, %Y", "%b %d, %Y", "%d %B, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(limpio, fmt).date()
        except ValueError:
            continue
    return None


def consultar_detalle_steam(appid):
    try:
        det_raw = json.loads(
            http_get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english", timeout=8, retries=2)
        )
        bloque = det_raw.get(str(appid)) or {}
        if bloque.get("success"):
            return bloque.get("data") or {}
    except Exception:
        pass
    return None


def sumar_estrenos_steam(lanzamientos_map):
    try:
        data = json.loads(
            http_get("https://store.steampowered.com/api/featuredcategories/?cc=uy&l=english", timeout=12, retries=2)
        )
    except Exception as e:
        print(f"[Steam] No se pudo consultar featuredcategories: {e}")
        return

    candidatos = {}
    for item in ((data.get("new_releases") or {}).get("items") or [])[:16]:
        appid = item.get("id")
        if appid:
            candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": False}
    for item in ((data.get("coming_soon") or {}).get("items") or [])[:16]:
        appid = item.get("id")
        if appid and appid not in candidatos:
            candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": False}
    for item in ((data.get("top_sellers") or {}).get("items") or [])[:12]:
        appid = item.get("id")
        if appid:
            if appid in candidatos:
                candidatos[appid]["top_seller"] = True
            else:
                candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": True}

    agregados = 0
    with ThreadPoolExecutor(max_workers=3) as ex:
        futuros = {ex.submit(consultar_detalle_steam, aid): (aid, meta) for aid, meta in candidatos.items()}
        for fut in as_completed(futuros):
            appid, meta = futuros[fut]
            info = fut.result()
            if not info or not es_limpio_steam(info):
                continue
            titulo = (info.get("name") or meta["name"]).strip()
            clave = normalizar_clave(titulo)
            if not clave:
                continue

            fecha_steam = parsear_fecha_steam((info.get("release_date") or {}).get("date", ""))
            cat = clasificar_por_fecha_real(fecha_steam, max_dias=7)
            if not cat:
                continue

            if clave in lanzamientos_map:
                if "PC" not in lanzamientos_map[clave]["plataformas"]:
                    lanzamientos_map[clave]["plataformas"].append("PC")
                lanzamientos_map[clave]["urlTienda"] = f"https://store.steampowered.com/app/{appid}/"
                if meta["top_seller"] and "Top ventas" not in lanzamientos_map[clave]["resumen"]:
                    lanzamientos_map[clave]["resumen"] = "Top ventas en Steam · " + lanzamientos_map[clave]["resumen"]
                continue

            generos_raw = [g.get("description", "") for g in (info.get("genres") or [])]
            generos = [GENEROS_ES.get(g, g) for g in generos_raw if g]
            indie = any(g.lower() == "indie" for g in generos_raw)
            etiqueta_venta = "Entre los más vendidos en Steam · " if meta["top_seller"] else ""
            q = urllib.parse.quote_plus(titulo)

            lanzamientos_map[clave] = {
                "id": f"steam-{cat}-{appid}",
                "titulo": titulo,
                "fecha": formatear_fecha_corta(fecha_steam),
                "categoria": cat,
                "plataformas": ["PC"],
                "genero": " / ".join(generos[:2]) if generos else "PC / Steam",
                "indie": indie,
                "resumen": f"{etiqueta_venta}Estreno destacado en Steam ({' / '.join(generos[:2]) or 'PC'}).",
                "urlTienda": f"https://store.steampowered.com/app/{appid}/",
                "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                "_score": 500 if meta["top_seller"] else 220,
                "_resumen_generico": True,
            }
            agregados += 1

    print(f"[Steam] {agregados} estrenos/próximos/top ventas sumados.")


def construir_lanzamientos_base():
    ayer_iso = (ahora - timedelta(days=1)).strftime("%Y-%m-%d")
    hace_7_iso = hace_7_date.strftime("%Y-%m-%d")
    manana_iso = (ahora + timedelta(days=1)).strftime("%Y-%m-%d")
    en_7_iso = en_7_date.strftime("%Y-%m-%d")
    en_8_iso = (ahora + timedelta(days=8)).strftime("%Y-%m-%d")
    en_365_iso = (ahora + timedelta(days=365)).strftime("%Y-%m-%d")

    rangos_consola = [
        ("hoy", hoy_iso, hoy_iso, 12),
        ("semana", manana_iso, en_7_iso, 15),
        ("reciente", hace_7_iso, ayer_iso, 15),
        ("wish", en_8_iso, en_365_iso, 8),
    ]
    rangos_global = [
        ("hoy", hoy_iso, hoy_iso, 18),
        ("semana", manana_iso, en_7_iso, 25),
        ("reciente", hace_7_iso, ayer_iso, 25),
    ]
    rangos_indie = [
        ("hoy", hoy_iso, hoy_iso, 12),
        ("semana", manana_iso, en_7_iso, 20),
        ("reciente", hace_7_iso, ayer_iso, 20),
    ]

    tareas = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for plat_nombre, plat_id in PLATAFORMAS_RAWG:
            for cat, ini, fin, lim in rangos_consola:
                tareas.append(ex.submit(consultar_rawg_plataforma, plat_nombre, plat_id, cat, ini, fin, lim, None))
        for cat, ini, fin, lim in rangos_global:
            tareas.append(ex.submit(consultar_rawg_plataforma, "Global", None, cat, ini, fin, lim, None))
        for cat, ini, fin, lim in rangos_indie:
            tareas.append(ex.submit(consultar_rawg_plataforma, "Indie", None, cat, ini, fin, lim, "51"))
        resultados = [f.result() for f in as_completed(tareas)]

    lanzamientos_map = {}
    wish_map = {}

    for plat_nombre, cat, juegos in resultados:
        for g in juegos:
            titulo = (g.get("name") or "").strip()
            clave = normalizar_clave(titulo)
            if not clave:
                continue

            generos = [GENEROS_ES.get(x.get("name", ""), x.get("name", "")) for x in (g.get("genres") or [])]
            indie = (
                plat_nombre == "Indie"
                or any((x.get("slug") == "indie") for x in (g.get("genres") or []))
                or any((t.get("slug") == "indie") for t in (g.get("tags") or []))
            )
            plats = mapear_plataformas_rawg(g, plat_nombre)
            score = int(g.get("added") or 0)
            q = urllib.parse.quote_plus(titulo)

            if cat == "wish":
                plat_label = "Steam" if plat_nombre == "PC" else plat_nombre
                if clave in wish_map:
                    if plat_label not in wish_map[clave]["_plats"]:
                        wish_map[clave]["_plats"].append(plat_label)
                    wish_map[clave]["_score"] = max(wish_map[clave]["_score"], score)
                else:
                    wish_map[clave] = {
                        "titulo": titulo,
                        "_plats": [plat_label],
                        "fecha": formatear_fecha_corta(g.get("released")),
                        "indie": indie,
                        "resumen": f"Uno de los títulos de {' / '.join(generos[:2]) or 'próximo lanzamiento'} más deseados por la comunidad.",
                        "urlTienda": f"https://store.steampowered.com/search/?term={q}",
                        "_score": score,
                    }
            else:
                fecha_real = parsear_fecha_iso(g.get("released"))
                cat_real = clasificar_por_fecha_real(fecha_real, max_dias=7)
                if not cat_real:
                    continue

                if clave in lanzamientos_map:
                    for p in plats:
                        if p not in lanzamientos_map[clave]["plataformas"]:
                            lanzamientos_map[clave]["plataformas"].append(p)
                    if indie:
                        lanzamientos_map[clave]["indie"] = True
                    lanzamientos_map[clave]["_score"] = max(lanzamientos_map[clave]["_score"], score)
                else:
                    meta = g.get("metacritic")
                    meta_txt = f"Metacritic {meta} · " if meta else ""
                    lanzamientos_map[clave] = {
                        "titulo": titulo,
                        "fecha": formatear_fecha_corta(fecha_real),
                        "categoria": cat_real,
                        "plataformas": plats,
                        "genero": " / ".join(generos[:2]) if generos else "Videojuego",
                        "indie": indie,
                        "resumen": f"{meta_txt}Estreno {'indie ' if indie else ''}en {', '.join(plats)}.",
                        "urlTienda": f"https://store.steampowered.com/search/?term={q}",
                        "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                        "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                        "_score": score,
                        "_resumen_generico": True,
                    }

    sumar_estrenos_steam(lanzamientos_map)

    wish_ordenados = sorted(wish_map.values(), key=lambda x: -x.get("_score", 0))[:20]
    wishlisteados = []
    for idx, w in enumerate(wish_ordenados, 1):
        plats_w = w.pop("_plats", ["PC"])
        w.pop("_score", None)
        w["id"] = f"wish-{idx}"
        w["plataforma"] = " · ".join(plats_w)
        wishlisteados.append(w)

    print(
        f"[Base RAWG+Steam] {len(lanzamientos_map)} lanzamientos base "
        f"y {len(wishlisteados)} wishlisteados."
    )
    return lanzamientos_map, wishlisteados


# =============================================================================
# 4. CAPA RSS Y EVENTOS DE RESPALDO
# =============================================================================
def leer_un_rss(fuente, url, max_items=8, filtrar_vigencia=True):
    lista_f = []
    try:
        xml_txt = http_get(url, timeout=10, retries=2)
        root = ET.fromstring(xml_txt)
        nodos = [el for el in root.iter() if el.tag.split("}")[-1] in ("item", "entry")]
        for nodo in nodos:
            if len(lista_f) >= max_items:
                break
            titulo = link = desc = pub = source_name = ""
            for child in nodo:
                tag = child.tag.split("}")[-1]
                if tag == "title" and not titulo:
                    titulo = limpiar_html(child.text)
                elif tag == "link" and not link:
                    link = (child.attrib.get("href") or child.text or "").strip()
                elif tag in ("description", "summary") and not desc:
                    desc = limpiar_html(child.text)[:260]
                elif tag in ("pubDate", "published", "updated") and not pub:
                    pub = (child.text or "").strip()
                elif tag == "source" and not source_name:
                    source_name = limpiar_html(child.text)
            if titulo and link:
                if filtrar_vigencia and not es_noticia_vigente(pub, max_dias_atras=14):
                    continue
                lista_f.append({
                    "titulo": titulo,
                    "resumen": desc or "Novedad reciente de la industria.",
                    "fuente": source_name or fuente,
                    "url": link,
                    "pub": pub,
                })
    except Exception as e:
        print(f"[RSS] Omitido {fuente}: {str(e)[:90]}")
    return fuente, lista_f


def obtener_rss_noticias():
    resultados_por_fuente = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futuros = [ex.submit(leer_un_rss, fuente, url, 8, True) for fuente, url in RSS_FEEDS]
        for fut in as_completed(futuros):
            fuente, lista_f = fut.result()
            if lista_f:
                resultados_por_fuente[fuente] = lista_f

    listas_ordenadas = [resultados_por_fuente[f] for f, _ in RSS_FEEDS if f in resultados_por_fuente]
    intercalados = []
    max_len = max((len(x) for x in listas_ordenadas), default=0)
    for i in range(max_len):
        for lista_f in listas_ordenadas:
            if i < len(lista_f):
                intercalados.append(lista_f[i])

    print(f"[RSS] {len(intercalados)} titulares de {len(listas_ordenadas)}/{len(RSS_FEEDS)} medios.")
    return intercalados


def obtener_candidatos_eventos_gnews(rss_items):
    resultados = []
    vistos_url = set()
    with ThreadPoolExecutor(max_workers=4) as ex:
        futuros = []
        for nombre, query, hl, gl, ceid in CONSULTAS_EVENTOS_GNEWS:
            url = (
                "https://news.google.com/rss/search?"
                f"q={urllib.parse.quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
            )
            futuros.append(ex.submit(leer_un_rss, nombre, url, 10, False))
        for fut in as_completed(futuros):
            _, lista = fut.result()
            for it in lista:
                if it["url"] not in vistos_url:
                    vistos_url.add(it["url"])
                    resultados.append(it)

    for it in rss_items:
        texto = (it["titulo"] + " " + it["resumen"]).lower()
        if any(p in texto for p in PALABRAS_EVENTO) and it["url"] not in vistos_url:
            vistos_url.add(it["url"])
            resultados.append(it)

    print(f"[Eventos RSS/GNews] {len(resultados)} notas candidatas.")
    return resultados


def detectar_familia_evento(texto):
    tl = (texto or "").lower()
    for slug, nombre_limpio, claves in EVENTOS_CONOCIDOS:
        if any(c in tl for c in claves):
            return slug, nombre_limpio
    return None, None


def respaldo_eventos_sin_ia(candidatos_eventos):
    eventos = []
    familias_vistas = set()
    titulos_vistos = set()

    for it in candidatos_eventos:
        texto = f"{it['titulo']} {it['resumen']}"
        slug, nombre_evento = detectar_familia_evento(texto)
        titulo_base = limpiar_titulo_gnews(it["titulo"])

        if slug:
            if slug in familias_vistas:
                continue
            familias_vistas.add(slug)
            titulo_limpio = nombre_evento
        else:
            tl = titulo_base.lower()
            if not any(k in tl for k in ("showcase", "awards", "direct", "fest", "state of play", "evento")):
                continue
            clave_t = normalizar_clave(titulo_base)[:34]
            if clave_t in titulos_vistos:
                continue
            titulos_vistos.add(clave_t)
            titulo_limpio = titulo_base

        f_pub = parsear_fecha_publicacion(it.get("pub", ""))
        fecha_ev = f"Nota del {formatear_fecha_corta(f_pub)}" if f_pub else "Por confirmar"
        resumen_ev = f"{titulo_base} (vía {it['fuente']})." if it.get("fuente") else titulo_base

        eventos.append({
            "id": f"ev-{len(eventos) + 1}",
            "titulo": titulo_limpio,
            "fecha": fecha_ev,
            "resumen": resumen_ev[:220],
            "url": it["url"],
        })
        if len(eventos) >= 8:
            break

    return eventos


def es_texto_rumor(texto):
    tl = (texto or "").lower()
    return any(p in tl for p in PALABRAS_RUMOR)


def respaldo_sin_ia(rss_items):
    noticias = []
    rumores = []
    vistos_claves = set()
    vistos_tokens = []

    for it in rss_items:
        if es_duplicado_por_similitud(it["titulo"], vistos_claves, vistos_tokens):
            continue
        tl = it["titulo"] + " " + it["resumen"]

        if es_texto_rumor(tl) and len(rumores) < 8:
            rumores.append({
                "id": f"rum-{len(rumores) + 1}",
                "titulo": f"{it['titulo']} (No confirmado)",
                "resumen": it["resumen"],
                "fuente": it["fuente"],
                "url": it["url"],
            })
        elif len(noticias) < 26:
            es_indie = ("indie" in tl.lower()) or (it["fuente"] in ("Rock Paper Shotgun", "AnaitGames"))
            noticias.append({
                "id": f"not-{len(noticias) + 1}",
                "titulo": it["titulo"],
                "tipo": "Indie" if es_indie else "Industria",
                "resumen": it["resumen"],
                "fuente": it["fuente"],
                "url": it["url"],
            })

    return noticias, rumores


# =============================================================================
# 5. GEMINI PASO 1 (CON GOOGLE SEARCH): LANZAMIENTOS, DLCS, INDIES, EVENTOS
# =============================================================================
def obtener_modelos_gemini():
    env_models = os.environ.get("GEMINI_MODELS", "").strip()
    if env_models:
        return [m.strip() for m in env_models.split(",") if m.strip()]
    return [
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-4-neon",
    ]


def buscar_radar_web_con_gemini(candidatos_eventos):
    """
    Usa Google Search Grounding en Gemini para encontrar:
    - Lanzamientos reales (hoy, últimos 7 días, próximos 7 días), incluyendo DLCs,
      expansiones, versiones 1.0 e indies destacados que RAWG/Steam omiten.
    - Eventos/showcases con horario convertido a Uruguay (UTC-3).
    - Aniversarios reales del día.
    """
    if not GEMINI_KEY:
        return None, None

    client = genai.Client(api_key=GEMINI_KEY)
    pistas_eventos = "\n".join([
        f"- {limpiar_titulo_gnews(e['titulo'])} ({e['fuente']}) | {e['url']}"
        for e in candidatos_eventos[:14]
    ]) or "Sin pistas previas."

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), fecha ISO {hoy_iso}, zona horaria Uruguay (UTC-3).
Ventana exacta de lanzamientos: desde {hace_7_date.strftime('%Y-%m-%d')} hasta {en_7_date.strftime('%Y-%m-%d')}.

USÁ GOOGLE SEARCH ACTIVAMENTE para verificar información real y actualizada de videojuegos en esa ventana exacta.
Buscá específicamente:
1. Estrenos destacados de HOY ({hoy_iso}) y de los PRÓXIMOS 7 DÍAS (hasta {en_7_date.strftime('%Y-%m-%d')}) en PC, PS5, Nintendo Switch / Switch 2 y Xbox.
2. DLCs, expansiones importantes, actualizaciones gratuitas mayores y salidas 1.0 en esta ventana (ej: expansiones de juegos populares, lanzamientos 1.0 de ARPGs/indies).
3. Juegos INDIES destacados lanzados en los ÚLTIMOS 7 DÍAS (desde {hace_7_date.strftime('%Y-%m-%d')}) o que salen esta semana (metroidvanias, roguelikes, cozy, RPGs, puzles, etc.) consultando medios de videojuegos e indies.
4. Eventos, showcases y transmisiones de videojuegos de esta semana o los próximos 10 días (ej: The Game Awards, Wholesome Snack, Day of the Devs, LAGS, Nintendo Direct, State of Play, etc.) con fecha y horario exacto en Uruguay (UTC-3; en diciembre PT + 5h = UY, ET + 2h = UY, CET - 4h = UY).
5. Entre 4 y 6 aniversarios/efemérides reales de videojuegos ocurridos exactamente un {dia_mes}.

PISTAS DE EVENTOS DETECTADAS EN RSS (verificá fechas/horarios y completá los que falten):
{pistas_eventos}

Devolvé ÚNICAMENTE un bloque JSON válido (sin texto antes ni después) con esta estructura exacta:
{{
  "lanzamientos_web": [
    {{
      "titulo": "Nombre exacto del juego o DLC",
      "fecha_iso": "YYYY-MM-DD (fecha real verificada en Google Search; si no existe día exacto dejar vacío '')",
      "fecha": "DD mes (ej: '11 dic', '3 dic')",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género en español (indicar 'DLC', 'Expansión' o 'v1.0' si corresponde)",
      "indie": true,
      "resumen": "Descripción clara en español (máximo 15 palabras)",
      "urlTienda": "URL oficial de Steam/web si la encontraste, o vacío ''"
    }}
  ],
  "eventos": [
    {{
      "titulo": "Nombre oficial del evento o showcase (sin duplicar)",
      "fecha": "DD mes · HH:MM hs (UY) si tiene horario confirmado",
      "resumen": "Qué presenta y dónde verlo",
      "url": "URL oficial o de la nota"
    }}
  ],
  "aniversarios": [
    {{
      "anio": 2006,
      "titulo": "Nombre del juego o consola",
      "resumen": "Hito real ocurrido un {dia_mes}"
    }}
  ]
}}

REGLAS CRÍTICAS:
- Incluí entre 14 y 22 ítems en "lanzamientos_web" repartidos entre HOY, PRÓXIMOS 7 DÍAS y ÚLTIMOS 7 DÍAS (al menos 7 deben ser indies o DLCs/expansiones relevantes).
- Verificá cada fecha con Google Search: NO inventes fechas ni pongas juegos de otros meses.
- Si es un DLC o actualización grande, incluí el nombre del juego base + nombre del DLC en "titulo".
"""

    for modelo in obtener_modelos_gemini():
        try:
            print(f"[Gemini Search] Probando '{modelo}' con Google Search...")
            resp = client.models.generate_content(
                model=modelo,
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    max_output_tokens=16384,
                ),
            )
            texto = (resp.text or "").strip()
            if not texto:
                raise ValueError("Respuesta vacía de Gemini Search")
            data = extraer_json_robusto(texto)
            n_lan = len(data.get("lanzamientos_web") or [])
            n_ev = len(data.get("eventos") or [])
            print(f"[Gemini Search] Éxito con '{modelo}' ({n_lan} lanzamientos web, {n_ev} eventos).")
            return data, modelo
        except Exception as e:
            print(f"[Gemini Search] '{modelo}' omitido: {str(e)[:180]}")
            time.sleep(2)

    return None, None


# =============================================================================
# 6. FUSIÓN SEGURA DE LANZAMIENTOS WEB + RAWG + STEAM
# =============================================================================
def fusionar_lanzamientos_web(lanzamientos_map, lanzamientos_web):
    """
    Integra los lanzamientos verificados por Google Search con el mapa RAWG+Steam:
    - Si el título ya existe: enriquece resumen, fecha, plataformas e indie.
    - Si falta (DLCs, expansiones, indies recientes): lo suma con prioridad editorial.
    """
    agregados = 0
    enriquecidos = 0

    for idx, item in enumerate(lanzamientos_web or [], 1):
        if not isinstance(item, dict):
            continue
        titulo = (item.get("titulo") or "").strip()
        clave = normalizar_clave(titulo)
        if not titulo or not clave:
            continue

        # 1) Prioridad absoluta a fecha_iso, 2) luego campo dedicado 'fecha' (NUNCA el resumen)
        fecha_obj = parsear_fecha_iso(item.get("fecha_iso"))
        fecha_corta = formatear_fecha_corta(fecha_obj) if fecha_obj else None
        if not fecha_obj:
            fecha_obj, fecha_corta = parsear_campo_fecha(item.get("fecha"))

        if fecha_obj:
            # Tolerancia de 8 días para cubrir desfases horarios UTC/PT vs UY
            cat_real = clasificar_por_fecha_real(fecha_obj, max_dias=8)
            if not cat_real:
                continue
            fecha_final = fecha_corta
        else:
            # No descartamos un estreno real solo por falta de día exacto
            cat_sug = (item.get("categoria") or "").strip().lower()
            cat_real = cat_sug if cat_sug in ("hoy", "semana", "reciente") else "semana"
            fecha_cruda = (item.get("fecha") or "").strip()
            fecha_final = fecha_cruda if fecha_cruda and len(fecha_cruda) <= 22 else "Esta semana"

        plats = normalizar_plataformas_lista(item.get("plataformas"))
        indie = bool(item.get("indie", False))
        resumen = (item.get("resumen") or "").strip()
        genero = (item.get("genero") or ("Indie" if indie else "Videojuego")).strip()
        url_tienda = (item.get("urlTienda") or "").strip()
        if url_tienda and not re.match(r"^https?://", url_tienda, re.IGNORECASE):
            url_tienda = ""

        if clave in lanzamientos_map:
            existente = lanzamientos_map[clave]
            for p in plats:
                if p not in existente["plataformas"]:
                    existente["plataformas"].append(p)
            if indie:
                existente["indie"] = True
            if resumen:
                existente["resumen"] = resumen
                existente["_resumen_generico"] = False
            if fecha_obj:
                existente["fecha"] = fecha_final
                existente["categoria"] = cat_real
            if url_tienda and "search/?" in (existente.get("urlTienda") or ""):
                existente["urlTienda"] = url_tienda
            existente["_score"] = max(existente.get("_score", 0), 950)
            enriquecidos += 1
        else:
            q = urllib.parse.quote_plus(titulo)
            lanzamientos_map[clave] = {
                "id": f"web-{cat_real}-{idx}",
                "titulo": titulo,
                "fecha": fecha_final,
                "categoria": cat_real,
                "plataformas": plats,
                "genero": genero,
                "indie": indie,
                "resumen": resumen or f"Estreno destacado en {', '.join(plats)}.",
                "urlTienda": url_tienda or f"https://store.steampowered.com/search/?term={q}",
                "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                "_score": 950,
                "_resumen_generico": not bool(resumen),
            }
            agregados += 1

    print(f"[Fusión Web] +{agregados} lanzamientos/DLCs nuevos, {enriquecidos} enriquecidos.")


# =============================================================================
# 7. GEMINI PASO 2 (JSON ESTRICTO): NOTICIAS RSS, RUMORES Y RESÚMENES
# =============================================================================
def curar_rss_y_resumenes_con_gemini(lanzamientos, rss_items):
    """
    Sin Google Search -> puede usar response_mime_type='application/json' sin conflictos.
    Cura noticias confirmadas, separa rumores y redacta resúmenes breves en español
    solo para los juegos de RAWG/Steam que aún tengan texto genérico (top 30).
    """
    if not GEMINI_KEY:
        return None, None

    client = genai.Client(api_key=GEMINI_KEY)

    juegos_a_mejorar = [g for g in lanzamientos if g.get("_resumen_generico")][:30]
    lista_juegos = "\n".join([
        f"- {g['id']}: {g['titulo']} ({g['genero']} | {', '.join(g['plataformas'])})"
        for g in juegos_a_mejorar
    ]) or "Ninguno."

    rumores_rss = [n for n in rss_items if es_texto_rumor(n["titulo"] + " " + n["resumen"])][:12]
    normales_rss = [n for n in rss_items if n not in rumores_rss][:56]
    seleccion_rss = rumores_rss + normales_rss

    lista_rss = "\n".join([
        f"- [{i}] ({n['fuente']}) {n['titulo']} | {n['resumen'][:160]} | URL: {n['url']}"
        for i, n in enumerate(seleccion_rss)
    ])

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), Uruguay (UTC-3).
Actuá como editor jefe de videojuegos en español para Pixel Vessel.
Con los datos de abajo, devolvé ÚNICAMENTE un JSON válido con esta estructura:

{{
  "resumenes_juegos": {{
    "id_del_juego": "Descripción breve y clara en español (máximo 14 palabras)"
  }},
  "noticias": [
    {{
      "titulo": "Titular claro en español (sin repetir el mismo tema)",
      "tipo": "Industria | Indie",
      "resumen": "Resumen claro de 1 línea en español",
      "fuente": "Nombre exacto del medio",
      "url": "URL exacta del titular RSS"
    }}
  ],
  "rumores": [
    {{
      "titulo": "Titular del rumor en español (aclarando que no está confirmado)",
      "resumen": "Detalle breve en español",
      "fuente": "Fuente",
      "url": "URL exacta"
    }}
  ]
}}

REGLAS:
- "noticias": seleccioná entre 20 y 24 noticias confirmadas relevantes y variadas de TITULARES RSS (traducí al español las de inglés, conservá la URL exacta, descartá notas repetidas sobre el mismo anuncio e incluí al menos 6 indies).
- "rumores": separá entre 4 y 8 rumores, filtraciones o reportes de insiders de TITULARES RSS, aclarando siempre que no están confirmados.
- "resumenes_juegos": redactá en español una descripción breve (máximo 14 palabras) solo para los juegos que conozcas de JUEGOS A MEJORAR.

JUEGOS A MEJORAR:
{lista_juegos}

TITULARES RSS:
{lista_rss}
"""

    for modelo in obtener_modelos_gemini():
        try:
            print(f"[Gemini RSS] Probando '{modelo}' en modo JSON...")
            resp = client.models.generate_content(
                model=modelo,
                contents=prompt,
                config=types.GenerateContentConfig(
                    max_output_tokens=16384,
                    response_mime_type="application/json",
                ),
            )
            texto = (resp.text or "").strip()
            if not texto:
                raise ValueError("Respuesta vacía de Gemini RSS")
            data = extraer_json_robusto(texto)
            print(f"[Gemini RSS] Éxito con '{modelo}'.")
            return data, modelo
        except Exception as e:
            print(f"[Gemini RSS] '{modelo}' omitido: {str(e)[:180]}")
            time.sleep(2)

    return None, None


def limpiar_lista_editorial(items, prefix):
    out = []
    vistos_claves = set()
    vistos_tokens = []
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        tit = (it.get("titulo") or "").strip()
        if not tit or es_duplicado_por_similitud(tit, vistos_claves, vistos_tokens):
            continue
        url = (it.get("url") or "").strip()
        if url and not re.match(r"^https?://", url, re.IGNORECASE):
            url = ""
        clone = dict(it)
        clone["id"] = f"{prefix}-{len(out) + 1}"
        clone["titulo"] = tit
        clone["url"] = url
        out.append(clone)
    return out


def limpiar_aniversarios(items):
    out = []
    vistos = set()
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        tit = (it.get("titulo") or "").strip()
        cl = normalizar_clave(tit)
        if not tit or cl in vistos:
            continue
        vistos.add(cl)
        try:
            anio = int(re.search(r"\d{4}", str(it.get("anio", ""))).group(0))
        except Exception:
            anio = hoy_date.year
        out.append({
            "id": f"aniv-{len(out) + 1}",
            "anio": anio,
            "titulo": tit,
            "resumen": (it.get("resumen") or "").strip(),
        })
    return out[:6]


# =============================================================================
# 8. EJECUCIÓN PRINCIPAL
# =============================================================================
lanzamientos_map, wishlisteados = construir_lanzamientos_base()
rss_items = obtener_rss_noticias()
candidatos_eventos = obtener_candidatos_eventos_gnews(rss_items)

# Paso 1: Radar web con Google Search (lanzamientos, DLCs, indies, eventos, aniversarios)
radar_web, modelo_search = buscar_radar_web_con_gemini(candidatos_eventos)
if radar_web:
    fusionar_lanzamientos_web(lanzamientos_map, radar_web.get("lanzamientos_web"))
    eventos = limpiar_lista_editorial(radar_web.get("eventos"), "ev")
    aniversarios = limpiar_aniversarios(radar_web.get("aniversarios"))
else:
    eventos = respaldo_eventos_sin_ia(candidatos_eventos)
    aniversarios = []

# Ordenar lanzamientos por categoría (hoy -> semana -> reciente) y relevancia
orden_cat = {"hoy": 0, "semana": 1, "reciente": 2}
lanzamientos = sorted(
    lanzamientos_map.values(),
    key=lambda x: (orden_cat.get(x.get("categoria"), 9), -x.get("_score", 0))
)
for idx, g in enumerate(lanzamientos, 1):
    if not g.get("id"):
        g["id"] = f"lan-{g['categoria']}-{idx}"

# Paso 2: Curación RSS (noticias, rumores y resúmenes en español)
curado_rss, modelo_rss = curar_rss_y_resumenes_con_gemini(lanzamientos, rss_items)
if curado_rss:
    resumenes_map = curado_rss.get("resumenes_juegos") or {}
    for g in lanzamientos:
        if g["id"] in resumenes_map and resumenes_map[g["id"]]:
            g["resumen"] = str(resumenes_map[g["id"]]).strip()
    noticias = limpiar_lista_editorial(curado_rss.get("noticias"), "not")
    rumores = limpiar_lista_editorial(curado_rss.get("rumores"), "rum")
else:
    noticias, rumores = respaldo_sin_ia(rss_items)

# Limpiar claves internas antes de guardar JSON
for g in lanzamientos:
    g.pop("_score", None)
    g.pop("_resumen_generico", None)

# Garantizar volumen mínimo de noticias, rumores y eventos
if len(noticias) < 20 or len(rumores) < 3:
    not_fb, rum_fb = respaldo_sin_ia(rss_items)
    urls_not = {n.get("url") for n in noticias if n.get("url")}
    for n in not_fb:
        if n["url"] not in urls_not and len(noticias) < 26:
            n["id"] = f"not-fb-{len(noticias) + 1}"
            noticias.append(n)
            urls_not.add(n["url"])
    urls_rum = {r.get("url") for r in rumores if r.get("url")}
    for r in rum_fb:
        if r["url"] not in urls_rum and len(rumores) < 8:
            r["id"] = f"rum-fb-{len(rumores) + 1}"
            rumores.append(r)
            urls_rum.add(r["url"])

if len(eventos) < 3 and candidatos_eventos:
    ev_fb = respaldo_eventos_sin_ia(candidatos_eventos)
    familias_ya = {detectar_familia_evento(e.get("titulo", ""))[0] for e in eventos}
    titulos_ya = {normalizar_clave(e.get("titulo", ""))[:24] for e in eventos}
    for ev in ev_fb:
        fam, _ = detectar_familia_evento(ev["titulo"])
        cl = normalizar_clave(ev["titulo"])[:24]
        if (fam and fam in familias_ya) or cl in titulos_ya:
            continue
        ev["id"] = f"ev-fb-{len(eventos) + 1}"
        eventos.append(ev)
        if fam:
            familias_ya.add(fam)
        titulos_ya.add(cl)
        if len(eventos) >= 8:
            break

partes_modelo = ["RAWG", "Steam", "RSS"]
if modelo_search:
    partes_modelo.append(f"Search({modelo_search})")
if modelo_rss and modelo_rss != modelo_search:
    partes_modelo.append(f"RSS({modelo_rss})")
modelo_usado = " + ".join(partes_modelo)

datos_finales = {
    "actualizado": f"{ahora.strftime('%d/%m/%Y %H:%M')} (UY)",
    "modelo": modelo_usado,
    "lanzamientos": lanzamientos,
    "wishlisteados": wishlisteados,
    "noticias": noticias,
    "rumores": rumores,
    "eventos": eventos,
    "aniversarios": aniversarios,
}

with open("datos.json", "w", encoding="utf-8") as f:
    json.dump(datos_finales, f, ensure_ascii=False, indent=2)

print(
    f"OK [{modelo_usado}] -> "
    f"{len(lanzamientos)} lanzamientos, {len(wishlisteados)} wishlisteados, "
    f"{len(noticias)} noticias, {len(rumores)} rumores, "
    f"{len(eventos)} eventos, {len(aniversarios)} aniversarios."
)
