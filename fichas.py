"""Ficha compartible por historia: imagen SVG 1080x1350 (formato redes).

Módulo puro, sin dependencias: recibe datos ya calculados (titular de
la historia, medios con su titular y hora, enfoque estimado solo si
hay señal) y devuelve el SVG como texto. Sin orientación estimada no
se etiqueta ningún enfoque: la ficha comparte la comparación, no una
conclusión inventada.

Diseño de Óscar: «PRISMA · COMPARADOR DE NARRATIVAS / Una misma
noticia. Distintas formas de contarla.» y pie «Comparación de
enfoques detectados. No determina qué medio tiene razón. Más
contexto · Menos ruido».
"""

import glob
import os
from xml.sax.saxutils import escape

ANCHO = 1080
ALTO = 1350
MAX_MEDIOS_FICHA = 4
DIR_FICHAS = "fichas"

_FONDO = "#0f172a"
_TARJETA = "#1e293b"
_TEXTO = "#f8fafc"
_TEXTO_SUAVE = "#cbd5e1"
_AZUL = "#60a5fa"
_NARANJA = "#fb923c"
_FUENTE = "Arial, Helvetica, sans-serif"


def partir_lineas(texto, max_chars, max_lineas=None):
    """Parte un texto en líneas por palabras; recorta con «…» si sobra."""
    palabras = str(texto or "").split()
    lineas = []
    actual = ""
    for palabra in palabras:
        candidata = f"{actual} {palabra}".strip()
        if len(candidata) <= max_chars or not actual:
            actual = candidata
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    if max_lineas and len(lineas) > max_lineas:
        lineas = lineas[:max_lineas]
        lineas[-1] = lineas[-1].rstrip(" .,;:") + "…"
    return lineas or [""]


def etiqueta_enfoque(fila_mapa):
    """'progresista'/'conservador' solo con orientación estimada.

    fila_mapa es una fila del mapa de enfoques ({medio, estado,
    posicion}); sin punto (sin señal, mixto, insuficiente) o sin
    fila, devuelve None y la ficha no etiqueta enfoque alguno.
    """
    if not fila_mapa:
        return None
    posicion = fila_mapa.get("posicion")
    if posicion is None or posicion == 50:
        return None
    return "progresista" if posicion < 50 else "conservador"


def _texto(x, y, contenido, tamano, color=_TEXTO, peso="normal",
           ancla="start"):
    return (f'<text x="{x}" y="{y}" font-family="{_FUENTE}" '
            f'font-size="{tamano}" font-weight="{peso}" fill="{color}" '
            f'text-anchor="{ancla}">{escape(str(contenido))}</text>')


def svg_ficha(titular, items, fecha_legible, url_historia,
              total_medios=None):
    """SVG de la ficha. items: [{medio, titulo, hora, enfoque}].

    Como máximo MAX_MEDIOS_FICHA medios; si la historia tiene más,
    se añade «y N medios más». enfoque es 'progresista',
    'conservador' o None (sin etiqueta).
    """
    items = list(items or [])
    mostrados = items[:MAX_MEDIOS_FICHA]
    total = total_medios if total_medios is not None else len(items)
    restantes = max(0, total - len(mostrados))

    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{ANCHO}" '
        f'height="{ALTO}" viewBox="0 0 {ANCHO} {ALTO}" role="img">',
        f"<title>{escape(str(titular))} — Prisma</title>",
        f'<rect width="{ANCHO}" height="{ALTO}" fill="{_FONDO}"/>',
        f'<rect width="{ANCHO}" height="14" fill="{_NARANJA}"/>',
        _texto(64, 92, "PRISMA · COMPARADOR DE NARRATIVAS", 34,
               _NARANJA, "bold"),
        _texto(64, 140, "Una misma noticia. Distintas formas de contarla.",
               36, _TEXTO_SUAVE),
    ]

    y = 216
    for linea in partir_lineas(titular, 34,
                               max_lineas=2 if len(mostrados) >= 4 else 3):
        partes.append(_texto(64, y, linea, 52, _TEXTO, "bold"))
        y += 62
    y += 18
    partes.append(_texto(64, y, fecha_legible, 30, _TEXTO_SUAVE))
    y += 44

    # Bloques de medio: altura según líneas de su titular.
    for item in mostrados:
        lineas = partir_lineas(item.get("titulo", ""), 46,
                               max_lineas=2 if len(mostrados) >= 4 else 3)
        alto_bloque = 50 + len(lineas) * 38 + (38 if item.get("enfoque")
                                              else 10)
        partes.append(
            f'<rect x="64" y="{y}" width="{ANCHO - 128}" '
            f'height="{alto_bloque}" rx="20" fill="{_TARJETA}"/>')
        cabecera = str(item.get("medio", "")).upper()
        if item.get("hora"):
            cabecera += f" · {item['hora']}"
        partes.append(_texto(96, y + 40, cabecera, 30, _NARANJA, "bold"))
        yy = y + 40
        for linea in lineas:
            yy += 38
            partes.append(_texto(96, yy, linea, 34))
        if item.get("enfoque"):
            color = _AZUL if item["enfoque"] == "progresista" else _NARANJA
            partes.append(_texto(
                96, yy + 38,
                f"Enfoque estimado: {item['enfoque']}", 28, color))
        y += alto_bloque + 16

    if restantes:
        etiqueta = (f"y {restantes} medio más" if restantes == 1
                    else f"y {restantes} medios más")
        partes.append(_texto(64, y + 6, etiqueta, 32, _TEXTO_SUAVE))
        y += 52

    # Pie fijo abajo: metodología y enlace, siempre visibles.
    partes.append(_texto(
        64, ALTO - 128,
        "Comparación de enfoques detectados. No determina qué medio "
        "tiene razón.", 28, _TEXTO_SUAVE))
    partes.append(_texto(64, ALTO - 84, url_historia, 28, _AZUL))
    partes.append(_texto(64, ALTO - 40, "Más contexto · Menos ruido",
                         30, _TEXTO, "bold"))
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


def nombre_ficha(numero):
    return f"historia-{numero}.svg"


def escribir_fichas(fichas, directorio=DIR_FICHAS):
    """Escribe {nombre: svg} limpiando antes las fichas antiguas.

    Solo borra *.svg dentro del directorio de fichas, para no
    acumular historias de generaciones anteriores. Devuelve las
    rutas escritas, ordenadas.
    """
    os.makedirs(directorio, exist_ok=True)
    for antigua in glob.glob(os.path.join(directorio, "*.svg")):
        os.remove(antigua)
    rutas = []
    for nombre, svg in sorted(fichas.items()):
        ruta = os.path.join(directorio, nombre)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(svg)
        rutas.append(ruta)
    return rutas
