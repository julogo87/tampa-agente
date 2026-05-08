# agent/tools.py — Búsqueda en documentos de conocimiento
# Generado por AgentKit

"""
Herramientas de búsqueda para el agente Tampa.
Busca en el contenido completo de los documentos extraídos de /knowledge/processed/
y retorna los fragmentos más relevantes para responder la consulta del tripulante.

Documentos indexados:
  - MAP Tampa Cargo 0.00.txt      → Manual Administrativo de Pilotos y Copilotos (108 páginas)
  - MO.txt                        → Manual de Operaciones MO-001 Rev.80 (572 páginas)
  - Plan Institucional Pilotos QT → Plan Institucional Pilotos Colfondos
  - Retiro de cesantias.txt       → Procedimiento legalización retiro de cesantías (OCR)
  - Guia-CREW-QT.txt              → Guía atención médica en Colombia y exterior (OCR)
"""

import os
import re
import logging

logger = logging.getLogger("agentkit")

KNOWLEDGE_DIR = "knowledge/processed"
MAX_CHARS_POR_FRAGMENTO = 600   # reducido de 1000
MAX_FRAGMENTOS = 5              # reducido de 8

# ─────────────────────────────────────────────────────────────
# Mapa de temas → términos de búsqueda relacionados
# Cubre todos los capítulos del MO (A1-A14, B, C, D) y el MAP
# ─────────────────────────────────────────────────────────────
MAPA_TEMAS = {
    # ── MANUAL ADMINISTRATIVO DE PILOTOS (MAP) ──
    "incapacidad": [
        "incapacidad", "incapacitado", "enfermo", "médico", "ausentismo",
        "crew wallet", "reporte incapacidades", "indisponibilidad médica",
        "arlsura", "arl sura", "paso 1", "paso 2",
    ],
    "viaticos": [
        "viático", "viatico", "tarjeta prepago", "tarjeta de viaticos",
        "redeban", "rbm", "mastercard", "davivienda", "base de viaticos",
        "permanencia", "manutención", "sustento",
    ],
    "licencia": [
        "licencia", "maternidad", "matrimonio", "gestación", "embarazo",
        "permiso remunerado", "registro civil", "licencia maternidad",
        "licencia matrimonio",
    ],
    "dias_libres": [
        "días libres", "dia libre", "dias libres", "9 dias", "días de descanso",
        "periodo libre", "días consecutivos",
    ],
    "vacaciones": [
        "vacaciones", "vacación", "programación de vacaciones",
        "lustros", "vacaciones extraordinarias",
    ],
    "escalafon": [
        "escalafón", "escalafon", "ascenso", "promoción", "precomando",
        "nuevos ingresos", "contratación", "posiciones", "equipo mayor",
        "equipo menor", "transición", "copiloto", "capitán",
    ],
    "tiquetes": [
        "tiquete", "tiquetes", "aviajar", "beneficio", "acompañante privilegio",
        "cupo confirmado", "beneficiario", "grupo familiar", "vigencia",
        "reembolso", "reinstalación", "código de vestimenta",
    ],
    "lustros": [
        "lustro", "lustros", "años de servicio", "5 años", "10 años",
        "bonificación", "vacaciones extraordinarias", "tiquetes lustro",
    ],
    "cesantias": [
        "cesantía", "cesantias", "retiro de cesantías", "fondo de cesantías",
        "legalización de retiro", "legalizar cesantías", "amortización hipotecario",
        "adquisición de vivienda", "reparaciones locativas", "estudios superiores",
        "impuesto predial", "colfondos cesantías", "fna", "porvenir", "protección",
        "consulta tu solicitud", "en espera", "60 días legalización",
    ],
    "seguridad_salud": [
        "accidente de trabajo", "arl sura", "sura", "emergencia laboral",
        "primeros auxilios", "medicina laboral", "grupo mok", "amde",
        "reporte accidente", "enfermedad laboral",
    ],
    "nomina_beneficios": [
        "nómina", "cuenta de nomina", "eps", "fondo de pensiones", "carne corporativo",
        "carné", "cambio de eps", "seguridad social", "póliza",
        "alivio tributario", "certificación laboral",
    ],
    "plan_institucional": [
        "plan institucional", "colfondos", "seniority premium", "inversión",
        "aportes", "uvt", "retención en la fuente", "pensión",
    ],
    "office_tecnologia": [
        "office 365", "contraseña", "microsoft", "herramientas tecnológicas",
        "correo corporativo", "sharepoint",
    ],
    "traslados_base": [
        "traslado", "base de operación", "base de residencia", "tripadi",
        "notificación de asignaciones", "activación", "desconectado",
        "crew commuting pass",
    ],
    "cco_contactos": [
        "cco", "centro de control", "programadores", "despacho",
        "programación de tripulantes", "centro integrado", "+57 313", "contacto",
    ],
    "asistencia_medica_viaje": [
        "enfermo viaje", "enfermo exterior", "enfermo fuera", "grupo mok",
        "asistencia médica exterior", "asistencia médica colombia",
        "cobertura médica", "póliza de salud", "amde", "wellbeing",
        "teleorientación", "cobro revertido", "+57 3159266451",
        "qué hacer cuando te enfermas", "abc médico", "libro de vuelo médico",
        "IRO accidente", "arl sura accidente trabajo",
        "me enfermé", "me siento mal", "qué hago si me enfermo",
        "atención médica", "asistencia médica", "atendido médicamente",
        "sabes qué hacer", "póliza suramericana", "sura wellbeing",
        "síntomas", "accidente trabajo aeropuerto",
    ],
    "plan_institucional": [
        "plan institucional", "colfondos", "seniority premium", "inversión",
        "aportes", "uvt", "retención en la fuente", "pensión colfondos",
        "permanencia plan", "movimientos cuenta", "asesoría financiera",
        "planeación tributaria", "compra de vivienda plan",
    ],
    "etica_conducta": [
        "código de ética", "normas de conducta", "línea ética", "redes sociales",
        "medios de comunicación", "vocero", "confidencialidad",
    ],

    # ── MANUAL DE OPERACIONES (MO) ─── PARTE A ──
    "piloto_mando": [
        "piloto al mando", "capitán", "autoridad de comando",
        "responsabilidades del piloto", "sucesión de mando", "copiloto",
        "funciones del piloto", "A2.5", "A2.6",
    ],
    "composicion_tripulacion": [
        "composición de tripulación", "tripulación mínima", "tripulantes",
        "relevo en crucero", "tripulación múltiple", "A5",
    ],
    "licencias_calificaciones": [
        "licencia de piloto", "habilitación", "calificación", "certificado médico",
        "revalidación", "idoneidad", "experiencia reciente", "A6", "A3.1",
    ],
    "entrenamiento_capacitacion": [
        "entrenamiento", "capacitación", "instrucción", "simulador", "instructor",
        "piloto chequeador", "entrenamiento inicial", "entrenamiento recurrente",
        "recurrente", "A6", "D1",
    ],
    "fatiga_descanso": [
        "fatiga", "tiempo de vuelo", "tiempo de servicio", "descanso",
        "limitaciones de vuelo", "horas de vuelo", "frms", "A8",
        "vuelo nocturno", "vuelo diurno", "vuelo consecutivo",
    ],
    "tiempos_servicio": [
        "tiempo de servicio", "horas de servicio", "límite de horas",
        "tiempo programado", "A8.1", "limitaciones al tiempo",
    ],
    "salud_higiene_vuelo": [
        "alcohol", "drogas", "medicamentos", "somníferos", "vacunas",
        "buceo", "donación de sangre", "alimentación", "comida en vuelo",
        "sueño", "embarazo piloto", "intervención quirúrgica", "A7",
    ],
    "procedimientos_vuelo": [
        "procedimiento de vuelo", "sop", "procedimiento normal", "briefing",
        "despegue", "aterrizaje", "taxi", "abortaje", "RTO",
        "B3", "A9.3",
    ],
    "emergencias_vuelo": [
        "emergencia", "procedimiento de emergencia", "evacuación",
        "incapacidad en vuelo", "emergencia médica a bordo", "B4", "A9.3.29",
        "declaración de emergencia", "señal de socorro",
    ],
    "minimos_meteorologicos": [
        "mínimos", "minimos meteorologicos", "IFR", "VFR", "visibilidad",
        "techo", "aproximación", "instrumentos", "A9.1.3", "A9.3.4",
        "mínimos de aterrizaje", "mínimos de despegue",
    ],
    "combustible": [
        "combustible", "fuel", "abastecimiento", "tanqueo", "aceite",
        "administración de combustible", "A9.1.8", "A9.3.18",
        "peso y balance", "plan de vuelo",
    ],
    "peso_balance": [
        "peso y balance", "weight and balance", "carga", "cargue",
        "A9.1.9", "B7", "B8", "peso vacio",
    ],
    "plan_vuelo": [
        "plan de vuelo", "ATC", "redespacho", "plan operacional",
        "desvío", "A9.1.10", "A9.1.11", "B6",
    ],
    "meteorologia": [
        "meteorología", "clima", "tiempo meteorológico", "información meteorológica",
        "turbulencia", "wind shear", "hielo", "tormentas", "A9.1.5",
        "volcanic ash", "ceniza volcánica",
    ],
    "navegacion": [
        "navegación", "RNAV", "GPS", "base de datos", "altímetro",
        "ajuste altímetro", "GPWS", "TCAS", "A9.3.9", "A9.3.10",
    ],
    "comunicaciones_atc": [
        "comunicaciones", "ATC", "radio", "fraseología", "autorizaciones ATC",
        "reporte de posición", "A13", "boom mic",
    ],
    "seguridad_operacional": [
        "seguridad operacional", "SMS", "FRMS", "análisis de datos",
        "reporte de incidente", "IRO", "MOR", "CVR", "FDR", "A4", "A12",
        "accidente aéreo", "incidente aéreo",
    ],
    "mercancias_peligrosas": [
        "mercancías peligrosas", "dangerous goods", "HAZMAT", "A10",
        "carga peligrosa",
    ],
    "seguridad_aeroportuaria": [
        "seguridad aeroportuaria", "secuestro", "interdicción", "amenaza de bomba",
        "armas", "A11", "highjack",
    ],
    "cabina_acceso": [
        "cabina de mando", "cabina estéril", "acceso a cabina", "puerta de cabina",
        "dispositivos electrónicos", "celular en cabina", "A3.5",
    ],
    "rutas_aeropuertos": [
        "ruta", "aeropuerto", "aeródromo", "aeropuertos especiales",
        "autorización aeropuerto", "C1", "calificación de ruta",
        "aeropuerto sin torre", "ATCO",
    ],
    "mel_cdl": [
        "MEL", "CDL", "lista de equipo mínimo", "lista de desviación",
        "B9", "B10", "equipo mínimo",
    ],
    "vuelos_especiales": [
        "vuelo ferry", "vuelo charter", "vuelo de prueba", "vuelo de posicionamiento",
        "A9.3.37", "vuelo especial",
    ],
    "performance_aeronave": [
        "performance", "datos de performance", "despegue performance",
        "aterrizaje performance", "B5", "distancia de aterrizaje",
    ],
    "sistemas_aeronave": [
        "sistemas de la aeronave", "B14", "aviónica",
    ],
    "libro_vuelo": [
        "libro de vuelo", "libro de abordo", "registro técnico", "DMI",
        "códigos de demora", "A9.1.12",
    ],
}


