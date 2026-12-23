"""Indicador de encuadre ideológico de titulares (lógica pura, sin modelo).

Método: el centroide de los titulares de una tarjeta se compara con dos
listas equilibradas de referencias de encuadre (20 progresistas y 20
conservadoras, frases específicas con postura, no palabras genéricas).
La similitud de cada lado es la media de sus 5 referencias más cercanas.

Calibración (2026-12-23, modelo paraphrase-multilingual-MiniLM-L12-v2,
titulares reales de portada + controles): los controles ideológicos
claros dan |diferencia| de 0,13 a 0,21 con similitud ganadora ~0,5; los
temas neutros (tecnología, meteo, deporte, cultura) dan similitud
ganadora < 0,20 y |diferencia| < 0,09. De ahí los umbrales:

- Datos insuficientes: menos de 2 titulares, no se estima nada.
- Sin señal ideológica clara: similitud débil (< 0,20) o diferencia
  pequeña (< 0,10) sin coincidencia fuerte con ambos lados. No se
  asigna porcentaje: una similitud baja no es una orientación.
- Enfoque mixto: coincidencia con ambos lados (>= 0,20) y diferencia
  pequeña (< 0,10).
- Orientación estimada: diferencia >= 0,10 y similitud ganadora
  >= 0,20. El porcentaje es lineal y acotado: 50 ± diferencia*150,
  entre 15 y 85. Nunca 0/100: es una estimación de encuadre.

Esto analiza el lenguaje de los titulares, no la ideología del
periodista o del medio, ni la veracidad de la noticia.
"""

REFERENCIAS_PROGRESISTAS = [
    "sanidad pública universal y estado del bienestar fuerte",
    "subida del salario mínimo y derechos de los trabajadores",
    "pensiones públicas dignas revalorizadas con el IPC",
    "vivienda pública y límites a los alquileres abusivos",
    "igualdad de género y cierre de la brecha salarial",
    "feminismo y lucha contra la violencia machista",
    "derechos LGTBI y respeto a la diversidad sexual",
    "defender la acogida humanitaria y los derechos de quien busca asilo",
    "lucha contra el cambio climático y transición ecológica justa",
    "educación pública gratuita y becas para estudiantes",
    "más gasto social en dependencia y servicios sociales",
    "ley de memoria democrática y exhumación de fosas del franquismo",
    "topes a los precios de la energía y protección del consumidor",
    "negociación colectiva y fortalecimiento de los sindicatos",
    "impuestos a las grandes fortunas para financiar lo público",
    "derecho al aborto libre y gratuito en la sanidad pública",
    "fin de la precariedad laboral y de los contratos basura",
    "protección del medio ambiente y reducción de emisiones",
    "alquiler asequible y acceso universal a la vivienda",
    "justicia social e igualdad real de oportunidades",
]

REFERENCIAS_CONSERVADORAS = [
    "bajada de impuestos y recorte del gasto público",
    "mano dura contra la delincuencia y penas más duras",
    "expulsar a quien entra ilegalmente y cerrar el paso a la inmigración",
    "oposición a la independencia de Cataluña y el País Vasco",
    "familia tradicional y valores cristianos en la sociedad",
    "monarquía parlamentaria frente a la república",
    "fuerzas armadas fuertes y seguridad nacional",
    "libre mercado y liberalización de la economía",
    "menos burocracia y apoyo a autónomos y emprendedores",
    "tauromaquia como patrimonio cultural español",
    "cadena perpetua para los crímenes más graves",
    "protección de la propiedad privada frente a la okupación",
    "orden público y respaldo a la policía nacional",
    "oposición al aborto y defensa de la vida del no nacido",
    "crítica a la ideología de género en las escuelas",
    "libertad de elección de centro y educación concertada",
    "bajada del impuesto de sociedades para atraer inversión",
    "símbolos patrios y orgullo de ser español",
    "recorte de ayudas sociales y lucha contra el fraude",
    "energía nuclear y rechazo a las prohibiciones ecologistas",
]

