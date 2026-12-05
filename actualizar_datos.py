import os
import json
import re
from datetime import datetime, timezone, timedelta
from google import genai
from google.genai import types

# Hora actual en Uruguay (UTC-3)
uy_tz = timezone(timedelta(hours=-3))
ahora = datetime.now(uy_tz)
fecha_str = ahora.strftime("%d/%m/%Y")
hace_7_dias = (ahora - timedelta(days=7)).strftime("%d/%m/%Y")
en_7_dias = (ahora + timedelta(days=7)).strftime("%d/%m/%Y")
dia_mes = ahora.strftime("%d de %B")

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

def pedir_json(prompt):
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
            max_output_tokens=8192,
        ),
    )
    texto = response.text.strip()
    match = re.search(r"\{.*\}", texto, re.DOTALL)
    if not match:
        raise ValueError("No se encontró un JSON válido en la respuesta.")
    return json.loads(match.group(0))

# --- LLAMADA 1: SOLO LANZAMIENTOS Y WISHLISTEADOS ---
prompt_lanzamientos = f"""
Hoy es {fecha_str} (hora de Uruguay). Tu ÚNICA tarea es buscar en internet calendarios de lanzamientos de videojuegos
(Vandal, 3DJuegos, PC Gamer, Gematsu, Steam y medios de juegos indies) y devolver ÚNICAMENTE un JSON válido (sin texto extra) con esta estructura:

{{
  "lanzamientos": [
    {{
      "id": "lan-1",
      "titulo": "Nombre del juego",
      "fecha": "DD dic",
      "categoria": "hoy | semana | reciente",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género",
      "indie": true,
      "resumen": "Descripción breve en español (1-2 líneas)",
      "urlTienda": "URL oficial o Steam",
      "urlVandal": "URL ficha Vandal o búsqueda",
      "urlTrailer": "URL búsqueda YouTube trailer"
    }}
  ],
  "wishlisteados": [
    {{
      "id": "wish-1",
      "titulo": "Nombre",
      "plataforma": "Steam | PS5 | Switch | Xbox",
      "fecha": "Fecha estimada",
      "indie": false,
      "resumen": "Por qué es esperado",
      "urlTienda": "URL"
    }}
  ]
}}

REGLAS ESTRICTAS:
- Prioriza juegos RELEVANTES (AAA, AA e indies con buena recepción o expectativa; evita relleno desconocido).
- "hoy" ({fecha_str}): incluye los estrenos relevantes de hoy si los hay.
- "semana" (del {fecha_str} al {en_7_dias}): incluye entre 10 y 15 lanzamientos relevantes de los próximos 7 días.
- "reciente" (del {hace_7_dias} hasta ayer): incluye entre 10 y 14 lanzamientos relevantes que ya salieron en los últimos 7 días.
- "wishlisteados": incluye 8 juegos muy esperados (2 de Steam, 2 de PS5, 2 de Switch/Switch 2 y 2 de Xbox).
- Todo en español.
"""

# --- LLAMADA 2: NOTICIAS, RUMORES, EVENTOS Y ANIVERSARIOS ---
prompt_actualidad = f"""
Hoy es {fecha_str} (hora de Uruguay). Busca la actualidad de videojuegos (Vandal, Eurogamer, IGN, VGC y medios indies)
y devuelve ÚNICAMENTE un JSON válido (sin texto extra) con esta estructura:

{{
  "noticias": [
    {{
      "id": "not-1",
      "titulo": "Titular sin repeticiones",
      "tipo": "Industria | Indie",
      "resumen": "Resumen claro y conciso",
      "fuente": "Nombre del medio",
      "url": "URL de la noticia"
    }}
  ],
  "rumores": [
    {{
      "id": "rum-1",
      "titulo": "Titular del rumor (aclarando que no está confirmado)",
      "resumen": "Detalle breve",
      "fuente": "Fuente",
      "url": "URL"
    }}
  ],
  "eventos": [
    {{
      "id": "ev-1",
      "titulo": "Nombre del evento o showcase",
      "fecha": "Fecha y hora en Uruguay (UY)",
      "resumen": "Qué se espera ver",
      "url": "URL oficial"
    }}
  ],
  "aniversarios": [
    {{
      "id": "aniv-1",
      "anio": 2006,
      "titulo": "Juego o consola",
      "resumen": "Hito ocurrido un {dia_mes}"
    }}
  ]
}}

REGLAS:
- "noticias": entre 6 y 8 noticias confirmadas más importantes (sin repetir temas, al menos 2 indies).
- "rumores": entre 2 y 4 rumores relevantes recientes (si existen).
- "eventos": entre 3 y 5 eventos/showcases recientes o próximos con horario en Uruguay (UY).
- "aniversarios": entre 4 y 6 efemérides reales ocurridas un {dia_mes}.
- Todo en español.
"""

datos_lanzamientos = pedir_json(prompt_lanzamientos)
datos_actualidad = pedir_json(prompt_actualidad)

datos_finales = {
    "actualizado": f"{ahora.strftime('%d/%m/%Y %H:%M')} (UY)",
    "lanzamientos": datos_lanzamientos.get("lanzamientos", []),
    "wishlisteados": datos_lanzamientos.get("wishlisteados", []),
    "noticias": datos_actualidad.get("noticias", []),
    "rumores": datos_actualidad.get("rumores", []),
    "eventos": datos_actualidad.get("eventos", []),
    "aniversarios": datos_actualidad.get("aniversarios", []),
}

with open("datos.json", "w", encoding="utf-8") as f:
    json.dump(datos_finales, f, ensure_ascii=False, indent=2)

print(f"Listo: {len(datos_finales['lanzamientos'])} lanzamientos y {len(datos_finales['noticias'])} noticias.")
