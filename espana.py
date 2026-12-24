"""«España en el mundo»: relevancia, idioma, agrupación y tarjetas.

Módulo puro: no carga el modelo ni hace red. Lo usa rss_prisma.py con
los embeddings ya calculados (modelo multilingüe) y la doble condición
de agrupacion.py, igual que la portada.

Qué / cuándo / cómo, sin inventar datos:
- Qué: solo entra lo que menciona de verdad a España o a una entidad
  española. Una coincidencia débil («congreso» a secas, que también
  hay en Argentina; «Ministerpräsident», que es alemán; «Valencia»,
  que también está en Venezuela) no basta.
- Cuándo: hora por titular en Europe/Madrid y orden cronológico,
  reutilizando historias.py como la portada.
- Cómo: tarjetas por historia con medios únicos, etiqueta de idioma
  del titular y país del medio solo si feeds.py lo sabe. Los titulares
  no se traducen: mejor decir en qué idioma están que inventar una
  traducción.
"""

import html
import json
import re
import unicodedata
import urllib.parse

from agrupacion import clusterizar_con_guardia, etiqueta_medios
from historias import (etiqueta_noticias_mas, etiqueta_tiempo,
                       fecha_iso, preparar_tarjeta)

URL_ESPANA = "https://prismanews.github.io/prisma/espana.html"

# ========== RELEVANCIA SOBRE ESPAÑA ==========
# Entidades fuertes: nombran a España o a algo inequívocamente español
# en los idiomas de los feeds internacionales. Se comparan sin acentos
# y con límite de palabra, para que «espanol» no cuele dentro de otra
# palabra ni «madrid» dentro de un apellido compuesto raro.
_ENTIDADES_FUERTES = [
    # España y gentilicio, por idioma
    "espana", "espanol", "espanola", "espanoles", "espanolas",
    "spain", "spanish", "spaniard", "spaniards",
    "espagne", "espagnol", "espagnole", "espagnols", "espagnoles",
    "spanien", "spanisch", "spanische", "spanischer", "spanischen",
    "spanier", "spanierin",
    "spagna", "spagnolo", "spagnola", "spagnoli", "spagnole",
    "espanha", "espanhol", "espanhola", "espanhols", "espanhois",
    # Territorio inequívoco
    "madrid", "barcelona", "sevilla", "seville", "bilbao", "mallorca",
    "ibiza", "eivissa", "menorca", "cataluna", "catalunya", "catalonia",
    "catalogne", "katalonien", "catalogna", "catalunha",
    "pais vasco", "euskadi", "basque country", "pays basque",
    "baskenland", "paesi baschi", "pais basco", "andalucia",
    "andalusia", "andalousie", "andalusien", "galicia", "galiza",
    "canarias", "canary islands", "islas canarias", "baleares",
    "balears", "balearic", "asturias", "cantabria", "extremadura",
    "aragon", "murcia", "la rioja", "navarra", "navarre",
    "castilla", "castile", "catalan", "catalana", "catalanes",
    # Instituciones y personas inequívocamente españolas
    "moncloa", "pedro sanchez", "feijoo", "abascal", "yolanda diaz",
    "alvarez de toledo", "cayetana", "felipe vi", "reina letizia",
    "letizia ortiz", "ayuso", "puigdemont", "psoe", "vox",
    "gobierno espanol", "spanish government", "gouvernement espagnol",
    "spanische regierung", "governo spagnolo", "governo espanhol",
    "congreso de los diputados", "spanish parliament",
    "parlement espagnol", "spanisches parlament",
    "tribunal constitucional espanol", "guardia civil",
    "policia nacional", "mossos",
    # Deporte inequívoco
    "real madrid", "fc barcelona", "barca", "la liga", "atletico de madrid",
    "seleccion espanola", "spanish national team",
    # Otros alfabetos (se comparan tal cual, sin normalizar acentos)
    "испания", "испанский", "испанская", "испанские", "мадрид",
    "барселона", "каталония",
    "西班牙", "马德里", "巴塞罗那", "加泰罗尼亚",
    "スペイン", "マドリード", "バルセロナ", "カタルーニャ",
    "스페인", "마드리드", "바르셀로나", "카탈루냐",
    "إسبانيا", "الإسبانية", "مدريد", "برشلونة", "كاتالونيا",
]

