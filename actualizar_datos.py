import os
import json
import re
import time
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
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

fecha_str = ahora.strftime("%d/%m/%Y")
dia_mes = f"{ahora.day} de {MESES_LARGOS[ahora.month - 1]}"
RAWG_KEY = os.environ.get("RAWG_API_KEY", "518340c3338e47c1a830558884f57453")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")

TAGS_PROHIBIDOS = {"nsfw", "nudity", "sexual-content", "hentai", "erotic", "porn", "adult"}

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

# 25 medios confiables (español + industria global + consolas + indies)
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

MEDIOS_CONSOLAS = {"Push Square", "Nintendo Life", "Pure Xbox"}
CLAVES_REPASO_ESTRENOS = (
    "out this week", "new games", "eshop", "ps store", "playstation store",
    "game pass", "coming to", "releases", "releasing this week", "new releases"
)

PALABRAS_RUMOR = (
    "rumor", "rumour", "filtrac", "filtra", "leak", "leaked", "leaker",
    "supuesto", "supuesta", "insider", "reportedly", "datamine", "datamining",
    "especulac", "speculation", "unannounced", "sin anunciar", "podría anunciarse",
    "podria anunciarse", "podría llegar", "podria llegar", "hints at",
    "pista sobre", "clasificado por", "rated for", "age rating", "se habría filtrado"
)


def http_get(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
            )
        }
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def formatear_fecha_corta(iso_date):
    if not iso_date:
        return "TBA"
    try:
        d = datetime.strptime(iso_date[:10], "%Y-%m-%d")
        return f"{d.day} {MESES_ES[d.month - 1]}"
    except Exception:
        return iso_date


def normalizar_clave(titulo):
    return re.sub(r"\W+", "", (titulo or "").lower())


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
    if plat_forzada and plat_forzada not in nombres:
        nombres.insert(0, plat_forzada)
    return nombres or [plat_forzada or "PC"]


def es_limpio_nsfw(item):
    tags = item.get("tags") or []
    return not any((t.get("slug") or "").lower() in TAGS_PROHIBIDOS for t in tags)


def consultar_rawg_plataforma(plat_nombre, plat_id, categoria, fecha_inicio, fecha_fin, limite=6):
    url = (
        f"https://api.rawg.io/api/games?key={RAWG_KEY}"
        f"&platforms={plat_id}&dates={fecha_inicio},{fecha_fin}"
        f"&ordering=-added&page_size={limite + 6}"
    )
    try:
        data = json.loads(http_get(url, timeout=14))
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
            http_get(f"https://store.steampowered.com/api/appdetails?appids={appid}&l=english", timeout=8)
        )
        bloque = det_raw.get(str(appid)) or {}
        if bloque.get("success"):
            return bloque.get("data") or {}
    except Exception:
        pass
    return None


def sumar_estrenos_steam(lanzamientos_map):
    """Suma estrenos destacados y más vendidos recientes desde Steam."""
    try:
        data = json.loads(
            http_get("https://store.steampowered.com/api/featuredcategories/?cc=uy&l=english", timeout=12)
        )
    except Exception as e:
        print(f"[Steam] No se pudo consultar featuredcategories: {e}")
        return

    candidatos = {}
    for item in ((data.get("new_releases") or {}).get("items") or [])[:10]:
        appid = item.get("id")
        if appid:
            candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": False}
    for item in ((data.get("top_sellers") or {}).get("items") or [])[:10]:
        appid = item.get("id")
        if appid:
            if appid in candidatos:
                candidatos[appid]["top_seller"] = True
            else:
                candidatos[appid] = {"name": (item.get("name") or "").strip(), "top_seller": True}

    agregados = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futuros = {ex.submit(consultar_detalle_steam, aid): (aid, meta) for aid, meta in candidatos.items()}
        for fut in as_completed(futuros):
            appid, meta = futuros[fut]
            info = fut.result()
            if not info:
                continue
            titulo = (info.get("name") or meta["name"]).strip()
            clave = normalizar_clave(titulo)
            if not clave:
                continue

            fecha_steam = parsear_fecha_steam((info.get("release_date") or {}).get("date", ""))
            if not fecha_steam:
                continue
            diff = (hoy_date - fecha_steam).days
            if diff == 0:
                cat = "hoy"
            elif 1 <= diff <= 7:
                cat = "reciente"
            elif -7 <= diff <= -1:
                cat = "semana"
            else:
                continue

            if clave in lanzamientos_map:
                if "PC" not in lanzamientos_map[clave]["plataformas"]:
                    lanzamientos_map[clave]["plataformas"].append("PC")
                lanzamientos_map[clave]["urlTienda"] = f"https://store.steampowered.com/app/{appid}/"
                if meta["top_seller"] and "Más vendido" not in lanzamientos_map[clave]["resumen"]:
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
                "_score": 500 if meta["top_seller"] else 200,
            }
            agregados += 1

    print(f"[Steam] {agregados} estrenos/top ventas recientes sumados.")


