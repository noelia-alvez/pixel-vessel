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
MESES_EN_LARGOS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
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
mes_es_actual = MESES_LARGOS[ahora.month - 1]
mes_en_actual = MESES_EN_LARGOS[ahora.month - 1]
anio_actual = ahora.year
dia_mes = f"{ahora.day} de {mes_es_actual}"

RAWG_KEY = os.environ.get("RAWG_API_KEY", "518340c3338e47c1a830558884f57453")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

TAGS_PROHIBIDOS = {"nsfw", "nudity", "sexual-content", "hentai", "erotic", "porn", "adult"}
STEAM_DESCRIPTORES_PROHIBIDOS = {3, 4}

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

# Consultas separadas por objetivo para evitar que un grupo tape al otro
CONSULTAS_JUEGOS_INDIES_GNEWS = [
    (
        "Calendario ES",
        f'("lanzamientos de la semana" OR "estrenos de la semana" OR "lanzamientos de {mes_es_actual}") videojuegos when:14d',
        "es-419", "UY", "UY:es-419"
    ),
    (
        "Indies ES",
        '("juego indie" OR "juegos indies" OR metroidvania OR roguelike) ("ya disponible" OR "se estrena" OR llega OR lanzamiento) videojuegos when:14d',
        "es-419", "UY", "UY:es-419"
    ),
    (
        "Calendario EN",
        f'("games out this week" OR "biggest game releases" OR "{mes_en_actual} {anio_actual} game releases") when:14d',
        "en-US", "US", "US:en"
    ),
    (
        "Indies EN",
        '("indie game" OR "indie games" OR metroidvania) ("out now" OR launches OR releases OR arrives) when:14d',
        "en-US", "US", "US:en"
    ),
]

CONSULTAS_DLCS_GNEWS = [
    (
        "DLCs y Expansiones ES",
        f'(DLC OR expansión OR "expansión gratuita" OR "actualización gratuita" OR "versión 1.0") (llega OR "se estrena" OR lanzamiento OR "{mes_es_actual}") videojuegos when:14d',
        "es-419", "UY", "UY:es-419"
    ),
    (
        "DLCs y Expansiones EN",
        f'(DLC OR expansion OR "free expansion" OR "free update" OR "1.0 launch") (releases OR arrives OR launches OR coming OR "{mes_en_actual}") game when:14d',
        "en-US", "US", "US:en"
    ),
]

CONSULTAS_EVENTOS_GNEWS = [
    (
        "Eventos Globales",
        '("The Game Awards" OR "Nintendo Direct" OR "State of Play" OR "Xbox Showcase" OR "Day of the Devs") (schedule OR "how to watch" OR livestream OR "start time") when:14d',
        "en-US", "US", "US:en"
    ),
    (
        "Showcases Indies y Latam",
        '("Latin American Games Showcase" OR "LAGS Awards" OR "Women-Led Games" OR "Wholesome Snack" OR "Wholesome Direct" OR "Indie World" OR "PC Gaming Show" OR "Devolver Direct" OR "Future Games Show") (schedule OR date OR "how to watch" OR stream) when:14d',
        "en-US", "US", "US:en"
    ),
    (
        "Eventos en Español",
        '("Game Awards" OR "Nintendo Direct" OR "State of Play" OR "Wholesome" OR "LAGS" OR "showcase") videojuegos (horarios OR "cómo ver" OR "dónde ver" OR transmisión) when:14d',
        "es-419", "UY", "UY:es-419"
    ),
]

EVENTOS_CONOCIDOS = [
    ("the-game-awards", "The Game Awards", ("the game awards", "game awards", "tga 202")),
    ("lags", "LAGS / Latin American Games Showcase", ("latin american games showcase", "lags awards", "lags 202")),
    ("women-led", "Women-Led Games Showcase", ("women-led games", "women led games")),
    ("wholesome", "Wholesome Snack / Direct", ("wholesome snack", "wholesome direct")),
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
    ("indie-live-expo", "INDIE Live Expo", ("indie live expo",)),
]

REGEX_EVENTO_REAL = re.compile(
    r"\b("
    r"the game awards|game awards|lags awards|latin american games showcase|"
    r"women[- ]led games|wholesome snack|wholesome direct|day of the devs|"
    r"nintendo direct|indie world|partner showcase|state of play|playstation showcase|"
    r"xbox games showcase|xbox partner preview|developer[_ ]direct|pc gaming show|"
    r"future games show|summer game fest|triple[- ]i(?: initiative)?|devolver direct|"
    r"gamescom|opening night live|tokyo game show|guerrilla collective|"
    r"indie live expo|mix showcase|uploadvr showcase|ign fan fest|"
    r"(?:indie|games?|gaming)\s+(?:showcase|direct|fest|awards)"
    r")\b",
    re.IGNORECASE,
)