# Contexto débil: puede ser español, pero también de otro país. Solo
# suma si el resumen ya trae una entidad fuerte; por sí solo no entra.
_CONTEXTOS_DEBILES = [
    "congreso", "senado", "congress", "senate", "ministerprasident",
    "ministerpräsident", "valencia", "atletico", "gobierno",
    "parlamento", "parliament", "parlement", "regierung", "governo",
]


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto)


def _entidades_en(texto_norm):
    """Entidades fuertes presentes, como conjunto (sin repetir)."""
    encontradas = set()
    for entidad in _ENTIDADES_FUERTES:
        patron = r"(?<!\w)" + re.escape(_normalizar(entidad)) + r"(?!\w)"
        if re.search(patron, texto_norm):
            encontradas.add(_normalizar(entidad))
    return encontradas


def es_relevante_espana(titulo, resumen=""):
    """True solo si la noticia habla de verdad de España.

    - Entidad fuerte en el titular: entra.
    - Sin entidad en el titular, la entradilla del resumen (primera
      frase) tiene que traer dos entidades fuertes distintas, o una
      fuerte y un contexto débil en el titular. Una sola mención de pasada en el resumen (el
      diplomático que fue embajador en España, la lista de países
      donde pasa algo) no convierte la noticia en «sobre España».
    - Contexto débil a secas («congreso», «Ministerpräsident»,
      «Valencia») nunca basta: era la vía de entrada de los intrusos
      observados en producción el 23/12/2026.
    """
    titulo_norm = _normalizar(titulo)
    if _entidades_en(titulo_norm):
        return True
    # Sin entidad en el titular, solo cuenta la entradilla del resumen
    # (primera frase): una mención de fondo más adelante («el ex del
    # Real Madrid, que jugó en España…» en una noticia de Arabia
    # Saudí, intruso observado el 23/12/2026) no hace la noticia
    # «sobre España». Si la historia es española, la entradilla lo dice.
    entradilla = re.split(r"[.!?]", resumen or "", maxsplit=1)[0]
    entidades_resumen = _entidades_en(_normalizar(entradilla))
    if len(entidades_resumen) >= 2:
        return True
    if len(entidades_resumen) == 1 and any(
            re.search(r"(?<!\w)" + re.escape(_normalizar(c)) + r"(?!\w)",
                      titulo_norm)
            for c in _CONTEXTOS_DEBILES):
        return True
    return False


# ========== IDIOMA DEL TITULAR ==========
NOMBRES_IDIOMA = {
    "es": "español", "en": "inglés", "fr": "francés", "de": "alemán",
    "it": "italiano", "pt": "portugués", "ru": "ruso", "zh": "chino",
    "ja": "japonés", "ko": "coreano", "ar": "árabe", "hi": "hindi",
    "ca": "catalán",
}

# Palabras vacías muy frecuentes: si aparecen dos o más de un idioma
# y ese idioma gana en solitario, el titular está en ese idioma.
_VACIAS = {
    "es": {"el", "la", "los", "las", "de", "del", "en", "que", "por",
           "para", "con", "una", "su", "al", "se", "no", "es", "tras"},
    "en": {"the", "of", "to", "in", "for", "and", "on", "with", "as",
           "at", "by", "from", "after", "over", "says", "new"},
    "fr": {"le", "les", "des", "du", "de", "la", "en", "et", "pour",
           "dans", "sur", "avec", "qui", "est", "aux", "par"},
    "de": {"der", "die", "das", "und", "in", "von", "für", "mit",
           "auf", "den", "im", "nach", "über", "bei", "aus", "ist"},
    "it": {"il", "lo", "la", "di", "che", "in", "per", "con", "del",
           "della", "le", "gli", "un", "una", "da", "su", "e"},
    "pt": {"o", "a", "os", "as", "de", "do", "da", "em", "para", "com",
           "que", "no", "na", "por", "um", "uma", "e"},
}