def construir_lanzamientos():
    hoy_iso = ahora.strftime("%Y-%m-%d")
    ayer_iso = (ahora - timedelta(days=1)).strftime("%Y-%m-%d")
    hace_7_iso = (ahora - timedelta(days=7)).strftime("%Y-%m-%d")
    manana_iso = (ahora + timedelta(days=1)).strftime("%Y-%m-%d")
    en_7_iso = (ahora + timedelta(days=7)).strftime("%Y-%m-%d")
    en_8_iso = (ahora + timedelta(days=8)).strftime("%Y-%m-%d")
    en_365_iso = (ahora + timedelta(days=365)).strftime("%Y-%m-%d")

    rangos = [
        ("hoy", hoy_iso, hoy_iso, 6),
        ("semana", manana_iso, en_7_iso, 6),
        ("reciente", hace_7_iso, ayer_iso, 6),
        ("wish", en_8_iso, en_365_iso, 6),
    ]

    # Consultas separadas por plataforma en paralelo (4 consolas x 4 rangos)
    tareas = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for plat_nombre, plat_id in PLATAFORMAS_RAWG:
            for cat, ini, fin, lim in rangos:
                tareas.append(
                    ex.submit(consultar_rawg_plataforma, plat_nombre, plat_id, cat, ini, fin, lim)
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
            indie = any((x.get("slug") == "indie") for x in (g.get("genres") or []))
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
                if clave in lanzamientos_map:
                    for p in plats:
                        if p not in lanzamientos_map[clave]["plataformas"]:
                            lanzamientos_map[clave]["plataformas"].append(p)
                    lanzamientos_map[clave]["_score"] = max(lanzamientos_map[clave]["_score"], score)
                else:
                    meta = g.get("metacritic")
                    meta_txt = f"Metacritic {meta} · " if meta else ""
                    lanzamientos_map[clave] = {
                        "titulo": titulo,
                        "fecha": formatear_fecha_corta(g.get("released")),
                        "categoria": cat,
                        "plataformas": plats,
                        "genero": " / ".join(generos[:2]) if generos else "Videojuego",
                        "indie": indie,
                        "resumen": f"{meta_txt}Estreno {'indie ' if indie else ''}en {', '.join(plats)}.",
                        "urlTienda": f"https://store.steampowered.com/search/?term={q}",
                        "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
                        "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
                        "_score": score,
                    }

    # Sumar estrenos y top ventas recientes de Steam
    sumar_estrenos_steam(lanzamientos_map)

    # Ordenar cada categoría por relevancia (_score) y asignar IDs limpios
    orden_cat = {"hoy": 0, "semana": 1, "reciente": 2}
    lanzamientos_ordenados = sorted(
        lanzamientos_map.values(),
        key=lambda x: (orden_cat.get(x["categoria"], 9), -x.get("_score", 0))
    )
    lanzamientos = []
    for idx, item in enumerate(lanzamientos_ordenados, 1):
        item.pop("_score", None)
        item["id"] = item.get("id") or f"lan-{item['categoria']}-{idx}"
        lanzamientos.append(item)

    # Ordenar wishlisteados por popularidad (manteniendo representación de las 4 plataformas)
    wish_ordenados = sorted(wish_map.values(), key=lambda x: -x.get("_score", 0))[:20]
    wishlisteados = []
    for idx, w in enumerate(wish_ordenados, 1):
        plats_w = w.pop("_plats", ["PC"])
        w.pop("_score", None)
        w["id"] = f"wish-{idx}"
        w["plataforma"] = " · ".join(plats_w)
        wishlisteados.append(w)

    print(
        f"[Lanzamientos] {len(lanzamientos)} estrenos (por consola + Steam) "
        f"y {len(wishlisteados)} wishlisteados."
    )
    return lanzamientos, wishlisteados


def limpiar_html(texto):
    t = html.unescape(texto or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def leer_un_rss(fuente, url):
    lista_f = []
    try:
        xml_txt = http_get(url, timeout=10)
        root = ET.fromstring(xml_txt)
        nodos = [el for el in root.iter() if el.tag.split("}")[-1] in ("item", "entry")]
        for nodo in nodos:
            if len(lista_f) >= 8:
                break
            titulo = ""
            link = ""
            desc = ""
            for child in nodo:
                tag = child.tag.split("}")[-1]
                if tag == "title" and not titulo:
                    titulo = limpiar_html(child.text)
                elif tag == "link" and not link:
                    link = (child.attrib.get("href") or child.text or "").strip()
                elif tag in ("description", "summary") and not desc:
                    desc = limpiar_html(child.text)[:240]
            if titulo and link:
                lista_f.append({
                    "titulo": titulo,
                    "resumen": desc or "Noticia reciente de la industria.",
                    "fuente": fuente,
                    "url": link,
                })
    except Exception as e:
        print(f"[RSS] Omitido {fuente}: {str(e)[:90]}")
    return fuente, lista_f


def obtener_rss_noticias():
    """Lee todos los feeds RSS en paralelo y los intercala para variedad máxima."""
    resultados_por_fuente = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        futuros = [ex.submit(leer_un_rss, fuente, url) for fuente, url in RSS_FEEDS]
        for fut in as_completed(futuros):
            fuente, lista_f = fut.result()
            if lista_f:
                resultados_por_fuente[fuente] = lista_f

    # Mantener orden base de RSS_FEEDS e intercalar (round-robin)
    listas_ordenadas = [resultados_por_fuente[f] for f, _ in RSS_FEEDS if f in resultados_por_fuente]
    intercalados = []
    max_len = max((len(x) for x in listas_ordenadas), default=0)
    for i in range(max_len):
        for lista_f in listas_ordenadas:
            if i < len(lista_f):
                intercalados.append(lista_f[i])

    # Detectar notas de repasos de estrenos en PS Store / eShop / Xbox
    repasos_consola = [
        it for it in intercalados
        if it["fuente"] in MEDIOS_CONSOLAS
        and any(k in (it["titulo"] + " " + it["resumen"]).lower() for k in CLAVES_REPASO_ESTRENOS)
    ][:6]

    print(
        f"[RSS] {len(intercalados)} titulares de {len(listas_ordenadas)}/{len(RSS_FEEDS)} medios "
        f"({len(repasos_consola)} repasos de estrenos de consola)."
    )
    return intercalados, repasos_consola


def es_texto_rumor(texto):
    tl = (texto or "").lower()
    return any(p in tl for p in PALABRAS_RUMOR)


def curar_con_gemini(lanzamientos, rss_items, repasos_consola):
    """1 sola llamada a Gemini SIN GoogleSearch para curar, traducir y detectar estrenos extra de consola."""
    if not GEMINI_KEY:
        return None, "RAWG (4 consolas) + Steam + RSS"

    client = genai.Client(api_key=GEMINI_KEY)
    modelos_preferidos = [
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
    ]

    rumores_rss = [n for n in rss_items if es_texto_rumor(n["titulo"] + " " + n["resumen"])][:12]
    normales_rss = [n for n in rss_items if n not in rumores_rss][:55]
    seleccion_rss = rumores_rss + normales_rss

    lista_juegos = "\n".join([
        f"- {g['id']}: {g['titulo']} ({', '.join(g['plataformas'])}, {g['genero']})"
        for g in lanzamientos[:30]
    ])
    lista_repasos = "\n".join([
        f"- ({r['fuente']}) {r['titulo']} | {r['resumen']}"
        for r in repasos_consola
    ]) or "Sin repasos específicos hoy."
    lista_rss = "\n".join([
        f"- [{i}] ({n['fuente']}) {n['titulo']} | {n['resumen'][:120]} | URL: {n['url']}"
        for i, n in enumerate(seleccion_rss)
    ])

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}). Actúa como editor jefe de videojuegos en español para Pixel Vessel.
Con la información de abajo, devuelve ÚNICAMENTE un JSON válido (sin markdown ni texto extra):