REGEX_NO_ES_EVENTO = re.compile(
    r"\b("
    r"estar[áaíi]a?\s+en|aparecer[áaíi]a?\s+en|se\s+mostrar[áaíi]a?\s+en|se\s+anunciar[áaíi]a?\s+en|"
    r"confirmad[oa]s?\s+para|presentar[áa]\s+en|ausente\s+en|no\s+estar[áa]\s+en|llegar[áa]\s+a\s+los|"
    r"will\s+be\s+at|won['’]t\s+be\s+at|confirmed\s+for|appearing\s+at|teased\s+for|"
    r"revealed\s+at|shown\s+at|skipping|no[- ]show|rumor(?:ed|s)?\s+for|rumoured\s+for|"
    r"remake|secuela|sequel|gameplay\s+de|"
    r"nominaciones|nominations|nominees|lidera|leads|"
    r"tr[áa]iler\s+de|trailer\s+for|era\s+para|was\s+for|"
    r"bundle|humble\s+bundle|descuento|ofertas?|rebajas|gratis\s+en\s+epic|"
    r"rumor|rumour|filtraci[oó]n|filtrado|filtra|leak|leaked|insider|"
    r"an[áa]lisis|rese[ñn]a|review|opini[oó]n|gu[íi]a|guide|"
    r"parche|patch\s+notes|actualizaci[oó]n|temporada\s*\d|season\s*\d|"
    r"fortnite|warzone|call\s+of\s+duty|genshin|overwatch|valorant|diablo\s+iv|apex\s+legends|rocket\s+league|"
    r"pase\s+de\s+batalla|battle\s+pass|skins?|cosm[ée]ticos?"
    r")\b",
    re.IGNORECASE,
)

REGEX_MENCION_EN_EVENTO = re.compile(
    r"\b(?:en\s+(?:los\s+|el\s+|la\s+)?|para\s+(?:los\s+|el\s+|la\s+)?|at\s+(?:the\s+)?|for\s+(?:the\s+)?)"
    r"(?:the\s+game\s+awards|game\s+awards|nintendo\s+direct|state\s+of\s+play|"
    r"xbox\s+(?:games\s+)?showcase|summer\s+game\s+fest|gamescom|wholesome\s+(?:snack|direct)|"
    r"day\s+of\s+the\s+devs|pc\s+gaming\s+show|future\s+games\s+show)\b",
    re.IGNORECASE,
)

REGEX_GUIA_EMISION = re.compile(
    r"\b("
    r"horario|horarios|c[óo]mo\s+ver|d[óo]nde\s+ver|cu[áa]ndo\s+es|cu[áa]ndo\s+empieza|"
    r"transmisi[óo]n|en\s+vivo|en\s+directo|schedule|how\s+to\s+watch|where\s+to\s+watch|"
    r"start\s+time|livestream|airing|time\s+and\s+date"
    r")\b",
    re.IGNORECASE,
)

CLAVES_NOTA_JUEGO = (
    "out this week", "new games", "new releases", "releases this week", "releasing this week",
    "eshop", "ps store", "playstation store", "game pass", "lanzamientos", "estrenos de la semana",
    "ya disponible", "available now", "se estrena", "sale hoy", "launches", "release date",
    "arrives", "metroidvania", "roguelike", "indie"
)

