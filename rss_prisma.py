#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PRISMA - Generador principal (VERSIÓN MEJORADA CON MODO VIGILANTE Y ANÁLISIS DE ENFOQUES)
"""

import feedparser
import re
import html as html_mod
import random
from datetime import datetime
from collections import Counter
import numpy as np
import hashlib
import json
import os
import time
import calendar
import logging
import urllib.request
import socket
import urllib.parse
from difflib import SequenceMatcher
from typing import List, Dict, Any, Tuple
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, as_completed

from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

# ========== IMPORTAR CONFIGURACIÓN Y FEEDS ==========
from config import *
from feeds import (feeds_espanoles, feeds_internacionales,
                   feeds_internacionales_info)
from espana import (agrupar_historias, es_relevante_espana,
                    html_tarjetas_espana, resumen_cabecera)
from agrupacion import clusterizar_con_guardia, etiqueta_medios
from cache_embeddings import cargar_cache, guardar_cache
from sesgo import (REFERENCIAS_PROGRESISTAS, REFERENCIAS_CONSERVADORAS,
                   EXPLICACION_INDICADOR, similitud_top_k, clasificar_encuadre,
                   clasificar_medio, posicion_mapa)
from enfoques import (html_lo_que_no_cuentan, html_mapa_enfoques,
                      medios_ausentes)
from historias import (actualizar_historico, cargar_historico, clave_historia,
                       etiqueta_tiempo, fecha_iso as fecha_iso_noticia,
                       guardar_historico, preparar_tarjeta, etiqueta_noticias_mas)

from tema import HTML_SELECTOR_TEMA, SCRIPT_TEMA_HEAD
from fichas import (DIR_FICHAS, MAX_MEDIOS_FICHA, escribir_fichas,
                    etiqueta_enfoque, html_vista_previa, nombre_ficha,
                    nombre_vista_previa, png_ficha, url_vista_previa)
from explora import (cita_historia, csv_historia, html_explora, nombre_csv,
                     preparar_historias)
from ingesta import (es_termino_tecnico, filtrar_por_antiguedad,
                     limpiar_html as _limpiar_html_ingesta,
                     ordenar_grupos_portada)

HISTORICO_FILE = "historico_historias.json"
URL_PRISMA = "https://prismanews.github.io/prisma/"


# ========== CONFIGURAR LOGGING ==========
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)

# ========== MODELO IA ==========
modelo = SentenceTransformer(MODELO_EMBEDDINGS)

# ========== REFERENCIAS DE ENCUADRE (ver sesgo.py) ==========
referencias_politicas = {
    "progresista": modelo.encode(REFERENCIAS_PROGRESISTAS),
    "conservador": modelo.encode(REFERENCIAS_CONSERVADORAS),
}

# ========== FUNCIONES DE UTILIDAD ==========
def limpiar_html(texto):
    # Bloques style/script/svg, etiquetas, entidades y CSS suelto
    # fuera (ver ingesta.py: caso Yorokobu 23/12/2026).
    return _limpiar_html_ingesta(texto)

def limpiar(texto):
    texto = texto.lower()
    texto = re.sub(r'[^\w\s]', '', texto)
    palabras = texto.split()
    return [p for p in palabras if p not in STOPWORDS and len(p) > 3
            and not es_termino_tecnico(p)]

def get_embedding_cache_key(texto):
    return hashlib.md5(texto.encode('utf-8')).hexdigest()

def cargar_cache_embeddings():
    # La caché se invalida sola si cambió el modelo de embeddings:
    # mezclar vectores de dos modelos daría similitudes sin sentido.
    return cargar_cache(CACHE_FILE, MODELO_EMBEDDINGS)

def guardar_cache_embeddings(cache):
    guardar_cache(CACHE_FILE, MODELO_EMBEDDINGS, cache)

def son_duplicados_texto(texto1, texto2, umbral_texto=0.8):
    if not texto1 or not texto2:
        return False
    ratio = SequenceMatcher(None, texto1.lower(), texto2.lower()).ratio()
    return ratio > umbral_texto

def extraer_fecha_noticia(entry):
    """(timestamp, conocida). feedparser entrega la fecha en UTC."""
    try:
        if hasattr(entry, 'published_parsed') and entry.published_parsed:
            return calendar.timegm(entry.published_parsed), True
        elif hasattr(entry, 'updated_parsed') and entry.updated_parsed:
            return calendar.timegm(entry.updated_parsed), True
    except Exception:
        pass
    return time.time(), False

def obtener_feed_seguro(url, medio, max_intentos=2):
    for intento in range(max_intentos):
        try:
            headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
            feed = feedparser.parse(url, request_headers=headers)
            if not feed.bozo or intento == max_intentos-1:
                return feed
            time.sleep(1)
        except Exception as e:
            if intento == max_intentos-1:
                logging.error(f"Error feed {medio} tras {max_intentos} intentos: {e}")
            time.sleep(1)
    return None    

def menciona_espana(texto):
    """Detecta si el texto menciona España (versión multilingüe mejorada)"""
    if not texto:
        return False
    texto_lower = texto.lower()
    
    for keyword in KEYWORDS_ESPANA:
        if keyword.lower() in texto_lower:
            return True
    
    patrones = [
        r'\bspanish\b', r'\bspain\b', r'\besp(a|á)ñol\b', r'\bespaña\b',
        r'\bmadrid\b', r'\bbarcelona\b', r'\bcatalonia\b', r'\bbasque\b',
        r'pedro sánchez', r'\bfeijóo\b', r'\bvox\b', r'\bpsoe\b', r'\bpp\b',
    ]
    
    for patron in patrones:
        if re.search(patron, texto_lower):
            return True
    
    return False

# ========== RECOGER NOTICIAS PARALELO ==========
def recoger_noticias_paralelo(feeds_dict, max_por_feed, max_total, filtrar_espana=False):
    noticias = []
    
    with ThreadPoolExecutor(max_workers=10) as executor:
        future_to_medio = {}
        for medio, url in feeds_dict.items():
            future = executor.submit(obtener_feed_seguro, url, medio)
            future_to_medio[future] = medio
        for future in as_completed(future_to_medio):
            medio = future_to_medio[future]
            feed = future.result()
            if not feed:
                continue
            
            try:
                candidatas = []
                for entry in feed.entries:
                    if "title" in entry and "link" in entry:
                        titulo = limpiar_html(entry.title)
                        resumen = limpiar_html(entry.summary) if hasattr(entry, "summary") else ""
                        
                        if filtrar_espana and not es_relevante_espana(titulo, resumen):
                            # Entidad española real en el titular (o
                            # doble señal en el resumen): una mención
                            # débil tipo «congreso» o «Valencia» ya
                            # no cuela intrusos (ver espana.py).
                            continue
                        
                        fecha_noticia, fecha_conocida = extraer_fecha_noticia(entry)
                        if not titulo:
                            continue
                        candidatas.append({
                            "medio": medio,
                            "titulo": titulo,
                            "resumen": resumen,
                            "link": entry.link.strip(),
                            "fecha": fecha_noticia,
                            "fecha_conocida": fecha_conocida
                        })
                # Antigüedad dura antes de recortar/agrupar: fecha
                # conocida de más de 72 h fuera (feed zombi tipo
                # Verne 2021); sin fecha, ver ingesta.py.
                candidatas = filtrar_por_antiguedad(candidatas, time.time())
                candidatas.sort(key=lambda x: x["fecha"], reverse=True)
                noticias.extend(candidatas[:max_por_feed])
            except Exception as e:
                logging.error(f"Error procesando entradas de {medio}: {e}")
    
    noticias.sort(key=lambda x: x["fecha"], reverse=True)
    return noticias[:max_total]

# ========== CALCULAR EMBEDDINGS CON CACHÉ ==========
def calcular_embeddings(noticias, embedding_cache):
    titulos = [n["titulo"] for n in noticias]
    embeddings_list = []
    titulos_procesar = []
    indices_procesar = []
    
    for i, titulo in enumerate(titulos):
        key = get_embedding_cache_key(titulo)
        if key in embedding_cache:
            embeddings_list.append(np.array(embedding_cache[key]))
        else:
            titulos_procesar.append(titulo)
            indices_procesar.append(i)
    
    if titulos_procesar:
        nuevos = modelo.encode(titulos_procesar, batch_size=32, show_progress_bar=False)
        
        for idx, emb in zip(indices_procesar, nuevos):
            key = get_embedding_cache_key(titulos[idx])
            embedding_cache[key] = emb.tolist()
        
        emb_completos = [None] * len(titulos)
        j = 0
        for i in range(len(titulos)):
            if i in indices_procesar:
                emb_completos[i] = nuevos[j]
                j += 1
            else:
                key = get_embedding_cache_key(titulos[i])
                emb_completos[i] = np.array(embedding_cache[key])
        
        embeddings = np.array(emb_completos)
    else:
        embeddings = np.array(embeddings_list)
    
    return embeddings

# ========== DEDUPLICACIÓN ==========
def deduplicar_noticias(noticias, embeddings):
    filtradas = []
    emb_filtrados = []
    links_vistos = set()
    
    for i, emb in enumerate(embeddings):
        n = noticias[i]
        if n["link"] in links_vistos:
            continue
        
        if not emb_filtrados:
            filtradas.append(n)
            emb_filtrados.append(emb)
            links_vistos.add(n["link"])
            continue
        
        sims = cosine_similarity([emb], emb_filtrados)[0]
        
        if max(sims) < UMBRAL_DUPLICADO:
            es_duplicado_texto = any(
                son_duplicados_texto(n["titulo"], fn["titulo"])
                for fn in filtradas
            )
            if not es_duplicado_texto:
                filtradas.append(n)
                emb_filtrados.append(emb)
                links_vistos.add(n["link"])
    
    return filtradas, np.array(emb_filtrados)

# ========== CLUSTERING ==========
def clusterizar(embeddings, noticias=None):
    """Agrupa titulares con doble condición (ver agrupacion.py).

    Además de la cercanía semántica, un titular solo entra en una
    tarjeta si comparte entidad o palabra clave con algún titular del
    grupo y no se aleja de la historia semilla. Sin noticias no hay
    titulares que comprobar y se mantiene el comportamiento anterior.
    """
    if noticias is None:
        titulos = [""] * len(embeddings)
    else:
        titulos = [n["titulo"] for n in noticias]
    return clusterizar_con_guardia(
        embeddings, titulos,
        umbral_cluster=UMBRAL_CLUSTER,
        umbral_semilla=UMBRAL_CLUSTER_SEMILLA,
    )

# ========== ANÁLISIS DE ENCUADRE (ver sesgo.py) ==========
def _sims_encuadre(emb):
    # emb puede ser matriz de titulares o un centroide ya calculado.
    emb = np.atleast_2d(emb)
    centroide = np.mean(emb, axis=0).reshape(1, -1)
    sim_prog = similitud_top_k(
        cosine_similarity(centroide, referencias_politicas["progresista"])[0])
    sim_cons = similitud_top_k(
        cosine_similarity(centroide, referencias_politicas["conservador"])[0])
    return sim_prog, sim_cons

def analizar_sesgo(indices, noticias):
    """(clasificación de la tarjeta, filas del mapa por medio).

    Una sola codificación: media de centroides por medio (un voto
    por medio) para la cabecera y centroide de cada medio para su
    fila del mapa.
    Sin orientación consistente, la fila va sin punto (posicion None).
    """
    textos = [noticias[i]["titulo"] for i in indices]
    if len(textos) < 2:
        return clasificar_encuadre(0.0, 0.0, len(textos)), []
    emb = modelo.encode(textos, batch_size=16, show_progress_bar=False)
    por_medio = {}
    for posicion, i in enumerate(indices):
        por_medio.setdefault(noticias[i]["medio"], []).append(posicion)
    # Un voto por medio: el % de la tarjeta es la media de los
    # centroides de cada medio, no de todos los titulares. Así una
    # segunda aportación no pesa doble y el porcentaje cuadra con
    # las filas del mapa (cada fila valora solo su medio; por eso
    # puede salir «sin señal clara» aunque el conjunto oriente).
    centroides_medio = [np.mean(emb[pos], axis=0)
                        for pos in por_medio.values()]
    sesgo = clasificar_encuadre(
        *_sims_encuadre(np.array(centroides_medio)), len(por_medio))
    filas = []
    for medio, posiciones in por_medio.items():
        clasificacion = clasificar_medio(*_sims_encuadre(emb[posiciones]))
        filas.append({
            "medio": medio,
            "estado": clasificacion["estado"],
            "posicion": posicion_mapa(clasificacion),
        })
    # Con punto, de progresista a conservador; sin punto, al final
    # por orden alfabético, para que el mapa se lea de un vistazo.
    filas.sort(key=lambda f: (f["posicion"] is None,
                              f["posicion"] if f["posicion"] is not None else 0,
                              f["medio"]))
    return sesgo, filas

def titular_prisma(indices, noticias):
    palabras = []
    for i in indices:
        palabras += limpiar(noticias[i]["titulo"])
    
    comunes = [p for p, _ in Counter(palabras).most_common(10)]
    # Ni genéricas ni el nombre del medio: «Tema: Verne, nuestro y
    # gran» no etiqueta una historia, etiqueta el ruido.
    blacklist = {"gobierno", "españa", "hoy", "última", "nuevo", "tras",
                 "sobre", "según", "dice", "años", "afirma", "asegura",
                 "nuestro", "nuestra", "nuestros", "nuestras", "gran",
                 "grande", "primer", "primera", "último", "nueva"}
    blacklist |= {w.lower() for i in indices
                  for w in re.split(r"[^\w]+", noticias[i]["medio"]) if w}
    comunes = [p for p in comunes if p not in blacklist][:4]
    
    if len(comunes) >= 3:
        tema = f"{comunes[0]}, {comunes[1]} y {comunes[2]}"
    elif len(comunes) == 2:
        tema = f"{comunes[0]} y {comunes[1]}"
    elif comunes:
        tema = comunes[0]
    else:
        tema = "actualidad"
    
    tema = tema.capitalize()
    if len(tema) > 40:
        tema = tema[:37] + "..."
    
    prefijos = ["Claves:", "En foco:", "Hoy:", "Tema:", "Portada:", "Relevante:"]
    return f"{random.choice(prefijos)} {tema}"

def resumen_prisma(indices, noticias):
    # indices ya son los de la tarjeta visible (sin duplicados):
    # medios únicos y titulares/aportaciones se cuentan aparte,
    # la segunda aportación no suma un medio.
    medios = [noticias[i]["medio"] for i in indices]
    titulos = [noticias[i]["titulo"] for i in indices]
    
    angulos = []
    if len(set(medios)) > 3:
        angulos.append("múltiples perspectivas")
    if len(set(medios)) > 5:
        angulos.append("amplia cobertura mediática")
    
    palabras_pos = {"acuerdo", "mejora", "éxito", "avance", "logro", "beneficio", "positivo"}
    palabras_neg = {"crisis", "conflicto", "problema", "preocupación", "riesgo", "amenaza", "grave"}
    
    texto_completo = " ".join(titulos).lower()
    pos = sum(1 for p in palabras_pos if p in texto_completo)
    neg = sum(1 for p in palabras_neg if p in texto_completo)
    
    if pos > neg + 2:
        sentimiento = "tono positivo"
        emoji = "📈"
    elif neg > pos + 2:
        sentimiento = "tono preocupante"
        emoji = "📉"
    else:
        sentimiento = "tono equilibrado"
        emoji = "📊"
    
    return {
        "num_medios": len(set(medios)),
        "num_titulares": len(titulos),
        "cobertura_unica": len(set(medios)) == 1,
        "sentimiento": sentimiento,
        "angulos": angulos,
        "emoji": emoji
    }

# ========== BÚSQUEDA SEMÁNTICA PARA MODO VIGILANTE ==========
def buscar_noticias_semantico(consulta, noticias, embedding_cache, top_n=50):
    if not consulta or not noticias:
        return []
    
    key_consulta = get_embedding_cache_key(consulta)
    if key_consulta in embedding_cache:
        emb_consulta = np.array(embedding_cache[key_consulta])
    else:
        emb_consulta = modelo.encode([consulta])[0]
        embedding_cache[key_consulta] = emb_consulta.tolist()
    
    titulos = [n["titulo"] for n in noticias]
    embeddings_noticias = []
    indices_validos = []
    
    for i, titulo in enumerate(titulos):
        key = get_embedding_cache_key(titulo)
        if key in embedding_cache:
            embeddings_noticias.append(np.array(embedding_cache[key]))
            indices_validos.append(i)
        else:
            emb = modelo.encode([titulo])[0]
            embedding_cache[key] = emb.tolist()
            embeddings_noticias.append(emb)
            indices_validos.append(i)
    
    if not embeddings_noticias:
        return []
    
    embeddings_noticias = np.array(embeddings_noticias)
    similitudes = cosine_similarity([emb_consulta], embeddings_noticias)[0]
    
    resultados = []
    for idx, sim in zip(indices_validos, similitudes):
        if sim > 0.5:
            resultados.append({
                "noticia": noticias[idx],
                "similitud": sim
            })
    
    resultados.sort(key=lambda x: x["similitud"], reverse=True)
    return [r["noticia"] for r in resultados[:top_n]]

# ========== GENERAR INDEX.HTML ==========
def generar_index_html(noticias, grupos, fecha_legible, fecha_iso, cachebuster, medios_unicos):
    html = f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    {SCRIPT_TEMA_HEAD}
    <title>Prisma | Comparador IA de noticias</title>
    <meta name="description" content="Analizamos automáticamente {medios_unicos} medios para detectar enfoques editoriales, sesgos y tendencias, actualizado cada dos horas.">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="https://prismanews.github.io/prisma/">
    <meta property="og:type" content="website">
    <meta property="og:site_name" content="Prisma">
    <meta property="og:locale" content="es_ES">
    <meta property="og:title" content="Prisma | Comparador IA de noticias">
    <meta property="og:description" content="Cómo cuentan la misma historia {medios_unicos} medios: enfoques, encuadres y evolución de los titulares, actualizado cada dos horas.">
    <meta property="og:image" content="https://prismanews.github.io/prisma/Logo.PNG">
    <meta property="og:url" content="https://prismanews.github.io/prisma/">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="Prisma | Comparador IA de noticias">
    <meta name="twitter:description" content="Cómo cuentan la misma historia {medios_unicos} medios, actualizado cada dos horas.">
    <meta name="twitter:image" content="https://prismanews.github.io/prisma/Logo.PNG">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=yes">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">
    
    <!-- Google Analytics -->
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-9WZC3GQSN8"></script>
    <script>
        window.dataLayer = window.dataLayer || [];
        function gtag(){{dataLayer.push(arguments);}}
        gtag('js', new Date());
        gtag('config', 'G-9WZC3GQSN8');
    </script>
    
    <link rel="stylesheet" href="prisma.css?v={cachebuster}">
    <style>
        .buscador-rapido {{
            background: var(--bg-primary);
            border-radius: var(--radius-lg);
            padding: 20px 24px;
            margin-bottom: 28px;
            border: 1px solid var(--border-light);
            box-shadow: var(--shadow-sm);
        }}
        .buscador-rapido form {{
            display: flex;
            gap: 12px;
            align-items: center;
            flex-wrap: wrap;
        }}
        .buscador-rapido input {{
            flex: 1;
            min-width: 250px;
            padding: 10px 18px;
            border-radius: 40px;
            border: 1px solid var(--border-medium);
            background: var(--bg-primary);
            color: var(--text-primary);
            font-size: 14px;
        }}
        .buscador-rapido button {{
            padding: 10px 24px;
            border-radius: 40px;
            background: var(--primary);
            color: white;
            font-weight: 600;
            border: none;
            cursor: pointer;
            transition: var(--transition);
            font-size: 14px;
        }}
        .buscador-rapido button:hover {{
            background: var(--primary-dark);
            transform: translateY(-2px);
            box-shadow: var(--shadow-primary);
        }}
        .noticia-fecha {{ color: var(--text-secondary, #888); font-size: 12px; white-space: nowrap; }}
        .segunda-aportacion {{ color: var(--text-secondary, #888); font-size: 12px; }}
        .compartir-historia {{ font-size: 13px; margin-top: 10px; }}
        .citar-historia {{ margin-top: 2px; }}
        .cita-manual {{ font-size: 12px; margin-top: 2px; color: var(--text-secondary, #888); }}
        .cita-manual summary {{ cursor: pointer; padding: 4px 0; }}
        .cita-manual p {{ margin: 4px 0 0; line-height: 1.5; user-select: all; }}
        .ver-mas {{
            margin-top: 12px;
            border: 1px solid var(--border-light);
            border-radius: var(--radius-md);
            background: var(--bg-secondary);
        }}
        .ver-mas summary {{
            padding: 10px 14px;
            cursor: pointer;
            color: var(--primary);
            font-weight: 600;
            font-size: 13px;
            list-style: none;
            position: relative;
        }}
        .ver-mas summary::after {{
            content: "▼";
            font-size: 10px;
            position: absolute;
            right: 14px;
            transition: transform 0.2s;
        }}
        .ver-mas[open] summary::after {{
            transform: rotate(180deg);
        }}
        .ver-mas .noticias-extra {{
            padding: 0 14px 14px 14px;
            border-top: 1px solid var(--border-light);
        }}
    </style>
</head>
<body>
    <header class="header glass">
        <div class="header-content">
            <div class="logo">
                <img src="Logo.PNG" class="logo-img" alt="Prisma" onerror="this.style.display='none'">
                <a href="index.html" class="logo-link">PRISMA</a>
            </div>
            <div class="header-text">
                <p class="claim">EL COMPARADOR DE MEDIOS CON IA</p>
                <p class="explicacion">Analizamos automáticamente <strong>{medios_unicos} medios</strong> para detectar <strong>enfoques editoriales, sesgos y tendencias</strong>, actualizado cada dos horas.<br><span class="highlight">Entiende cómo te cuentan la actualidad.</span></p>
                <div class="stats">📰 {medios_unicos} medios · <time datetime="{fecha_iso}">Actualizado: {fecha_legible}</time></div>
            </div>
            <nav class="nav">
                <a href="index.html" class="active">Inicio</a>
                <a href="explora.html">🔎 Explora</a>
                <a href="sobre.html">Sobre Prisma</a>
                <a href="espana.html">🌍 España en el mundo</a>
                <a href="mailto:ovalero@gmail.com">Contacto</a>
            </nav>
            {HTML_SELECTOR_TEMA}
        </div>
    </header>

    <div class="container">
        <div class="filtro-container">
            <label for="filtro-medio">📋 Filtrar por medio:</label>
            <select id="filtro-medio">
                <option value="todos">Todos los medios</option>
'''
    
    medios_lista = sorted(set(n["medio"] for n in noticias))
    for medio in medios_lista:
        html += (f'                <option value="{html_mod.escape(medio, quote=True)}">'
                 f'{html_mod.escape(medio)}</option>\n')
    
    html += '''            </select>
        </div>
'''
    
    fichas = {}
    # Comparadas (>=2 medios) antes que cobertura única.
    grupos = ordenar_grupos_portada(grupos, noticias)
    for i, grupo in enumerate(grupos[:15]):
        # Todo se cuenta sobre la tarjeta visible: resumen, mapa,
        # lista y «lo que no cuentan» cuadran entre sí.
        tarjeta = preparar_tarjeta(grupo, noticias)
        indices_tarjeta = [item["indice"] for item in tarjeta]
        sesgo, filas_mapa = analizar_sesgo(indices_tarjeta, noticias)
        resumen = resumen_prisma(indices_tarjeta, noticias)
        titular = titular_prisma(indices_tarjeta, noticias)

        medios_grupo = sorted({noticias[j]["medio"]
                               for j in indices_tarjeta})
        medios_str = html_mod.escape(json.dumps(medios_grupo, ensure_ascii=False), quote=True)
        
        html += f'''
        <div class="card" id="historia-{i + 1}" data-medios="{medios_str}">
            <h2>{titular}</h2>
            <div class="resumen">
                {resumen['emoji']} <strong>Resumen IA:</strong>
                {etiqueta_medios(resumen['num_medios'])} · {resumen['num_titulares']} {'titular' if resumen['num_titulares'] == 1 else 'titulares'}{' · Cobertura única' if resumen['cobertura_unica'] else ''} · {resumen['sentimiento']} ·
                {', '.join(resumen['angulos']) if resumen['angulos'] else 'enfoque directo'}
            </div>
            <div class="sesgo-simple">
                <div class="sesgo-header">
                    <span class="sesgo-texto">{sesgo['texto']}</span>
                    <span class="sesgo-info" title="{EXPLICACION_INDICADOR}">ⓘ</span>
                </div>
'''
        
        if sesgo['pct_prog'] is not None:
            html += f"""
                <div class="sesgo-barra">
                    <div class="barra-progresista" style="width: {sesgo['pct_prog']}%;"></div>
                    <div class="barra-conservadora" style="width: {sesgo['pct_cons']}%;"></div>
                </div>
                <div class="sesgo-etiquetas">
                    <span>Progresista {sesgo['pct_prog']}%</span>
                    <span>Conservador {sesgo['pct_cons']}%</span>
                </div>
                <p class="sesgo-nota">Porcentaje del conjunto, un voto por medio; cada fila del mapa valora solo ese medio y puede salir «sin señal clara».</p>