def detectar_idioma(texto, idioma_feed=None):
    """Código de idioma del titular, o el del feed si no se sabe.

    Primero el alfabeto (árabe, cirílico, CJK, hangul, devanagari),
    después palabras vacías; si no hay señal clara se devuelve el
    idioma declarado del feed, y si tampoco consta, None: mejor sin
    etiqueta que con una inventada.
    """
    texto = texto or ""
    if re.search(r"[\u0600-\u06ff]", texto):
        return "ar"
    if re.search(r"[\u0400-\u04ff]", texto):
        return "ru"
    if re.search(r"[\u3040-\u30ff]", texto):
        return "ja"
    if re.search(r"[\uac00-\ud7a3]", texto):
        return "ko"
    if re.search(r"[\u0900-\u097f]", texto):
        return "hi"
    if re.search(r"[\u4e00-\u9fff]", texto):
        return "zh"
    palabras = set(re.findall(r"[a-záéíóúüñàèêçãõäöüß]+", texto.lower()))
    puntos = {idioma: len(palabras & vacias)
              for idioma, vacias in _VACIAS.items()}
    mejor = max(puntos.values()) if puntos else 0
    ganadores = [i for i, p in puntos.items() if p == mejor]
    if mejor >= 2 and len(ganadores) == 1:
        return ganadores[0]
    return idioma_feed or None


def etiqueta_idioma_pais(noticia, info_medios):
    """«Reino Unido · en inglés»; solo lo que consta, sin inventar."""
    info = (info_medios or {}).get(noticia.get("medio"), {})
    idioma = detectar_idioma(noticia.get("titulo", ""),
                              info.get("idioma"))
    partes = []
    if info.get("pais"):
        partes.append(info["pais"])
    if idioma and idioma in NOMBRES_IDIOMA:
        partes.append(f"en {NOMBRES_IDIOMA[idioma]}")
    return " · ".join(partes)


# ========== AGRUPACIÓN POR HISTORIA ==========

def agrupar_historias(embeddings, noticias, umbral_cluster=0.55,
                      umbral_semilla=0.50):
    """Grupos de índices: historias compartidas y sueltas de 1 medio.

    Misma doble condición que la portada (cercanía semántica con el
    modelo multilingüe + entidad compartida + no alejarse de la
    semilla), pero sin tirar las noticias que ningún otro medio
    cuenta: en «España en el mundo» una historia de un solo medio
    también es información, y va en su tarjeta como «1 medio».
    Orden: primero las historias con más medios; a igualdad, la más
    reciente primero.
    """
    if not noticias:
        return []
    titulos = [n["titulo"] for n in noticias]
    grupos = clusterizar_con_guardia(
        embeddings, titulos,
        umbral_cluster=umbral_cluster, umbral_semilla=umbral_semilla)
    agrupados = {i for grupo in grupos for i in grupo}
    grupos = grupos + [[i] for i in range(len(noticias))
                       if i not in agrupados]

    def clave(grupo):
        medios = len({noticias[i]["medio"] for i in grupo})
        reciente = max(
            (noticias[i].get("fecha") or 0)
            if noticias[i].get("fecha_conocida", True) else 0
            for i in grupo)
        return (-medios, -reciente)

    return sorted(grupos, key=clave)


def resumen_cabecera(noticias, grupos, info_medios):
    """«N historias · M medios · K países», solo con lo que consta."""
    medios = {n["medio"] for n in noticias}
    paises = {(info_medios or {}).get(m, {}).get("pais")
              for m in medios}
    paises.discard(None)
    partes = [
        f"{len(grupos)} historia" + ("s" if len(grupos) != 1 else ""),
        etiqueta_medios(len(medios)),
    ]
    if paises:
        partes.append(f"{len(paises)} país" +
                      ("es" if len(paises) != 1 else ""))
    return " · ".join(partes)


