"""Módulo Evaluación: 3 momentos configurables, currículo editable, 4 niveles y rectificaciones auditadas.

Reglas estrictas v1:
- Inicial: observación descriptiva únicamente (escala oficial PENDIENTE DE VALIDACIÓN).
- Primaria: escala cualitativa A-E.
- Media General: escala cuantitativa 1-20 + observación opcional.
- Media Técnica: escala cuantitativa 1-20 + rúbricas prácticas, criterios técnicos y ponderaciones independientes.
"""

import json
import sqlite3

from flask import Blueprint, jsonify, request, session

from db import conectar
from domain_rules import (
    ESCALA_POR_NIVEL,
    MOMENTOS_POR_DEFECTO,
    calcular_ponderado_media_tecnica,
    validar_nivel_permitido,
    validar_resultado_evaluacion,
)
from security import (
    bp_requiere_sesion,
    docente_autorizado_en_grupo,
    obtener_membresia,
    registrar_auditoria,
)

bp = Blueprint("evaluacion", __name__)


def _asegurar_tres_momentos(conexion, institucion_id, period_id):
    """Inicializa los 3 espacios pedagógicos configurables sin inventar nombres oficiales."""
    existentes = conexion.execute(
        "SELECT * FROM pedagogical_moments WHERE academic_period_id = ? AND institucion_id = ? ORDER BY numero_momento",
        (period_id, institucion_id),
    ).fetchall()
    if len(existentes) == 3:
        return existentes

    presentes = {r["numero_momento"] for r in existentes}
    for num, nombre_def in MOMENTOS_POR_DEFECTO:
        if num not in presentes:
            conexion.execute(
                """
                INSERT INTO pedagogical_moments (
                    institucion_id, academic_period_id, numero_momento, nombre, estado
                )
                VALUES (?, ?, ?, ?, 'abierto')
                """,
                (institucion_id, period_id, num, nombre_def),
            )
    conexion.commit()
    return conexion.execute(
        "SELECT * FROM pedagogical_moments WHERE academic_period_id = ? AND institucion_id = ? ORDER BY numero_momento",
        (period_id, institucion_id),
    ).fetchall()


