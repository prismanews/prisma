"""Mapa de enfoques y «lo que no cuentan» de cada tarjeta (HTML puro).

Sin modelo ni red: recibe clasificaciones ya calculadas (sesgo.py) y
listas de medios, y devuelve HTML/CSS simple, legible en móvil y en
oscuro con las variables de prisma.css. Sin librerías externas.

Mapa de enfoques: una fila por medio sobre un eje
progresista-conservador. Solo se pinta punto si hay orientación
estimada; un medio sin señal clara o con enfoque mixto se muestra
como texto, nunca como un punto ideológico en el centro. No se
muestran porcentajes por medio: la posición es una estimación del
encuadre de sus titulares en esta historia, no una medida exacta ni
la ideología del medio.

Lo que no cuentan: medios analizados que no han publicado sobre la
historia dentro de los feeds y del periodo analizados. Nunca se
afirma una omisión deliberada: puede no haber llegado al feed, estar
fuera del periodo o simplemente no haberlo publicado aún.
"""

import html

# A partir de aquí la lista de ausentes va plegada para no saturar.
MAX_AUSENTES_EN_LINEA = 6

_ETIQUETA_SIN_PUNTO = {
    "sin_senal": "sin señal clara",
    "mixto": "enfoque mixto",
    "insuficiente": "datos insuficientes",
}


def html_mapa_enfoques(filas):
    """filas: [{medio, estado, posicion}] con posicion 0-100 o None.

    Devuelve cadena vacía si no hay comparación posible (menos de 2
    medios) o si ningún medio tiene orientación estimada: en ese
    caso la cabecera de la tarjeta ya dice «sin señal» y un mapa
    vacío solo añadiría ruido.
    """
    if len(filas) < 2:
        return ""
    if not any(f.get("posicion") is not None for f in filas):
        return ""
    partes = [
        '<div class="mapa-enfoques" role="img" '
        'aria-label="Mapa de enfoques por medio en esta historia">',
        '<div class="mapa-eje"><span>← Progresista</span>'
        "<span>Conservador →</span></div>",
    ]
    for fila in filas:
        medio = html.escape(str(fila["medio"]))
        posicion = fila.get("posicion")
        if posicion is not None:
            lado = "prog" if posicion < 50 else "cons"
            pista = (
                f'<span class="mapa-punto {lado}" '
                f'style="left: {posicion}%" '
                f'title="{medio}: orientación estimada de sus titulares">'
                "</span>"
            )
        else:
            etiqueta = _ETIQUETA_SIN_PUNTO.get(fila.get("estado"),
                                               "sin señal clara")
            pista = f'<span class="mapa-sin-senal">{etiqueta}</span>'
        partes.append(
            f'<div class="mapa-fila"><span class="mapa-medio">{medio}</span>'
            f'<span class="mapa-pista">{pista}</span></div>'
        )
    partes.append("</div>")
    return "\n".join(partes) + "\n"


def medios_ausentes(medios_analizados, medios_presentes):
    """Analizados que no están en la historia, únicos y ordenados."""
    presentes = set(medios_presentes)
    return sorted(set(medios_analizados) - presentes)


def _enumerar(nombres):
    nombres = [html.escape(str(n)) for n in nombres]
    if len(nombres) == 1:
        return nombres[0]
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def html_lo_que_no_cuentan(ausentes, total_analizados):
    """Bloque discreto con el matiz de feeds y periodo analizados."""
    if not ausentes:
        return (
            '<p class="no-cuentan">Lo que no cuentan: todos los medios '
            "analizados han publicado sobre esta historia en los feeds "
            "y el periodo analizados.</p>\n"
        )
    if len(ausentes) <= MAX_AUSENTES_EN_LINEA:
        verbo = "ha" if len(ausentes) == 1 else "han"
        return (
            f'<p class="no-cuentan">Lo que no cuentan: '
            f"{_enumerar(ausentes)} no {verbo} publicado sobre esta "
            "historia en los feeds y el periodo analizados.</p>\n"
        )
    lista = ", ".join(html.escape(str(m)) for m in ausentes)
    return (
        '<details class="no-cuentan-plegable">'
        f"<summary>Lo que no cuentan: {len(ausentes)} de "
        f"{total_analizados} medios analizados no han publicado sobre "
        "esta historia en los feeds y el periodo analizados</summary>"
        f'<p class="no-cuentan-lista">{lista}</p>'
        "</details>\n"
    )
