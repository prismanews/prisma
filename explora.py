#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prisma Explora v1: buscador de historias y exportación CSV.

Módulo puro (sin red ni modelo): lo usa rss_prisma.py al generar.

- ``preparar_historias`` fusiona el histórico persistente
  (``historico_historias.json``) con las historias de la ejecución
  actual, deduplicando titulares por enlace. Las actuales llevan
  ``ancla`` (``historia-N``) si siguen vivas en portada.
- ``html_explora`` genera ``explora.html``: buscador por texto
  (tema/titular/medio), filtro por medio y por fecha
  (hoy/ayer/7 días/todo), todo en cliente con JavaScript sencillo
  y sin librerías. Si no hay historias (histórico vacío o corrupto
  y sin actuales), la página lo dice con honestidad: el archivo se
  está construyendo.
- ``csv_historia`` exporta una historia para trabajar con ella:
  medio, titular, fecha/hora ISO, URL y enfoque estimado solo si
  hay señal (sin señal, la celda va vacía, nunca inventada).
- ``cita_historia`` genera la cita automática para copiar, desde
  los mismos items que el CSV: máximo 3 medios, hora del feed o
  «sin hora en el feed» (nunca inventada), enlace permanente a la
  vista previa y fecha de consulta.
"""

import csv
import html
import io
import json
import re
import unicodedata
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    ZONA = ZoneInfo("Europe/Madrid")
except Exception:  # pragma: no cover
    ZONA = timezone.utc

from historias import etiqueta_tiempo
from tema import HTML_SELECTOR_TEMA, SCRIPT_TEMA_HEAD

URL_PRISMA = "https://prismanews.github.io/prisma/"


# ========== DATOS ==========

def normalizar_busqueda(texto):
    """Minúsculas sin acentos, para buscar «vivienda» o «VIVIENDA»."""
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip()


def _titular_valido(t):
    return (isinstance(t, dict) and t.get("medio") and t.get("titulo")
            and t.get("link"))


def preparar_historias(historico, historias_actuales, ahora_ts):
    """Fusiona histórico + actuales en una lista lista para pintar.

    historico: dict de cargar_historico (puede venir vacío/corrupto
    ya saneado, o incluso no ser dict: se tolera). historias_actuales:
    lista de {clave, titulo, titulares, ancla?}. Devuelve historias
    ordenadas por actividad reciente, cada una con titulo, ancla
    (o None), primera_vez, ultima_vez, titulares cronológicos
    deduplicados por enlace, medios únicos y texto de búsqueda.
    """
    fusion = {}

    def entrada(clave, titulo):
        if clave not in fusion:
            fusion[clave] = {
                "clave": clave, "titulo": titulo or "Historia sin título",
                "ancla": None, "primera_vez": None, "ultima_vez": None,
                "por_enlace": {},
            }
        return fusion[clave]

    def anadir_titulares(destino, titulares):
        for t in titulares or []:
            if _titular_valido(t):
                destino["por_enlace"].setdefault(t["link"], {
                    "medio": t["medio"], "titulo": t["titulo"],
                    "link": t["link"], "fecha": t.get("fecha") or 0,
                })

    guardadas = {}
    if isinstance(historico, dict) and isinstance(
            historico.get("historias"), dict):
        guardadas = historico["historias"]
    for clave, datos in guardadas.items():
        if not isinstance(datos, dict):
            continue
        e = entrada(clave, datos.get("titulo"))
        e["primera_vez"] = datos.get("primera_vez") or None
        e["ultima_vez"] = datos.get("ultima_vez") or None
        anadir_titulares(e, datos.get("titulares"))

    for actual in historias_actuales or []:
        if not isinstance(actual, dict) or not actual.get("clave"):
            continue
        e = entrada(actual["clave"], actual.get("titulo"))
        if actual.get("titulo"):
            e["titulo"] = actual["titulo"]
        e["ancla"] = actual.get("ancla")
        e["ultima_vez"] = ahora_ts
        if not e["primera_vez"]:
            e["primera_vez"] = ahora_ts
        anadir_titulares(e, actual.get("titulares"))

    historias = []
    for e in fusion.values():
        titulares = sorted(e["por_enlace"].values(),
                            key=lambda t: (t["fecha"] or 0, t["medio"]))
        if not titulares:
            continue
        fechas = [t["fecha"] for t in titulares if t["fecha"]]
        ultima = e["ultima_vez"] or (max(fechas) if fechas else 0)
        medios = sorted({t["medio"] for t in titulares})
        busqueda = normalizar_busqueda(" ".join(
            [e["titulo"]] + medios
            + [t["titulo"] for t in titulares]))
        historias.append({
            "clave": e["clave"], "titulo": e["titulo"],
            "ancla": e["ancla"],
            "primera_vez": e["primera_vez"] or (min(fechas) if fechas else 0),
            "ultima_vez": ultima,
            "titulares": titulares, "medios": medios,
            "busqueda": busqueda,
        })
    historias.sort(key=lambda h: h["ultima_vez"], reverse=True)
    return historias


def fecha_legible_corta(ts):
    """«23/12/2026 · 21:30» en Europe/Madrid; vacío sin fecha."""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, tz=ZONA).strftime("%d/%m/%Y · %H:%M")


def dia_local(ts):
    """«2026-12-23» en Europe/Madrid, para el filtro hoy/ayer."""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, tz=ZONA).strftime("%Y-%m-%d")


def _enlace_seguro(url):
    url = (url or "").strip()
    return url if url.startswith(("https://", "http://")) else "#"


# ========== CSV POR HISTORIA ==========

def nombre_csv(numero):
    return f"datos-historia-{numero}.csv"


def csv_historia(items):
    """CSV de una historia: medio, titular, fecha ISO, URL, enfoque.

    items: [{medio, titulo, fecha (ts), link, enfoque}]. El enfoque
    solo se escribe si es «progresista» o «conservador» (orientación
    estimada con señal); en cualquier otro caso, celda vacía.
    BOM inicial para que Excel lo abra bien en español.
    """
    salida = io.StringIO()
    escritor = csv.writer(salida, lineterminator="\n")
    escritor.writerow(["medio", "titular", "fecha_hora_iso", "url",
                       "enfoque_estimado"])
    for item in items or []:
        fecha = item.get("fecha") or 0
        iso = (datetime.fromtimestamp(fecha, tz=ZONA).isoformat()
               if fecha else "")
        enfoque = item.get("enfoque")
        if enfoque not in ("progresista", "conservador"):
            enfoque = ""
        escritor.writerow([item.get("medio", ""), item.get("titulo", ""),
                           iso, item.get("link", ""), enfoque])
    return "\ufeff" + salida.getvalue()


# ========== CITA AUTOMÁTICA ==========

MAX_MEDIOS_CITA = 3

_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio",
          "julio", "agosto", "septiembre", "octubre", "noviembre",
          "diciembre")


def _fecha_larga(momento):
    return (f"{momento.day} de {_MESES[momento.month - 1]} "
            f"de {momento.year}")


def cita_historia(tema, items, url_permanente, consulta_ts):
    """Cita lista para copiar, desde los mismos items que el CSV.

    items: [{medio, titulo, fecha (ts), fecha_conocida?, ...}] en
    orden cronológico. Se cita un titular por medio, máximo
    MAX_MEDIOS_CITA, y «y N medios más» si la historia tiene más.
    La hora es la indicada por el feed (Europe/Madrid); sin fecha
    conocida no se inventa: «sin hora en el feed».
    """
    por_medio, vistos = [], set()
    for item in items or []:
        medio = (item.get("medio") or "").strip()
        titulo = (item.get("titulo") or "").strip()
        if not medio or not titulo or medio in vistos:
            continue
        vistos.add(medio)
        fecha = item.get("fecha") or 0
        if item.get("fecha_conocida") is False:
            fecha = 0
        por_medio.append({"medio": medio, "titulo": titulo,
                          "fecha": fecha})
    citados = por_medio[:MAX_MEDIOS_CITA]
    resto = len(por_medio) - len(citados)

    momentos = [datetime.fromtimestamp(c["fecha"], tz=ZONA)
                if c["fecha"] else None for c in citados]
    dias = {m.date() for m in momentos if m}
    # Fecha única al final solo si todos los citados tienen fecha
    # y es el mismo día; si no, cada uno lleva la suya.
    fecha_unica = len(dias) == 1 and all(momentos)

    segmentos = []
    for citado, momento in zip(citados, momentos):
        segmento = f"{citado['medio']} publicó «{citado['titulo']}»"
        if momento:
            segmento += f" a las {momento.strftime('%H:%M')}"
            if not fecha_unica:
                segmento += f" del {_fecha_larga(momento)}"
        else:
            segmento += " (sin hora en el feed)"
        segmentos.append(segmento)
    if resto:
        segmentos.append(
            "1 medio más" if resto == 1 else f"{resto} medios más")

    if len(segmentos) > 1:
        lista = ", ".join(segmentos[:-1]) + " y " + segmentos[-1]
    elif segmentos:
        lista = segmentos[0]
    else:
        lista = "ningún medio ha publicado todavía"

    tema = (tema or "esta historia").strip().rstrip(".")
    cita = (f"En la historia comparada por Prisma sobre {tema}, "
            f"{lista}")
    if fecha_unica:
        cita += f" del {_fecha_larga(next(m for m in momentos if m))}"
    cita += (". La comparación recoge los titulares y horarios "
             "disponibles en los feeds analizados. "
             f"Fuente: Prisma · {url_permanente} · Consultado el "
             f"{_fecha_larga(datetime.fromtimestamp(consulta_ts, tz=ZONA))}.")
    return cita


# ========== PÁGINA EXPLORA ==========

_ESTILO = """
        .explora-buscador { background: var(--bg-primary); border: 1px solid var(--border-light);
            border-radius: var(--radius-lg); padding: 16px 20px; margin-bottom: 20px;
            box-shadow: var(--shadow-sm); display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
        .explora-buscador input[type="search"] { flex: 1 1 220px; padding: 10px 16px;
            border-radius: 40px; border: 1px solid var(--border-medium);
            background: var(--bg-primary); color: var(--text-primary); font-size: 14px; }
        .explora-buscador select { padding: 9px 12px; border-radius: 30px;
            border: 1px solid var(--border-medium); background: var(--bg-primary);
            color: var(--text-primary); font-size: 13px; cursor: pointer; }
        .explora-conteo { font-size: 13px; color: var(--text-secondary); margin: 0 0 16px; }
        .explora-card h2 { font-size: 20px; margin-bottom: 8px; }
        .explora-meta { font-size: 13px; color: var(--text-secondary); margin: 0 0 10px; }
        .explora-titulares { list-style: none; margin: 0; padding: 0; }
        .explora-titulares li { padding: 6px 0; border-top: 1px solid var(--border-light);
            font-size: 14px; color: var(--text-secondary); }
        .explora-titulares strong { color: var(--accent); text-transform: uppercase;
            font-size: 12px; letter-spacing: 0.5px; }
        .explora-titulares time { font-size: 12px; white-space: nowrap; }
        .explora-vacio { background: var(--bg-primary); border: 1px solid var(--border-light);
            border-radius: var(--radius-lg); padding: 24px; color: var(--text-secondary); }
        @media (max-width: 768px) {
            .explora-buscador { padding: 12px; gap: 8px; }
            .explora-buscador input[type="search"] { flex-basis: 100%; }
            .explora-buscador select { flex: 1; min-width: 0; }
            .explora-card h2 { font-size: 17px; }
        }
"""

_SCRIPT = """
    <script>
        (function () {
            var texto = document.getElementById('explora-texto');
            var medio = document.getElementById('explora-medio');
            var fecha = document.getElementById('explora-fecha');
            var conteo = document.getElementById('explora-conteo');
            var sinResultados = document.getElementById('explora-sin-resultados');
            var tarjetas = Array.prototype.slice.call(
                document.querySelectorAll('.explora-card'));
            function normalizar(s) {
                return (s || '').toLowerCase()
                    .normalize('NFD').replace(/[\\u0300-\\u036f]/g, '');
            }
            function diaLocal(d) {
                var m = String(d.getMonth() + 1).padStart(2, '0');
                var dia = String(d.getDate()).padStart(2, '0');
                return d.getFullYear() + '-' + m + '-' + dia;
            }
            function filtrar() {
                var terminos = normalizar(texto.value).split(/\\s+/)
                    .filter(Boolean);
                var hoy = new Date();
                var ayer = new Date(hoy.getTime() - 86400000);
                var limite7 = hoy.getTime() / 1000 - 7 * 86400;
                var visibles = 0;
                tarjetas.forEach(function (tarjeta) {
                    var ok = terminos.every(function (t) {
                        return tarjeta.dataset.busqueda.indexOf(t) !== -1;
                    });
                    if (ok && medio.value) {
                        var medios = JSON.parse(tarjeta.dataset.medios);
                        ok = medios.indexOf(medio.value) !== -1;
                    }
                    if (ok && fecha.value === 'hoy') {
                        ok = tarjeta.dataset.dia === diaLocal(hoy);
                    } else if (ok && fecha.value === 'ayer') {
                        ok = tarjeta.dataset.dia === diaLocal(ayer);
                    } else if (ok && fecha.value === '7dias') {
                        ok = Number(tarjeta.dataset.ts) >= limite7;
                    }
                    tarjeta.style.display = ok ? '' : 'none';
                    if (ok) visibles++;
                });
                conteo.textContent = visibles + (visibles === 1
                    ? ' historia' : ' historias');
                sinResultados.style.display = visibles ? 'none' : '';
            }
            [texto, medio, fecha].forEach(function (control) {
                control.addEventListener('input', filtrar);
                control.addEventListener('change', filtrar);
            });
            filtrar();
        })();
    </script>
"""


def _tarjeta_html(historia, ahora_ts):
    titulo = html.escape(historia["titulo"])
    medios_json = html.escape(json.dumps(historia["medios"],
                                         ensure_ascii=False), quote=True)
    num_medios = len(historia["medios"])
    etiqueta = "1 medio" if num_medios == 1 else f"{num_medios} medios"
    meta = []
    if historia["ultima_vez"]:
        meta.append(f"Última actividad: {fecha_legible_corta(historia['ultima_vez'])}")
    meta.append(etiqueta)
    meta.append(f"{len(historia['titulares'])} titulares")
    if historia["ancla"]:
        meta.append(f'<a href="index.html#{html.escape(historia["ancla"], quote=True)}">'
                    "ver en portada</a>")
    filas = []
    for t in historia["titulares"]:
        tiempo = etiqueta_tiempo(
            {"fecha": t["fecha"], "fecha_conocida": bool(t["fecha"])},
            ahora_ts)
        marca = ""
        if tiempo:
            iso = datetime.fromtimestamp(
                t["fecha"], tz=timezone.utc).isoformat()
            dia = datetime.fromtimestamp(t["fecha"], tz=ZONA).strftime("%d/%m")
            marca = (f' <time datetime="{iso}">'
                     f"{dia} · {html.escape(tiempo)}</time>")
        filas.append(
            f"<li><strong>{html.escape(t['medio'])}:</strong> "
            f'<a href="{html.escape(_enlace_seguro(t["link"]), quote=True)}" '
            f'target="_blank" rel="noopener">{html.escape(t["titulo"])}</a>'
            f"{marca}</li>")
    return f"""
        <article class="card explora-card" data-busqueda="{html.escape(historia['busqueda'], quote=True)}"
                 data-medios="{medios_json}" data-dia="{dia_local(historia['ultima_vez'])}"
                 data-ts="{int(historia['ultima_vez'] or 0)}">
            <h2>{titulo}</h2>
            <p class="explora-meta">{' · '.join(meta)}</p>
            <ul class="explora-titulares">
                {''.join(filas)}
            </ul>
        </article>"""


def html_explora(historias, fecha_legible, fecha_iso, cachebuster,
                 medios_unicos, ahora_ts):
    """Página completa de Explora, coherente con el resto de Prisma."""
    medios = sorted({m for h in historias for m in h["medios"]})
    opciones = "".join(
        f'<option value="{html.escape(m, quote=True)}">{html.escape(m)}</option>'
        for m in medios)
    if historias:
        cuerpo = f"""
        <div class="explora-buscador">
            <input type="search" id="explora-texto" autocomplete="off"
                   placeholder="🔍 Busca un tema, un titular o un medio (ej. vivienda)"
                   aria-label="Buscar en el archivo de historias">
            <select id="explora-medio" aria-label="Filtrar por medio">
                <option value="">Todos los medios</option>
                {opciones}
            </select>
            <select id="explora-fecha" aria-label="Filtrar por fecha">
                <option value="todo">Todas las fechas</option>
                <option value="hoy">Hoy</option>
                <option value="ayer">Ayer</option>
                <option value="7dias">Últimos 7 días</option>
            </select>
        </div>
        <p class="explora-conteo" id="explora-conteo"></p>
        <div class="explora-vacio" id="explora-sin-resultados" style="display:none">
            Ninguna historia del archivo coincide con esa búsqueda.
            Prueba con otro tema o amplía la fecha.
        </div>
        {''.join(_tarjeta_html(h, ahora_ts) for h in historias)}
        <p class="explora-conteo">Archivo de los últimos 30 días, construido
        ejecución a ejecución desde los feeds analizados. Cada titular enlaza
        a su fuente original; Prisma no decide qué medio tiene razón.</p>
{_SCRIPT}"""
    else:
        cuerpo = """
        <div class="explora-vacio">
            <h2>El archivo se está construyendo</h2>
            <p>Todavía no hay historias guardadas en el archivo de Prisma.
            Cada actualización automática (cada dos horas) añade las
            historias de la portada, y aquí podrás buscarlas por tema,
            medio y fecha. Vuelve en unas horas.</p>
            <p><a href="index.html">Ver las historias de hoy en portada</a></p>
        </div>"""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    {SCRIPT_TEMA_HEAD}
    <title>Prisma Explora | Busca historias y compara medios</title>
    <meta name="description" content="Busca en el archivo de Prisma por tema, medio y fecha: qué ha publicado cada medio, cuándo y cómo lo ha enfocado.">
    <meta name="robots" content="index, follow">
    <link rel="canonical" href="{URL_PRISMA}explora.html">
    <meta property="og:type" content="website">
    <meta property="og:site_name" content="Prisma">
    <meta property="og:locale" content="es_ES">
    <meta property="og:title" content="Prisma Explora | Busca historias y compara medios">
    <meta property="og:description" content="Qué ha publicado cada medio, cuándo y cómo lo ha enfocado. Archivo buscable de historias comparadas.">
    <meta property="og:image" content="{URL_PRISMA}Logo.PNG">
    <meta property="og:url" content="{URL_PRISMA}explora.html">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" href="prisma.css?v={cachebuster}">
    <style>{_ESTILO}</style>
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
                <p class="explicacion">Explora el archivo: busca un tema y mira <strong>qué ha publicado cada medio, cuándo y cómo lo ha enfocado</strong>.</p>
                <div class="stats">📰 {medios_unicos} medios · <time datetime="{fecha_iso}">Actualizado: {fecha_legible}</time></div>
            </div>
            <nav class="nav">
                <a href="index.html">Inicio</a>
                <a href="explora.html" class="active">🔎 Explora</a>
                <a href="sobre.html">Sobre Prisma</a>
                <a href="espana.html">🌍 España en el mundo</a>
                <a href="mailto:ovalero@gmail.com">Contacto</a>
            </nav>
            {HTML_SELECTOR_TEMA}
        </div>
    </header>

    <div class="container">
{cuerpo}
    </div>
</body>
</html>
"""
