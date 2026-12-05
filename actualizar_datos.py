import os
import json
import re
import time
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from google import genai
from google.genai import types

# --- CONFIGURACIÓN GENERAL ---
uy_tz = timezone(timedelta(hours=-3))
ahora = datetime.now(uy_tz)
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
}

RSS_FEEDS = [
    ("Vandal", "https://vandal.elespanol.com/noticias.xml"),
    ("Eurogamer ES", "https://www.eurogamer.es/feed"),
    ("IGN Latam", "https://latam.ign.com/feed.xml"),
    ("PlayStation Blog ES", "https://blog.es.playstation.com/feed/"),
    ("Xbox Wire ES", "https://news.xbox.com/es-latam/feed/"),
    ("Gematsu", "https://www.gematsu.com/feed"),
    ("Nintendo Life", "https://www.nintendolife.com/feeds/latest"),
]


def http_get(url, timeout=15):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; PixelVesselBot/2.0)"}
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


def mapear_plataformas(item):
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
    return nombres or ["PC"]


def es_limpio_nsfw(item):
    tags = item.get("tags") or []
    return not any((t.get("slug") or "").lower() in TAGS_PROHIBIDOS for t in tags)


def consultar_rawg(fecha_inicio, fecha_fin, limite=12):
    url = (
        f"https://api.rawg.io/api/games?key={RAWG_KEY}"
        f"&dates={fecha_inicio},{fecha_fin}&ordering=-added&page_size={limite + 6}"
    )
    try:
        data = json.loads(http_get(url))
        resultados = [g for g in (data.get("results") or []) if es_limpio_nsfw(g)]
        return resultados[:limite]
    except Exception as e:
        print(f"[RAWG] Error consultando {fecha_inicio}..{fecha_fin}: {e}")
        return []


def construir_lanzamientos_rawg():
    hoy_iso = ahora.strftime("%Y-%m-%d")
    ayer_iso = (ahora - timedelta(days=1)).strftime("%Y-%m-%d")
    hace_7_iso = (ahora - timedelta(days=7)).strftime("%Y-%m-%d")
    manana_iso = (ahora + timedelta(days=1)).strftime("%Y-%m-%d")
    en_7_iso = (ahora + timedelta(days=7)).strftime("%Y-%m-%d")
    en_8_iso = (ahora + timedelta(days=8)).strftime("%Y-%m-%d")
    en_365_iso = (ahora + timedelta(days=365)).strftime("%Y-%m-%d")

    bloques = [
        ("hoy", hoy_iso, hoy_iso, 5),
        ("semana", manana_iso, en_7_iso, 12),
        ("reciente", hace_7_iso, ayer_iso, 12),
    ]

    lanzamientos = []
    vistos = set()

    for cat, ini, fin, lim in bloques:
        juegos = consultar_rawg(ini, fin, lim)
        for idx, g in enumerate(juegos, 1):
            titulo = (g.get("name") or "").strip()
            clave = titulo.lower()
            if not titulo or clave in vistos:
                continue
            vistos.add(clave)

            generos = [GENEROS_ES.get(x.get("name", ""), x.get("name", "")) for x in (g.get("genres") or [])]
            indie = any((x.get("slug") == "indie") for x in (g.get("genres") or []))
            plats = mapear_plataformas(g)
            meta = g.get("metacritic")
            meta_txt = f"Metacritic {meta} · " if meta else ""
            q = urllib.parse.quote_plus(titulo)

            lanzamientos.append({
                "id": f"lan-{cat}-{idx}",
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
            })

    # Wishlisteados (próximos más esperados)
    wish_raw = consultar_rawg(en_8_iso, en_365_iso, 10)
    wishlisteados = []
    for idx, g in enumerate(wish_raw[:8], 1):
        titulo = (g.get("name") or "").strip()
        if not titulo:
            continue
        plats = mapear_plataformas(g)
        plat_principal = "Steam" if "PC" in plats else plats[0]
        indie = any((x.get("slug") == "indie") for x in (g.get("genres") or []))
        generos = [GENEROS_ES.get(x.get("name", ""), x.get("name", "")) for x in (g.get("genres") or [])]
        q = urllib.parse.quote_plus(titulo)

        wishlisteados.append({
            "id": f"wish-{idx}",
            "titulo": titulo,
            "plataforma": plat_principal,
            "fecha": formatear_fecha_corta(g.get("released")),
            "indie": indie,
            "resumen": f"Uno de los títulos de {' / '.join(generos[:2]) or 'próximo lanzamiento'} más seguidos por la comunidad.",
            "urlTienda": f"https://store.steampowered.com/search/?term={q}",
        })

    print(f"[RAWG] {len(lanzamientos)} lanzamientos y {len(wishlisteados)} wishlisteados obtenidos.")
    return lanzamientos, wishlisteados


