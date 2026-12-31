"""Reglas de dominio puras de EvalúaCDR (sin dependencias externas).

Alcance académico no negociable v1:
- Educación Inicial
- Educación Primaria
- Educación Media General
- Educación Media Técnica
"""

import re
from datetime import date, datetime, timedelta, timezone


def hoy_ve() -> date:
    """Devuelve la fecha calendario actual de Venezuela (UTC-4, sin depender de tzdata)."""
    return datetime.now(timezone(timedelta(hours=-4))).date()


def anio_actual_ve() -> int:
    return hoy_ve().year


def mes_actual_ve() -> str:
    return hoy_ve().strftime("%Y-%m")

# Niveles permitidos estrictamente en esta etapa (no ampliar).
NIVELES_PERMITIDOS = (
    "Inicial",
    "Primaria",
    "Media General",
    "Media Técnica",
)

# Etiquetas por defecto de los 3 momentos pedagógicos (configurables; no se
# inventan nombres oficiales hasta validación humana).
MOMENTOS_POR_DEFECTO = (
    (1, "Momento 1 (configurable)"),
    (2, "Momento 2 (configurable)"),
    (3, "Momento 3 (configurable)"),
)

ESCALA_POR_NIVEL = {
    "Inicial": "inicial_descriptiva",
    "Primaria": "primaria_ae",
    "Media General": "media_general_1_20",
    "Media Técnica": "media_tecnica_rubrica",
}

LETRAS_PRIMARIA = ("A", "B", "C", "D", "E")

TIPOS_IDENTIFICACION_ESTUDIANTE = ("V", "E", "CE")

ESTADOS_MATRICULA = (
    "activo",
    "trasladado",
    "retirado",
    "egresado",
)

MOVIMIENTOS_MATRICULA = (
    "inscripcion",
    "traslado_entrada",
    "traslado_salida",
    "retiro",
    "reincorporacion",
    "cambio_grupo",
)

# Claves sensibles que nunca deben escribirse en auditoría ni logs.
CLAVES_SENSIBLES = {
    "password",
    "password_hash",
    "confirmar_password",
    "nueva_password",
    "secret_key",
    "token",
    "csrf_token",
    "reset_token",
    "authorization",
    "cookie",
}


def sanitizar_para_auditoria(objeto):
    """Elimina contraseñas, tokens y secretos antes de guardar en audit_logs."""
    if objeto is None:
        return None
    if isinstance(objeto, dict):
        limpio = {}
        for clave, valor in objeto.items():
            clave_norm = str(clave).lower()
            if clave_norm in CLAVES_SENSIBLES or "password" in clave_norm or "secret" in clave_norm or "token" in clave_norm:
                limpio[clave] = "[REDACTADO]"
            else:
                limpio[clave] = sanitizar_para_auditoria(valor)
        return limpio
    if isinstance(objeto, list):
        return [sanitizar_para_auditoria(item) for item in objeto]
    return objeto


def validar_nivel_permitido(nivel):
    """Valida que el nivel esté dentro del alcance aprobado v1."""
    if not isinstance(nivel, str) or nivel.strip() not in NIVELES_PERMITIDOS:
        raise ValueError(
            "Nivel educativo fuera del alcance permitido v1 "
            "(Inicial, Primaria, Media General, Media Técnica)."
        )
    return nivel.strip()


def normalizar_identificacion_estudiante(tipo, numero):
    """Valida y normaliza cédula venezolana (V), extranjera (E) o cédula escolar (CE)."""
    if not isinstance(tipo, str):
        raise ValueError("El tipo de identificación es obligatorio (V, E o CE).")
    tipo_norm = tipo.strip().upper()
    if tipo_norm not in TIPOS_IDENTIFICACION_ESTUDIANTE:
        raise ValueError("Tipo de identificación no válido. Use V, E o CE.")

    if not isinstance(numero, str):
        raise ValueError("El número de identificación es obligatorio.")
    num_norm = re.sub(r"[\s.]", "", numero.strip().upper())

    if tipo_norm in ("V", "E"):
        # Permitir quitar prefijo redundante si vino como "V-12345678".
        if num_norm.startswith(f"{tipo_norm}-"):
            num_norm = num_norm[2:]
        if not re.fullmatch(r"\d{5,12}", num_norm):
            raise ValueError(
                "La cédula debe contener entre 5 y 12 dígitos numéricos."
            )
    else:
        # Cédula Escolar (CE): formato alfanumérico/dígitos estándar 5..20.
        if num_norm.startswith("CE-"):
            num_norm = num_norm[3:]
        if not re.fullmatch(r"[A-Z0-9-]{5,20}", num_norm):
            raise ValueError(
                "La Cédula Escolar (CE) debe tener entre 5 y 20 caracteres alfanuméricos."
            )

    identificacion_formateada = f"{tipo_norm}-{num_norm}"
    return tipo_norm, num_norm, identificacion_formateada