"""
        # Mapa de enfoques: dónde cae cada medio en esta historia.
        html += html_mapa_enfoques(filas_mapa)
        html += "            </div>\n"

        # Línea de tiempo: titulares en orden cronológico, sin duplicar
        # medio con titulares casi idénticos, con hora y tiempo relativo.
        ahora_ts = time.time()

        def fila_titular(item):
            n = item["noticia"]
            tiempo = etiqueta_tiempo(n, ahora_ts)
            marca = ""
            if tiempo:
                marca = (f' <time class="noticia-fecha" datetime="{fecha_iso_noticia(n["fecha"])}">'
                         f"{tiempo}</time>")
            segunda = ' <span class="segunda-aportacion">(segunda aportación)</span>' if item["segunda_aportacion"] else ""
            return (f'<p><strong>{n["medio"]}:</strong>{segunda} '
                    f'<a href="{n["link"]}" target="_blank" rel="noopener">{n["titulo"]}</a>{marca}</p>\n')

        for item in tarjeta[:3]:
            html += fila_titular(item)

        if len(tarjeta) > 3:
            resto = len(tarjeta) - 3
            html += f'''
            <details class="ver-mas">
                <summary>{etiqueta_noticias_mas(resto)} · línea de tiempo completa</summary>
                <div class="noticias-extra">
'''
            for item in tarjeta[3:]:
                html += fila_titular(item)
            html += '''
                </div>
            </details>
'''

        # Lo que no cuentan: ausentes en los feeds y el periodo
        # analizados, sin afirmar omisión deliberada (ver enfoques.py).
        html += html_lo_que_no_cuentan(
            medios_ausentes(medios_lista, medios_grupo), len(medios_lista))

        # Compartir esta historia (enlaces simples, sin JS pesado)
        texto_compartir = urllib.parse.quote(
            f"En Prisma: {titular} — cómo lo cuentan {etiqueta_medios(resumen['num_medios'])}")
        url_historia = f"{URL_PRISMA}#historia-{i + 1}"
        # Ficha compartible (PNG 1080x1350) en fichas/: un titular
        # por medio, enfoque solo si hay orientación estimada.
        enfoque_por_medio = {f["medio"]: etiqueta_enfoque(f)
                             for f in filas_mapa}
        items_ficha, medios_vistos = [], set()
        for item in tarjeta:
            n = item["noticia"]
            if n["medio"] in medios_vistos:
                continue
            medios_vistos.add(n["medio"])
            items_ficha.append({
                "medio": n["medio"], "titulo": n["titulo"],
                "hora": etiqueta_tiempo(n, ahora_ts),
                "enfoque": enfoque_por_medio.get(n["medio"]),
            })
            if len(items_ficha) >= MAX_MEDIOS_FICHA:
                break
        fichas[nombre_ficha(i + 1)] = png_ficha(
            titular, items_ficha, fecha_legible, url_historia,
            total_medios=resumen['num_medios'])
        fichas[nombre_vista_previa(i + 1)] = html_vista_previa(
            titular, i + 1, url_historia)
        # Datos descargables (CSV) de la historia, en fichas/ para no
        # necesitar carpeta nueva en el workflow: medio, titular,
        # fecha/hora ISO, URL y enfoque solo si hay señal. La cita
        # automática se genera desde estos mismos items.
        items_datos = [{
            "medio": item["noticia"]["medio"],
            "titulo": item["noticia"]["titulo"],
            "fecha": item["noticia"].get("fecha") or 0,
            "fecha_conocida": item["noticia"].get("fecha_conocida", True),
            "link": item["noticia"]["link"],
            "enfoque": enfoque_por_medio.get(item["noticia"]["medio"]),
        } for item in tarjeta]
        fichas[nombre_csv(i + 1)] = csv_historia(items_datos)
        # WhatsApp/X apuntan a la vista previa pública: es la URL
        # cuyo og:image (la ficha PNG) leen. «copiar enlace», en
        # cambio, copia la historia completa en portada
        # (index.html#historia-N), no la ficha.
        url_compartir = url_vista_previa(i + 1)
        cita = cita_historia(titular, items_datos, url_compartir,
                             ahora_ts)
        cita_attr = html_mod.escape(cita, quote=True)
        # «cita» y «datos» en línea discreta propia: en móvil la de
        # compartir ya va justa y ningún enlace queda aislado.
        html += f'''
            <p class="compartir-historia">Compartir:
                <a href="https://wa.me/?text={texto_compartir}%20{url_compartir}" target="_blank" rel="noopener">WhatsApp</a> ·
                <a href="https://twitter.com/intent/tweet?text={texto_compartir}&url={url_compartir}" target="_blank" rel="noopener">X</a> ·
                <a href="{url_historia}" onclick="return copiarEnlacePrisma(this, '{url_historia}')">copiar enlace</a> ·
                <a href="{DIR_FICHAS}/{nombre_vista_previa(i + 1)}">ficha</a>
            </p>
            <p class="compartir-historia citar-historia">Para citar:
                <a href="#" data-cita="{cita_attr}" onclick="return copiarCitaPrisma(this)">cita</a> ·
                <a href="{DIR_FICHAS}/{nombre_csv(i + 1)}" download>datos</a>
            </p>
            <details class="cita-manual">
                <summary>cita en texto, para copiar a mano</summary>
                <p>{html_mod.escape(cita)}</p>
            </details>
        </div>
'''
    
    # Fichas de esta generación; escribir_fichas limpia las antiguas.
    # OJO workflow: hay que añadir fichas/ al git add para publicarlas.
    escribir_fichas(fichas)
    html += '''
        <div class="cta-section">
            <h3>¿Te gusta Prisma?</h3>
            <p>Ayúdanos a crecer y entender mejor los medios de comunicación</p>
            <div class="cta-buttons">
                <button onclick="compartirPrisma()" class="cta-btn primary">📢 Compartir</button>
                <a href="sobre.html" class="cta-btn secondary">🔍 Cómo funciona</a>
                <a href="https://github.com/tu-usuario/prisma" target="_blank" class="cta-btn github">⭐ Seguir proyecto</a>
            </div>
        </div>
    </div>

    <div class="compartir-flotante">
        <a href="https://twitter.com/intent/tweet?text=📊%20Descubre%20cómo%20la%20IA%20analiza%20el%20sesgo%20de%20los%20medios%20en%20Prisma&url=https://prismanews.github.io/prisma/" target="_blank" class="share-btn twitter">🐦</a>
        <a href="https://www.facebook.com/sharer/sharer.php?u=https://prismanews.github.io/prisma/" target="_blank" class="share-btn facebook">📘</a>
        <a href="https://wa.me/?text=📊%20Descubre%20cómo%20la%20IA%20analiza%20el%20sesgo%20de%20los%20medios%20en%20Prisma%20https://prismanews.github.io/prisma/" target="_blank" class="share-btn whatsapp">📱</a>
        <a href="https://t.me/share/url?url=https://prismanews.github.io/prisma/&text=📊%20Descubre%20cómo%20la%20IA%20analiza%20el%20sesgo%20de%20los%20medios%20en%20Prisma" target="_blank" class="share-btn telegram">📨</a>
        <button onclick="copiarPortapapeles('https://prismanews.github.io/prisma/')" class="share-btn copy">📋</button>
    </div>

    <script>
        function copiarPortapapeles(texto) {{
            navigator.clipboard.writeText(texto).then(() => {{
                let toast = document.createElement('div');
                toast.textContent = '✅ Enlace copiado';
                toast.style.cssText = `
                    position: fixed; bottom: 100px; left: 50%; transform: translateX(-50%);
                    background: rgba(0,0,0,0.9); color: white; padding: 12px 24px;
                    border-radius: 50px; font-size: 14px; z-index: 10000;
                    animation: slideUp 0.3s ease;
                `;
                document.body.appendChild(toast);
                setTimeout(() => toast.remove(), 2000);
            }});
        }}


        function copiarEnlacePrisma(enlace, url) {{
            if (navigator.clipboard && navigator.clipboard.writeText) {{
                navigator.clipboard.writeText(url).then(function() {{
                    var original = enlace.textContent;
                    enlace.textContent = '¡copiado!';
                    setTimeout(function() {{ enlace.textContent = original; }}, 2000);
                }});
                return false;
            }}
            return true;
        }}
        function copiarCitaPrisma(enlace) {{
            function abrirManual() {{
                var tarjeta = enlace.closest('.card');
                var manual = tarjeta && tarjeta.querySelector('.cita-manual');
                if (manual) {{ manual.open = true; }}
            }}
            if (navigator.clipboard && navigator.clipboard.writeText) {{
                navigator.clipboard.writeText(enlace.dataset.cita).then(function() {{
                    var original = enlace.textContent;
                    enlace.textContent = '¡cita copiada!';
                    setTimeout(function() {{ enlace.textContent = original; }}, 2000);
                }}).catch(abrirManual);
            }} else {{
                abrirManual();
            }}
            return false;
        }}
        function compartirPrisma() {{
            if (navigator.share) {{
                navigator.share({{
                    title: 'Prisma | Comparador IA de noticias',
                    text: 'Analizamos el sesgo de los medios con IA',
                    url: 'https://prismanews.github.io/prisma/'
                }});
            }} else {{
                copiarPortapapeles('https://prismanews.github.io/prisma/');
            }}
        }}

        document.getElementById('filtro-medio').addEventListener('change', function(e) {{
            const medio = e.target.value;
            document.querySelectorAll('.card[data-medios]').forEach(card => {{
                let mediosCard = [];
                try {{ mediosCard = JSON.parse(card.dataset.medios || '[]'); }}
                catch (err) {{ mediosCard = (card.dataset.medios || '').split(','); }}
                card.style.display =
                    (medio === 'todos' || mediosCard.includes(medio)) ? '' : 'none';
            }});
        }});

        document.querySelectorAll('.card').forEach((card, index) => {{
            card.style.opacity = '0';
            card.style.transform = 'translateY(20px)';
            setTimeout(() => {{
                card.style.transition = 'all 0.5s ease';
                card.style.opacity = '1';
                card.style.transform = 'translateY(0)';
            }}, index * 100);
        }});
    </script>
</body>
</html>
'''
    return html

# ========== GENERAR SOBRE.HTML ==========
def generar_sobre_html(fecha_legible, fecha_iso, cachebuster, medios_unicos):
    html = f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    {SCRIPT_TEMA_HEAD}
    <title>Sobre Prisma | Comparador IA de noticias</title>
    <meta name="description" content="Prisma es un comparador inteligente de noticias que analiza titulares de distintos medios para ofrecer contexto, detectar tendencias y reducir ruido informativo.">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="https://prismanews.github.io/prisma/sobre.html">
    <meta property="og:title" content="Sobre Prisma | IA para entender los medios">
    <meta property="og:description" content="Comparador de noticias con IA que analiza distintos medios para entender mejor la actualidad.">
    <meta property="og:image" content="Logo.PNG">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=yes">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">
    
    <!-- Google Analytics -->
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-9WZC3GQSN8"></script>
    <script>
        window.dataLayer = window.dataLayer || [];
        function gtag(){{dataLayer.push(arguments);}}
        gtag('js', new Date());
        gtag('config', 'G-9WZC3GQSN8');
    </script>
    
    <link rel="stylesheet" href="prisma.css?v={cachebuster}">
    <style>
        .about-container {{ max-width: 900px; margin: 0 auto; }}
        .about-card {{
            background: var(--bg-primary);
            border-radius: var(--radius-xl);
            padding: 48px;
            box-shadow: var(--shadow-lg);
            border: 1px solid var(--border-light);
            position: relative;
            overflow: hidden;
        }}
        .about-card::before {{
            content: '';
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            height: 6px;
            background: linear-gradient(90deg, var(--primary), var(--accent), var(--primary));
            background-size: 200% 100%;
            animation: gradientMove 8s ease infinite;
        }}
        @keyframes gradientMove {{
            0% {{ background-position: 0% 50%; }}
            50% {{ background-position: 100% 50%; }}
            100% {{ background-position: 0% 50%; }}
        }}
        .hero-about {{
            text-align: center;
            margin-bottom: 48px;
            padding-bottom: 32px;
            border-bottom: 2px dashed var(--border-light);
        }}
        .hero-about h1 {{
            font-size: 2.8rem;
            margin-bottom: 20px;
            background: linear-gradient(135deg, var(--primary), var(--accent));
            -webkit-background-clip: text;
            background-clip: text;
            -webkit-text-fill-color: transparent;
        }}
        .hero-about p {{
            font-size: 1.3rem;
            color: var(--text-secondary);
            max-width: 700px;
            margin: 0 auto;
            font-weight: 300;
        }}
        .about-section {{
            margin-bottom: 40px;
        }}
        .about-section h2 {{
            font-size: 2rem;
            margin-bottom: 20px;
            color: var(--text-primary);
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        .about-section h2::before {{
            content: '◆';
            color: var(--accent);
            font-size: 1.8rem;
            opacity: 0.7;
        }}
        .about-section p {{
            font-size: 1.1rem;
            line-height: 1.8;
            color: var(--text-secondary);
            margin-bottom: 20px;
        }}
        .about-highlight {{
            background: linear-gradient(135deg, var(--primary-soft), var(--accent-soft));
            padding: 24px 32px;
            border-radius: var(--radius-lg);
            margin: 32px 0;
            border-left: 4px solid var(--primary);
            font-style: italic;
        }}
        .contacto-box {{
            background: var(--bg-secondary);
            border-radius: var(--radius-lg);
            padding: 32px;
            text-align: center;
            border: 1px solid var(--border-light);
            margin: 40px 0 20px;
        }}
        .contacto-box a {{
            display: inline-block;
            font-size: 1.5rem;
            font-weight: 700;
            color: var(--primary);
            text-decoration: none;
            padding: 12px 32px;
            border-radius: 50px;
            background: var(--bg-primary);
            border: 2px solid var(--primary);
            transition: var(--transition);
        }}
        .contacto-box a:hover {{
            background: var(--primary);
            color: white;
            transform: translateY(-2px);
        }}
        .firma {{
            text-align: center;
            margin-top: 48px;
            padding-top: 32px;
            border-top: 2px dashed var(--border-light);
            font-size: 1.2rem;
            color: var(--text-tertiary);
            font-style: italic;
        }}
        @media (max-width: 768px) {{
            .about-container {{ max-width: 100%; }}
            .about-card {{ padding: 20px 14px; }}
            .hero-about {{ margin-bottom: 24px; padding-bottom: 18px; }}
            .hero-about h1 {{ font-size: 1.7rem; line-height: 1.2; margin-bottom: 10px; }}
            .hero-about p {{ font-size: 1rem; line-height: 1.5; max-width: none; }}
            .about-section {{ margin-bottom: 24px; }}
            .about-section h2 {{ font-size: 1.35rem; margin-bottom: 10px; }}
            .about-section h2::before {{ font-size: 1.1rem; }}
            .about-section p {{ font-size: 0.95rem; line-height: 1.6; margin-bottom: 12px; }}
            .about-highlight {{ padding: 14px 16px; margin: 16px 0; }}
            .contacto-box {{ padding: 18px 14px; margin: 24px 0 12px; }}
            .contacto-box a {{ font-size: 1rem; padding: 8px 18px; }}
            .firma {{ font-size: 1rem; margin-top: 24px; padding-top: 18px; }}
        }}
        @media (max-width: 480px) {{
            .about-card {{ padding: 18px 12px; }}
            .hero-about h1 {{ font-size: 1.45rem; }}
            .hero-about p {{ font-size: 0.95rem; }}
            .about-section h2 {{ font-size: 1.2rem; }}
            .about-section p {{ font-size: 0.92rem; }}
        }}
    </style>
</head>
<body>
    <header class="header glass">
        <div class="header-content">
            <div class="logo">
                <img src="Logo.PNG" class="logo-img" alt="Prisma" onerror="this.style.display='none'">
                <a href="index.html" class="logo-link">PRISMA</a>
            </div>
            <div class="header-text">
                <p class="claim">EL COMPARADOR DE MEDIOS CON IA</p>
                <p class="explicacion">Analizamos automáticamente <strong>{medios_unicos} medios</strong> para detectar <strong>enfoques editoriales, sesgos y tendencias</strong>, actualizado cada dos horas.<br><span class="highlight">Entiende cómo te cuentan la actualidad.</span></p>
                <div class="stats">📰 {medios_unicos} medios · <time datetime="{fecha_iso}">Actualizado: {fecha_legible}</time></div>
            </div>
            <nav class="nav">
                <a href="index.html">Inicio</a>
                <a href="explora.html">🔎 Explora</a>
                <a href="sobre.html" class="active">Sobre Prisma</a>
                <a href="espana.html">🌍 España en el mundo</a>
                <a href="mailto:ovalero@gmail.com">Contacto</a>
            </nav>
            {HTML_SELECTOR_TEMA}
        </div>
    </header>

    <div class="container about-container">
        <div class="about-card">
            <div class="hero-about">
                <h1>IA para entender mejor las noticias</h1>
                <p>Prisma compara titulares de múltiples medios para detectar tendencias, enfoques y temas dominantes. Más contexto. Menos ruido.</p>
            </div>
            
            <div class="about-section">
                <h2>Qué es Prisma</h2>
                <p>Prisma es un proyecto independiente que utiliza inteligencia artificial para analizar cómo distintos medios cuentan la actualidad. No genera noticias ni opinión: solo agrupa titulares existentes y aplica análisis semántico para facilitar una visión más amplia.</p>
                <div class="about-highlight">
                    <p>"Si varios medios hablan de lo mismo, compararlos ayuda a entender mejor qué está ocurriendo en el mundo."</p>
                </div>
            </div>
            
            <div class="about-section">
                <h2>Por qué nace</h2>
                <p>Como lector habitual de prensa y profesional técnico, me interesaba explorar cómo la IA puede reducir el ruido informativo, evitar burbujas mediáticas y ofrecer una perspectiva más completa de la actualidad.</p>
                <p>Es un experimento abierto: sin ánimo comercial ni ideológico. Solo curiosidad, aprendizaje y ganas de crear algo útil.</p>
            </div>
            
            <div class="about-section">
                <h2>Cómo interpretamos el indicador ideológico</h2>
                <p>{EXPLICACION_INDICADOR}</p>
            </div>
            
            <div class="about-section">
                <h2>Estado del proyecto</h2>
                <p>Prisma está en evolución constante. Se irán incorporando nuevas fuentes, mejor análisis semántico y mejoras visuales. Este es solo el comienzo.</p>
            </div>
            
            <div class="contacto-box">
                <p>📩 <strong>Contacto directo</strong></p>
                <a href="mailto:ovalero@gmail.com">ovalero@gmail.com</a>
            </div>
            
            <p class="firma">Proyecto personal creado con curiosidad, IA y muchas ganas 🙂</p>
        </div>
    </div>

    <div class="compartir-flotante">
        <a href="https://twitter.com/intent/tweet?text=📊%20Descubre%20Prisma%2C%20el%20comparador%20de%20medios%20con%20IA&url=https://prismanews.github.io/prisma/sobre.html" target="_blank" class="share-btn twitter">🐦</a>
        <a href="https://www.facebook.com/sharer/sharer.php?u=https://prismanews.github.io/prisma/sobre.html" target="_blank" class="share-btn facebook">📘</a>
        <button onclick="copiarPortapapeles('https://prismanews.github.io/prisma/sobre.html')" class="share-btn copy">📋</button>
    </div>

    <script>
        function copiarPortapapeles(texto) {{
            navigator.clipboard.writeText(texto).then(() => {{
                let toast = document.createElement('div');
                toast.textContent = '✅ Enlace copiado';
                toast.style.cssText = `
                    position: fixed; bottom: 100px; left: 50%; transform: translateX(-50%);
                    background: rgba(0,0,0,0.9); color: white; padding: 12px 24px;
                    border-radius: 50px; font-size: 14px; z-index: 10000;
                `;
                document.body.appendChild(toast);
                setTimeout(() => toast.remove(), 2000);
            }});
        }}
    </script>
</body>
</html>
'''
    return html
    
# ========== GENERAR ESPANA.HTML ==========
def generar_espana_html(noticias_espana, fecha_legible, fecha_iso, cachebuster, medios_unicos, grupos_espana=None):
    """«España en el mundo» por historias, como la portada.

    grupos_espana: grupos de índices ya agrupados con la doble
    condición (ver espana.agrupar_historias). Sin grupos, cada
    noticia va en su tarjeta: nunca se vuelve a la lista plana.
    """
    if grupos_espana is None:
        grupos_espana = [[i] for i in range(len(noticias_espana))]
    tarjetas_html = html_tarjetas_espana(
        noticias_espana, grupos_espana, feeds_internacionales_info,
        time.time())
    cabecera = resumen_cabecera(
        noticias_espana, grupos_espana, feeds_internacionales_info)
    medios_lista = sorted({n["medio"] for n in noticias_espana})
    opciones_medios = "".join(
        f'                <option value="{html_mod.escape(medio, quote=True)}">'
        f'{html_mod.escape(medio)}</option>\n' for medio in medios_lista)

    html_pagina = f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    {SCRIPT_TEMA_HEAD}
    <title>España en el mundo | Visión internacional · Prisma</title>
    <meta name="description" content="Lo que la prensa internacional publica sobre España, agrupado por historias: qué publica cada medio, cuándo y en qué idioma. Actualizado cada dos horas.">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="https://prismanews.github.io/prisma/espana.html">
    <meta property="og:type" content="website">
    <meta property="og:site_name" content="Prisma">
    <meta property="og:locale" content="es_ES">
    <meta property="og:title" content="🌍 España en el mundo | Prisma">
    <meta property="og:description" content="Sigue la actualidad de España vista por la prensa internacional, historia a historia.">
    <meta property="og:image" content="https://prismanews.github.io/prisma/Logo.PNG">
    <meta property="og:url" content="https://prismanews.github.io/prisma/espana.html">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="🌍 España en el mundo | Prisma">
    <meta name="twitter:description" content="Cómo cuentan España los medios de fuera, actualizado cada dos horas.">
    <meta name="twitter:image" content="https://prismanews.github.io/prisma/Logo.PNG">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=yes">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">

    <!-- Google Analytics -->
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-9WZC3GQSN8"></script>
    <script>
        window.dataLayer = window.dataLayer || [];
        function gtag(){{dataLayer.push(arguments);}}
        gtag('js', new Date());
        gtag('config', 'G-9WZC3GQSN8');
    </script>

    <link rel="stylesheet" href="prisma.css?v={cachebuster}">
    <style>
        .noticia-fecha {{ color: var(--text-secondary, #888); font-size: 12px; white-space: nowrap; }}
        .noticia-idioma {{ color: var(--text-secondary, #888); font-size: 12px; white-space: nowrap; }}
        .segunda-aportacion {{ color: var(--text-secondary, #888); font-size: 12px; }}
        .compartir-historia {{ font-size: 13px; margin-top: 10px; }}
        .ver-mas {{
            margin-top: 12px;
            border: 1px solid var(--border-light);
            border-radius: var(--radius-md);
            background: var(--bg-secondary);
        }}
        .ver-mas summary {{
            padding: 10px 14px;
            cursor: pointer;
            color: var(--primary);
            font-weight: 600;
            font-size: 13px;
            list-style: none;
            position: relative;
        }}
        .ver-mas summary::after {{
            content: "▼";
            font-size: 10px;
            position: absolute;
            right: 14px;
            transition: transform 0.2s;
        }}
        .ver-mas[open] summary::after {{
            transform: rotate(180deg);
        }}
        .ver-mas .noticias-extra {{
            padding: 0 14px 14px 14px;
            border-top: 1px solid var(--border-light);
        }}
    </style>
</head>
<body>
    <header class="header glass">
        <div class="header-content">
            <div class="logo">
                <img src="Logo.PNG" class="logo-img" alt="Prisma" onerror="this.style.display='none'">
                <a href="index.html" class="logo-link">PRISMA</a>
            </div>
            <div class="header-text">
                <p class="claim">EL COMPARADOR DE MEDIOS CON IA</p>
                <p class="explicacion">Analizamos automáticamente <strong>{medios_unicos} medios</strong> para detectar <strong>enfoques editoriales, sesgos y tendencias</strong>, actualizado cada dos horas.<br><span class="highlight">Entiende cómo te cuentan la actualidad.</span></p>
                <div class="stats">📰 {medios_unicos} medios · <time datetime="{fecha_iso}">Actualizado: {fecha_legible}</time></div>
            </div>
            <nav class="nav">
                <a href="index.html">Inicio</a>
                <a href="explora.html">🔎 Explora</a>
                <a href="sobre.html">Sobre Prisma</a>
                <a href="espana.html" class="active">🌍 España en el mundo</a>
                <a href="mailto:ovalero@gmail.com">Contacto</a>
            </nav>
            {HTML_SELECTOR_TEMA}
        </div>
    </header>

    <div class="container">
        <div class="internacional-header">
            <h2><span>🌍</span> España en el mundo</h2>
            <p>Lo que la prensa internacional publica sobre España, agrupado por historias: qué publica cada medio, cuándo y en qué idioma. Los titulares van en su idioma original, sin traducir.</p>
            <div class="stats" style="margin-top: 16px; justify-content: flex-start;">
                <span>📰 {cabecera} · actualizado cada dos horas</span>
            </div>
        </div>

        <div class="filtro-medios">
            <label for="filtro-medio">📋 Filtrar por medio:</label>
            <select id="filtro-medio">
                <option value="todos">🌐 Todos los medios</option>
{opciones_medios}            </select>
        </div>

        <div id="lista-historias">
            {tarjetas_html}
        </div>
    </div>

    <div class="compartir-flotante">
        <a href="https://twitter.com/intent/tweet?text=🌍%20España%20en%20el%20mundo%20según%20Prisma&url=https://prismanews.github.io/prisma/espana.html" target="_blank" class="share-btn twitter">🐦</a>
        <a href="https://www.facebook.com/sharer/sharer.php?u=https://prismanews.github.io/prisma/espana.html" target="_blank" class="share-btn facebook">📘</a>
        <a href="https://wa.me/?text=🌍%20España%20en%20el%20mundo%20según%20Prisma%20https://prismanews.github.io/prisma/espana.html" target="_blank" class="share-btn whatsapp">📱</a>
        <button onclick="copiarPortapapeles('https://prismanews.github.io/prisma/espana.html')" class="share-btn copy">📋</button>
    </div>

    <script>
        function copiarPortapapeles(texto) {{
            navigator.clipboard.writeText(texto).then(() => {{
                let toast = document.createElement('div');
                toast.textContent = '✅ Enlace copiado';
                toast.style.cssText = `
                    position: fixed; bottom: 100px; left: 50%; transform: translateX(-50%);
                    background: rgba(0,0,0,0.9); color: white; padding: 12px 24px;
                    border-radius: 50px; font-size: 14px; z-index: 10000;
                `;
                document.body.appendChild(toast);
                setTimeout(() => toast.remove(), 2000);
            }});
        }}

        function copiarEnlacePrisma(enlace, url) {{
            if (navigator.clipboard && navigator.clipboard.writeText) {{
                navigator.clipboard.writeText(url).then(function() {{
                    var original = enlace.textContent;
                    enlace.textContent = '¡copiado!';
                    setTimeout(function() {{ enlace.textContent = original; }}, 2000);
                }});
                return false;
            }}
            return true;
        }}

        const select = document.getElementById('filtro-medio');
        select.addEventListener('change', function(e) {{
            const medio = e.target.value;
            document.querySelectorAll('#lista-historias .card[data-medios]').forEach(tarjeta => {{
                let medios = [];
                try {{ medios = JSON.parse(tarjeta.dataset.medios || '[]'); }}
                catch (err) {{ medios = (tarjeta.dataset.medios || '').split(','); }}
                tarjeta.style.display =
                    (medio === 'todos' || medios.includes(medio)) ? '' : 'none';
            }});
        }});
    </script>
</body>
</html>
'''
    return html_pagina


# ========== GENERAR VIGILANTE.HTML (con búsqueda real desde JSON) ==========
def generar_vigilante_html(consulta, noticias_filtradas, grupos, fecha_legible, fecha_iso, cachebuster, medios_unicos):
    consulta_url = urllib.parse.quote(consulta)
    
    with open("noticias_cache.json", "r", encoding="utf-8") as f:
        todas_noticias = json.load(f)
    
    noticias_json = json.dumps(todas_noticias, ensure_ascii=False)
    
    resultados_html = '''
        <div id="resultados-container"></div>
    '''
    
    html = f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    {SCRIPT_TEMA_HEAD}
    <title>Prisma Vigilante | Comparador IA</title>
    <meta name="description" content="Busca cualquier tema y descubre cómo lo tratan los medios.">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="https://prismanews.github.io/prisma/vigilante.html">
    <meta property="og:title" content="Modo Vigilante | Prisma">
    <meta property="og:description" content="Busca cualquier tema y analizamos cómo lo cubren los medios.">
    <meta property="og:image" content="Logo.PNG">
    <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=yes">
    <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
    <meta http-equiv="Pragma" content="no-cache">
    <meta http-equiv="Expires" content="0">
    
    <!-- Google Analytics -->
    <script async src="https://www.googletagmanager.com/gtag/js?id=G-9WZC3GQSN8"></script>
    <script>
        window.dataLayer = window.dataLayer || [];
        function gtag(){{dataLayer.push(arguments);}}
        gtag('js', new Date());
        gtag('config', 'G-9WZC3GQSN8');
    </script>
    
    <link rel="stylesheet" href="prisma.css?v={cachebuster}">
    <style>
        .vigilante-header {{
            background: linear-gradient(135deg, #05966920, #04785720);
            border-radius: var(--radius-xl);
            padding: 32px;
            margin-bottom: 32px;
            border: 1px solid var(--border-light);
        }}
        .vigilante-header h2 {{
            font-size: 2.2rem;
            margin-bottom: 16px;
            display: flex;
            align-items: center;
            gap: 12px;
        }}
        .search-box {{
            background: var(--bg-primary);
            border-radius: var(--radius-lg);
            padding: 24px;
            margin-bottom: 32px;
            border: 1px solid var(--border-light);
            box-shadow: var(--shadow-md);
        }}
        .search-form {{
            display: flex;
            gap: 12px;
            align-items: center;
            flex-wrap: wrap;
        }}
        .search-form input {{
            flex: 1;
            min-width: 250px;
            padding: 12px 20px;
            border-radius: 40px;
            border: 1px solid var(--border-medium);
            background: var(--bg-primary);
            color: var(--text-primary);
            font-size: 16px;
        }}
        .search-form button {{
            padding: 12px 32px;
            border-radius: 40px;
            background: var(--primary);
            color: white;
            font-weight: 600;
            border: none;
            cursor: pointer;
            transition: var(--transition);
            font-size: 16px;
        }}
        .search-form button:hover {{
            background: var(--primary-dark);
            transform: translateY(-2px);
            box-shadow: var(--shadow-primary);
        }}
        .stats-vigilante {{
            display: flex;
            gap: 24px;
            margin-top: 16px;
            color: var(--text-tertiary);
            font-size: 14px;
            flex-wrap: wrap;
        }}
        .card {{
            background: var(--bg-primary);
            border-radius: var(--radius-xl);
            padding: 28px;
            margin-bottom: 28px;
            border: 1px solid var(--border-light);
            transition: var(--transition-slow);
            position: relative;
            overflow: hidden;
            animation: fadeIn 0.5s ease-out;
            box-shadow: var(--shadow-sm);
        }}
        .card:hover {{
            transform: translateY(-4px);
            box-shadow: var(--shadow-lg), var(--shadow-primary);
            border-color: transparent;
        }}
        .card h2 {{
            font-size: 24px;
            margin: 0 0 16px;
            color: var(--text-primary);
            line-height: 1.3;
        }}
        .resumen {{
            background: var(--bg-secondary);
            border-radius: var(--radius-lg);
            padding: 14px 20px;
            margin: 16px 0;
            font-size: 14px;
            color: var(--text-secondary);
            border-left: 4px solid var(--primary);
            line-height: 1.6;
        }}
        .explicacion-indicador {{
            font-size: 13px;
            color: var(--text-tertiary);
            line-height: 1.6;
            margin: 10px 4px 0;
        }}
        .explicacion-indicador summary {{
            cursor: pointer;
            font-size: 13px;
            opacity: 0.85;
        }}
        .explicacion-indicador p {{
            margin: 8px 0 0;
            font-size: 13px;
        }}
        .sesgo-simple {{
            background: var(--accent-soft);
            border-radius: var(--radius-lg);
            padding: 16px;
            margin: 16px 0;
            border: 1px solid var(--accent-light);
        }}
        .sesgo-header {{
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 10px;
        }}
        .sesgo-texto {{
            font-weight: 600;
            color: var(--text-primary);
            font-size: 14px;
        }}
        .sesgo-barra {{
            display: flex;
            height: 24px;
            border-radius: 12px;
            overflow: hidden;
            margin: 10px 0 6px;
            box-shadow: inset 0 1px 3px rgba(0,0,0,0.2);
        }}
        .barra-progresista {{
            background: linear-gradient(90deg, #3b82f6, #60a5fa);
            height: 100%;
            transition: width 0.3s ease;
        }}
        .barra-conservadora {{
            background: linear-gradient(90deg, #f97316, #fb923c);
            height: 100%;
            transition: width 0.3s ease;
        }}
        .sesgo-etiquetas {{
            display: flex;
            justify-content: space-between;
            font-size: 13px;
            font-weight: 600;
            margin-bottom: 6px;
        }}
        .ver-mas {{
            margin-top: 12px;
            border: 1px solid var(--border-light);
            border-radius: var(--radius-md);
            background: var(--bg-secondary);
        }}
        .ver-mas summary {{
            padding: 10px 14px;
            cursor: pointer;
            color: var(--primary);
            font-weight: 600;
            font-size: 13px;
            list-style: none;
            position: relative;
        }}
        .ver-mas summary::after {{
            content: "▼";
            font-size: 10px;
            position: absolute;
            right: 14px;
            transition: transform 0.2s;
        }}
        .ver-mas[open] summary::after {{
            transform: rotate(180deg);
        }}
        .ver-mas .noticias-extra {{
            padding: 0 14px 14px 14px;
            border-top: 1px solid var(--border-light);
        }}
        @keyframes fadeIn {{
            from {{ opacity: 0; transform: translateY(15px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}
    </style>
</head>
<body>
    <header class="header glass">
        <div class="header-content">
            <div class="logo">
                <img src="Logo.PNG" class="logo-img" alt="Prisma" onerror="this.style.display='none'">
                <a href="index.html" class="logo-link">PRISMA</a>
            </div>
            <div class="header-text">
                <p class="claim">EL COMPARADOR DE MEDIOS CON IA</p>
                <p class="explicacion">Analizamos automáticamente <strong>{medios_unicos} medios</strong> para detectar enfoques editoriales, sesgos y tendencias, actualizado cada dos horas.<br><span class="highlight">Entiende cómo te cuentan la actualidad.</span></p>
                <div class="stats">📰 {medios_unicos} medios · <time datetime="{fecha_iso}">Actualizado: {fecha_legible}</time></div>
            </div>
            <nav class="nav">
                <a href="index.html">Inicio</a>
                <a href="explora.html">🔎 Explora</a>
                <a href="sobre.html">Sobre Prisma</a>
                <a href="espana.html">🌍 España en el mundo</a>
                <a href="mailto:ovalero@gmail.com">Contacto</a>
            </nav>
            {HTML_SELECTOR_TEMA}
        </div>
    </header>

    <div class="container">
        <div class="vigilante-header">
            <h2><span>👁️</span> Modo Vigilante: <span id="consulta-titulo"></span></h2>
            <p>Estamos vigilando cómo los medios hablan de <strong>"<span id="consulta-descripcion"></span>"</strong>. Aquí tienes las noticias relacionadas y su análisis.</p>
        </div>

        <div class="search-box">
            <form class="search-form" id="search-form" onsubmit="return buscar(event)">
                <input type="text" id="search-input" placeholder="Ej: vivienda, inmigración, sanidad..." autofocus>
                <button type="submit">🔍 Vigilar</button>
            </form>
            <div class="stats-vigilante" id="stats">
                <span>📊 <span id="num-noticias">0</span> noticias encontradas</span>
                <span>📰 <span id="num-medios">0</span> medios diferentes</span>
                <span>⚡ <span id="num-grupos">0</span> enfoques detectados</span>
            </div>
        </div>

        <div id="resultados-container" class="loading">
            Cargando resultados...
        </div>
        
    </div>

    <div class="compartir-flotante">
        <a href="#" id="twitter-share" target="_blank" class="share-btn twitter">🐦</a>
        <button onclick="copiarPortapapeles()" class="share-btn copy">📋</button>
    </div>

    <script>
        const todasNoticias = {noticias_json};
        
        function getQueryParam(param) {{
            const urlParams = new URLSearchParams(window.location.search);
            return urlParams.get(param) || "";
        }}
        
        function buscar(event) {{
            if (event) event.preventDefault();
            const consulta = document.getElementById('search-input').value;
            if (consulta) {{
                window.location.href = `vigilante.html?q=${{encodeURIComponent(consulta)}}`;
            }}
            return false;
        }}
        
        function filtrarNoticias(consulta) {{
            if (!consulta) return [];
            const consultaLower = consulta.toLowerCase();
            return todasNoticias.filter(noticia => 
                noticia.titulo.toLowerCase().includes(consultaLower)
            );
        }}
        
        function agruparNoticias(noticias) {{
            return [noticias];
        }}

        function analizarEnfoques(noticias) {{
            const palabrasProgresista = [
                "derecho", "vivienda", "pública", "social", "igualdad", 
                "LGTBI", "feminismo", "refugiados", "climático", "públicas"
            ];
    
            const palabrasConservador = [
                "seguridad", "orden", "fronteras", "unidad", "nación",
                "impuestos", "mercado", "familia", "tradicional", "autoridad"
            ];

            let progresista = 0;
            let conservador = 0;
            let neutro = 0;
    
            noticias.forEach(noticia => {{
                const titulo = noticia.titulo.toLowerCase();
                let esProgresista = palabrasProgresista.some(p => titulo.includes(p));
                let esConservador = palabrasConservador.some(p => titulo.includes(p));
        
                if (esProgresista && !esConservador) progresista++;
                else if (esConservador && !esProgresista) conservador++;
                else neutro++;
            }});
    
            return {{ progresista, conservador, neutro }};        
        }}
        
        function mostrarResultados(consulta) {{
            const noticiasFiltradas = filtrarNoticias(consulta);
            const grupos = agruparNoticias(noticiasFiltradas);
            const enfoques = analizarEnfoques(noticiasFiltradas);

            const enfoquesHTML = `
                <div class="enfoques-mini">
                    <h3>📊 Enfoques detectados</h3>
                    <div class="enfoques-barras">
                        <div class="enfoque-item">
                            <span class="enfoque-label">Progresista</span>
                            <div class="barra-container">
                                <div class="barra barra-progresista" style="width: ${{(enfoques.progresista/noticiasFiltradas.length*100).toFixed(0)}}%"></div>
                            </div>
                            <span class="enfoque-numero">${{enfoques.progresista}}</span>
                        </div>
                        <div class="enfoque-item">
                            <span class="enfoque-label">Conservador</span>
                            <div class="barra-container">
                                <div class="barra barra-conservadora" style="width: ${{(enfoques.conservador/noticiasFiltradas.length*100).toFixed(0)}}%"></div>
                            </div>
                            <span class="enfoque-numero">${{enfoques.conservador}}</span>
                        </div>
                        <div class="enfoque-item">
                            <span class="enfoque-label">Neutro</span>
                            <div class="barra-container">
                                <div class="barra barra-neutra" style="width: ${{(enfoques.neutro/noticiasFiltradas.length*100).toFixed(0)}}%"></div>
                            </div>
                            <span class="enfoque-numero">${{enfoques.neutro}}</span>
                        </div>
                    </div>
                </div>
            `;

            const container = document.getElementById('resultados-container');
            container.insertAdjacentHTML('beforebegin', enfoquesHTML);
            
            document.getElementById('consulta-titulo').textContent = consulta || "sin consulta";
            document.getElementById('consulta-descripcion').textContent = consulta || "sin consulta";
            document.getElementById('search-input').value = consulta;
            
            document.getElementById('num-noticias').textContent = noticiasFiltradas.length;
            document.getElementById('num-medios').textContent = [...new Set(noticiasFiltradas.map(n => n.medio))].length;
            document.getElementById('num-grupos').textContent = grupos.length;
            
            const twitterBtn = document.getElementById('twitter-share');
            twitterBtn.href = consulta 
                ? `https://twitter.com/intent/tweet?text=👁️%20Estoy%20vigilando%20'${{consulta}}'%20con%20Prisma&url=https://prismanews.github.io/prisma/vigilante.html?q=${{encodeURIComponent(consulta)}}`
                : '#';
            
            container.innerHTML = '';
            
            if (noticiasFiltradas.length === 0) {{
                container.innerHTML = `
                    <div class="card" style="text-align: center; padding: 60px;">
                        <h2>😕 No encontramos noticias sobre "${{consulta}}"</h2>
                        <p>Prueba con otras palabras o términos más generales.</p>
                        <p style="margin-top: 20px; font-size: 14px; color: var(--text-tertiary);">
                            La búsqueda es semántica, no solo por palabras exactas. 
                            Intenta con: vivienda, sanidad, inmigración, cambio climático...
                        </p>
                    </div>
                `;
                return;
            }}
            
            grupos.forEach(grupo => {{
                let noticiasHTML = '';
                grupo.forEach(noticia => {{
                    noticiasHTML += `
                        <p><strong>${{noticia.medio}}:</strong> <a href="${{noticia.link}}" target="_blank" rel="noopener">${{noticia.titulo}}</a></p>
                    `;
                }});
                
                const card = document.createElement('div');
                card.className = 'card';
                card.innerHTML = `
                    <h2>Noticias sobre "${{consulta}}"</h2>
                    <div class="resumen">
                        📊 <strong>Resumen IA:</strong>
                        ${{grupo.length}} noticias
                    </div>
                    ${{noticiasHTML}}
                `;
                
                container.appendChild(card);
            }});
        }}
        
        function copiarPortapapeles() {{
            const consulta = getQueryParam('q');
            const url = consulta 
                ? `https://prismanews.github.io/prisma/vigilante.html?q=${{encodeURIComponent(consulta)}}`
                : 'https://prismanews.github.io/prisma/vigilante.html';
            
            navigator.clipboard.writeText(url).then(() => {{
                let toast = document.createElement('div');
                toast.textContent = '✅ Enlace copiado';
                toast.style.cssText = `
                    position: fixed; bottom: 100px; left: 50%; transform: translateX(-50%);
                    background: rgba(0,0,0,0.9); color: white; padding: 12px 24px;
                    border-radius: 50px; font-size: 14px; z-index: 10000;
                    animation: slideUp 0.3s ease;
                `;
                document.body.appendChild(toast);
                setTimeout(() => toast.remove(), 2000);
            }});
        }}
        
        document.addEventListener('DOMContentLoaded', () => {{
            const consulta = getQueryParam('q');
            mostrarResultados(consulta);
        }});
    </script>
</body>
</html>
'''
    return html
    
# ========== GENERAR SITEMAP Y ROBOTS ==========
def generar_sitemap():
    fecha_iso = datetime.now().isoformat()
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    <url><loc>https://prismanews.github.io/prisma/</loc><lastmod>{fecha_iso}</lastmod></url>
    <url><loc>https://prismanews.github.io/prisma/explora.html</loc><lastmod>{fecha_iso}</lastmod></url>
    <url><loc>https://prismanews.github.io/prisma/sobre.html</loc><lastmod>{fecha_iso}</lastmod></url>
    <url><loc>https://prismanews.github.io/prisma/espana.html</loc><lastmod>{fecha_iso}</lastmod></url>
    <url><loc>https://prismanews.github.io/prisma/vigilante.html</loc><lastmod>{fecha_iso}</lastmod></url>
</urlset>
'''

def generar_robots():
    return '''User-agent: *
Allow: /
Sitemap: https://prismanews.github.io/prisma/sitemap.xml
'''

# ========== MAIN ==========
if __name__ == "__main__":
    inicio_total = time.time()
    logging.info("🚀 Iniciando generación de Prisma")
    
    embedding_cache = cargar_cache_embeddings() if CACHE_EMBEDDINGS else {}
    
    logging.info("📰 Recogiendo noticias españolas...")
    noticias = recoger_noticias_paralelo(feeds_espanoles, MAX_NOTICIAS_FEED_ES, MAX_NOTICIAS_TOTAL, filtrar_espana=False)
    logging.info(f"✅ {len(noticias)} noticias recogidas")
    
    if not noticias:
        logging.error("❌ No hay noticias. Abortando.")
        exit(1)
    
    logging.info("🧠 Calculando embeddings...")
    embeddings = calcular_embeddings(noticias, embedding_cache)
    
    if CACHE_EMBEDDINGS:
        guardar_cache_embeddings(embedding_cache)
    
    logging.info("🔄 Deduplicando...")
    noticias, embeddings = deduplicar_noticias(noticias, embeddings)
    logging.info(f"✅ {len(noticias)} noticias tras deduplicar")
    
    logging.info("📊 Clusterizando...")
    grupos = ordenar_grupos_portada(clusterizar(embeddings, noticias),
                                     noticias)
    logging.info(f"✅ {len(grupos)} grupos formados")
    
    logging.info("🕰️ Actualizando histórico de historias...")
    historico = {"version": 1, "historias": {}}
    historias_actuales = []
    try:
        historico = cargar_historico(HISTORICO_FILE)
        historias_actuales = []
        for posicion, grupo in enumerate(grupos[:15]):
            tarjeta = preparar_tarjeta(grupo, noticias)
            historias_actuales.append({
                "ancla": f"historia-{posicion + 1}",
                "clave": clave_historia([noticias[j]["titulo"] for j in grupo]),
                "titulo": titular_prisma(grupo, noticias),
                "titulares": [{
                    "medio": item["noticia"]["medio"],
                    "titulo": item["noticia"]["titulo"],
                    "link": item["noticia"]["link"],
                    "fecha": item["noticia"]["fecha"],
                } for item in tarjeta],
            })
        historico = actualizar_historico(historico, historias_actuales, time.time())
        guardar_historico(HISTORICO_FILE, historico)
        logging.info(f"✅ Histórico: {len(historico['historias'])} historias")
    except Exception as e:
        logging.warning(f"Histórico no actualizado: {e}")

    logging.info("📝 Generando index.html...")
    fecha = datetime.now()
    fecha_legible = fecha.strftime("%d/%m/%Y %H:%M")
    fecha_iso = fecha.isoformat()
    cachebuster = int(fecha.timestamp())
    medios_unicos = len(set(n["medio"] for n in noticias))
    
    html_index = generar_index_html(noticias, grupos, fecha_legible, fecha_iso, cachebuster, medios_unicos)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html_index)

    # Prisma Explora: archivo buscable desde el histórico + actuales.
    # OJO workflow: hay que añadir explora.html al git add (una línea,
    # junto a index.html) para publicarla; los CSV van en fichas/,
    # que ya se commitea.
    logging.info("🔎 Generando explora.html...")
    try:
        historias_explora = preparar_historias(
            historico, historias_actuales, time.time())
    except Exception as e:
        logging.warning(f"Explora sin archivo: {e}")
        historias_explora = []
    html_explora_pagina = html_explora(
        historias_explora, fecha_legible, fecha_iso, cachebuster,
        medios_unicos, time.time())
    with open("explora.html", "w", encoding="utf-8") as f:
        f.write(html_explora_pagina)
    
    logging.info("👁️ Preparando modo vigilante...")
    with open("noticias_cache.json", "w", encoding="utf-8") as f:
        json.dump([{
            "titulo": n["titulo"],
            "medio": n["medio"],
            "fecha": n["fecha"],
            "link": n["link"],
            "resumen": n.get("resumen", "")
        } for n in noticias], f, ensure_ascii=False, indent=2)
    logging.info("✅ Caché para modo vigilante guardado")
    
    logging.info("🌍 Recogiendo noticias internacionales...")
    noticias_espana = recoger_noticias_paralelo(
        feeds_internacionales, 
        MAX_NOTICIAS_FEED_INT, 
        MAX_NOTICIAS_INTERNACIONAL,
        filtrar_espana=True
    )
    
    noticias_espana = list({n["link"]: n for n in noticias_espana}.values())
    noticias_espana.sort(key=lambda x: x["fecha"], reverse=True)
    noticias_espana = noticias_espana[:MAX_NOTICIAS_INTERNACIONAL]
    logging.info(f"✅ {len(noticias_espana)} noticias sobre España encontradas")

    # Agrupar por historia con la misma doble condición y el mismo
    # modelo multilingüe que la portada; las sueltas van de 1 medio.
    grupos_espana = []
    if noticias_espana:
        embeddings_espana = calcular_embeddings(noticias_espana, embedding_cache)
        if CACHE_EMBEDDINGS:
            guardar_cache_embeddings(embedding_cache)
        grupos_espana = agrupar_historias(
            embeddings_espana, noticias_espana,
            umbral_cluster=UMBRAL_CLUSTER,
            umbral_semilla=UMBRAL_CLUSTER_SEMILLA)
        logging.info(f"✅ {len(grupos_espana)} historias sobre España")

    logging.info("📝 Generando espana.html...")
    html_espana = generar_espana_html(noticias_espana, fecha_legible, fecha_iso, cachebuster, medios_unicos, grupos_espana)
    with open("espana.html", "w", encoding="utf-8") as f:
        f.write(html_espana)
    
    logging.info("📝 Generando sobre.html...")
    html_sobre = generar_sobre_html(fecha_legible, fecha_iso, cachebuster, medios_unicos)
    with open("sobre.html", "w", encoding="utf-8") as f:
        f.write(html_sobre)
    
    logging.info("👁️ Generando página de vigilante (búsqueda vacía)...")
    html_vigilante = generar_vigilante_html("", [], [], fecha_legible, fecha_iso, cachebuster, medios_unicos)
    with open("vigilante.html", "w", encoding="utf-8") as f:
        f.write(html_vigilante)
    
    logging.info("🗺️ Generando sitemap.xml...")
    with open("sitemap.xml", "w", encoding="utf-8") as f:
        f.write(generar_sitemap())
    
    with open("robots.txt", "w", encoding="utf-8") as f:
        f.write(generar_robots())
    
    tiempo_total = time.time() - inicio_total
    logging.info(f"✅ Generación completada en {tiempo_total:.2f} segundos")