def limpiar_html(texto):
    t = html.unescape(texto or "")
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def obtener_rss_noticias():
    items = []
    for fuente, url in RSS_FEEDS:
        try:
            xml_txt = http_get(url, timeout=12)
            root = ET.fromstring(xml_txt)
            nodos = [el for el in root.iter() if el.tag.split("}")[-1] in ("item", "entry")]
            agregados = 0
            for nodo in nodos:
                if agregados >= 5:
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
                    items.append({
                        "titulo": titulo,
                        "resumen": desc or "Noticia reciente de la industria.",
                        "fuente": fuente,
                        "url": link,
                    })
                    agregados += 1
        except Exception as e:
            print(f"[RSS] Omitido {fuente}: {e}")
    print(f"[RSS] {len(items)} titulares recopilados.")
    return items


def curar_con_gemini(lanzamientos, rss_items):
    """Usa 1 sola llamada a Gemini SIN GoogleSearch para curar, traducir y sumar eventos/aniversarios."""
    if not GEMINI_KEY:
        return None, "RAWG + RSS (sin API key)"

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

    lista_juegos = "\n".join([f"- {g['id']}: {g['titulo']} ({g['genero']})" for g in lanzamientos[:25]])
    lista_rss = "\n".join([
        f"- [{i}] ({n['fuente']}) {n['titulo']} | {n['resumen'][:140]} | URL: {n['url']}"
        for i, n in enumerate(rss_items[:28])
    ])

    prompt = f"""
Hoy es {fecha_str} ({dia_mes}). Actúa como editor de videojuegos en español para Pixel Vessel.
Usa los titulares RSS y juegos de abajo y devuelve ÚNICAMENTE un JSON válido (sin markdown ni texto extra):

{{
  "resumenes_juegos": {{
    "lan-semana-1": "Descripción breve y atractiva en español (máximo 18 palabras)"
  }},
  "noticias": [
    {{
      "id": "not-1",
      "titulo": "Titular claro en español (sin repetir temas)",
      "tipo": "Industria | Indie",
      "resumen": "Resumen claro de 1-2 líneas en español",
      "fuente": "Nombre exacto del medio",
      "url": "URL exacta del titular RSS"
    }}
  ],
  "rumores": [
    {{
      "id": "rum-1",
      "titulo": "Titular del rumor en español (aclarando que no está confirmado)",
      "resumen": "Detalle breve",
      "fuente": "Fuente",
      "url": "URL exacta"
    }}
  ],
  "eventos": [
    {{
      "id": "ev-1",
      "titulo": "Nombre del evento o showcase real cercano a {fecha_str}",
      "fecha": "Fecha estimada / hora UY si se conoce",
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
- En "noticias": selecciona las 8 noticias confirmadas más relevantes y variadas del listado RSS (traduce al español si el medio es en inglés, mantén su URL exacta y no repitas el mismo tema).
- En "rumores": mueve allí cualquier filtración o rumor del listado RSS (si no hay ninguno, devuelve []).
- En "resumenes_juegos": escribe una descripción útil en español para los juegos que conozcas de la lista (si alguno es muy nuevo o desconocido, puedes omitirlo).
- En "aniversarios": incluye 4 a 6 efemérides reales ocurridas un {dia_mes}.
- No uses comillas dobles dentro de los textos.

JUEGOS:
{lista_juegos}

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
                    max_output_tokens=6000,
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
            return curado, f"RAWG + RSS + {modelo}"
        except Exception as e:
            print(f"[Gemini] '{modelo}' omitido: {str(e)[:180]}")
            time.sleep(2)

    return None, "RAWG + RSS (cuota IA en espera)"


def respaldo_sin_ia(rss_items):
    noticias = []
    rumores = []
    vistos = set()
    palabras_rumor = ("rumor", "filtrac", "leak", "supuesto", "podría anunciarse", "insider")

    for it in rss_items:
        clave = re.sub(r"\W+", "", it["titulo"].lower())[:36]
        if clave in vistos:
            continue
        vistos.add(clave)
        tl = (it["titulo"] + " " + it["resumen"]).lower()

        if any(p in tl for p in palabras_rumor) and len(rumores) < 4:
            rumores.append({
                "id": f"rum-{len(rumores) + 1}",
                "titulo": f"{it['titulo']} (No confirmado)",
                "resumen": it["resumen"],
                "fuente": it["fuente"],
                "url": it["url"],
            })
        elif len(noticias) < 10:
            es_indie = "indie" in tl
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
lanzamientos, wishlisteados = construir_lanzamientos_rawg()
rss_items = obtener_rss_noticias()
curado, modelo_usado = curar_con_gemini(lanzamientos, rss_items)

if curado:
    resumenes_map = curado.get("resumenes_juegos") or {}
    for g in lanzamientos:
        if g["id"] in resumenes_map and resumenes_map[g["id"]]:
            g["resumen"] = resumenes_map[g["id"]]
    noticias = curado.get("noticias") or []
    rumores = curado.get("rumores") or []
    eventos = curado.get("eventos") or []
    aniversarios = curado.get("aniversarios") or []
else:
    noticias, rumores = respaldo_sin_ia(rss_items)
    eventos = []
    aniversarios = []

# Si faltan noticias por algún motivo, completar con RSS directo
if not noticias and rss_items:
    noticias, rumores_fb = respaldo_sin_ia(rss_items)
    if not rumores:
        rumores = rumores_fb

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
