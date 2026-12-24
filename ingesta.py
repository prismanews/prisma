"""Limpieza y filtro de antigüedad de la ingesta RSS (módulo puro).

Casos reales 23/12/2026 que motivan este módulo:

- Yorokobu colaba CSS de un SVG en el titular:
  «.st0, .st1 {fill: #F5A623;}.st1 {fill-rule: evenodd;} Gaudí…».
  Ese ruido acababa en la etiqueta de la tarjeta («Fill, f5a623st1
  y fillrule») y en la cita.
- Verne arrastraba entradas de marzo de 2021 («hace 2119 días»):
  un feed zombi no puede competir en portada con la actualidad.

Sin modelo ni red: lo usa rss_prisma.py al recoger y se prueba
con los titulares reales citados.
"""

import html
import re
import unicodedata

# Ventana dura de portada: con fecha conocida, más de 72 horas
# fuera antes de agrupar. Prisma se actualiza cada dos horas; una
# historia de hace una semana no es actualidad comparada.
MAX_ANTIGUEDAD_HORAS = 72

# Términos técnicos/HTML/CSS que nunca identifican una historia.
PALABRAS_TECNICAS = {
    "fill", "fillrule", "evenodd", "svg", "css", "html", "script",
    "style", "div", "span", "class", "href", "src", "img", "nbsp",
    "quot", "amp", "lt", "gt", "rgb", "rgba", "px", "rem", "font",
    "color", "background", "width", "height", "viewbox", "xmlns",
    "path", "rect", "circle", "polygon", "stroke", "opacity",
    "display", "none", "block", "inline", "margin", "padding",
    "border", "content", "url", "http", "https", "www",
}

_BLOQUES_RUIDO = re.compile(
    r"<(style|script|svg)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_BLOQUE_SIN_CIERRE = re.compile(
    r"<(style|script|svg)\b[^>]*>.*$", re.IGNORECASE | re.DOTALL)
_ETIQUETAS = re.compile(r"<[^>]+>")
# Regla CSS suelta: «.st0, .st1 {fill: #F5A623;}» o «{fill-rule: evenodd;}»
_REGLA_CSS = re.compile(
    r"(?:[.#][\w-]+(?:\s*,\s*[.#][\w-]+)*\s*)?\{[^{}]*:[^{}]*\}")
# Declaración CSS suelta: «fill: #F5A623;», «fill-rule: evenodd;»
_DECLARACION_CSS = re.compile(
    r"\b(?:fill|stroke|fill-rule|stroke-width|opacity|display|color|"
    r"background(?:-color)?|font(?:-size|-family|-weight)?|width|"
    r"height|margin|padding|border)\s*:\s*[^;{}]+;?")
# Selector suelto: «.st0,» «.st1»
_SELECTOR_SUELTO = re.compile(r"(?<![\w.])[.#][a-zA-Z_][\w-]*(?![\w-])")
_COLOR_HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def limpiar_html(texto):
    """Titular/resumen sin HTML, SVG ni CSS, con entidades decodificadas.

    Orden importante: primero se quitan los bloques style/script/svg
    tal cual vienen y, tras decodificar entidades (pueden venir
    escapados como &lt;style&gt;), se repite la pasada. Al final se
    barren reglas/declaraciones CSS que ya vengan como texto plano,
    que es como llegaba lo de Yorokobu.
    """
    if not texto:
        return ""
    texto = str(texto)
    for _ in range(2):
        texto = _BLOQUES_RUIDO.sub(" ", texto)
        texto = _BLOQUE_SIN_CIERRE.sub(" ", texto)
        texto = html.unescape(texto)
    texto = _ETIQUETAS.sub(" ", texto)
    texto = _REGLA_CSS.sub(" ", texto)
    texto = _DECLARACION_CSS.sub(" ", texto)
    texto = _SELECTOR_SUELTO.sub(" ", texto)
    texto = _COLOR_HEX.sub(" ", texto)
    texto = re.sub(r"\s+", " ", texto)
    # Puntuación huérfana que deja el barrido al principio.
    texto = re.sub(r"^[\s,;:.·|-]+", "", texto)
    return texto.strip()


def _normalizar(palabra):
    palabra = unicodedata.normalize("NFKD", (palabra or "").lower())
    return "".join(c for c in palabra if not unicodedata.combining(c))


def es_termino_tecnico(palabra):
    """True si la palabra es ruido técnico y no debe etiquetar nada.

    Cubre la stop-list, selectores tipo st0/st1, colores hex
    (f5a623) y fusiones tipo f5a623st1 que salen al tokenizar CSS.
    """
    norm = _normalizar(palabra).strip(".-#")
    if not norm:
        return True
    if norm in PALABRAS_TECNICAS:
        return True
    if re.fullmatch(r"st\d+", norm):
        return True
    # Hex con letras y dígitos mezclados: f5a623, f5a623st1, a1b2c3.
    if (re.fullmatch(r"[0-9a-f]+", norm) and len(norm) >= 5
            and any(c.isdigit() for c in norm)
            and any(c.isalpha() for c in norm)):
        return True
    if re.fullmatch(r"[0-9a-f]{5,}st\d+", norm):
        return True
    return False


def filtrar_por_antiguedad(noticias, ahora_ts,
                            max_horas=MAX_ANTIGUEDAD_HORAS):
    """Descarta lo viejo antes de agrupar, sin inventar fechas.

    - Fecha conocida y más de max_horas: fuera (Verne 2021).
    - Sin fecha conocida: se conserva solo si su feed tiene alguna
      entrada reciente con fecha (el feed vive y esa pieza puede ser
      real sin fecha en el RSS), o si el feed no trae ninguna fecha
      (no hay referencia para juzgarlo y se prioriza no perder
      noticias reales). Si todas las fechas del feed son viejas, es
      un feed zombi y sus piezas sin fecha tampoco entran.
    """
    limite = ahora_ts - max_horas * 3600
    reciente_por_medio = {}
    con_fecha_por_medio = {}
    for n in noticias:
        medio = n.get("medio")
        if n.get("fecha_conocida", True) and n.get("fecha"):
            con_fecha_por_medio[medio] = True
            if n["fecha"] >= limite:
                reciente_por_medio[medio] = True
    filtradas = []
    for n in noticias:
        if n.get("fecha_conocida", True) and n.get("fecha"):
            if n["fecha"] >= limite:
                filtradas.append(n)
            continue
        medio = n.get("medio")
        if reciente_por_medio.get(medio) or not con_fecha_por_medio.get(medio):
            filtradas.append(n)
    return filtradas


def ordenar_grupos_portada(grupos, noticias):
    """Historias con >=2 medios primero; cobertura única al final.

    Dentro de cada bloque se conserva el orden recibido (tamaño de
    grupo), que ya viene de clusterizar. Una historia de un solo
    medio con dos piezas no es contraste editorial y no debe abrir
    la portada por delante de historias comparadas.
    """
    def es_comparada(grupo):
        return len({noticias[i]["medio"] for i in grupo}) >= 2
    comparadas = [g for g in grupos if es_comparada(g)]
    unicas = [g for g in grupos if not es_comparada(g)]
    return comparadas + unicas
