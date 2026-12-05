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

# --- CONFIGURACIÓN GENERAL ---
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
dia_mes = f"{ahora.day} de {MESES_LARGOS[ahora.month - 1]}"
RAWG_KEY = os.environ.get("RAWG_API_KEY", "518340c3338e47c1a830558884f57453")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

TAGS_PROHIBIDOS = {"nsfw", "nudity", "sexual-content", "hentai", "erotic", "porn", "adult"}
STEAM_DESCRIPTORES_PROHIBIDOS = {3, 4}  # 3: nudity/sexual content, 4: adult only sexual content

# IDs oficiales de plataformas en RAWG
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

# 24 medios confiables (español + industria global + consolas + indies)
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

# Consultas limpias y enfocadas a eventos/showcases vía Google News RSS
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

# Consultas separadas por idioma para calendarios editoriales, DLCs, indies y salidas 1.0
CONSULTAS_LANZAMIENTOS_GNEWS = [
    (
        "Calendario ES",
        '("lanzamientos de la semana" OR "estrenos de la semana") videojuegos when:10d',
        "es-419", "UY", "UY:es-419"
    ),
    (
        "DLCs ES",
        '(DLC OR expansión OR "versión 1.0" OR "actualización gratuita") (lanzamiento OR "se estrena" OR fecha) videojuegos when:10d',
        "es-419", "UY", "UY:es-419"
    ),
    (
        "Calendario EN",
        '("games out this week" OR "biggest game releases" OR "indie games out this week") when:10d',
        "en-US", "US", "US:en"
    ),
    (
        "DLCs EN",
        '(DLC OR expansion OR "free update" OR "1.0 launch") ("release date" OR "out next week" OR "launches" OR "out now") game when:10d',
        "en-US", "US", "US:en"
    ),
]

# Familias de eventos (todas tuplas de 3 elementos: slug, nombre_limpio, claves)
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

