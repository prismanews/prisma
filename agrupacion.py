"""Agrupación de titulares de Prisma con doble condición.

Un titular solo entra en una tarjeta si se cumplen las dos cosas:

1. Cercanía semántica con el grupo (embeddings, como hasta ahora).
2. Alguna entidad o palabra clave compartida con un titular del grupo.

La segunda condición evita que una tarjeta derive por "ambiente parecido"
y acabe mezclando historias distintas (p. ej. lluvias/AEMET con censos
del siglo XVIII). Además se exige una similitud mínima con el titular
semilla del grupo, para que la tarjeta no se vaya alejando eslabón a
eslabón de la historia original.

Este módulo no carga el modelo de IA: recibe los embeddings ya calculados
y se puede probar con vectores sintéticos.
"""

import math
import re
import unicodedata

from ingesta import es_termino_tecnico

# Palabras frecuentes en titulares que no identifican una historia concreta.
PALABRAS_GENERICAS = {
    "gobierno", "espana", "espanol", "espanola", "hoy", "ayer", "manana",
    "nuevo", "nueva", "nuevos", "nuevas", "ultima", "ultimo", "tras",
    "sobre", "segun", "dice", "afirma", "asegura", "explica", "anos",
    "ano", "dia", "dias", "semana", "mes", "pais", "mundo", "parte",
    "caso", "forma", "vez", "veces", "hombre", "mujer", "persona",
    "personas", "gente", "casa", "calle", "ciudad", "pueblo", "millones",
    "euros", "porcentaje", "primera", "primero", "segunda", "segundo",
    "gran", "grande", "mayor", "menor", "mejor", "peor", "todos", "todas",
    "todo", "toda", "otro", "otra", "otros", "otras", "mismo", "misma",
    "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
    "para", "porque", "cuando", "donde", "como", "pero", "aunque",
    "tambien", "solo", "sola", "hasta", "desde", "entre", "contra",
    "ante", "durante", "mediante", "hacia", "segun", "sin", "con",
    "del", "las", "los", "una", "uno", "unos", "unas", "que", "por",
    "sus", "mas", "muy", "ya", "asi", "han", "hay", "fue", "son",
    "era", "ser", "estar", "tiene", "tienen", "puede", "pueden",
    "quiero", "quiere", "hace", "hacen", "deja", "dejan", "pone",
    "ponen", "llega", "llegan", "sigue", "siguen", "vuelve", "vuelven",
}


# Palabras que aparecen en muchas historias distintas: meses, días,
# referencias temporales y sustantivos de suceso muy comunes. Una sola
# coincidencia débil no basta para compartir tarjeta (casos reales
# 23/12/2026: «diciembre/miércoles» unió Bonoloto con La Promesa, y
# «dron» unió Finlandia con Irán). Hacen falta una entidad específica
# o al menos dos coincidencias débiles.
PALABRAS_DEBILES = {
    # Meses y días (español e inglés, titulares internacionales)
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "setiembre", "octubre", "noviembre",
    "diciembre", "lunes", "martes", "miercoles", "jueves", "viernes",
    "sabado", "domingo", "january", "february", "march", "april",
    "june", "july", "august", "september", "october", "november",
    "december", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
    # Referencias temporales y de formato
    "noticias", "noticia", "news", "directo", "ultima", "hora",
    "horas", "minutos", "tarde", "noche", "madrugada", "festivo",
    "puente", "navidad", "ano", "nuevo", "today", "yesterday",
    "tomorrow", "live", "latest",
    # Sustantivos de suceso comunes a historias muy distintas
    "dron", "drones", "drone", "ataque", "ataques", "guerra",
    "conflicto", "crisis", "acuerdo", "reunion", "visita", "viaje",
    "muerte", "muere", "fallece", "incendio", "accidente",
    "detenido", "detenida", "detienen", "juicio", "elecciones",
    "resultado", "resultados", "comprobar", "premios", "premiados",
}


