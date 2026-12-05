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
dia_mes = ahora.strftime("%d de %B")

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

prompt = f"""
Hoy es {fecha_str} (hora de Uruguay). Busca información actualizada de videojuegos en internet
(incluyendo medios generalistas como Vandal, Eurogamer, IGN, VGC y medios especializados en indies)
y devuelve ÚNICAMENTE un objeto JSON válido (sin texto adicional ni bloques markdown) con esta estructura exacta:

{{
  "actualizado": "{ahora.strftime('%d/%m/%Y %H:%M')} (UY)",
  "lanzamientos": [
    {{
      "id": "unico-1",
      "titulo": "Nombre del juego",
      "fecha": "DD dic",
      "categoria": "hoy | semana | reciente",
      "plataformas": ["PC", "PS5", "Switch", "Xbox"],
      "genero": "Género",
      "indie": true,
      "resumen": "Breve descripción de 1-2 líneas",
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
  ],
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

Reglas:
- Incluye lanzamientos de hoy ("hoy"), de la semana entrante ("semana") y de los últimos 7 días ("reciente"), dando buen espacio a indies destacados.
- Agrupa noticias para que no haya temas repetidos.
- Separa cualquier filtración en "rumores".
- Todo el texto debe estar en español.
"""

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
    config=types.GenerateContentConfig(
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    ),
)

texto = response.text.strip()
# Limpiar posibles bloques ```json ... ```
match = re.search(r"\{.*\}", texto, re.DOTALL)
if not match:
    raise ValueError("No se encontró un JSON válido en la respuesta.")

datos = json.loads(match.group(0))

with open("datos.json", "w", encoding="utf-8") as f:
    json.dump(datos, f, ensure_ascii=False, indent=2)

print("datos.json actualizado correctamente.")