MEDIOS_CONSOLAS = {
    "Push Square", "Nintendo Life", "Pure Xbox", "Vandal", "3DJuegos",
    "Gematsu", "Rock Paper Shotgun", "AnaitGames", "Eurogamer ES"
}
CLAVES_REPASO_ESTRENOS = (
    "out this week", "new games", "eshop", "ps store", "playstation store",
    "game pass", "coming to", "releases", "releasing this week", "new releases",
    "lanzamientos", "estrenos de la semana", "dlc", "expansión", "expansion",
    "ya disponible", "out now", "llega el", "sale el", "free update"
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


def parsear_fecha_iso(iso_date):
    if not iso_date:
        return None
    try:
        return datetime.strptime(iso_date[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def formatear_fecha_corta(iso_date):
    d = parsear_fecha_iso(iso_date)
    if not d:
        return "Por confirmar"
    return f"{d.day} {MESES_ES[d.month - 1]}"


def clasificar_por_fecha_real(fecha_obj):
    """Clasifica una fecha real contra hoy_date: 'hoy', 'reciente' (1..7d), 'semana' (-7..-1d) o None."""
    if not fecha_obj:
        return None
    diff = (hoy_date - fecha_obj).days
    if diff == 0:
        return "hoy"
    if 1 <= diff <= 7:
        return "reciente"
    if -7 <= diff <= -1:
        return "semana"
    return None


def parsear_fecha_publicacion(pub_str):
    if not pub_str:
        return None
    s = pub_str.strip()
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo:
            return dt.astimezone(uy_tz).date()
        return dt.date()
    except Exception:
        pass
    try:
        limpio = s.replace("Z", "+00:00")
        dt = datetime.fromisoformat(limpio)
        if dt.tzinfo:
            return dt.astimezone(uy_tz).date()
        return dt.date()
    except Exception:
        return None


def es_noticia_vigente(pub_str, max_dias_atras=14):
    """Filtra noticias viejas si traen fecha de publicación; si no traen fecha, las conserva."""
    f_pub = parsear_fecha_publicacion(pub_str)
    if not f_pub:
        return True
    return (hoy_date - f_pub).days <= max_dias_atras


def extraer_fecha_mencionada_texto(texto):
    """
    Busca una fecha explícita en múltiples formatos:
    - ISO: 2026-12-11
    - ES/EN corto o largo: '11 dic', '11 dic.', '11 de diciembre', '11 diciembre', '11 Dec'
    - EN/ES mes primero: 'Dec 11', 'December 11th', 'dic 11'
    - Numérico: '11/12' o '11/12/2026'
    Devuelve (date_obj, '11 dic') o (None, None).
    """
    t = (texto or "").strip()
    if not t:
        return None, None

    def construir_fecha(dia, mes, anio=None):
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
            return d_obj, f"{d_obj.day} {MESES_ES[d_obj.month - 1]}"
        except ValueError:
            return None, None

    m_iso = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m_iso:
        res = construir_fecha(int(m_iso.group(3)), int(m_iso.group(2)), int(m_iso.group(1)))
        if res[0]:
            return res

    m_dm = re.search(rf"\b(\d{{1,2}})\s*(?:de\s+)?({MESES_PATTERN})\.?\b", t, re.IGNORECASE)
    if m_dm:
        res = construir_fecha(int(m_dm.group(1)), MESES_MAP.get(m_dm.group(2).lower()))
        if res[0]:
            return res

    m_md = re.search(rf"\b({MESES_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", t, re.IGNORECASE)
    if m_md:
        res = construir_fecha(int(m_md.group(2)), MESES_MAP.get(m_md.group(1).lower()))
        if res[0]:
            return res

    m_slash = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b", t)
    if m_slash:
        anio_opt = int(m_slash.group(3)) if m_slash.group(3) else None
        res = construir_fecha(int(m_slash.group(1)), int(m_slash.group(2)), anio_opt)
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
    """Quita solo el sufijo ' - Medio' al final sin cortar subtítulos con guiones."""
    if " - " in (titulo or ""):
        return titulo.rsplit(" - ", 1)[0].strip()
    return (titulo or "").strip()


def mapear_plataformas(item, plat_forzada=None):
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
    if desc_ids & STEAM_DESCRIPTORES_PROHIBIDOS:
        return False
    return True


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
    """Suma estrenos destacados, próximos lanzamientos (coming_soon) y más vendidos recientes de Steam."""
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
            cat = clasificar_por_fecha_real(fecha_steam)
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
                "fecha": f"{fecha_steam.day} {MESES_ES[fecha_steam.month - 1]}",
                "categoria": cat,
                "plataformas": ["PC"],
                "genero": " / ".join(generos[:2]) if generos else "PC / Steam",
                "indie": indie,
                "resumen": f"{etiqueta_venta}Estreno destacado en Steam ({' / '.join(generos[:2]) or 'PC'}).",
                "urlTienda": f"https://store.steampowered.com/app/{appid}/",
                "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                "_score": 500 if meta["top_seller"] else 220,
            }
            agregados += 1

    print(f"[Steam] {agregados} estrenos/próximos/top ventas sumados.")


def construir_lanzamientos():
    hoy_iso = ahora.strftime("%Y-%m-%d")
    ayer_iso = (ahora - timedelta(days=1)).strftime("%Y-%m-%d")
    hace_7_iso = (ahora - timedelta(days=7)).strftime("%Y-%m-%d")
    manana_iso = (ahora + timedelta(days=1)).strftime("%Y-%m-%d")
    en_7_iso = (ahora + timedelta(days=7)).strftime("%Y-%m-%d")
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
    # Pasada exclusiva de Indies (genres=51) para que los AAA no los desplacen en rangos de 7 días
    rangos_indie = [
        ("hoy", hoy_iso, hoy_iso, 12),
        ("semana", manana_iso, en_7_iso, 20),
        ("reciente", hace_7_iso, ayer_iso, 20),
    ]

    tareas = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for plat_nombre, plat_id in PLATAFORMAS_RAWG:
            for cat, ini, fin, lim in rangos_consola:
                tareas.append(
                    ex.submit(consultar_rawg_plataforma, plat_nombre, plat_id, cat, ini, fin, lim, None)
                )
        for cat, ini, fin, lim in rangos_global:
            tareas.append(
                ex.submit(consultar_rawg_plataforma, "Global", None, cat, ini, fin, lim, None)
            )
        for cat, ini, fin, lim in rangos_indie:
            tareas.append(
                ex.submit(consultar_rawg_plataforma, "Indie", None, cat, ini, fin, lim, "51")
            )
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
            plats = mapear_plataformas(g, plat_nombre)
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
                cat_real = clasificar_por_fecha_real(fecha_real)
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
                        "fecha": f"{fecha_real.day} {MESES_ES[fecha_real.month - 1]}",
                        "categoria": cat_real,
                        "plataformas": plats,
                        "genero": " / ".join(generos[:2]) if generos else "Videojuego",
                        "indie": indie,
                        "resumen": f"{meta_txt}Estreno {'indie ' if indie else ''}en {', '.join(plats)}.",
                        "urlTienda": f"https://store.steampowered.com/search/?term={q}",
                        "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                        "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                        "_score": score,
                    }

    sumar_estrenos_steam(lanzamientos_map)

    orden_cat = {"hoy": 0, "semana": 1, "reciente": 2}
    lanzamientos_ordenados = sorted(
        lanzamientos_map.values(),
        key=lambda x: (orden_cat.get(x["categoria"], 9), -x.get("_score", 0))
    )
    lanzamientos = []
    for idx, item in enumerate(lanzamientos_ordenados, 1):
        item["id"] = item.get("id") or f"lan-{item['categoria']}-{idx}"
        lanzamientos.append(item)

    wish_ordenados = sorted(wish_map.values(), key=lambda x: -x.get("_score", 0))[:20]
    wishlisteados = []
    for idx, w in enumerate(wish_ordenados, 1):
        plats_w = w.pop("_plats", ["PC"])
        w.pop("_score", None)
        w["id"] = f"wish-{idx}"
        w["plataforma"] = " · ".join(plats_w)
        wishlisteados.append(w)

    print(
        f"[Lanzamientos] {len(lanzamientos)} estrenos (RAWG Global+Consolas+Indies + Steam) "
        f"y {len(wishlisteados)} wishlisteados."
    )
    return lanzamientos, wishlisteados


def leer_un_rss(fuente, url, max_items=8, filtrar_vigencia=True):
    lista_f = []
    try:
        xml_txt = http_get(url, timeout=10, retries=2)
        root = ET.fromstring(xml_txt)
        nodos = [el for el in root.iter() if el.tag.split("}")[-1] in ("item", "entry")]
        for nodo in nodos:
            if len(lista_f) >= max_items:
                break
            titulo = ""
            link = ""
            desc = ""
            pub = ""
            source_name = ""
            for child in nodo:
                tag = child.tag.split("}")[-1]
                if tag == "title" and not titulo:
                    titulo = limpiar_html(child.text)
                elif tag == "link" and not link:
                    link = (child.attrib.get("href") or child.text or "").strip()
                elif tag in ("description", "summary") and not desc:
                    desc = limpiar_html(child.text)[:280]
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

    repasos_consola = [
        it for it in intercalados
        if it["fuente"] in MEDIOS_CONSOLAS
        and any(k in (it["titulo"] + " " + it["resumen"]).lower() for k in CLAVES_REPASO_ESTRENOS)
    ][:16]

    print(
        f"[RSS] {len(intercalados)} titulares de {len(listas_ordenadas)}/{len(RSS_FEEDS)} medios "
        f"({len(repasos_consola)} notas de estrenos/DLCs)."
    )
    return intercalados, repasos_consola


def obtener_gnews_busquedas(lista_consultas, max_por_consulta=10):
    resultados = []
    vistos_url = set()
    with ThreadPoolExecutor(max_workers=4) as ex:
        futuros = []
        for nombre, query, hl, gl, ceid in lista_consultas:
            url = (
                "https://news.google.com/rss/search?"
                f"q={urllib.parse.quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
            )
            futuros.append(ex.submit(leer_un_rss, nombre, url, max_por_consulta, False))
        for fut in as_completed(futuros):
            _, lista = fut.result()
            for it in lista:
                if it["url"] not in vistos_url:
                    vistos_url.add(it["url"])
                    resultados.append(it)
    return resultados


def obtener_candidatos_eventos(rss_items):
    candidatos = obtener_gnews_busquedas(CONSULTAS_EVENTOS_GNEWS, max_por_consulta=12)
    vistos_url = {c["url"] for c in candidatos}

    for it in rss_items:
        texto = (it["titulo"] + " " + it["resumen"]).lower()
        if any(p in texto for p in PALABRAS_EVENTO):
            if it["url"] not in vistos_url:
                vistos_url.add(it["url"])
                candidatos.append(it)

    print(f"[Eventos] {len(candidatos)} notas candidatas de showcases/eventos encontradas.")
    return candidatos


def obtener_calendarios_editoriales(repasos_consola):
    gnews_cal = obtener_gnews_busquedas(CONSULTAS_LANZAMIENTOS_GNEWS, max_por_consulta=10)
    vistos_url = {c["url"] for c in gnews_cal}
    for r in repasos_consola:
        if r["url"] not in vistos_url:
            vistos_url.add(r["url"])
            gnews_cal.append(r)
    print(f"[Calendarios] {len(gnews_cal)} notas editoriales de estrenos/DLCs recopiladas.")
    return gnews_cal


def detectar_familia_evento(texto):
    tl = (texto or "").lower()
    for slug, nombre_limpio, claves in EVENTOS_CONOCIDOS:
        if any(c in tl for c in claves):
            return slug, nombre_limpio
    return None, None


def extraer_fecha_evento_texto(texto, pub=""):
    _, fecha_mencionada = extraer_fecha_mencionada_texto(texto)
    if fecha_mencionada:
        return fecha_mencionada
    f_pub = parsear_fecha_publicacion(pub)
    if f_pub:
        return f"Nota del {f_pub.day} {MESES_ES[f_pub.month - 1]}"
    return "Por confirmar"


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

        fecha_ev = extraer_fecha_evento_texto(texto, it.get("pub", ""))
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


def curar_con_gemini(lanzamientos, rss_items, calendarios_editoriales, candidatos_eventos):
    """1 sola llamada a Gemini con JSON estricto para curar noticias, eventos y rescatar DLCs/estrenos."""
    if not GEMINI_KEY:
        return None, "RAWG (Global+4 consolas+Indies) + Steam + RSS + Eventos"

    client = genai.Client(api_key=GEMINI_KEY)
    env_models = os.environ.get("GEMINI_MODELS", "").strip()
    modelos_preferidos = (
        [m.strip() for m in env_models.split(",") if m.strip()]
        if env_models else [
            "gemini-3.8-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-4-neon",
        ]
    )

    rumores_rss = [n for n in rss_items if es_texto_rumor(n["titulo"] + " " + n["resumen"])][:12]
    normales_rss = [n for n in rss_items if n not in rumores_rss][:56]
    seleccion_rss = rumores_rss + normales_rss

    # Enviamos hasta 75 juegos ya detectados para evitar duplicados y mejorar resúmenes
    lista_juegos = "\n".join([
        f"- {g['id']}: {g['titulo']} ({g['categoria']} | {g['fecha']} | {', '.join(g['plataformas'])})"
        for g in lanzamientos[:75]
    ])
    lista_calendarios = "\n".join([
        f"- ({r['fuente']} | {r.get('pub', '')}) {limpiar_titulo_gnews(r['titulo'])} | {r['resumen'][:200]}"
        for r in calendarios_editoriales[:26]
    ]) or "Sin notas de calendario."
    lista_eventos = "\n".join([
        f"- ({e['fuente']} | {e.get('pub', '')}) {limpiar_titulo_gnews(e['titulo'])} | {e['resumen'][:160]} | URL: {e['url']}"
        for e in candidatos_eventos[:22]
    ]) or "Sin notas de eventos."
    lista_rss = "\n".join([
        f"- [{i}] ({n['fuente']} | {n.get('pub', '')}) {n['titulo']} | {n['resumen'][:165]} | URL: {n['url']}"
        for i, n in enumerate(seleccion_rss)
    ])

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), zona horaria Uruguay (UTC-3).
Actúa como editor jefe de videojuegos en español para Pixel Vessel.
Con la información de abajo, devuelve ÚNICAMENTE un objeto JSON válido con esta estructura:

{{
  "resumenes_juegos": {{
    "lan-semana-1": "Descripción breve en español (máximo 14 palabras)"
  }},
  "lanzamientos_extra_editoriales": [
    {{
      "titulo": "Nombre exacto del juego, DLC, expansión, port o versión 1.0 que falte en JUEGOS YA DETECTADOS",
      "fecha": "DD mes (ej: '11 dic') si figura explícita en el texto o es un estreno confirmado de esta semana; si no figura, usar 'Esta semana' o 'Por confirmar'",
      "categoria": "hoy | semana | reciente",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género (indicar DLC o v1.0 si aplica)",
      "indie": true,
      "resumen": "Descripción breve en español (máximo 15 palabras)"
    }}
  ],
  "noticias": [
    {{
      "id": "not-1",
      "titulo": "Titular claro en español (sin repetir temas)",
      "tipo": "Industria | Indie",
      "resumen": "Resumen claro de 1 línea en español",
      "fuente": "Nombre exacto del medio",
      "url": "URL exacta del titular RSS"
    }}
  ],
  "rumores": [
    {{
      "id": "rum-1",
      "titulo": "Titular del rumor en español (aclarando que no está confirmado)",
      "resumen": "Detalle breve en español",
      "fuente": "Fuente",
      "url": "URL exacta"
    }}
  ],
  "eventos": [
    {{
      "id": "ev-1",
      "titulo": "Nombre oficial del evento o showcase (sin repetir el mismo evento)",
      "fecha": "Fecha y hora en Uruguay (UY, UTC-3) si aparece horario",
      "resumen": "Qué presenta y dónde verlo",
      "url": "URL exacta de la nota o sitio oficial"
    }}
  ],
  "aniversarios": [
    {{
      "id": "aniv-1",
      "anio": 2006,
      "titulo": "Juego o consola clásica",
      "resumen": "Hito real ocurrido un {dia_mes}"
    }}
  ]
}}