def validar_fecha_iso(valor, etiqueta="fecha", permitir_futura=True):
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"La {etiqueta} es obligatoria (YYYY-MM-DD).")
    limpio = valor.strip()
    try:
        parsed = date.fromisoformat(limpio)
    except ValueError:
        raise ValueError(f"La {etiqueta} no es válida. Use YYYY-MM-DD.")
    if parsed.isoformat() != limpio:
        raise ValueError(f"La {etiqueta} debe usar formato YYYY-MM-DD.")
    if not permitir_futura:
        limite = hoy_ve()
        minimo = date(1900, 1, 1)
        if parsed < minimo:
            raise ValueError(
                f"La {etiqueta} no puede ser anterior al {minimo.isoformat()}."
            )
        if parsed > limite:
            raise ValueError(
                f"La {etiqueta} no puede ser posterior al día actual ({limite.isoformat()})."
            )
    return limpio


def validar_hora_hhmm(valor, etiqueta="hora"):
    if not isinstance(valor, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", valor.strip()):
        raise ValueError(f"La {etiqueta} debe tener formato HH:MM (24 horas).")
    return valor.strip()


def detectar_solapamientos_horario(franjas):
    """Detecta solapamientos en una lista de franjas con dia_semana, hora_inicio, hora_fin.

    Devuelve lista de pares en conflicto: [(franja_a, franja_b), ...].
    """
    por_dia = {}
    for idx, franja in enumerate(franjas):
        dia = int(franja["dia_semana"])
        if dia < 1 or dia > 7:
            raise ValueError("El día de la semana debe estar entre 1 (lunes) y 7 (domingo).")
        hi = validar_hora_hhmm(franja["hora_inicio"], "hora inicial")
        hf = validar_hora_hhmm(franja["hora_fin"], "hora final")
        if hi >= hf:
            raise ValueError("La hora final debe ser posterior a la hora inicial.")
        por_dia.setdefault(dia, []).append((hi, hf, idx, franja))

    conflictos = []
    for dia, items in por_dia.items():
        items.sort(key=lambda x: (x[0], x[1]))
        for i in range(len(items)):
            hi_a, hf_a, _, fa = items[i]
            for j in range(i + 1, len(items)):
                hi_b, hf_b, _, fb = items[j]
                if hi_b < hf_a:
                    conflictos.append({
                        "dia_semana": dia,
                        "franja_a": {
                            "hora_inicio": hi_a,
                            "hora_fin": hf_a,
                            "detalle": fa.get("detalle", ""),
                        },
                        "franja_b": {
                            "hora_inicio": hi_b,
                            "hora_fin": hf_b,
                            "detalle": fb.get("detalle", ""),
                        },
                    })
                else:
                    break
    return conflictos


def validar_resultado_evaluacion(
    nivel,
    valor_cualitativo=None,
    valor_numerico=None,
    observacion_descriptiva=None,
    rubrica_detalle=None,
):
    """Valida un resultado evaluativo según las reglas aprobadas de EvalúaCDR.

    - Inicial: observación descriptiva obligatoria; sin letras A-E ni números.
    - Primaria: escala cualitativa A-E; sin nota numérica.
    - Media General: escala cuantitativa 1-20; observación cualitativa opcional.
    - Media Técnica: escala cuantitativa 1-20 + criterios/rúbricas técnicas opcionales
      o obligatorias según la actividad (sin porcentajes universales inventados).
    """
    nivel = validar_nivel_permitido(nivel)
    escala = ESCALA_POR_NIVEL[nivel]
    obs = (observacion_descriptiva or "").strip() if isinstance(observacion_descriptiva, str) else ""

    if nivel == "Inicial":
        if valor_cualitativo not in (None, ""):
            raise ValueError(
                "Educación Inicial no utiliza escala literal A-E (regla pendiente de validación oficial)."
            )
        if valor_numerico not in (None, ""):
            raise ValueError(
                "Educación Inicial no utiliza calificaciones numéricas ni promedios."
            )
        if not obs:
            raise ValueError(
                "Educación Inicial requiere una observación descriptiva del proceso de aprendizaje."
            )
        return {
            "escala_tipo": escala,
            "valor_cualitativo": None,
            "valor_numerico": None,
            "observacion_descriptiva": obs,
            "rubrica_detalle": None,
        }

    if nivel == "Primaria":
        if valor_numerico not in (None, ""):
            raise ValueError(
                "Educación Primaria utiliza escala cualitativa A-E, no valores numéricos."
            )
        if not isinstance(valor_cualitativo, str) or valor_cualitativo.strip().upper() not in LETRAS_PRIMARIA:
            raise ValueError("En Educación Primaria el resultado debe estar en la escala A, B, C, D o E.")
        return {
            "escala_tipo": escala,
            "valor_cualitativo": valor_cualitativo.strip().upper(),
            "valor_numerico": None,
            "observacion_descriptiva": obs or None,
            "rubrica_detalle": None,
        }

    # Media General y Media Técnica (1..20)
    if valor_cualitativo not in (None, ""):
        raise ValueError(f"{nivel} utiliza escala cuantitativa 1-20, no letras A-E.")
    if valor_numerico in (None, "") or isinstance(valor_numerico, bool):
        raise ValueError(f"En {nivel} debe indicar un valor numérico entre 1 y 20.")
    try:
        num = float(valor_numerico)
    except (TypeError, ValueError):
        raise ValueError(f"El valor numérico para {nivel} no es válido.")
    if num < 1.0 or num > 20.0:
        raise ValueError(f"La calificación de {nivel} debe estar en el rango 1 a 20.")

    rubrica_limpia = None
    if nivel == "Media Técnica" and rubrica_detalle is not None:
        if not isinstance(rubrica_detalle, list):
            raise ValueError("El detalle de rúbrica técnica debe ser una lista de criterios.")
        rubrica_limpia = []
        for item in rubrica_detalle:
            if not isinstance(item, dict) or not str(item.get("criterio", "")).strip():
                raise ValueError("Cada ítem de rúbrica debe indicar el criterio evaluado.")
            puntaje = item.get("puntaje")
            if puntaje is not None:
                if isinstance(puntaje, bool):
                    raise ValueError("El puntaje de rúbrica debe ser numérico.")
                puntaje = float(puntaje)
                if puntaje < 0 or puntaje > 20:
                    raise ValueError("El puntaje del criterio debe estar entre 0 y 20.")
            ponderacion = item.get("ponderacion")
            if ponderacion is not None:
                if isinstance(ponderacion, bool):
                    raise ValueError("La ponderación del criterio debe ser numérica.")
                ponderacion = float(ponderacion)
                if ponderacion < 0 or ponderacion > 100:
                    raise ValueError("La ponderación debe estar entre 0 y 100%.")
            rubrica_limpia.append({
                "criterio": str(item["criterio"]).strip(),
                "nivel_logro": str(item.get("nivel_logro", "")).strip() or None,
                "puntaje": round(puntaje, 2) if puntaje is not None else None,
                "ponderacion": round(ponderacion, 2) if ponderacion is not None else None,
                "evidencia": str(item.get("evidencia", "")).strip() or None,
            })

    return {
        "escala_tipo": escala,
        "valor_cualitativo": None,
        "valor_numerico": round(num, 2),
        "observacion_descriptiva": obs or None,
        "rubrica_detalle": rubrica_limpia,
    }


def calcular_ponderado_media_tecnica(componentes):
    """Calcula un resultado ponderado configurable sin porcentajes universales inventados.

    `componentes`: lista de dicts con `puntaje` (1..20) y `ponderacion` (>0).
    Si la suma no es 100, informa advertencia explícita y NO asume pesos ocultos.
    """
    if not componentes:
        return {"resultado": None, "suma_ponderaciones": 0.0, "advertencia": "Sin componentes."}

    suma_pesos = 0.0
    acumulado = 0.0
    for comp in componentes:
        peso = float(comp.get("ponderacion", 0))
        puntaje = float(comp.get("puntaje", 0))
        if peso < 0 or peso > 100:
            raise ValueError("Las ponderaciones deben estar entre 0 y 100.")
        if puntaje < 1 or puntaje > 20:
            raise ValueError("Los puntajes deben estar entre 1 y 20.")
        suma_pesos += peso
        acumulado += puntaje * peso

    if suma_pesos <= 0:
        return {
            "resultado": None,
            "suma_ponderaciones": 0.0,
            "advertencia": "La suma de ponderaciones es 0; configure pesos autorizados.",
        }

    advertencia = None
    if abs(suma_pesos - 100.0) > 0.01:
        advertencia = (
            f"La suma de ponderaciones configuradas es {round(suma_pesos, 2)}% (distinta de 100%)."
        )
    resultado = round(acumulado / suma_pesos, 2)
    return {
        "resultado": resultado,
        "suma_ponderaciones": round(suma_pesos, 2),
        "advertencia": advertencia,
    }


def evaluar_sincronizacion(entity_type, base_version, server_version, existing_op=False):
    """Política de sincronización idempotente sin «última escritura gana» para notas/identidad.

    Devuelve: 'duplicado' | 'aplicar' | 'conflicto'
    """
    if existing_op:
        return "duplicado"

    entidades_estrictas = {
        "student",
        "student_identification",
        "evaluation_result",
        "evaluation_rectification",
        "report_card",
        "teacher_availability",
        "academic_period",
    }

    if base_version is None or server_version is None:
        return "aplicar" if entity_type not in entidades_estrictas else "conflicto"

    if int(base_version) != int(server_version):
        return "conflicto"

    return "aplicar"