def _normalizar(palabra):
    palabra = unicodedata.normalize("NFKD", palabra.lower())
    return "".join(c for c in palabra if not unicodedata.combining(c))


def palabras_clave(titulo):
    """Palabras que identifican la historia: entidades y términos propios.

    Se quedan las palabras de 4+ letras que no son genéricas, más
    cualquier palabra con mayúscula interna o inicial no genérica
    (nombres propios) aunque sea corta, y los números con unidad
    pegada tipo "11076" o "6.000" cuando aparecen.
    """
    claves = set()
    for bruto in re.findall(r"[\wÁÉÍÓÚÜÑáéíóúüñ.-]+", titulo or ""):
        limpia = bruto.strip(".-")
        if not limpia:
            continue
        norm = _normalizar(limpia)
        # Ruido técnico (CSS/SVG colado en el titular) nunca es
        # entidad: «fill», «f5a623st1» o «st0» no identifican nada.
        if es_termino_tecnico(norm):
            continue
        es_propio = limpia[0].isupper() and norm not in PALABRAS_GENERICAS
        if norm.isdigit() and len(norm) >= 3:
            claves.add(norm)
        elif len(norm) >= 4 and norm not in PALABRAS_GENERICAS:
            claves.add(norm)
        elif es_propio and len(norm) >= 3:
            claves.add(norm)
    return claves


def _es_debil(palabra):
    # Los años (2026) son referencia temporal, no entidad.
    if palabra.isdigit() and len(palabra) == 4 and palabra[:2] in ("19", "20"):
        return True
    return palabra in PALABRAS_DEBILES


def comparten_historia(titulo_a, titulo_b):
    """True si comparten entidad específica o dos coincidencias débiles.

    Una sola palabra genérica o temporal («diciembre», «dron»,
    «noticias») no identifica una historia y no basta.
    """
    compartidas = palabras_clave(titulo_a) & palabras_clave(titulo_b)
    fuertes = [p for p in compartidas if not _es_debil(p)]
    if fuertes:
        return True
    return len(compartidas) >= 2


def _coseno(a, b):
    num = sum(x * y for x, y in zip(a, b))
    den = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return num / den if den else 0.0


def _centroide(embeddings, indices):
    dim = len(embeddings[indices[0]])
    return [sum(embeddings[i][d] for i in indices) / len(indices) for d in range(dim)]


def clusterizar_con_guardia(embeddings, titulos, umbral_cluster=0.63,
                            umbral_semilla=0.55):
    """Agrupa índices de titulares con doble condición.

    embeddings: secuencia de vectores (listas o arrays convertibles).
    titulos: titular de cada embedding, en el mismo orden.
    Devuelve grupos de 2+ índices, ordenados de mayor a menor.
    """
    emb = [[float(x) for x in vector] for vector in embeddings]
    grupos = []

    for i, vector in enumerate(emb):
        candidatos = []
        for g_idx, grupo in enumerate(grupos):
            score = _coseno(vector, _centroide(emb, grupo))
            if score > umbral_cluster:
                candidatos.append((score, g_idx))
        candidatos.sort(reverse=True)

        colocado = False
        for _score, g_idx in candidatos:
            grupo = grupos[g_idx]
            # Guardia 1: misma historia que algún titular del grupo.
            if not any(comparten_historia(titulos[i], titulos[j]) for j in grupo):
                continue
            # Guardia 2: no alejarse de la historia semilla del grupo.
            if _coseno(vector, emb[grupo[0]]) < umbral_semilla:
                continue
            grupo.append(i)
            colocado = True
            break

        if not colocado:
            grupos.append([i])

    grupos = [g for g in grupos if len(g) >= 2]
    grupos.sort(key=len, reverse=True)
    return grupos


def etiqueta_medios(num_medios, sufijo_singular="", sufijo_plural=""):
    """«1 medio» en singular; «N medios» en plural, con sufijo opcional."""
    if num_medios == 1:
        return f"1 medio{sufijo_singular}"
    return f"{num_medios} medios{sufijo_plural}"
