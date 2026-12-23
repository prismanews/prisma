"""Ficha compartible por historia: imagen PNG 1080x1350 (SVG como extra) (formato redes).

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
URL_BASE_PRISMA = "https://prismanews.github.io/prisma/"
URL_IMAGEN_GENERAL = URL_BASE_PRISMA + "Logo.PNG"
DESCRIPCION_SOCIAL = ("Una misma noticia. Distintas formas de contarla. "
                      "Comparación de enfoques publicados. No determina "
                      "qué medio tiene razón.")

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
    return f"historia-{numero}.png"


def escribir_fichas(fichas, directorio=DIR_FICHAS):
    """Escribe {nombre: bytes|str} limpiando antes las fichas antiguas.

    Solo borra *.png, *.svg, *.html y *.csv (datos) dentro de fichas, para no
    acumular historias de generaciones anteriores. Devuelve las
    rutas escritas, ordenadas.
    """
    os.makedirs(directorio, exist_ok=True)
    for patron in ("*.png", "*.svg", "*.html", "*.csv"):
        for antigua in glob.glob(os.path.join(directorio, patron)):
            os.remove(antigua)
    rutas = []
    for nombre, contenido in sorted(fichas.items()):
        ruta = os.path.join(directorio, nombre)
        if isinstance(contenido, bytes):
            with open(ruta, "wb") as f:
                f.write(contenido)
        else:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
        rutas.append(ruta)
    return rutas


# --- PNG con Pillow: formato que WhatsApp/Instagram abren sin más ---
# Pillow ya viene con sentence-transformers en el workflow; si en el
# futuro se instala suelto, basta declarar `pillow` en el pip install.
import io

_FUENTES = {
    False: ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "DejaVuSans.ttf", "Arial.ttf"],
    True: ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
           "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
           "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
           "DejaVuSans-Bold.ttf", "Arial Bold.ttf"],
}


def _fuente(tamano, negrita=False):
    from PIL import ImageFont
    for ruta in _FUENTES[bool(negrita)]:
        try:
            return ImageFont.truetype(ruta, tamano)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=tamano)
    except TypeError:
        return ImageFont.load_default()


def _lineas_px(draw, texto, fuente, max_px, max_lineas=None):
    palabras = str(texto or "").split()
    lineas, actual = [], ""
    for palabra in palabras:
        candidata = f"{actual} {palabra}".strip()
        if draw.textlength(candidata, font=fuente) <= max_px or not actual:
            actual = candidata
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    if max_lineas and len(lineas) > max_lineas:
        lineas = lineas[:max_lineas]
        while lineas[-1] and draw.textlength(
                lineas[-1].rstrip(" .,;:") + "…", font=fuente) > max_px:
            lineas[-1] = lineas[-1].rsplit(" ", 1)[0] if " " in lineas[-1] else ""
        lineas[-1] = lineas[-1].rstrip(" .,;:") + "…"
    return lineas or [""]


def png_ficha(titular, items, fecha_legible, url_historia,
              total_medios=None):
    """PNG 1080x1350 en bytes, mismo diseño que svg_ficha."""
    from PIL import Image, ImageDraw
    items = list(items or [])
    mostrados = items[:MAX_MEDIOS_FICHA]
    total = total_medios if total_medios is not None else len(items)
    restantes = max(0, total - len(mostrados))
    img = Image.new("RGB", (ANCHO, ALTO), _FONDO)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, ANCHO, 14], fill=_NARANJA)

    def texto(x, y, contenido, tamano, color=_TEXTO, negrita=False):
        d.text((x, y), str(contenido), font=_fuente(tamano, negrita),
               fill=color, anchor="ls")

    texto(64, 92, "PRISMA · COMPARADOR DE NARRATIVAS", 34, _NARANJA, True)
    texto(64, 140, "Una misma noticia. Distintas formas de contarla.",
          36, _TEXTO_SUAVE)
    y = 216
    f_titular = _fuente(52, True)
    for linea in _lineas_px(d, titular, f_titular, ANCHO - 128,
                            max_lineas=2 if len(mostrados) >= 4 else 3):
        texto(64, y, linea, 52, _TEXTO, True)
        y += 62
    y += 18
    texto(64, y, fecha_legible, 30, _TEXTO_SUAVE)
    y += 44
    f_item = _fuente(34)
    for item in mostrados:
        lineas = _lineas_px(d, item.get("titulo", ""), f_item, ANCHO - 192,
                            max_lineas=2 if len(mostrados) >= 4 else 3)
        alto = 62 + len(lineas) * 38 + (42 if item.get("enfoque") else 14)
        d.rounded_rectangle([64, y, ANCHO - 64, y + alto], radius=20,
                            fill=_TARJETA)
        cabecera = str(item.get("medio", "")).upper()
        if item.get("hora"):
            cabecera += f" · {item['hora']}"
        texto(96, y + 40, cabecera, 30, _NARANJA, True)
        yy = y + 40
        for linea in lineas:
            yy += 38
            texto(96, yy, linea, 34)
        if item.get("enfoque"):
            color = _AZUL if item["enfoque"] == "progresista" else _NARANJA
            texto(96, yy + 38, f"Enfoque estimado: {item['enfoque']}",
                  28, color)
        y += alto + 16
    if restantes:
        etiqueta = (f"y {restantes} medio más" if restantes == 1
                    else f"y {restantes} medios más")
        texto(64, y + 6, etiqueta, 32, _TEXTO_SUAVE)
    texto(64, ALTO - 150,
          "Comparación de enfoques detectados.", 28, _TEXTO_SUAVE)
    texto(64, ALTO - 114,
          "No determina qué medio tiene razón.", 28, _TEXTO_SUAVE)
    texto(64, ALTO - 78, url_historia, 27, _AZUL)
    texto(64, ALTO - 40, "Más contexto · Menos ruido", 30, _TEXTO, True)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def nombre_vista_previa(numero):
    return f"historia-{numero}.html"


def url_vista_previa(numero):
    """URL pública de la vista previa (la que leen WhatsApp/X)."""
    return f"{URL_BASE_PRISMA}{DIR_FICHAS}/{nombre_vista_previa(numero)}"


def url_imagen_ficha(numero):
    return f"{URL_BASE_PRISMA}{DIR_FICHAS}/{nombre_ficha(numero)}"


def html_vista_previa(titular, numero, url_historia, hay_ficha=True):
    """Página sencilla de vista previa: ver, descargar PNG y compartir.

    Sin JavaScript pesado: imagen vertical, botón de descarga PNG,
    compartir por WhatsApp/X y vuelta a la historia en Prisma.
    """
    import urllib.parse
    png = nombre_ficha(numero)
    # og:image absoluta al PNG de la historia; sin ficha, logo general.
    imagen_social = url_imagen_ficha(numero) if hay_ficha else URL_IMAGEN_GENERAL
    titulo_social = escape(f"Prisma: {titular}", {'"': "&quot;"})
    descripcion = escape(DESCRIPCION_SOCIAL, {'"': "&quot;"})
    texto = urllib.parse.quote(
        f"En Prisma: {titular} — una misma noticia, distintas formas "
        "de contarla")
    # Compartir apunta a esta vista previa: WhatsApp/X leen su og:image.
    url = urllib.parse.quote(url_vista_previa(numero), safe="")
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ficha para compartir — Prisma</title>
<meta property="og:type" content="article">
<meta property="og:site_name" content="Prisma">
<meta property="og:locale" content="es_ES">
<meta property="og:title" content="{titulo_social}">
<meta property="og:description" content="{descripcion}">
<meta property="og:image" content="{imagen_social}">
<meta property="og:url" content="{url_vista_previa(numero)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{titulo_social}">
<meta name="twitter:description" content="{descripcion}">
<meta name="twitter:image" content="{imagen_social}">
<style>
body{{margin:0;background:#0f172a;color:#f8fafc;font-family:Arial,Helvetica,sans-serif;
display:flex;flex-direction:column;align-items:center;padding:20px;box-sizing:border-box}}
h1{{font-size:20px;text-align:center;max-width:560px}}
img.ficha{{width:min(92vw,480px);height:auto;border-radius:16px}}
.acciones{{display:flex;flex-wrap:wrap;gap:10px;justify-content:center;margin:18px 0}}
.acciones a{{background:#1e293b;color:#f8fafc;text-decoration:none;font-weight:bold;
padding:12px 18px;border-radius:999px}}
.acciones a.principal{{background:#fb923c;color:#0f172a}}
p{{color:#cbd5e1;text-align:center;max-width:560px}}
a.volver{{color:#60a5fa}}
</style></head><body>
<h1>{escape(str(titular))}</h1>
<img class="ficha" src="{png}" alt="Ficha de Prisma: una misma noticia, distintas formas de contarla">
<div class="acciones">
<a class="principal" href="{png}" download>Descargar imagen PNG</a>
<a href="https://wa.me/?text={texto}%20{url}" target="_blank" rel="noopener">Compartir en WhatsApp</a>
<a href="https://twitter.com/intent/tweet?text={texto}&amp;url={url}" target="_blank" rel="noopener">Compartir en X</a>
</div>
<p>Descarga la imagen y súbela a WhatsApp, Instagram, Facebook o Threads.
Comparación de enfoques detectados. No determina qué medio tiene razón.</p>
<p><a class="volver" href="{escape(str(url_historia))}">Ver la historia completa en Prisma</a></p>
</body></html>
"""
