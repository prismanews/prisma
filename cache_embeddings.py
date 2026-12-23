"""Caché de embeddings con invalidación por modelo.

Los vectores de dos modelos distintos no son comparables: si Prisma
cambia de modelo, la caché antigua debe descartarse entera. Para eso
la caché se guarda junto al nombre del modelo que la generó y solo se
reutiliza si coincide con el modelo actual.

Formato nuevo: {"modelo": <nombre>, "version": <n>, "embeddings": {clave: vector}}.
El formato antiguo era el diccionario de embeddings a secas, sin
nombre de modelo: se trata como inválido y se devuelve caché vacía,
sin romper nada.
"""

import logging
import os
import pickle

VERSION_CACHE = 1


def cargar_cache(ruta, modelo):
    """Devuelve los embeddings cacheados solo si son de este modelo."""
    if not os.path.exists(ruta):
        return {}
    try:
        with open(ruta, "rb") as f:
            datos = pickle.load(f)
    except Exception as e:
        logging.warning(f"Error cargando caché {ruta}: {e}")
        return {}
    if (not isinstance(datos, dict) or datos.get("modelo") != modelo
            or datos.get("version") != VERSION_CACHE):
        logging.info(
            f"Caché {ruta} de otro modelo (o formato antiguo): se descarta."
        )
        return {}
    embeddings = datos.get("embeddings")
    return embeddings if isinstance(embeddings, dict) else {}


def guardar_cache(ruta, modelo, embeddings):
    try:
        with open(ruta, "wb") as f:
            pickle.dump({"modelo": modelo, "version": VERSION_CACHE,
                         "embeddings": embeddings}, f)
    except Exception as e:
        logging.warning(f"Error guardando caché {ruta}: {e}")