def _cargar_documentos() -> dict[str, str]:
    """Carga todos los archivos de texto del directorio de conocimiento procesado."""
    documentos = {}
    if not os.path.exists(KNOWLEDGE_DIR):
        return documentos
    for archivo in os.listdir(KNOWLEDGE_DIR):
        if not archivo.endswith(".txt"):
            continue
        ruta = os.path.join(KNOWLEDGE_DIR, archivo)
        try:
            with open(ruta, "r", encoding="utf-8", errors="replace") as f:
                contenido = f.read().strip()
                if contenido:
                    documentos[archivo] = contenido
        except IOError as e:
            logger.warning(f"No se pudo leer {archivo}: {e}")
    return documentos


def _dividir_en_secciones(texto: str) -> list[str]:
    """Divide el texto en secciones por página o bloques de contenido."""
    secciones = re.split(r"--- Pagina \d+ ---", texto)
    resultado = []
    for seccion in secciones:
        seccion = seccion.strip()
        if len(seccion) < 50:
            continue
        if len(seccion) > MAX_CHARS_POR_FRAGMENTO * 2:
            parrafos = [p.strip() for p in seccion.split("\n\n") if len(p.strip()) > 30]
            resultado.extend(parrafos)
        else:
            resultado.append(seccion)
    return resultado