CLAVES_NOTA_DLC = (
    "dlc", "expansión", "expansion", "free expansion", "free update",
    "actualización gratuita", "versión 1.0", "1.0 launch", "1.0 update", "major update"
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

REGEX_TAGS_VERSION = re.compile(
    r"\s*[\(\[]\s*(?:versi[oó]n\s*1\.0|version\s*1\.0|v?1\.0|full release|early access|"
    r"acceso anticipado|pc|ps5|ps4|switch(?:\s*2)?|xbox|console port|port)\s*[\)\]]",
    re.IGNORECASE,
)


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
        return "Fecha por confirmar"
    return f"{d.day} {MESES_ES[d.month - 1]}"


def clasificar_por_fecha_real(fecha_obj, max_dias=7):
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
    t = (texto_fecha or "").strip()
    if not t:
        return None, None

    d_iso = parsear_fecha_iso(t)
    if d_iso:
        return d_iso, formatear_fecha_corta(d_iso)

    def construir(dia, mes, anio=None):
        if not (mes and 1 <= mes <= 12 and 1 <= dia <= 31):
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
        p1, p2 = int(m_slash.group(1)), int(m_slash.group(2))
        anio_opt = int(m_slash.group(3)) if m_slash.group(3) else None
        cand_dm = construir(p1, p2, anio_opt)
        cand_md = construir(p2, p1, anio_opt)
        if cand_dm[0] and cand_md[0]:
            if abs((hoy_date - cand_md[0]).days) <= 10 < abs((hoy_date - cand_dm[0]).days):
                return cand_md
            return cand_dm
        return cand_dm if cand_dm[0] else cand_md

    return None, None


def extraer_fecha_evento_real(texto):
    t = texto or ""
    patron_meses_seguros = (
        r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre|"
        r"january|february|march|april|june|july|august|september|october|november|december|"
        r"jan|feb|apr|jun|jul|aug|sep|sept|oct|nov|dec|ene|abr|ago|dic"
    )
    candidatos = []
    for m in re.finditer(rf"\b(\d{{1,2}})\s*(?:de\s+)?({patron_meses_seguros})\.?\b", t, re.IGNORECASE):
        candidatos.append((int(m.group(1)), MESES_MAP.get(m.group(2).lower())))
    for m in re.finditer(rf"\b({patron_meses_seguros})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", t, re.IGNORECASE):
        candidatos.append((int(m.group(2)), MESES_MAP.get(m.group(1).lower())))
    for m in re.finditer(r"\b(May)\s+(\d{1,2})(?:st|nd|rd|th)?\b", t):
        candidatos.append((int(m.group(2)), 5))

    for dia, mes in candidatos:
        if not (mes and 1 <= dia <= 31):
            continue
        anio = hoy_date.year
        if mes == 1 and hoy_date.month == 12:
            anio += 1
        elif mes == 12 and hoy_date.month == 1:
            anio -= 1
        try:
            d_obj = datetime(anio, mes, dia).date()
        except ValueError:
            continue
        diff = (d_obj - hoy_date).days
        if -7 <= diff <= 45:
            return d_obj, formatear_fecha_corta(d_obj)
    return None, None


def normalizar_clave(titulo):
    return re.sub(r"\W+", "", (titulo or "").lower())


def clave_fusion_lanzamiento(titulo):
    base = REGEX_TAGS_VERSION.sub("", (titulo or "").strip()).strip()
    cl = normalizar_clave(base)
    return cl or normalizar_clave(titulo)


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
# 3. CAPA BASE: RAWG + STEAM + MEMORIA DE VENTANA (datos.json previo)
# =============================================================================
def consultar_rawg_plataforma(plat_nombre, plat_id, categoria, fecha_inicio, fecha_fin, limite=20, genre_id=None):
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
    for item in ((data.get("new_releases") or {}).get("items") or [])[:20]:
        appid = item.get("id")
        if appid:
            candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": False}
    for item in ((data.get("coming_soon") or {}).get("items") or [])[:20]:
        appid = item.get("id")
        if appid and appid not in candidatos:
            candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": False}
    for item in ((data.get("top_sellers") or {}).get("items") or [])[:14]:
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
            clave = clave_fusion_lanzamiento(titulo)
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
                "fecha_iso": fecha_steam.isoformat(),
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
        ("hoy", hoy_iso, hoy_iso, 15),
        ("semana", manana_iso, en_7_iso, 20),
        ("reciente", hace_7_iso, ayer_iso, 20),
        ("wish", en_8_iso, en_365_iso, 10),
    ]
    rangos_global = [
        ("hoy", hoy_iso, hoy_iso, 24),
        ("semana", manana_iso, en_7_iso, 32),
        ("reciente", hace_7_iso, ayer_iso, 32),
    ]
    rangos_indie = [
        ("hoy", hoy_iso, hoy_iso, 16),
        ("semana", manana_iso, en_7_iso, 28),
        ("reciente", hace_7_iso, ayer_iso, 28),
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
            clave = clave_fusion_lanzamiento(titulo)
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
                        "fecha_iso": fecha_real.isoformat(),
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


def cargar_lanzamientos_previos(lanzamientos_map, ruta="datos.json"):
    """
    Conserva lanzamientos editoriales/web verificados en corridas anteriores mientras
    su fecha real siga dentro de la ventana vigente (-7 a +7 días), recalculando su categoría.
    Evita que un estreno válido desaparezca al azar entre una corrida y otra.
    """
    if not os.path.exists(ruta):
        return
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            prev = json.load(f)
    except Exception as e:
        print(f"[Memoria] No se pudo leer {ruta} previo: {e}")
        return

    conservados = 0
    for idx, item in enumerate(prev.get("lanzamientos") or [], 1):
        if not isinstance(item, dict):
            continue
        titulo = (item.get("titulo") or "").strip()
        clave = clave_fusion_lanzamiento(titulo)
        if not titulo or not clave:
            continue

        fecha_obj = parsear_fecha_iso(item.get("fecha_iso"))
        if not fecha_obj:
            fecha_obj, _ = parsear_campo_fecha(item.get("fecha"))
        cat_real = clasificar_por_fecha_real(fecha_obj, max_dias=7)
        if not cat_real:
            continue

        resumen_prev = (item.get("resumen") or "").strip()
        es_generico = (
            not resumen_prev
            or resumen_prev.startswith("Estreno ")
            or resumen_prev.startswith("Metacritic ")
            or resumen_prev.startswith("Top ventas en Steam")
            or resumen_prev.startswith("Entre los más vendidos en Steam")
        )

        if clave in lanzamientos_map:
            ex = lanzamientos_map[clave]
            if ex.get("_resumen_generico") and not es_generico:
                ex["resumen"] = resumen_prev
                ex["_resumen_generico"] = False
            continue

        plats = normalizar_plataformas_lista(item.get("plataformas"))
        q = urllib.parse.quote_plus(titulo)
        lanzamientos_map[clave] = {
            "id": item.get("id") or f"prev-{cat_real}-{idx}",
            "titulo": titulo,
            "fecha": formatear_fecha_corta(fecha_obj),
            "fecha_iso": fecha_obj.isoformat(),
            "categoria": cat_real,
            "plataformas": plats,
            "genero": (item.get("genero") or "Videojuego").strip(),
            "indie": bool(item.get("indie", False)),
            "resumen": resumen_prev or f"Estreno destacado en {', '.join(plats)}.",
            "urlTienda": item.get("urlTienda") or f"https://store.steampowered.com/search/?term={q}",
            "urlVandal": item.get("urlVandal") or f"https://vandal.elespanol.com/buscar?q={q}",
            "urlTrailer": item.get("urlTrailer") or f"https://www.youtube.com/results?search_query={q}+official+trailer",
            "_score": 820,
            "_resumen_generico": es_generico,
        }
        conservados += 1

    print(f"[Memoria] {conservados} lanzamientos vigentes conservados desde {ruta} previo.")


# =============================================================================
# 4. CAPA RSS, PISTAS INTERCALADAS Y FILTRO ESTRICTO DE EVENTOS
# =============================================================================
def leer_un_rss(fuente, url, max_items=15, filtrar_vigencia=True):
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
        futuros = [ex.submit(leer_un_rss, fuente, url, 15, True) for fuente, url in RSS_FEEDS]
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


def intercalar_listas_unicas(listas):
    """Intercala listas en orden determinístico (round-robin) sin duplicar URL ni título."""
    out = []
    vistos_url = set()
    vistos_cl = set()
    max_len = max((len(x) for x in listas), default=0)
    for i in range(max_len):
        for lista in listas:
            if i < len(lista):
                it = lista[i]
                cl = normalizar_clave(limpiar_titulo_gnews(it["titulo"]))
                if it["url"] not in vistos_url and cl and cl not in vistos_cl:
                    vistos_url.add(it["url"])
                    vistos_cl.add(cl)
                    out.append(it)
    return out


def obtener_gnews_intercalado(lista_consultas, max_por_consulta=12):
    por_nombre = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futuros = {}
        for nombre, query, hl, gl, ceid in lista_consultas:
            url = (
                "https://news.google.com/rss/search?"
                f"q={urllib.parse.quote_plus(query)}&hl={hl}&gl={gl}&ceid={ceid}"
            )
            futuros[ex.submit(leer_un_rss, nombre, url, max_por_consulta, False)] = nombre
        for fut in as_completed(futuros):
            nombre, lista = fut.result()
            por_nombre[nombre] = lista

    listas_en_orden = [por_nombre.get(nombre, []) for nombre, *_ in lista_consultas]
    return intercalar_listas_unicas(listas_en_orden)


def obtener_pistas_separadas(rss_items):
    """
    Arma dos grupos balanceados y sin truncamientos aleatorios:
    - pistas_juegos: calendarios + indies (GNews intercalado + notas de estrenos de los 24 RSS).
    - pistas_dlcs: DLCs, expansiones gratuitas y salidas 1.0 (GNews intercalado + RSS).
    """
    gnews_juegos = obtener_gnews_intercalado(CONSULTAS_JUEGOS_INDIES_GNEWS, max_por_consulta=10)
    gnews_dlcs = obtener_gnews_intercalado(CONSULTAS_DLCS_GNEWS, max_por_consulta=12)

    rss_juegos = []
    rss_dlcs = []
    for it in rss_items:
        texto = (it["titulo"] + " " + it["resumen"]).lower()
        if any(k in texto for k in CLAVES_NOTA_DLC):
            rss_dlcs.append(it)
        if any(k in texto for k in CLAVES_NOTA_JUEGO):
            rss_juegos.append(it)

    pistas_juegos = intercalar_listas_unicas([gnews_juegos[:28], rss_juegos[:20]])[:40]
    pistas_dlcs = intercalar_listas_unicas([gnews_dlcs[:20], rss_dlcs[:16]])[:32]
    pistas_mix = intercalar_listas_unicas([pistas_juegos, pistas_dlcs])[:48]

    print(
        f"[Pistas] {len(pistas_juegos)} juegos/indies + {len(pistas_dlcs)} DLCs/1.0 "
        f"(GNews + 24 RSS balanceados)."
    )
    return pistas_juegos, pistas_dlcs, pistas_mix


def detectar_familia_evento(texto):
    tl = (texto or "").lower()
    for slug, nombre_limpio, claves in EVENTOS_CONOCIDOS:
        if any(c in tl for c in claves):
            return slug, nombre_limpio
    return None, None


def es_candidato_evento_valido(titulo, resumen=""):
    tit = limpiar_titulo_gnews(titulo or "")
    if not tit:
        return False
    if REGEX_NO_ES_EVENTO.search(tit):
        return False
    if not REGEX_EVENTO_REAL.search(tit):
        return False

    tiene_guia_emision = bool(REGEX_GUIA_EMISION.search(f"{tit} {resumen}"))
    if REGEX_MENCION_EN_EVENTO.search(tit) and not tiene_guia_emision:
        return False

    slug, _ = detectar_familia_evento(tit)
    if not slug and not tiene_guia_emision:
        return False
    return True


def es_evento_limpio_post(ev):
    tit = (ev.get("titulo") or "").strip()
    if not tit or len(tit) > 100:
        return False
    if REGEX_NO_ES_EVENTO.search(tit):
        return False
    if REGEX_MENCION_EN_EVENTO.search(tit) and not REGEX_GUIA_EMISION.search(tit):
        return False
    return True


def obtener_candidatos_eventos_gnews(rss_items):
    gnews_ev = obtener_gnews_intercalado(CONSULTAS_EVENTOS_GNEWS, max_por_consulta=10)
    resultados = []
    vistos_url = set()

    for it in gnews_ev:
        if it["url"] not in vistos_url and es_candidato_evento_valido(it["titulo"], it["resumen"]):
            vistos_url.add(it["url"])
            resultados.append(it)

    for it in rss_items:
        if it["url"] not in vistos_url and es_candidato_evento_valido(it["titulo"], it["resumen"]):
            vistos_url.add(it["url"])
            resultados.append(it)

    print(f"[Eventos RSS/GNews] {len(resultados)} candidatos limpios de showcases/galas.")
    return resultados


def respaldo_eventos_sin_ia(candidatos_eventos):
    eventos = []
    familias_vistas = set()
    vistos_claves = set()
    vistos_tokens = []

    for it in candidatos_eventos:
        titulo_base = limpiar_titulo_gnews(it["titulo"])
        resumen_base = it.get("resumen", "")
        if not es_candidato_evento_valido(titulo_base, resumen_base):
            continue

        slug, nombre_evento = detectar_familia_evento(titulo_base)
        if slug:
            if slug in familias_vistas:
                continue
            familias_vistas.add(slug)
            titulo_limpio = nombre_evento
        else:
            if es_duplicado_por_similitud(titulo_base, vistos_claves, vistos_tokens):
                continue
            titulo_limpio = titulo_base

        _, fecha_real_corta = extraer_fecha_evento_real(f"{titulo_base} {resumen_base}")
        fecha_ev = fecha_real_corta if fecha_real_corta else "Fecha por confirmar"

        resumen_ev = f"{titulo_base} (vía {it['fuente']})." if it.get("fuente") else titulo_base
        eventos.append({
            "id": f"ev-{len(eventos) + 1}",
            "titulo": titulo_limpio,
            "fecha": fecha_ev,
            "resumen": resumen_ev[:220],
            "url": it["url"],
        })
        if len(eventos) >= 6:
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
# 5. GEMINI SEARCH DIVIDIDO EN 2 LLAMADAS ENFOCADAS (JUEGOS/INDIES vs DLCS/EVENTOS)
# =============================================================================
def obtener_modelos_gemini(preferido=None):
    env_models = os.environ.get("GEMINI_MODELS", "").strip()
    if env_models:
        base = [m.strip() for m in env_models.split(",") if m.strip()]
    else:
        base = [
            "gemini-3.8-flash",
            "gemini-3.6-flash",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash",
        ]
    if preferido:
        return [preferido] + [m for m in base if m != preferido]
    return base


def ejecutar_gemini_search(prompt, etiqueta, modelo_preferido=None):
    if not GEMINI_KEY:
        return None, None
    client = genai.Client(api_key=GEMINI_KEY)
    for modelo in obtener_modelos_gemini(preferido=modelo_preferido):
        try:
            print(f"[{etiqueta}] Probando '{modelo}' con Google Search...")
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
                raise ValueError("Respuesta vacía")
            data = extraer_json_robusto(texto)
            print(f"[{etiqueta}] Éxito con '{modelo}'.")
            return data, modelo
        except Exception as e:
            print(f"[{etiqueta}] '{modelo}' omitido: {str(e)[:220]}")
            time.sleep(2)
    return None, None


def buscar_juegos_e_indies_web(pistas_juegos, modelo_preferido=None):
    """Search 1A: enfocado 100% en lanzamientos de juegos completos e indies (últimos 7d + hoy + próximos 7d)."""
    bloque_pistas = "\n".join([
        f"- ({p['fuente']}) {limpiar_titulo_gnews(p['titulo'])} | {p['resumen'][:120]}"
        for p in pistas_juegos[:30]
    ]) or "Sin pistas previas."

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), fecha ISO {hoy_iso}, zona horaria Uruguay (UTC-3).
Ventana exacta: desde {hace_7_date.strftime('%Y-%m-%d')} hasta {en_7_date.strftime('%Y-%m-%d')}.

