"""Hora por titular, deduplicación de tarjeta, línea de tiempo e histórico.

Módulo puro: no carga el modelo ni hace red. Lo usa rss_prisma.py al
generar la portada.

- Tiempo relativo en español («hace 35 minutos») y hora de publicación
  en Europe/Madrid.
- Deduplicación dentro de una tarjeta: el mismo medio no aparece dos
  veces con titulares casi idénticos; si aporta dos titulares distintos
  de la misma historia se conservan ambos enlaces y el segundo se marca
  como segunda aportación (el conteo de medios ya usa medios únicos).
- Orden cronológico de la tarjeta: la evolución de la historia se lee
  de arriba abajo (09:00 El País, 11:30 El Mundo...).
- Histórico JSON de historias vistas entre ejecuciones: clave estable
  por historia y titulares con hora y medio. El workflow lo commitea
  junto a la página igual que noticias_cache.json; si no existe o está
  corrupto se empieza de cero sin romper.
"""

import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher

try:
    from zoneinfo import ZoneInfo
    ZONA = ZoneInfo("Europe/Madrid")
except Exception:  # pragma: no cover
    ZONA = timezone.utc

VERSION_HISTORICO = 1
DIAS_HISTORICO = 30
MAX_TITULARES_HISTORIA = 60


# ========== TIEMPO ==========

def etiqueta_noticias_mas(resto):
    """«+ 1 noticia más» en singular; «+ N noticias más» en plural."""
    if resto == 1:
        return "+ 1 noticia más"
    return f"+ {resto} noticias más"


def tiempo_relativo(fecha_ts, ahora_ts):
    """«hace 35 minutos», «hace 2 horas», «ayer», «hace 3 días»."""
    if not fecha_ts:
        return ""
    segundos = int(ahora_ts - fecha_ts)
    if segundos < 90:
        return "ahora mismo"
    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} minuto" + ("s" if minutos != 1 else "")
    horas = minutos // 60
    if horas < 24:
        return f"hace {horas} hora" + ("s" if horas != 1 else "")
    dias = horas // 24
    if dias == 1:
        return "ayer"
    return f"hace {dias} días"


def hora_publicacion(fecha_ts):
    """Hora HH:MM en Europe/Madrid; cadena vacía si no hay fecha."""
    if not fecha_ts:
        return ""
    return datetime.fromtimestamp(fecha_ts, tz=ZONA).strftime("%H:%M")


def fecha_iso(fecha_ts):
    if not fecha_ts:
        return ""
    return datetime.fromtimestamp(fecha_ts, tz=timezone.utc).isoformat()


def etiqueta_tiempo(noticia, ahora_ts):
    """«09:00 · hace 35 minutos»; sin fecha conocida, cadena vacía.

    Si el RSS no traía fecha, la noticia lleva fecha_conocida=False y
    no se inventa una hora: mejor sin hora que con una falsa.
    """
    if not noticia.get("fecha_conocida", True):
        return ""
    hora = hora_publicacion(noticia.get("fecha"))
    relativo = tiempo_relativo(noticia.get("fecha"), ahora_ts)
    if hora and relativo:
        # El día va delante: «ayer 14:00» no parece fuera de orden
        # junto a un «10:30 · hace 10 horas» de hoy, como pasaba
        # con «14:00 · ayer» en la tarjeta de la Estación Espacial.
        if relativo == "ayer" or (relativo.startswith("hace ")
                                   and "día" in relativo):
            return f"{relativo} · {hora}"
        return f"{hora} · {relativo}"
    return hora or relativo


# ========== DEDUPLICACIÓN Y ORDEN DE TARJETA ==========

def _titulos_casi_identicos(a, b, umbral=0.8):
    if not a or not b:
        return False
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() > umbral