REGLAS ESTRICTAS:
- En "lanzamientos_extra_editoriales": revisa CALENDARIOS EDITORIALES Y DLCS + TITULARES RSS y extrae hasta 12 estrenos importantes, DLCs, expansiones, ports a consolas, indies destacados o salidas 1.0 que NO aparezcan ya en JUEGOS YA DETECTADOS y cuya salida ocurra entre hace 7 días y los próximos 7 días.
  * Regla de fecha: usa formato corto 'DD mes' (ej: '11 dic', '3 dic') siempre que la fecha exacta aparezca en los textos. No uses la fecha de publicación del artículo como fecha de estreno del juego ni inventes días. Si no hay día exacto, escribe 'Esta semana' o 'Por confirmar'.
- En "eventos": revisa a fondo CANDIDATOS DE EVENTOS Y SHOWCASES. Extrae TODOS los eventos distintos recientes o próximos sin duplicar el mismo evento. Convierte horarios PT/EST/CET a hora de Uruguay (UY, UTC-3; en diciembre PT + 5h = UY, ET + 2h = UY).
- En "noticias": selecciona entre 20 y 24 noticias confirmadas relevantes y variadas de TITULARES RSS (traduce al español si vienen en inglés, conserva su URL exacta, descarta duplicados sobre el mismo anuncio e incluye al menos 6 noticias indies).
- En "rumores": separa entre 4 y 8 rumores, filtraciones o reportes de insiders de TITULARES RSS, aclarando siempre que no están confirmados.
- En "resumenes_juegos": mejora al español la descripción de los juegos más relevantes de JUEGOS YA DETECTADOS (máximo 14 palabras cada uno).
- En "aniversarios": incluye 4 a 6 efemérides reales ocurridas un {dia_mes}.