USÁ GOOGLE SEARCH ACTIVAMENTE para recopilar TODOS los lanzamientos relevantes de JUEGOS COMPLETOS (AAA, AA e INDIES destacados) en esa ventana exacta de 15 días:
1. Juegos AAA y AA que salieron en los ÚLTIMOS 7 DÍAS ({hace_7_date.strftime('%Y-%m-%d')} a ayer), HOY ({hoy_iso}) o salen en los PRÓXIMOS 7 DÍAS (hasta {en_7_date.strftime('%Y-%m-%d')}) en PC, PS5, Nintendo Switch / Switch 2 y Xbox.
2. Hacé una búsqueda específica de JUEGOS INDIES destacados lanzados en los ÚLTIMOS 7 DÍAS ({hace_7_date.strftime('%Y-%m-%d')} a ayer) y de los que salen esta semana (metroidvanias, roguelikes, cozy, RPGs, puzles, terror, plataformas, acción) consultando medios de videojuegos e indies en inglés y español.

PISTAS RECIENTES DE CALENDARIOS E INDIES (verificá fechas reales con Google Search y completá lo que falte):
{bloque_pistas}

Devolvé ÚNICAMENTE un bloque JSON válido (sin texto antes ni después) con esta estructura:
{{
  "lanzamientos_web": [
    {{
      "titulo": "Nombre exacto del juego",
      "fecha_iso": "YYYY-MM-DD (fecha real de lanzamiento verificada en Google Search)",
      "fecha": "DD mes (ej: '3 dic', '10 dic')",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género en español",
      "indie": true,
      "resumen": "Descripción clara en español (máximo 15 palabras)",
      "urlTienda": "URL oficial de Steam/web si la encontraste, o vacío ''"
    }}
  ]
}}