def preparar_tarjeta(indices, noticias):
    """Titulares de una tarjeta en orden cronológico y sin duplicados.

    Devuelve lista de dicts {indice, noticia, segunda_aportacion}.
    - Mismo medio + titular casi idéntico o mismo enlace: se queda el
      primero en el tiempo y se descarta el repetido.
    - Mismo medio con titular distinto: se conservan ambos enlaces y
      el posterior se marca segunda_aportacion=True.
    - Sin fecha conocida van al final, en su orden original.
    """
    def clave_orden(posicion_indice):
        posicion, i = posicion_indice
        fecha = noticias[i].get("fecha")
        # Sin fecha conocida, o fecha ausente/cero aunque conste como
        # conocida, al final: un 0 ordenaría como 1970 y abriría la
        # línea de tiempo con un titular sin hora. El empate conserva
        # el orden original (posición) para que sea estable.
        if noticias[i].get("fecha_conocida", True) and fecha:
            return (0, fecha, posicion)
        return (1, 0, posicion)

    ordenados = [i for _, i in sorted(enumerate(indices), key=clave_orden)]
    tarjeta = []
    vistos_por_medio = {}
    enlaces_vistos = set()
    for i in ordenados:
        n = noticias[i]
        if n.get("link") in enlaces_vistos:
            continue
        previos = vistos_por_medio.get(n["medio"], [])
        if any(_titulos_casi_identicos(n["titulo"], t) for t in previos):
            continue
        tarjeta.append({
            "indice": i,
            "noticia": n,
            "segunda_aportacion": bool(previos),
        })
        vistos_por_medio.setdefault(n["medio"], []).append(n["titulo"])
        enlaces_vistos.add(n.get("link"))
    return tarjeta


# ========== HISTÓRICO ENTRE EJECUCIONES ==========

def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", " ", texto)


def clave_historia(titulares):
    """Clave estable: palabras clave compartidas de los titulares.

    Se toman las palabras de 5+ letras que aparecen en al menos dos
    titulares (o todas si solo hay uno), ordenadas, y se hashean. La
    misma historia en ejecuciones distintas comparte entidades y
    genera la misma clave aunque entren titulares nuevos.
    """
    conteo = {}
    for titular in titulares:
        for palabra in set(_normalizar(titular).split()):
            if len(palabra) >= 5:
                conteo[palabra] = conteo.get(palabra, 0) + 1
    compartidas = sorted(p for p, c in conteo.items() if c >= 2)
    if len(compartidas) < 2:
        compartidas = sorted(conteo)
    base = " ".join(compartidas[:8]) or "sin-clave"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def cargar_historico(ruta):
    if not os.path.exists(ruta):
        return {"version": VERSION_HISTORICO, "historias": {}}
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
        if datos.get("version") != VERSION_HISTORICO:
            return {"version": VERSION_HISTORICO, "historias": {}}
        if not isinstance(datos.get("historias"), dict):
            return {"version": VERSION_HISTORICO, "historias": {}}
        return datos
    except Exception:
        return {"version": VERSION_HISTORICO, "historias": {}}


def actualizar_historico(historico, historias_actuales, ahora_ts):
    """Fusiona las historias de esta ejecución en el histórico.

    historias_actuales: lista de {clave, titulo, titulares:[{medio,
    titulo, link, fecha}]}. Los titulares se deduplican por enlace y
    se ordenan cronológicamente; se podan historias sin actividad en
    DIAS_HISTORICO días. Devuelve el histórico actualizado.
    """
    limite = ahora_ts - DIAS_HISTORICO * 86400
    historias = {
        k: v for k, v in historico.get("historias", {}).items()
        if v.get("ultima_vez", 0) >= limite
    }
    for actual in historias_actuales:
        clave = actual["clave"]
        entrada = historias.get(clave, {
            "titulo": actual["titulo"],
            "primera_vez": ahora_ts,
            "titulares": [],
        })
        entrada["titulo"] = actual["titulo"]
        entrada["ultima_vez"] = ahora_ts
        por_enlace = {t["link"]: t for t in entrada["titulares"]}
        for t in actual["titulares"]:
            por_enlace.setdefault(t["link"], t)
        titulares = sorted(por_enlace.values(), key=lambda t: t.get("fecha") or 0)
        entrada["titulares"] = titulares[-MAX_TITULARES_HISTORIA:]
        historias[clave] = entrada
    return {"version": VERSION_HISTORICO, "historias": historias}


def guardar_historico(ruta, historico):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(historico, f, ensure_ascii=False)
    os.replace(tmp, ruta)