TOP_K = 5
UMBRAL_SIMILITUD = 0.20   # por debajo, señal débil: sin porcentaje
UMBRAL_DIFERENCIA = 0.10  # por debajo, no hay orientación consistente
ESCALA_PCT = 150          # puntos de porcentaje por unidad de diferencia
PCT_MIN, PCT_MAX = 15, 85

EXPLICACION_INDICADOR = (
    "¿Cómo interpretamos este indicador? PRISMA analiza la similitud del "
    "lenguaje de los titulares con referencias de distintos enfoques "
    "ideológicos. El resultado es una estimación del encuadre discursivo, "
    "no una clasificación definitiva de la noticia. Cuando las señales "
    "son débiles, contradictorias o insuficientes, PRISMA evita asignar "
    "porcentajes y muestra «Sin señal ideológica clara». Este análisis es "
    "experimental y puede contener errores. La orientación de un titular "
    "no determina la ideología de un medio ni la veracidad de una "
    "información."
)


def similitud_top_k(similitudes, k=TOP_K):
    """Media de las k similitudes más altas (o de todas si hay menos)."""
    ordenadas = sorted(similitudes, reverse=True)
    if not ordenadas:
        return 0.0
    return sum(ordenadas[:k]) / len(ordenadas[:k])


def clasificar_encuadre(sim_prog, sim_cons, n_titulares):
    """Cuatro estados a partir de las similitudes ya calculadas.

    Devuelve dict con estado, texto, pct_prog/pct_cons (None si no se
    asigna porcentaje) y las similitudes, para transparencia.
    """
    if n_titulares < 2:
        return {"sim_prog": round(sim_prog, 3),
                "sim_cons": round(sim_cons, 3),
                "pct_prog": None, "pct_cons": None,
                "estado": "insuficiente", "texto": "⚪ Datos insuficientes"}
    return _clasificar(sim_prog, sim_cons)


def clasificar_medio(sim_prog, sim_cons):
    """Encuadre de los titulares de UN medio en una historia (mapa).

    Mismos umbrales que la tarjeta: un solo titular es evidencia más
    débil que un centroide, así que no se relaja nada para que salga
    un punto. Sin orientación consistente no hay posición en el mapa.
    """
    return _clasificar(sim_prog, sim_cons)


def posicion_mapa(clasificacion):
    """Posición 0-100 en el eje progresista(0)-conservador(100).

    Solo con orientación estimada; sin señal o mixto devuelve None
    para que no se pinte un punto ideológico donde no lo hay. La
    posición reutiliza el porcentaje acotado 15-85: nunca en los
    extremos, porque es una estimación, no una medida exacta.
    """
    if clasificacion.get("estado") != "orientacion":
        return None
    return clasificacion["pct_cons"]


def _clasificar(sim_prog, sim_cons):
    base = {"sim_prog": round(sim_prog, 3), "sim_cons": round(sim_cons, 3),
            "pct_prog": None, "pct_cons": None}
    diferencia = sim_prog - sim_cons
    if max(sim_prog, sim_cons) < UMBRAL_SIMILITUD:
        return {**base, "estado": "sin_senal",
                "texto": "⚪ Sin señal ideológica clara"}
    if abs(diferencia) < UMBRAL_DIFERENCIA:
        if min(sim_prog, sim_cons) >= UMBRAL_SIMILITUD:
            return {**base, "estado": "mixto",
                    "texto": "⚪ Enfoque mixto"}
        return {**base, "estado": "sin_senal",
                "texto": "⚪ Sin señal ideológica clara"}
    pct_prog = max(PCT_MIN, min(PCT_MAX, round(50 + diferencia * ESCALA_PCT)))
    if diferencia > 0:
        texto = ("🔵 Enfoque marcadamente progresista" if pct_prog >= 65
                 else "🔵 Enfoque ligeramente progresista")
    else:
        texto = ("🟠 Enfoque marcadamente conservador" if pct_prog <= 35
                 else "🟠 Enfoque ligeramente conservador")
    return {**base, "estado": "orientacion", "texto": texto,
            "pct_prog": pct_prog, "pct_cons": 100 - pct_prog}