REGLAS CRÍTICAS:
- Incluí todos los estrenos relevantes reales de la ventana {hace_7_date.strftime('%Y-%m-%d')} a {en_7_date.strftime('%Y-%m-%d')} (apuntá a 25–35 juegos, con al menos 12 indies destacados repartidos entre últimos 7 días, hoy y próximos 7 días).
- Verificá cada fecha real con Google Search; no uses fechas de noticias ni pongas juegos de otros meses.
"""
    return ejecutar_gemini_search(prompt, "Gemini Search Juegos/Indies", modelo_preferido)


def buscar_dlcs_eventos_aniversarios_web(pistas_dlcs, candidatos_eventos, modelo_preferido=None):
    """Search 1B: enfocado 100% en DLCs, expansiones gratuitas, salidas 1.0, Eventos (UY) y Aniversarios."""
    bloque_dlcs = "\n".join([
        f"- ({p['fuente']}) {limpiar_titulo_gnews(p['titulo'])} | {p['resumen'][:130]}"
        for p in pistas_dlcs[:24]
    ]) or "Sin pistas previas."

    bloque_ev = "\n".join([
        f"- ({e['fuente']}) {limpiar_titulo_gnews(e['titulo'])} | {e['url']}"
        for e in candidatos_eventos[:12]
    ]) or "Sin pistas previas."

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), fecha ISO {hoy_iso}, zona horaria Uruguay (UTC-3).
Ventana exacta de lanzamientos: desde {hace_7_date.strftime('%Y-%m-%d')} hasta {en_7_date.strftime('%Y-%m-%d')}.

USÁ GOOGLE SEARCH ACTIVAMENTE para verificar estas 3 cosas:
1. TODOS los **DLCs, expansiones gratuitas o pagas, actualizaciones mayores de contenido y salidas versión 1.0** de videojuegos que se lancen entre {hace_7_date.strftime('%Y-%m-%d')} y {en_7_date.strftime('%Y-%m-%d')} en PC, PS5, Switch / Switch 2 y Xbox.
2. Eventos, showcases, transmisiones y galas OFICIALES de videojuegos de esta semana o los próximos 10 días con su fecha real y horario convertido a Uruguay (UTC-3; en diciembre PT + 5h = UY, ET + 2h = UY, CET - 4h = UY).
   * REGLA ESTRICTA DE EVENTOS: incluí ÚNICAMENTE galas, showcases, ferias o presentaciones oficiales (ej: The Game Awards, Wholesome Snack/Direct, Day of the Devs, LAGS, Women-Led Games, Nintendo Direct, State of Play, etc.). NUNCA incluyas noticias sobre juegos concretos que aparecerían en el evento (como "Juego X estará en los Game Awards"), ni bundles, ni eventos in-game.
3. Entre 4 y 6 aniversarios/efemérides reales de videojuegos ocurridos exactamente un {dia_mes}.

PISTAS DE DLCS, EXPANSIONES Y VERSIONES 1.0 EN MEDIOS:
{bloque_dlcs}

PISTAS DE EVENTOS DETECTADAS EN RSS:
{bloque_ev}

Devolvé ÚNICAMENTE un bloque JSON válido (sin texto antes ni después) con esta estructura:
{{
  "dlcs_y_expansiones": [
    {{
      "titulo": "Juego Base — Nombre del DLC o Expansión (o 'Juego (Versión 1.0)')",
      "fecha_iso": "YYYY-MM-DD (fecha real verificada en Google Search)",
      "fecha": "DD mes (ej: '11 dic')",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género en español indicando 'DLC', 'Expansión gratis' o 'v1.0'",
      "indie": true,
      "resumen": "Descripción clara en español (máximo 15 palabras)",
      "urlTienda": "URL oficial si la encontraste, o vacío ''"
    }}
  ],
  "eventos": [
    {{
      "titulo": "Nombre oficial del evento o showcase",
      "fecha": "DD mes · HH:MM hs (UY) si tiene horario confirmado, o 'DD mes'",
      "resumen": "Qué presenta y dónde verlo",
      "url": "URL oficial o de la guía de horarios"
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
- Verificá cada fecha con Google Search: NO uses fechas de publicación de noticias como fecha de lanzamiento ni pongas DLCs de otros meses.
"""
    return ejecutar_gemini_search(prompt, "Gemini Search DLCs/Eventos", modelo_preferido)