{{
  "resumenes_juegos": {{
    "lan-semana-1": "Descripción breve en español (máximo 15 palabras)"
  }},
  "lanzamientos_extra_consola": [
    {{
      "titulo": "Nombre exacto del juego mencionado en los repasos de PS Store/eShop/Xbox que no esté en JUEGOS",
      "fecha": "{ahora.day} {MESES_ES[ahora.month - 1]}",
      "categoria": "hoy | semana | reciente",
      "plataformas": ["PS5"],
      "genero": "Género",
      "indie": true,
      "resumen": "Descripción breve en español"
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
      "titulo": "Evento o showcase real cercano a {fecha_str}",
      "fecha": "Fecha y hora en Uruguay (UY) si se conoce",
      "resumen": "Qué presenta",
      "url": "https://thegameawards.com/"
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

REGLAS:
- En "noticias": selecciona entre 24 y 28 noticias confirmadas relevantes y variadas de TITULARES RSS (traduce al español si vienen en inglés, conserva su URL exacta, sin repetir temas e incluyendo al menos 6 noticias indies).
- En "rumores": separa entre 4 y 8 rumores, filtraciones o reportes de insiders de TITULARES RSS, aclarando siempre que no están confirmados.
- En "lanzamientos_extra_consola": extrae hasta 5 juegos concretos mencionados en REPASOS DE CONSOLAS que falten en JUEGOS (si no hay nombres claros, devuelve []).
- En "resumenes_juegos": mejora al español la descripción de los juegos conocidos de la lista.
- En "aniversarios": incluye 4 a 6 efemérides reales ocurridas un {dia_mes}.
- No uses comillas dobles dentro de los textos.

JUEGOS:
{lista_juegos}

REPASOS DE CONSOLAS (PS Store / eShop / Xbox):
{lista_repasos}

TITULARES RSS:
{lista_rss}
"""

    for modelo in modelos_preferidos:
        try:
            print(f"[Gemini] Probando '{modelo}' (sin GoogleSearch)...")
            resp = client.models.generate_content(
                model=modelo,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    max_output_tokens=8192,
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
            return curado, f"RAWG + Steam + RSS + {modelo}"
        except Exception as e:
            print(f"[Gemini] '{modelo}' omitido: {str(e)[:160]}")
            time.sleep(2)

    return None, "RAWG (4 consolas) + Steam + RSS"


def respaldo_sin_ia(rss_items):
    noticias = []
    rumores = []
    vistos = set()

    for it in rss_items:
        clave = normalizar_clave(it["titulo"])[:38]
        if not clave or clave in vistos:
            continue
        vistos.add(clave)
        tl = it["titulo"] + " " + it["resumen"]

        if es_texto_rumor(tl) and len(rumores) < 8:
            rumores.append({
                "id": f"rum-{len(rumores) + 1}",
                "titulo": f"{it['titulo']} (No confirmado)",
                "resumen": it["resumen"],
                "fuente": it["fuente"],
                "url": it["url"],
            })
        elif len(noticias) < 28:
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


# --- EJECUCIÓN PRINCIPAL ---
lanzamientos, wishlisteados = construir_lanzamientos()
rss_items, repasos_consola = obtener_rss_noticias()
curado, modelo_usado = curar_con_gemini(lanzamientos, rss_items, repasos_consola)

if curado:
    resumenes_map = curado.get("resumenes_juegos") or {}
    claves_existentes = {normalizar_clave(g["titulo"]) for g in lanzamientos}

    for g in lanzamientos:
        if g["id"] in resumenes_map and resumenes_map[g["id"]]:
            g["resumen"] = resumenes_map[g["id"]]

    # Incorporar estrenos extra rescatados de Push Square / Nintendo Life / Pure Xbox
    for idx, ex in enumerate(curado.get("lanzamientos_extra_consola") or [], 1):
        tit = (ex.get("titulo") or "").strip()
        cl = normalizar_clave(tit)
        if not tit or cl in claves_existentes:
            continue
        claves_existentes.add(cl)
        q = urllib.parse.quote_plus(tit)
        lanzamientos.append({
            "id": f"extra-con-{idx}",
            "titulo": tit,
            "fecha": ex.get("fecha") or f"{ahora.day} {MESES_ES[ahora.month - 1]}",
            "categoria": ex.get("categoria") if ex.get("categoria") in ("hoy", "semana", "reciente") else "semana",
            "plataformas": ex.get("plataformas") or ["PS5"],
            "genero": ex.get("genero") or "Videojuego",
            "indie": bool(ex.get("indie", False)),
            "resumen": ex.get("resumen") or "Estreno destacado en consolas.",
            "urlTienda": f"https://store.steampowered.com/search/?term={q}",
            "urlVandal": f"https://vandal.elespanol.com/buscar?q={q}",
            "urlTrailer": f"https://www.youtube.com/results?search_query={q}+official+trailer",
        })

    noticias = curado.get("noticias") or []
    rumores = curado.get("rumores") or []
    eventos = curado.get("eventos") or []
    aniversarios = curado.get("aniversarios") or []
else:
    noticias, rumores = respaldo_sin_ia(rss_items)
    eventos = []
    aniversarios = []

# Garantizar volumen mínimo de noticias (26-28) y rumores si Gemini devolvió pocos
if len(noticias) < 22 or len(rumores) < 3:
    not_fb, rum_fb = respaldo_sin_ia(rss_items)
    urls_not = {n.get("url") for n in noticias}
    for n in not_fb:
        if n["url"] not in urls_not and len(noticias) < 28:
            n["id"] = f"not-fb-{len(noticias) + 1}"
            noticias.append(n)
            urls_not.add(n["url"])
    urls_rum = {r.get("url") for r in rumores}
    for r in rum_fb:
        if r["url"] not in urls_rum and len(rumores) < 8:
            r["id"] = f"rum-fb-{len(rumores) + 1}"
            rumores.append(r)
            urls_rum.add(r["url"])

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
    f"{len(noticias)} noticias, {len(rumores)} rumores."
)
