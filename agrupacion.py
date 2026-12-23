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
        es_propio = limpia[0].isupper() and norm not in PALABRAS_GENERICAS
        if norm.isdigit() and len(norm) >= 3:
            claves.add(norm)
        elif len(norm) >= 4 and norm not in PALABRAS_GENERICAS:
            claves.add(norm)
        elif es_propio and len(norm) >= 3:
            claves.add(norm)
    return claves


def comparten_historia(titulo_a, titulo_b):
    """True si dos titulares comparten entidad o palabra clave."""
    return bool(palabras_clave(titulo_a) & palabras_clave(titulo_b))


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