# ========== TARJETAS HTML ==========

def _titular_historia(grupo, noticias):
    """Titular de tarjeta: el más antiguo con fecha, como semilla.

    Sin traducir ni resumir con IA: se usa un titular real de la
    historia, el primero en el tiempo, que es el que la abrió.
    """
    tarjeta = preparar_tarjeta(grupo, noticias)
    if tarjeta:
        return tarjeta[0]["noticia"]["titulo"]
    return noticias[grupo[0]]["titulo"] if grupo else ""


def html_tarjetas_espana(noticias, grupos, info_medios, ahora_ts):
    """Tarjetas como las de portada: qué, cuándo, idioma y compartir."""
    if not grupos:
        return ("<p class='sin-noticias'>🌍 No hay noticias sobre "
                "España en este momento. Pronto se actualizará.</p>")
    html_tarjetas = ""
    for i, grupo in enumerate(grupos):
        tarjeta = preparar_tarjeta(grupo, noticias)
        medios_grupo = sorted({item["noticia"]["medio"]
                               for item in tarjeta})
        titular = _titular_historia(grupo, noticias)
        html_tarjetas += f"""
        <div class="card" id="historia-{i + 1}" data-medios="{html.escape(json.dumps(medios_grupo, ensure_ascii=False), quote=True)}">
            <h2>{html.escape(titular)}</h2>
            <div class="resumen">🌍 <strong>{etiqueta_medios(len(medios_grupo))}</strong> {"cuenta" if len(medios_grupo) == 1 else "cuentan"} esta historia</div>
"""

        def fila(item):
            n = item["noticia"]
            tiempo = etiqueta_tiempo(n, ahora_ts)
            marca = ""
            if tiempo:
                marca = (f' <time class="noticia-fecha" '
                         f'datetime="{fecha_iso(n["fecha"])}">{tiempo}</time>')
            segunda = (' <span class="segunda-aportacion">'
                       '(segunda aportación)</span>'
                       if item["segunda_aportacion"] else "")
            etiqueta = etiqueta_idioma_pais(n, info_medios)
            etiqueta_html = (f' <span class="noticia-idioma">'
                             f'{html.escape(etiqueta)}</span>'
                             if etiqueta else "")
            return (f'<p><strong>{html.escape(n["medio"])}:</strong>{segunda} '
                    f'<a href="{html.escape(n["link"], quote=True)}" '
                    f'target="_blank" rel="noopener">'
                    f'{html.escape(n["titulo"])}</a>{marca}{etiqueta_html}</p>\n')

        for item in tarjeta[:3]:
            html_tarjetas += fila(item)
        if len(tarjeta) > 3:
            resto = len(tarjeta) - 3
            html_tarjetas += f"""
            <details class="ver-mas">
                <summary>{etiqueta_noticias_mas(resto)} · línea de tiempo completa</summary>
                <div class="noticias-extra">
"""
            for item in tarjeta[3:]:
                html_tarjetas += fila(item)
            html_tarjetas += """
                </div>
            </details>
"""
        texto_compartir = urllib.parse.quote(
            f"En Prisma: {titular} — cómo lo cuentan "
            f"{etiqueta_medios(len(medios_grupo))} de fuera")
        url_historia = f"{URL_ESPANA}#historia-{i + 1}"
        html_tarjetas += f"""
            <p class="compartir-historia">Compartir:
                <a href="https://wa.me/?text={texto_compartir}%20{url_historia}" target="_blank" rel="noopener">WhatsApp</a> ·
                <a href="https://twitter.com/intent/tweet?text={texto_compartir}&amp;url={url_historia}" target="_blank" rel="noopener">X</a> ·
                <a href="{url_historia}" onclick="return copiarEnlacePrisma(this, '{url_historia}')">copiar enlace</a>
            </p>
        </div>
"""
    return html_tarjetas
