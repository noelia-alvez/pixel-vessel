import os
import json
import re
import time
from datetime import datetime, timezone, timedelta
from google import genai
from google.genai import types

# Hora actual en Uruguay (UTC-3)
uy_tz = timezone(timedelta(hours=-3))
ahora = datetime.now(uy_tz)
meses_es = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]
fecha_str = ahora.strftime("%d/%m/%Y")
hace_7_dias = (ahora - timedelta(days=7)).strftime("%d/%m/%Y")
en_7_dias = (ahora + timedelta(days=7)).strftime("%d/%m/%Y")
dia_mes = f"{ahora.day} de {meses_es[ahora.month - 1]}"

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])


def obtener_modelos_ordenados():
    """Consulta a la API los modelos reales habilitados para esta clave y los ordena de mayor a menor razonamiento."""
    excluidos = (
        "embedding", "imagen", "veo", "tts", "audio", "live",
        "image", "robotics", "computer-use", "aqa", "gemma", "vision"
    )
    candidatos = []

    try:
        for m in client.models.list():
            nombre = (m.name or "").replace("models/", "")
            acciones = getattr(m, "supported_actions", None) or []
            if not nombre.startswith("gemini-"):
                continue
            if any(x in nombre.lower() for x in excluidos):
                continue
            if acciones and "generateContent" not in acciones:
                continue
            candidatos.append(nombre)
    except Exception as e:
        print(f"No se pudo listar modelos automáticamente: {e}")

    def prioridad(nombre):
        n = nombre.lower()
        ver_match = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        version = float(ver_match.group(1)) if ver_match else 0.0
        # Prioridad: Pro (3) > Flash estándar (2) > Flash-Lite (1)
        if "pro" in n and "lite" not in n:
            tier = 3
        elif "flash" in n and "lite" not in n:
            tier = 2
        else:
            tier = 1
        es_estable = 0 if ("preview" in n or "exp" in n) else 1
        return (tier, version, es_estable)

    candidatos = sorted(set(candidatos), key=prioridad, reverse=True)

    # Garantizar el respaldo recomendado por la API al final
    if "gemini-3.5-flash-lite" not in candidatos:
        candidatos.append("gemini-3.5-flash-lite")

    print("Modelos disponibles detectados (en orden de prioridad):")
    for c in candidatos[:10]:
        print(f"  - {c}")

    return candidatos


def pedir_json(prompt, nombre_bloque, modelos_candidatos):
    ultimo_error = None
    for modelo in modelos_candidatos:
        for intento in range(1, 3):
            try:
                print(f"[{nombre_bloque}] Probando modelo '{modelo}' (intento {intento})...")
                response = client.models.generate_content(
                    model=modelo,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        tools=[types.Tool(google_search=types.GoogleSearch())],
                        temperature=0.2,
                        max_output_tokens=8192,
                    ),
                )
                texto = (response.text or "").strip()
                texto = re.sub(r"^```(?:json)?\s*", "", texto)
                texto = re.sub(r"\s*```$", "", texto)

                match = re.search(r"\{.*\}", texto, re.DOTALL)
                if not match:
                    raise ValueError("La respuesta no contiene un objeto JSON.")

                datos = json.loads(match.group(0))
                print(f"[{nombre_bloque}] OK usando '{modelo}'.")
                return datos, modelo

            except Exception as e:
                ultimo_error = e
                msg = str(e)
                print(f"[{nombre_bloque}] Falló '{modelo}': {msg[:220]}")
                # Si el modelo no existe, no está habilitado o no tiene cuota gratuita, pasar directo al siguiente
                if any(cod in msg for cod in ("404", "NOT_FOUND", "403", "PERMISSION_DENIED", "429", "RESOURCE_EXHAUSTED", "400")):
                    time.sleep(3)
                    break
                time.sleep(8)

    raise RuntimeError(f"Ningún modelo pudo completar [{nombre_bloque}]. Último error: {ultimo_error}")


# --- LLAMADA 1: SOLO LANZAMIENTOS Y WISHLISTEADOS ---
prompt_lanzamientos = f"""
Hoy es {fecha_str} (hora de Uruguay). Tu ÚNICA tarea es buscar en internet calendarios de lanzamientos de videojuegos
(Vandal, 3DJuegos, PC Gamer, Gematsu, Steam y medios de juegos indies) y devolver ÚNICAMENTE un JSON válido (sin texto extra, sin comillas dobles sin escapar dentro de los textos) con esta estructura:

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
      "resumen": "Descripción breve en español de 1 línea",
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
- "semana" (del {fecha_str} al {en_7_dias}): incluye entre 8 y 12 lanzamientos relevantes de los próximos 7 días.
- "reciente" (del {hace_7_dias} hasta ayer): incluye entre 8 y 12 lanzamientos relevantes que ya salieron en los últimos 7 días.
- "wishlisteados": incluye 8 juegos muy esperados (2 de Steam, 2 de PS5, 2 de Switch/Switch 2 y 2 de Xbox).
- Todo en español. No uses comillas dobles dentro de los valores de texto (usa comillas simples si necesitas citar algo).
"""

# --- LLAMADA 2: NOTICIAS, RUMORES, EVENTOS Y ANIVERSARIOS ---
prompt_actualidad = f"""
Hoy es {fecha_str} (hora de Uruguay). Busca la actualidad de videojuegos (Vandal, Eurogamer, IGN, VGC y medios indies)
y devuelve ÚNICAMENTE un JSON válido (sin texto extra, sin comillas dobles sin escapar dentro de los textos) con esta estructura:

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
- Todo en español. No uses comillas dobles dentro de los valores de texto (usa comillas simples si necesitas citar algo).
"""

modelos = obtener_modelos_ordenados()
datos_lanzamientos, modelo_ganador = pedir_json(prompt_lanzamientos, "Lanzamientos", modelos)

# Reutilizar primero el modelo que ya funcionó
modelos_actualidad = [modelo_ganador] + [m for m in modelos if m != modelo_ganador]
time.sleep(10)
datos_actualidad, _ = pedir_json(prompt_actualidad, "Actualidad", modelos_actualidad)

datos_finales = {
    "actualizado": f"{ahora.strftime('%d/%m/%Y %H:%M')} (UY)",
    "modelo": modelo_ganador,
    "lanzamientos": datos_lanzamientos.get("lanzamientos", []),
    "wishlisteados": datos_lanzamientos.get("wishlisteados", []),
    "noticias": datos_actualidad.get("noticias", []),
    "rumores": datos_actualidad.get("rumores", []),
    "eventos": datos_actualidad.get("eventos", []),
    "aniversarios": datos_actualidad.get("aniversarios", []),
}

with open("datos.json", "w", encoding="utf-8") as f:
    json.dump(datos_finales, f, ensure_ascii=False, indent=2)

print(
    f"Listo con '{modelo_ganador}': {len(datos_finales['lanzamientos'])} lanzamientos "
    f"y {len(datos_finales['noticias'])} noticias."
)