JUEGOS YA DETECTADOS:
{lista_juegos}

CALENDARIOS EDITORIALES Y DLCS:
{lista_calendarios}

CANDIDATOS DE EVENTOS Y SHOWCASES:
{lista_eventos}

TITULARES RSS:
{lista_rss}
"""

    for modelo in modelos_preferidos:
        try:
            print(f"[Gemini] Probando '{modelo}'...")
            resp = client.models.generate_content(
                model=modelo,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    max_output_tokens=8192,
                    response_mime_type="application/json",
                ),
            )
            texto = (resp.text or "").strip()
            texto = re.sub(r"^```(?:json)?\s*", "", texto)
            texto = re.sub(r"\s*```$", "", texto)
            match = re.search(r"\{.*\}", texto, re.DOTALL)
            if not match:
                raise ValueError("Respuesta sin JSON válido")
            curado = json.loads(match.group(0))
            print(f"[Gemini] Curación exitosa con '{modelo}'.")
            return curado, f"RAWG + Steam + RSS + Eventos + {modelo}"
        except Exception as e:
            print(f"[Gemini] '{modelo}' omitido: {str(e)[:160]}")
            time.sleep(2)

    return None, "RAWG (Global+4 consolas+Indies) + Steam + RSS + Eventos"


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


def normalizar_extra_editorial(ex, idx, claves_existentes):
    tit = (ex.get("titulo") or "").strip()
    cl = normalizar_clave(tit)
    if not tit or cl in claves_existentes:
        return None
    claves_existentes.add(cl)

    # Prioridad: primero parsear el campo 'fecha' explícito, recién después buscar en resumen
    fecha_menc, fecha_corta = extraer_fecha_mencionada_texto(ex.get("fecha") or "")
    if not fecha_menc:
        fecha_menc, fecha_corta = extraer_fecha_mencionada_texto(f"{tit} {ex.get('resumen') or ''}")

    cat_sugerida = ex.get("categoria") if ex.get("categoria") in ("hoy", "semana", "reciente") else "semana"

    if fecha_menc:
        diff = (hoy_date - fecha_menc).days
        # Descartar lanzamientos muy lejanos (> 14 días atrás o > 14 días adelante)
        if diff > 14 or diff < -14:
            return None
        fecha_final = fecha_corta
        cat_real = clasificar_por_fecha_real(fecha_menc)
        cat_final = cat_real if cat_real else ("semana" if diff < 0 else "reciente")
    else:
        fecha_cruda = (ex.get("fecha") or "").strip()
        if fecha_cruda.lower() in ("por confirmar", "esta semana", "tba", "próximamente", "hoy"):
            fecha_final = "Por confirmar" if fecha_cruda.lower() == "tba" else fecha_cruda
        else:
            fecha_final = "Por confirmar"
        cat_final = cat_sugerida

    plats = ex.get("plataformas")
    if isinstance(plats, str):
        plats = [p.strip() for p in plats.split(",") if p.strip()]
    elif not isinstance(plats, list) or not plats:
        plats = ["PC", "PS5", "Switch", "Xbox"]

    q = urllib.parse.quote_plus(tit)
    return {
        "id": f"extra-ed-{idx}",
        "titulo": tit,
        "fecha": fecha_final,
        "categoria": cat_final,
        "plataformas": plats,
        "genero": ex.get("genero") or "Videojuego",
        "indie": bool(ex.get("indie", False)),
        "resumen": ex.get("resumen") or "Estreno o expansión destacada de la semana.",
        "urlTienda": f"https://store.steampowered.com/search/?term={q}",
        "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
        "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
        "_score": 900,  # Prioridad editorial dentro de su propia categoría
    }


def limpiar_lista_editorial(items, prefix):
    """Deduplica y valida ítems devueltos por Gemini para evitar URLs rotas o duplicados."""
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


# --- EJECUCIÓN PRINCIPAL ---
lanzamientos, wishlisteados = construir_lanzamientos()
rss_items, repasos_consola = obtener_rss_noticias()
calendarios_editoriales = obtener_calendarios_editoriales(repasos_consola)
candidatos_eventos = obtener_candidatos_eventos(rss_items)
curado, modelo_usado = curar_con_gemini(
    lanzamientos, rss_items, calendarios_editoriales, candidatos_eventos
)

if curado:
    resumenes_map = curado.get("resumenes_juegos") or {}
    claves_existentes = {normalizar_clave(g["titulo"]) for g in lanzamientos}

    for g in lanzamientos:
        if g["id"] in resumenes_map and resumenes_map[g["id"]]:
            g["resumen"] = resumenes_map[g["id"]]

    extras = curado.get("lanzamientos_extra_editoriales") or []
    nuevos_extras = []
    for idx, ex in enumerate(extras, 1):
        norm = normalizar_extra_editorial(ex, idx, claves_existentes)
        if norm:
            nuevos_extras.append(norm)

    lanzamientos = nuevos_extras + lanzamientos
    noticias = limpiar_lista_editorial(curado.get("noticias"), "not")
    rumores = limpiar_lista_editorial(curado.get("rumores"), "rum")
    eventos = limpiar_lista_editorial(curado.get("eventos"), "ev")
    aniversarios = curado.get("aniversarios") or []
else:
    noticias, rumores = respaldo_sin_ia(rss_items)
    eventos = respaldo_eventos_sin_ia(candidatos_eventos)
    aniversarios = []

# Reordenar lanzamientos limpiamente por categoría y relevancia, limpiando _score
orden_cat = {"hoy": 0, "semana": 1, "reciente": 2}
lanzamientos.sort(key=lambda x: (orden_cat.get(x.get("categoria"), 9), -x.get("_score", 0)))
for g in lanzamientos:
    g.pop("_score", None)

# Garantizar volumen mínimo de noticias, rumores y eventos si Gemini devolvió pocos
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
    f"{len(noticias)} noticias, {len(rumores)} rumores, {len(eventos)} eventos."
)