# =============================================================================
# 6. FUSIÓN SEGURA DE LANZAMIENTOS WEB / EDITORIALES + RAWG + STEAM
# =============================================================================
def fusionar_lanzamientos_web(lanzamientos_map, lanzamientos_extra, origen="web", score_base=950):
    agregados = 0
    enriquecidos = 0
    descartados = []

    for idx, item in enumerate(lanzamientos_extra or [], 1):
        if not isinstance(item, dict):
            continue
        titulo = (item.get("titulo") or "").strip()
        clave = clave_fusion_lanzamiento(titulo)
        if not titulo or not clave:
            continue

        fecha_obj = parsear_fecha_iso(item.get("fecha_iso"))
        fecha_corta = formatear_fecha_corta(fecha_obj) if fecha_obj else None
        if not fecha_obj:
            fecha_obj, fecha_corta = parsear_campo_fecha(item.get("fecha"))

        if fecha_obj:
            cat_real = clasificar_por_fecha_real(fecha_obj, max_dias=8)
            if not cat_real:
                descartados.append(f"{titulo} ({fecha_obj})")
                continue
            fecha_final = fecha_corta
        else:
            cat_sug = (item.get("categoria") or "").strip().lower()
            cat_real = cat_sug if cat_sug in ("hoy", "semana", "reciente") else "semana"
            fecha_cruda = (item.get("fecha") or "").strip()
            fecha_final = fecha_cruda if fecha_cruda and len(fecha_cruda) <= 22 else "Fecha por confirmar"

        plats = normalizar_plataformas_lista(item.get("plataformas"))
        indie = bool(item.get("indie", False))
        resumen = (item.get("resumen") or "").strip()
        genero = (item.get("genero") or ("Indie" if indie else "Videojuego")).strip()
        url_tienda = (item.get("urlTienda") or "").strip()
        if url_tienda and not re.match(r"^https?://", url_tienda, re.IGNORECASE):
            url_tienda = ""

        if clave in lanzamientos_map:
            existente = lanzamientos_map[clave]
            if len(titulo) > len(existente["titulo"]) and REGEX_TAGS_VERSION.search(titulo):
                existente["titulo"] = titulo
            for p in plats:
                if p not in existente["plataformas"]:
                    existente["plataformas"].append(p)
            if indie:
                existente["indie"] = True
            if resumen and (existente.get("_resumen_generico") or origen.startswith("web")):
                existente["resumen"] = resumen
                existente["_resumen_generico"] = False
            if fecha_obj and origen.startswith("web"):
                existente["fecha"] = fecha_final
                existente["fecha_iso"] = fecha_obj.isoformat()
                existente["categoria"] = cat_real
            if genero and genero.lower() != "videojuego" and ("dlc" in genero.lower() or "1.0" in genero.lower() or "expansión" in genero.lower()):
                existente["genero"] = genero
            if url_tienda and "search/?" in (existente.get("urlTienda") or ""):
                existente["urlTienda"] = url_tienda
            existente["_score"] = max(existente.get("_score", 0), score_base)
            enriquecidos += 1
        else:
            q = urllib.parse.quote_plus(titulo)
            lanzamientos_map[clave] = {
                "id": f"{origen}-{cat_real}-{idx}",
                "titulo": titulo,
                "fecha": fecha_final,
                "fecha_iso": fecha_obj.isoformat() if fecha_obj else "",
                "categoria": cat_real,
                "plataformas": plats,
                "genero": genero,
                "indie": indie,
                "resumen": resumen or f"Estreno destacado en {', '.join(plats)}.",
                "urlTienda": url_tienda or f"https://store.steampowered.com/search/?term={q}",
                "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                "_score": score_base,
                "_resumen_generico": not bool(resumen),
            }
            agregados += 1

    print(
        f"[Fusión {origen}] +{agregados} nuevos, {enriquecidos} enriquecidos, "
        f"{len(descartados)} fuera de ventana."
    )
    if descartados:
        print(f"  -> Descartados ({origen}): {', '.join(descartados[:8])}")