def _puntuar_relevancia(fragmento: str, terminos: list[str]) -> int:
    """Asigna un puntaje de relevancia basado en coincidencias de términos."""
    fragmento_lower = fragmento.lower()
    puntaje = 0
    for termino in terminos:
        termino_lower = termino.lower()
        if termino_lower in fragmento_lower:
            # Más puntos a frases completas que a palabras sueltas
            puntaje += 10 if " " in termino_lower else 5
        # Palabras individuales del término
        for palabra in termino_lower.split():
            if len(palabra) > 3 and palabra in fragmento_lower:
                puntaje += 1
    return puntaje


def _expandir_terminos(consulta: str) -> list[str]:
    """Expande la consulta con sinónimos y términos relacionados del mapa de temas."""
    terminos = [consulta]
    consulta_lower = consulta.lower()

    # Agregar palabras individuales relevantes
    terminos.extend([p for p in consulta_lower.split() if len(p) > 4])

    # Buscar coincidencias en el mapa de temas
    for _tema, sinonimos in MAPA_TEMAS.items():
        if any(s.lower() in consulta_lower for s in sinonimos):
            terminos.extend(sinonimos)

    return terminos


def buscar_en_knowledge(consulta: str) -> str:
    """
    Busca en todos los documentos de knowledge/processed/ y retorna
    los fragmentos más relevantes para la consulta del tripulante.

    Args:
        consulta: El mensaje o pregunta del tripulante

    Returns:
        Texto con los fragmentos más relevantes encontrados, agrupados por fuente.
    """
    documentos = _cargar_documentos()
    if not documentos:
        return ""

    terminos = _expandir_terminos(consulta)

    candidatos = []
    for nombre_doc, contenido in documentos.items():
        secciones = _dividir_en_secciones(contenido)
        for fragmento in secciones:
            puntaje = _puntuar_relevancia(fragmento, terminos)
            if puntaje > 0:
                candidatos.append((puntaje, nombre_doc, fragmento[:MAX_CHARS_POR_FRAGMENTO]))

    if not candidatos:
        return ""

    # Ordenar por relevancia, eliminar duplicados aproximados
    candidatos.sort(key=lambda x: x[0], reverse=True)
    mejores = candidatos[:MAX_FRAGMENTOS]

    # Agrupar por documento fuente
    docs_incluidos: dict[str, list[str]] = {}
    for _puntaje, nombre_doc, fragmento in mejores:
        doc_base = nombre_doc.replace(".txt", "")
        if doc_base not in docs_incluidos:
            docs_incluidos[doc_base] = []
        docs_incluidos[doc_base].append(fragmento)

    partes = []
    for doc, fragmentos in docs_incluidos.items():
        partes.append(f"[Fuente: {doc}]\n" + "\n---\n".join(fragmentos))

    return "\n\n".join(partes)


def obtener_contactos_cco() -> dict:
    """Retorna los contactos del Centro de Control Operacional (CCO) disponibles 24/7."""
    return {
        "centro_integrado_operaciones": "+57 313 4775483",
        "programacion_tripulantes": "+57 313 4775489",
        "despacho": "+57 310 3258575",
        "horario": "24/7",
    }