# ============================================================
# TRES MOMENTOS PEDAGÓGICOS CONFIGURABLES
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/periodos/<int:period_id>/momentos", methods=["GET"])
@bp_requiere_sesion
def listar_momentos(institucion_id, period_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        per = conexion.execute(
            "SELECT id FROM academic_periods WHERE id = ? AND institucion_id = ?",
            (period_id, institucion_id),
        ).fetchone()
        if not per:
            return jsonify({"error": "Período no encontrado."}), 404

        momentos = _asegurar_tres_momentos(conexion, institucion_id, period_id)
        return jsonify({
            "momentos": [dict(m) for m in momentos],
            "plantillas_nombre": [
                {"id": "momento", "etiquetas": ["Primer Momento", "Segundo Momento", "Tercer Momento"]},
                {"id": "lapso", "etiquetas": ["Primer Lapso", "Segundo Lapso", "Tercer Lapso"]},
                {"id": "periodo", "etiquetas": ["Primer Período", "Segundo Período", "Tercer Período"]},
            ],
            "nota_normativa": "Tres espacios configurables. El docente o administrador puede editar sus nombres (Momento, Lapso, Período o etiqueta propia). Solo el administrador cierra o reabre.",
        }), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/momentos/<int:moment_id>", methods=["PUT"])
@bp_requiere_sesion
def actualizar_momento(institucion_id, moment_id):
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        m = conexion.execute(
            "SELECT * FROM pedagogical_moments WHERE id = ? AND institucion_id = ?",
            (moment_id, institucion_id),
        ).fetchone()
        if not m:
            return jsonify({"error": "Momento pedagógico no encontrado."}), 404

        es_admin = miembro["rol"] == "administrador"
        nombre = str(datos.get("nombre", m["nombre"])).strip()
        if not nombre:
            return jsonify({"error": "El nombre del momento no puede quedar vacío."}), 400
        if len(nombre) > 80:
            return jsonify({"error": "El nombre del momento no puede superar 80 caracteres."}), 400

        estado = str(datos.get("estado", m["estado"])).strip()
        if estado not in ("abierto", "cerrado"):
            return jsonify({"error": "Estado inválido (abierto/cerrado)."}), 400

        fecha_inicio = str(datos.get("fecha_inicio", m["fecha_inicio"] or "")).strip() or None
        fecha_fin = str(datos.get("fecha_fin", m["fecha_fin"] or "")).strip() or None

        # Regla aprobada: el docente puede editar la denominación (Momento/Lapso/Período/propia),
        # mientras que cambiar fechas o cerrar/reabrir queda reservado al administrador.
        cambia_estado = estado != m["estado"]
        cambia_fechas = (fecha_inicio != m["fecha_inicio"]) or (fecha_fin != m["fecha_fin"])
        if not es_admin and (cambia_estado or cambia_fechas):
            return jsonify({
                "error": "Como docente puedes editar el nombre de los momentos (Momento/Lapso/Período). Solo el administrador puede cambiar fechas, cerrar o reabrir."
            }), 403

        if m["estado"] == "cerrado" and not es_admin:
            return jsonify({"error": "No puedes editar un momento ya cerrado."}), 409

        motivo = str(datos.get("motivo", "")).strip() or None
        if m["estado"] == "cerrado" and estado == "abierto" and not motivo:
            return jsonify({"error": "Reabrir un momento cerrado exige indicar el motivo formal."}), 400

        conexion.execute(
            """
            UPDATE pedagogical_moments
            SET nombre = ?, fecha_inicio = ?, fecha_fin = ?, estado = ?,
                cerrado_por = CASE WHEN ? = 'cerrado' THEN ? ELSE cerrado_por END,
                cerrado_en = CASE WHEN ? = 'cerrado' THEN CURRENT_TIMESTAMP ELSE cerrado_en END,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                nombre,
                fecha_inicio,
                fecha_fin,
                estado, estado, actor_id, estado, moment_id,
            ),
        )
        if estado == "cerrado":
            conexion.execute(
                """
                UPDATE evaluation_results
                SET estado = 'cerrado', actualizado_en = CURRENT_TIMESTAMP
                WHERE activity_id IN (SELECT id FROM evaluation_activities WHERE moment_id = ?)
                """,
                (moment_id,),
            )

        registrar_auditoria(
            conexion, actor_id, "evaluacion", "actualizar_momento",
            "pedagogical_moments", moment_id, institucion_id=institucion_id,
            valor_anterior={"nombre": m["nombre"], "estado": m["estado"]},
            valor_nuevo={"nombre": nombre, "estado": estado}, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Momento pedagógico actualizado."}), 200
    finally:
        conexion.close()


# ============================================================
# CURRÍCULO CONFIGURABLE Y RÚBRICAS TÉCNICAS (Media Técnica)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/curriculo", methods=["GET", "POST"])
@bp_requiere_sesion
def curriculo_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            nivel = request.args.get("nivel")
            params = [institucion_id]
            filtro = ""
            if nivel:
                filtro = " AND nivel = ?"
                params.append(nivel)
            filas = conexion.execute(
                f"SELECT * FROM curriculum_areas WHERE institucion_id = ? AND activo = 1{filtro} ORDER BY nivel, grado_anio, nombre",
                params,
            ).fetchall()
            return jsonify({"areas": [dict(f) for f in filas]}), 200

        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede configurar el currículo."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            nivel = validar_nivel_permitido(datos.get("nivel"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        nombre = str(datos.get("nombre", "")).strip()
        if not nombre:
            return jsonify({"error": "El nombre del área/asignatura es obligatorio."}), 400

        cursor = conexion.execute(
            """
            INSERT INTO curriculum_areas (
                institucion_id, nivel, grado_anio, mencion, codigo, nombre,
                descripcion, version_curricular, fuente_referencia, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id, nivel,
                str(datos.get("grado_anio", "")).strip() or None,
                str(datos.get("mencion", "")).strip() or None,
                str(datos.get("codigo", "")).strip() or None,
                nombre,
                str(datos.get("descripcion", "")).strip() or None,
                str(datos.get("version_curricular", "1.0")).strip() or "1.0",
                str(datos.get("fuente_referencia", "")).strip() or None,
                user_id,
            ),
        )
        area_id = cursor.lastrowid
        registrar_auditoria(
            conexion, user_id, "evaluacion", "crear_area_curricular",
            "curriculum_areas", area_id, institucion_id=institucion_id,
            valor_nuevo={"nivel": nivel, "nombre": nombre},
        )
        conexion.commit()
        return jsonify({"mensaje": "Área curricular configurada.", "area_id": area_id}), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/rubricas", methods=["GET", "POST"])
@bp_requiere_sesion
def rubricas_tecnicas(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            rubs = conexion.execute(
                "SELECT * FROM technical_rubrics WHERE institucion_id = ? AND activo = 1 ORDER BY id DESC",
                (institucion_id,),
            ).fetchall()
            salida = []
            for r in rubs:
                d = dict(r)
                d["criterios"] = [
                    dict(c) for c in conexion.execute(
                        "SELECT * FROM technical_rubric_criteria WHERE rubric_id = ? ORDER BY orden, id",
                        (r["id"],),
                    ).fetchall()
                ]
                salida.append(d)
            return jsonify({"rubricas": salida}), 200

        datos = request.get_json(silent=True) or {}
        nombre = str(datos.get("nombre", "")).strip()
        criterios = datos.get("criterios", [])
        if not nombre or not isinstance(criterios, list) or not criterios:
            return jsonify({"error": "Nombre de rúbrica y al menos un criterio técnico son obligatorios."}), 400

        cur = conexion.execute(
            """
            INSERT INTO technical_rubrics (institucion_id, curriculum_area_id, nombre, descripcion, version, creado_por)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id,
                int(datos["curriculum_area_id"]) if datos.get("curriculum_area_id") else None,
                nombre,
                str(datos.get("descripcion", "")).strip() or None,
                str(datos.get("version", "1.0")).strip() or "1.0",
                user_id,
            ),
        )
        rubric_id = cur.lastrowid
        suma_pesos = 0.0
        for idx, c in enumerate(criterios, 1):
            peso = float(c.get("ponderacion", 0))
            if peso < 0 or peso > 100:
                conexion.rollback()
                return jsonify({"error": "Las ponderaciones deben estar entre 0 y 100%."}), 400
            suma_pesos += peso
            conexion.execute(
                """
                INSERT INTO technical_rubric_criteria (rubric_id, criterio, descripcion_niveles, ponderacion, puntaje_maximo, orden)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    rubric_id,
                    str(c.get("criterio", "")).strip(),
                    str(c.get("descripcion_niveles", "")).strip() or None,
                    peso,
                    min(20.0, max(1.0, float(c.get("puntaje_maximo", 20)))),
                    idx,
                ),
            )
        conexion.commit()
        advertencia = None
        if abs(suma_pesos - 100.0) > 0.01:
            advertencia = f"La suma de ponderaciones es {round(suma_pesos, 2)}% (distinta de 100%). No se aplican pesos ocultos."
        return jsonify({
            "mensaje": "Rúbrica técnica guardada.",
            "rubric_id": rubric_id,
            "advertencia": advertencia,
        }), 201
    finally:
        conexion.close()


# ============================================================
# ACTIVIDADES, EVIDENCIAS, RESULTADOS Y RECTIFICACIONES AUDITADAS
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/actividades", methods=["GET", "POST"])
@bp_requiere_sesion
def actividades_evaluacion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            params = [institucion_id]
            filtros = ""
            for campo, arg in (("group_id", "group_id"), ("moment_id", "moment_id"), ("curriculum_area_id", "area_id")):
                val = request.args.get(arg)
                if val:
                    filtros += f" AND ea.{campo} = ?"
                    params.append(int(val))

            if miembro["rol"] != "administrador":
                filtros += """
                    AND (
                        g.docente_guia_user_id = ?
                        OR EXISTS (
                            SELECT 1 FROM teacher_assignments ta
                            WHERE ta.group_id = g.id AND ta.docente_user_id = ? AND ta.estado = 'activa'
                        )
                        OR EXISTS (
                            SELECT 1 FROM teacher_substitutions ts
                            INNER JOIN teacher_assignments ta ON ta.id = ts.assignment_id
                            WHERE ta.group_id = g.id AND ts.suplente_user_id = ? AND ts.estado = 'activa'
                        )
                    )
                """
                params.extend([user_id, user_id, user_id])
            filas = conexion.execute(
                f"""
                SELECT
                    ea.*,
                    g.nivel, g.grado_anio, g.seccion,
                    ca.nombre AS area_nombre,
                    pm.nombre AS momento_nombre,
                    pm.numero_momento,
                    pr.nombres AS autor_nombres, pr.apellidos AS autor_apellidos
                FROM evaluation_activities ea
                INNER JOIN academic_groups g ON g.id = ea.group_id
                INNER JOIN curriculum_areas ca ON ca.id = ea.curriculum_area_id
                INNER JOIN pedagogical_moments pm ON pm.id = ea.moment_id
                INNER JOIN user_profiles pr ON pr.user_id = ea.creado_por
                WHERE ea.institucion_id = ?{filtros}
                ORDER BY ea.id DESC
                """,
                params,
            ).fetchall()
            return jsonify({"actividades": [dict(f) for f in filas]}), 200

        datos = request.get_json(silent=True) or {}
        try:
            group_id = int(datos.get("group_id"))
            moment_id = int(datos.get("moment_id"))
            area_id = int(datos.get("curriculum_area_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Grupo, momento pedagógico y área son obligatorios."}), 400

        autorizado, _ = docente_autorizado_en_grupo(conexion, user_id, institucion_id, group_id, area_id)
        if not autorizado:
            return jsonify({"error": "No estás autorizado para planificar evaluaciones en este grupo/área."}), 403

        grupo = conexion.execute(
            "SELECT * FROM academic_groups WHERE id = ? AND institucion_id = ?",
            (group_id, institucion_id),
        ).fetchone()
        momento = conexion.execute(
            "SELECT * FROM pedagogical_moments WHERE id = ? AND institucion_id = ?",
            (moment_id, institucion_id),
        ).fetchone()
        if not grupo or not momento:
            return jsonify({"error": "Grupo o momento inválido."}), 404
        if momento["estado"] == "cerrado":
            return jsonify({"error": "No se pueden añadir actividades a un momento pedagógico cerrado."}), 409

        titulo = str(datos.get("titulo", "")).strip()
        if not titulo:
            return jsonify({"error": "El título de la actividad es obligatorio."}), 400

        escala_tipo = ESCALA_POR_NIVEL[grupo["nivel"]]
        ponderacion = datos.get("ponderacion")
        if ponderacion not in (None, ""):
            ponderacion = float(ponderacion)
            if ponderacion < 0 or ponderacion > 100:
                return jsonify({"error": "La ponderación debe estar entre 0 y 100%."}), 400
        else:
            ponderacion = None

        cur = conexion.execute(
            """
            INSERT INTO evaluation_activities (
                institucion_id, academic_period_id, moment_id, group_id, curriculum_area_id,
                rubric_id, titulo, descripcion, instrumento, indicadores, escala_tipo,
                ponderacion, fecha_actividad, estado, creado_por, registrado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'abierta', ?, ?)
            """,
            (
                institucion_id, grupo["academic_period_id"], moment_id, group_id, area_id,
                int(datos["rubric_id"]) if datos.get("rubric_id") else None,
                titulo,
                str(datos.get("descripcion", "")).strip() or None,
                str(datos.get("instrumento", "registro_descriptivo")).strip(),
                str(datos.get("indicadores", "")).strip() or None,
                escala_tipo, ponderacion,
                str(datos.get("fecha_actividad", "")).strip() or None,
                user_id, user_id,
            ),
        )
        act_id = cur.lastrowid
        registrar_auditoria(
            conexion, user_id, "evaluacion", "crear_actividad",
            "evaluation_activities", act_id, institucion_id=institucion_id,
            valor_nuevo={"titulo": titulo, "escala_tipo": escala_tipo, "group_id": group_id},
        )
        conexion.commit()
        return jsonify({"mensaje": "Actividad evaluativa creada.", "activity_id": act_id, "escala_tipo": escala_tipo}), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/actividades/<int:activity_id>/resultados", methods=["GET", "POST"])
@bp_requiere_sesion
def resultados_actividad(institucion_id, activity_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        act = conexion.execute(
            """
            SELECT ea.*, g.nivel, g.grado_anio, g.seccion, pm.estado AS momento_estado
            FROM evaluation_activities ea
            INNER JOIN academic_groups g ON g.id = ea.group_id
            INNER JOIN pedagogical_moments pm ON pm.id = ea.moment_id
            WHERE ea.id = ? AND ea.institucion_id = ?
            """,
            (activity_id, institucion_id),
        ).fetchone()
        if not act:
            return jsonify({"error": "Actividad no encontrada."}), 404

        autorizado, _ = docente_autorizado_en_grupo(
            conexion, user_id, institucion_id, act["group_id"], act["curriculum_area_id"]
        )
        if not autorizado:
            return jsonify({"error": "No estás autorizado para acceder a los resultados de esta actividad."}), 403

        if request.method == "GET":
            filas = conexion.execute(
                """
                SELECT
                    s.id AS student_id,
                    s.identificacion_vigente,
                    s.nombres,
                    s.apellidos,
                    se.numero_lista,
                    er.id AS result_id,
                    er.valor_cualitativo,
                    er.valor_numerico,
                    er.observacion_descriptiva,
                    er.evidencia_ref,
                    er.rubrica_detalle_json,
                    er.estado AS result_estado,
                    er.autor_user_id,
                    er.actualizado_en
                FROM student_enrollments se
                INNER JOIN students s ON s.id = se.student_id
                LEFT JOIN evaluation_results er ON er.activity_id = ? AND er.student_id = s.id
                WHERE se.group_id = ? AND se.estado = 'activo'
                ORDER BY COALESCE(se.numero_lista, 9999), s.apellidos, s.nombres
                """,
                (activity_id, act["group_id"]),
            ).fetchall()
            salida = []
            for f in filas:
                d = dict(f)
                d["rubrica_detalle"] = json.loads(d["rubrica_detalle_json"]) if d["rubrica_detalle_json"] else None
                salida.append(d)
            return jsonify({"actividad": dict(act), "resultados": salida}), 200

        # POST: registrar/actualizar resultados abiertos (preservando autoría)
        if act["momento_estado"] == "cerrado" or act["estado"] == "cerrada":
            return jsonify({
                "error": "La actividad o el momento está cerrado. Use el flujo formal de rectificación auditada."
            }), 409

        datos = request.get_json(silent=True) or {}
        items = datos.get("resultados")
        if not isinstance(items, list):
            items = [datos]

        guardados = 0
        for item in items:
            student_id = int(item.get("student_id"))
            rubrica_det = item.get("rubrica_detalle")
            val_num = item.get("valor_numerico")

            # Si es Media Técnica con rúbrica y no mandó valor_numerico directo, calcularlo con ponderaciones explícitas.
            if act["nivel"] == "Media Técnica" and rubrica_det and val_num in (None, ""):
                calc = calcular_ponderado_media_tecnica(
                    [{"puntaje": r["puntaje"], "ponderacion": r["ponderacion"]} for r in rubrica_det if r.get("puntaje") is not None and r.get("ponderacion") is not None]
                )
                val_num = calc["resultado"]

            try:
                validado = validar_resultado_evaluacion(
                    act["nivel"],
                    valor_cualitativo=item.get("valor_cualitativo"),
                    valor_numerico=val_num,
                    observacion_descriptiva=item.get("observacion_descriptiva"),
                    rubrica_detalle=rubrica_det,
                )
            except ValueError as exc:
                conexion.rollback()
                return jsonify({"error": f"Estudiante {student_id}: {exc}"}), 400

            existente = conexion.execute(
                "SELECT * FROM evaluation_results WHERE activity_id = ? AND student_id = ?",
                (activity_id, student_id),
            ).fetchone()
            if existente and existente["estado"] == "cerrado":
                conexion.rollback()
                return jsonify({
                    "error": f"El resultado del estudiante {student_id} ya está cerrado; use rectificación auditada."
                }), 409

            contexto = json.dumps({
                "nivel": act["nivel"],
                "grado_anio": act["grado_anio"],
                "seccion": act["seccion"],
                "moment_id": act["moment_id"],
            }, ensure_ascii=False)
            rub_json = json.dumps(validado["rubrica_detalle"], ensure_ascii=False) if validado["rubrica_detalle"] else None

            if existente:
                # Preserva autor_user_id original; actualiza registrado_por (continuidad docente).
                conexion.execute(
                    """
                    UPDATE evaluation_results
                    SET valor_cualitativo = ?, valor_numerico = ?, observacion_descriptiva = ?,
                        evidencia_ref = ?, rubrica_detalle_json = ?, registrado_por = ?,
                        actualizado_en = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        validado["valor_cualitativo"], validado["valor_numerico"],
                        validado["observacion_descriptiva"],
                        str(item.get("evidencia_ref", "")).strip() or None,
                        rub_json, user_id, existente["id"],
                    ),
                )
            else:
                conexion.execute(
                    """
                    INSERT INTO evaluation_results (
                        activity_id, student_id, institucion_id, escala_tipo,
                        valor_cualitativo, valor_numerico, observacion_descriptiva,
                        evidencia_ref, rubrica_detalle_json, contexto_snapshot_json,
                        estado, autor_user_id, registrado_por, fecha_evaluacion
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'registrado', ?, ?, date('now'))
                    """,
                    (
                        activity_id, student_id, institucion_id, validado["escala_tipo"],
                        validado["valor_cualitativo"], validado["valor_numerico"],
                        validado["observacion_descriptiva"],
                        str(item.get("evidencia_ref", "")).strip() or None,
                        rub_json, contexto, user_id, user_id,
                    ),
                )
            guardados += 1

        registrar_auditoria(
            conexion, user_id, "evaluacion", "registrar_resultados",
            "evaluation_results", activity_id, institucion_id=institucion_id,
            valor_nuevo={"cantidad": guardados},
        )
        conexion.commit()
        return jsonify({"mensaje": f"Se guardaron {guardados} resultado(s) evaluativo(s)."}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/resultados/<int:result_id>/rectificar", methods=["POST"])
@bp_requiere_sesion
def rectificar_resultado(institucion_id, result_id):
    """Rectificación formal e inmutable de un resultado (especialmente cerrado)."""
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    motivo = str(datos.get("motivo", "")).strip()
    if not motivo:
        return jsonify({"error": "Toda rectificación exige un motivo documentado."}), 400

    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional autorizado puede rectificar resultados cerrados."}), 403

        res = conexion.execute(
            """
            SELECT er.*, g.nivel
            FROM evaluation_results er
            INNER JOIN evaluation_activities ea ON ea.id = er.activity_id
            INNER JOIN academic_groups g ON g.id = ea.group_id
            WHERE er.id = ? AND er.institucion_id = ?
            """,
            (result_id, institucion_id),
        ).fetchone()
        if not res:
            return jsonify({"error": "Resultado no encontrado."}), 404

        try:
            validado = validar_resultado_evaluacion(
                res["nivel"],
                valor_cualitativo=datos.get("valor_cualitativo"),
                valor_numerico=datos.get("valor_numerico"),
                observacion_descriptiva=datos.get("observacion_descriptiva"),
                rubrica_detalle=datos.get("rubrica_detalle"),
            )
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        anterior = {
            "valor_cualitativo": res["valor_cualitativo"],
            "valor_numerico": res["valor_numerico"],
            "observacion_descriptiva": res["observacion_descriptiva"],
        }
        nuevo = {
            "valor_cualitativo": validado["valor_cualitativo"],
            "valor_numerico": validado["valor_numerico"],
            "observacion_descriptiva": validado["observacion_descriptiva"],
        }

        conexion.execute(
            """
            INSERT INTO evaluation_rectifications (
                result_id, institucion_id, valor_anterior_json, valor_nuevo_json,
                motivo, autor_user_id, autorizado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result_id, institucion_id,
                json.dumps(anterior, ensure_ascii=False),
                json.dumps(nuevo, ensure_ascii=False),
                motivo, res["autor_user_id"], actor_id,
            ),
        )
        conexion.execute(
            """
            UPDATE evaluation_results
            SET valor_cualitativo = ?, valor_numerico = ?, observacion_descriptiva = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                validado["valor_cualitativo"], validado["valor_numerico"],
                validado["observacion_descriptiva"], result_id,
            ),
        )
        registrar_auditoria(
            conexion, actor_id, "evaluacion", "rectificar_resultado",
            "evaluation_results", result_id, institucion_id=institucion_id,
            valor_anterior=anterior, valor_nuevo=nuevo, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Rectificación registrada en el historial inmutable."}), 200
    finally:
        conexion.close()