# =============================================================================
# 7. GEMINI PASO 2 (JSON ESTRICTO): NOTICIAS, RUMORES, RESÚMENES Y RESCATE RSS
# =============================================================================
def curar_rss_y_resumenes_con_gemini(lanzamientos_map, rss_items, pistas_mix, modelo_previo=None):
    if not GEMINI_KEY:
        return None, None

    client = genai.Client(api_key=GEMINI_KEY)

    todos_actuales = list(lanzamientos_map.values())
    juegos_a_mejorar = [g for g in todos_actuales if g.get("_resumen_generico")][:40]
    lista_juegos_mejorar = "\n".join([
        f"- {g['id']}: {g['titulo']} ({g['genero']} | {', '.join(g['plataformas'])})"
        for g in juegos_a_mejorar
    ]) or "Ninguno."

    ya_detectados = ", ".join([g["titulo"] for g in todos_actuales[:90]]) or "Ninguno."

    bloque_pistas_lan = "\n".join([
        f"- ({p['fuente']} | {p.get('pub', '')}) {limpiar_titulo_gnews(p['titulo'])} | {p['resumen'][:145]}"
        for p in pistas_mix[:36]
    ]) or "Sin notas adicionales."

    rumores_rss = [n for n in rss_items if es_texto_rumor(n["titulo"] + " " + n["resumen"])][:12]
    normales_rss = [n for n in rss_items if n not in rumores_rss][:56]
    seleccion_rss = rumores_rss + normales_rss

    lista_rss = "\n".join([
        f"- [{i}] ({n['fuente']}) {n['titulo']} | {n['resumen'][:160]} | URL: {n['url']}"
        for i, n in enumerate(seleccion_rss)
    ])

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}), fecha ISO {hoy_iso}, Uruguay (UTC-3).
Ventana de lanzamientos: desde {hace_7_date.strftime('%Y-%m-%d')} hasta {en_7_date.strftime('%Y-%m-%d')}.
Actuá como editor jefe de videojuegos en español para Pixel Vessel.
Con los datos de abajo, devolvé ÚNICAMENTE un JSON válido con esta estructura:

{{
  "resumenes_juegos": {{
    "id_del_juego": "Descripción breve y clara en español (máximo 14 palabras)"
  }},
  "lanzamientos_rescate": [
    {{
      "titulo": "Nombre exacto del juego, indie, DLC o expansión que falte en YA DETECTADOS",
      "fecha_iso": "YYYY-MM-DD si la fecha figura explícita en el texto; si no, ''",
      "fecha": "DD mes si figura explícita; si no, 'Fecha por confirmar'",
      "categoria": "hoy | semana | reciente",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género en español (indicar DLC, Expansión o v1.0 si aplica)",
      "indie": true,
      "resumen": "Descripción clara en español (máximo 15 palabras)"
    }}
  ],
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
- "lanzamientos_rescate": revisá NOTAS DE ESTRENOS, INDIES Y DLCS + TITULARES RSS y rescatá cualquier lanzamiento relevante, juego indie, DLC, expansión gratuita o versión 1.0 dentro de {hace_7_date.strftime('%Y-%m-%d')} a {en_7_date.strftime('%Y-%m-%d')} que NO esté ya en YA DETECTADOS. Nunca uses la fecha de publicación del artículo como fecha de estreno si el texto indica otro día o no indica el día.
- "noticias": seleccioná entre 20 y 24 noticias confirmadas relevantes y variadas de TITULARES RSS (traducí al español las de inglés, conservá la URL exacta, descartá notas repetidas sobre el mismo anuncio e incluí al menos 6 indies).
- "rumores": separá entre 4 y 8 rumores, filtraciones o reportes de insiders de TITULARES RSS, aclarando siempre que no están confirmados.
- "resumenes_juegos": redactá en español una descripción breve (máximo 14 palabras) para los juegos que conozcas de JUEGOS A MEJORAR.

YA DETECTADOS (no repetir):
{ya_detectados}

JUEGOS A MEJORAR:
{lista_juegos_mejorar}

NOTAS DE ESTRENOS, INDIES Y DLCS:
{bloque_pistas_lan}

TITULARES RSS:
{lista_rss}
"""

    for modelo in obtener_modelos_gemini(preferido=modelo_previo):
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
            print(f"[Gemini RSS] '{modelo}' omitido: {str(e)[:220]}")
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


def limpiar_eventos(items):
    out = []
    familias_vistas = set()
    vistos_claves = set()
    vistos_tokens = []

    for it in (items or []):
        if not isinstance(it, dict):
            continue
        if not es_evento_limpio_post(it):
            print(f"[Eventos] Descartada nota no-evento: {it.get('titulo', '')[:80]}")
            continue
        tit = (it.get("titulo") or "").strip()
        fam, _ = detectar_familia_evento(tit)
        if fam:
            if fam in familias_vistas:
                continue
            familias_vistas.add(fam)
        elif es_duplicado_por_similitud(tit, vistos_claves, vistos_tokens):
            continue

        url = (it.get("url") or "").strip()
        if url and not re.match(r"^https?://", url, re.IGNORECASE):
            url = ""
        out.append({
            "id": f"ev-{len(out) + 1}",
            "titulo": tit,
            "fecha": (it.get("fecha") or "Fecha por confirmar").strip(),
            "resumen": (it.get("resumen") or "").strip(),
            "url": url,
        })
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
cargar_lanzamientos_previos(lanzamientos_map, "datos.json")
rss_items = obtener_rss_noticias()
pistas_juegos, pistas_dlcs, pistas_mix = obtener_pistas_separadas(rss_items)
candidatos_eventos = obtener_candidatos_eventos_gnews(rss_items)

# Paso 1A: Search enfocado en juegos completos e indies (últimos 7d + hoy + próximos 7d)
web_juegos, modelo_1a = buscar_juegos_e_indies_web(pistas_juegos)
if web_juegos:
    fusionar_lanzamientos_web(
        lanzamientos_map, web_juegos.get("lanzamientos_web"), origen="web-juego", score_base=950
    )

time.sleep(1.5)

# Paso 1B: Search enfocado en DLCs, expansiones, versiones 1.0, Eventos (UY) y Aniversarios
web_dlcs_ev, modelo_1b = buscar_dlcs_eventos_aniversarios_web(
    pistas_dlcs, candidatos_eventos, modelo_preferido=modelo_1a
)
if web_dlcs_ev:
    fusionar_lanzamientos_web(
        lanzamientos_map, web_dlcs_ev.get("dlcs_y_expansiones"), origen="web-dlc", score_base=960
    )
    eventos = limpiar_eventos(web_dlcs_ev.get("eventos"))
    aniversarios = limpiar_aniversarios(web_dlcs_ev.get("aniversarios"))
else:
    eventos = respaldo_eventos_sin_ia(candidatos_eventos)
    aniversarios = []

for idx, g in enumerate(lanzamientos_map.values(), 1):
    if not g.get("id"):
        g["id"] = f"lan-{g['categoria']}-{idx}"

time.sleep(1.5)

# Paso 2: Curación RSS (noticias, rumores, resúmenes en español y rescate final)
modelo_ganador = modelo_1b or modelo_1a
curado_rss, modelo_rss = curar_rss_y_resumenes_con_gemini(
    lanzamientos_map, rss_items, pistas_mix, modelo_previo=modelo_ganador
)
if curado_rss:
    resumenes_map = curado_rss.get("resumenes_juegos") or {}
    for g in lanzamientos_map.values():
        if g["id"] in resumenes_map and resumenes_map[g["id"]]:
            g["resumen"] = str(resumenes_map[g["id"]]).strip()
            g["_resumen_generico"] = False

    fusionar_lanzamientos_web(
        lanzamientos_map, curado_rss.get("lanzamientos_rescate"), origen="rss", score_base=750
    )
    noticias = limpiar_lista_editorial(curado_rss.get("noticias"), "not")
    rumores = limpiar_lista_editorial(curado_rss.get("rumores"), "rum")
else:
    noticias, rumores = respaldo_sin_ia(rss_items)

orden_cat = {"hoy": 0, "semana": 1, "reciente": 2}
lanzamientos = sorted(
    lanzamientos_map.values(),
    key=lambda x: (orden_cat.get(x.get("categoria"), 9), -x.get("_score", 0))
)
for idx, g in enumerate(lanzamientos, 1):
    g.pop("_score", None)
    g.pop("_resumen_generico", None)
    if not g.get("id"):
        g["id"] = f"lan-{g['categoria']}-{idx}"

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

if len(eventos) < 2 and candidatos_eventos:
    ev_fb = respaldo_eventos_sin_ia(candidatos_eventos)
    familias_ya = {detectar_familia_evento(e.get("titulo", ""))[0] for e in eventos}
    titulos_ya = {normalizar_clave(e.get("titulo", ""))[:24] for e in eventos}
    for ev in ev_fb:
        if not es_evento_limpio_post(ev):
            continue
        fam, _ = detectar_familia_evento(ev["titulo"])
        cl = normalizar_clave(ev["titulo"])[:24]
        if (fam and fam in familias_ya) or cl in titulos_ya:
            continue
        ev["id"] = f"ev-fb-{len(eventos) + 1}"
        eventos.append(ev)
        if fam:
            familias_ya.add(fam)
        titulos_ya.add(cl)
        if len(eventos) >= 6:
            break

modelos_search = [m for m in (modelo_1a, modelo_1b) if m]
modelo_search_txt = modelos_search[0] if modelos_search else None
partes_modelo = ["RAWG", "Steam", "RSS"]
if modelo_search_txt:
    partes_modelo.append(f"Search({modelo_search_txt})")
if modelo_rss and modelo_rss != modelo_search_txt:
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
