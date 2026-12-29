"""Gestión docente (extensión): disponibilidad, asignaciones, sustituciones e historial."""

import sqlite3
from flask import Blueprint, jsonify, request, session

from db import conectar
from domain_rules import detectar_solapamientos_horario, validar_fecha_iso, validar_hora_hhmm
from security import bp_requiere_sesion, obtener_membresia, registrar_auditoria

bp = Blueprint("docentes_extra", __name__)


# ============================================================
# DISPONIBILIDAD DOCENTE (propone -> revisa -> aprueba, con historial)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/mi-disponibilidad", methods=["GET", "POST"])
@bp_requiere_sesion
def mi_disponibilidad(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            periodo_id = request.args.get("academic_period_id")
            params = [miembro["membership_id"], institucion_id]
            filtro_per = ""
            if periodo_id:
                filtro_per = " AND ta.academic_period_id = ?"
                params.append(int(periodo_id))

            propuestas = conexion.execute(
                f"""
                SELECT ta.*, p.nombre AS periodo_nombre
                FROM teacher_availability ta
                INNER JOIN academic_periods p ON p.id = ta.academic_period_id
                WHERE ta.membership_id = ? AND ta.institucion_id = ?{filtro_per}
                ORDER BY ta.academic_period_id DESC, ta.version_number DESC
                """,
                params,
            ).fetchall()

            salida = []
            for prop in propuestas:
                d = dict(prop)
                d["franjas"] = [
                    dict(s) for s in conexion.execute(
                        "SELECT * FROM teacher_availability_slots WHERE availability_id = ? ORDER BY dia_semana, hora_inicio",
                        (prop["id"],),
                    ).fetchall()
                ]
                d["revisiones"] = [
                    dict(r) for r in conexion.execute(
                        """
                        SELECT r.*, pr.nombres, pr.apellidos
                        FROM teacher_availability_reviews r
                        LEFT JOIN user_profiles pr ON pr.user_id = r.reviewer_user_id
                        WHERE r.availability_id = ?
                        ORDER BY r.reviewed_at DESC
                        """,
                        (prop["id"],),
                    ).fetchall()
                ]
                salida.append(d)
            return jsonify({"propuestas": salida}), 200

        # POST: proponer nueva versión de disponibilidad
        datos = request.get_json(silent=True) or {}
        try:
            periodo_id = int(datos.get("academic_period_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Debes seleccionar un período académico válido."}), 400

        periodo = conexion.execute(
            "SELECT id, estado FROM academic_periods WHERE id = ? AND institucion_id = ?",
            (periodo_id, institucion_id),
        ).fetchone()
        if not periodo:
            return jsonify({"error": "El período indicado no pertenece a esta institución."}), 404
        if periodo["estado"] in ("cerrado", "cancelado"):
            return jsonify({"error": "No se puede proponer disponibilidad en un período cerrado."}), 409

        franjas = datos.get("franjas", [])
        if not isinstance(franjas, list) or not franjas:
            return jsonify({"error": "Debes añadir al menos una franja horaria."}), 400

        franjas_limpias = []
        try:
            for f in franjas:
                dia = int(f.get("dia_semana"))
                if dia < 1 or dia > 7:
                    raise ValueError("El día debe estar entre 1 (lunes) y 7 (domingo).")
                hi = validar_hora_hhmm(f.get("hora_inicio"), "hora de inicio")
                hf = validar_hora_hhmm(f.get("hora_fin"), "hora de fin")
                if hi >= hf:
                    raise ValueError("La hora final debe ser posterior a la inicial.")
                tipo = str(f.get("tipo_actividad", "docencia")).strip()
                if tipo not in ("docencia", "planificacion", "coordinacion", "administrativa", "cualquier_actividad"):
                    raise ValueError("Tipo de actividad inválido.")
                turno = str(f.get("turno", "")).strip() or None
                if turno and turno not in ("manana", "tarde", "noche", "mixto"):
                    raise ValueError("Turno inválido.")
                franjas_limpias.append({
                    "dia_semana": dia,
                    "hora_inicio": hi,
                    "hora_fin": hf,
                    "tipo_actividad": tipo,
                    "turno": turno,
                    "observaciones": str(f.get("observaciones", "")).strip() or None,
                })
            solapamientos = detectar_solapamientos_horario(franjas_limpias)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        if solapamientos:
            return jsonify({
                "error": "La propuesta contiene franjas horarias solapadas en el mismo día.",
                "conflictos": solapamientos,
            }), 400

        # Aviso preventivo si la propuesta choca con asignaciones activas en OTRA institución
        # (sin revelar el nombre ni detalles de la otra institución por privacidad).
        advertencias_cruce = []
        for fl in franjas_limpias:
            otras = conexion.execute(
                """
                SELECT dia_semana, hora_inicio, hora_fin
                FROM teacher_assignments
                WHERE docente_user_id = ?
                  AND institucion_id != ?
                  AND estado = 'activa'
                  AND dia_semana = ?
                  AND hora_inicio IS NOT NULL
                """,
                (user_id, institucion_id, fl["dia_semana"]),
            ).fetchall()
            if otras:
                chequeo = [{"dia_semana": fl["dia_semana"], "hora_inicio": fl["hora_inicio"], "hora_fin": fl["hora_fin"], "detalle": "Nueva propuesta"}]
                for o in otras:
                    chequeo.append({"dia_semana": o["dia_semana"], "hora_inicio": o["hora_inicio"], "hora_fin": o["hora_fin"], "detalle": "Otra asignación activa"})
                if detectar_solapamientos_horario(chequeo):
                    advertencias_cruce.append(
                        f"El día {fl['dia_semana']} ({fl['hora_inicio']}-{fl['hora_fin']}) coincide con otra asignación activa registrada."
                    )

        # Si ya existe una propuesta pendiente, marcarla como sustituida preservando historial.
        conexion.execute(
            """
            UPDATE teacher_availability
            SET estado = 'sustituida', updated_at = CURRENT_TIMESTAMP
            WHERE membership_id = ? AND academic_period_id = ? AND estado = 'pendiente'
            """,
            (miembro["membership_id"], periodo_id),
        )

        siguiente = conexion.execute(
            """
            SELECT COALESCE(MAX(version_number), 0) + 1 AS n
            FROM teacher_availability
            WHERE membership_id = ? AND academic_period_id = ?
            """,
            (miembro["membership_id"], periodo_id),
        ).fetchone()["n"]

        cursor = conexion.execute(
            """
            INSERT INTO teacher_availability (
                membership_id, institucion_id, academic_period_id,
                version_number, estado, observaciones_docente, submitted_at
            )
            VALUES (?, ?, ?, ?, 'pendiente', ?, CURRENT_TIMESTAMP)
            """,
            (
                miembro["membership_id"], institucion_id, periodo_id,
                siguiente, str(datos.get("observaciones_docente", "")).strip() or None,
            ),
        )
        availability_id = cursor.lastrowid
        for fl in franjas_limpias:
            conexion.execute(
                """
                INSERT INTO teacher_availability_slots (
                    availability_id, dia_semana, hora_inicio, hora_fin,
                    tipo_actividad, turno, observaciones
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    availability_id, fl["dia_semana"], fl["hora_inicio"], fl["hora_fin"],
                    fl["tipo_actividad"], fl["turno"], fl["observaciones"],
                ),
            )
        registrar_auditoria(
            conexion, user_id, "docentes", "proponer_disponibilidad",
            "teacher_availability", availability_id, institucion_id=institucion_id,
            valor_nuevo={"version_number": siguiente, "total_franjas": len(franjas_limpias)},
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Propuesta de disponibilidad enviada para revisión institucional.",
            "availability_id": availability_id,
            "version_number": siguiente,
            "advertencias_cruce": advertencias_cruce,
        }), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Conflicto al registrar la disponibilidad. Intenta nuevamente."}), 409
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/mi-disponibilidad/<int:availability_id>/cancelar", methods=["POST"])
@bp_requiere_sesion
def cancelar_mi_disponibilidad(institucion_id, availability_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        prop = conexion.execute(
            """
            SELECT * FROM teacher_availability
            WHERE id = ? AND membership_id = ? AND institucion_id = ?
            """,
            (availability_id, miembro["membership_id"], institucion_id),
        ).fetchone()
        if not prop:
            return jsonify({"error": "Propuesta no encontrada."}), 404
        if prop["estado"] != "pendiente":
            return jsonify({"error": "Solo puedes cancelar propuestas pendientes."}), 409

        conexion.execute(
            "UPDATE teacher_availability SET estado = 'cancelada', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (availability_id,),
        )
        registrar_auditoria(
            conexion, user_id, "docentes", "cancelar_disponibilidad",
            "teacher_availability", availability_id, institucion_id=institucion_id,
        )
        conexion.commit()
        return jsonify({"mensaje": "Propuesta cancelada; se conserva el historial."}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/disponibilidades", methods=["GET"])
@bp_requiere_sesion
def listar_disponibilidades_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede revisar disponibilidades."}), 403

        filas = conexion.execute(
            """
            SELECT
                ta.*,
                p.nombre AS periodo_nombre,
                pr.nombres,
                pr.apellidos,
                pr.cedula,
                im.user_id AS docente_user_id
            FROM teacher_availability ta
            INNER JOIN institution_members im ON im.id = ta.membership_id
            INNER JOIN user_profiles pr ON pr.user_id = im.user_id
            INNER JOIN academic_periods p ON p.id = ta.academic_period_id
            WHERE ta.institucion_id = ?
            ORDER BY CASE ta.estado WHEN 'pendiente' THEN 1 WHEN 'aprobada' THEN 2 ELSE 3 END,
                     ta.submitted_at DESC
            """,
            (institucion_id,),
        ).fetchall()

        salida = []
        for f in filas:
            d = dict(f)
            d["franjas"] = [
                dict(s) for s in conexion.execute(
                    "SELECT * FROM teacher_availability_slots WHERE availability_id = ? ORDER BY dia_semana, hora_inicio",
                    (f["id"],),
                ).fetchall()
            ]
            d["revisiones"] = [
                dict(r) for r in conexion.execute(
                    "SELECT * FROM teacher_availability_reviews WHERE availability_id = ? ORDER BY reviewed_at DESC",
                    (f["id"],),
                ).fetchall()
            ]
            salida.append(d)
        return jsonify({"disponibilidades": salida}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/disponibilidades/<int:availability_id>/revisar", methods=["POST"])
@bp_requiere_sesion
def revisar_disponibilidad(institucion_id, availability_id):
    datos = request.get_json(silent=True) or {}
    decision = str(datos.get("decision", "")).strip()
    observaciones = str(datos.get("observaciones", "")).strip() or None
    if decision not in ("aprobada", "rechazada", "solicitar_cambios"):
        return jsonify({"error": "Decisión inválida (aprobada, rechazada, solicitar_cambios)."}), 400

    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede aprobar disponibilidades."}), 403

        prop = conexion.execute(
            "SELECT * FROM teacher_availability WHERE id = ? AND institucion_id = ?",
            (availability_id, institucion_id),
        ).fetchone()
        if not prop:
            return jsonify({"error": "Propuesta no encontrada."}), 404
        if prop["estado"] != "pendiente":
            return jsonify({"error": "Solo se pueden revisar propuestas en estado pendiente."}), 409

        # Si se aprueba, sustituir una aprobada previa del mismo docente/período conservando historial.
        if decision == "aprobada":
            conexion.execute(
                """
                UPDATE teacher_availability
                SET estado = 'sustituida', updated_at = CURRENT_TIMESTAMP
                WHERE membership_id = ? AND academic_period_id = ? AND estado = 'aprobada'
                """,
                (prop["membership_id"], prop["academic_period_id"]),
            )
            nuevo_estado = "aprobada"
        elif decision == "rechazada":
            nuevo_estado = "rechazada"
        else:
            # Solicitar cambios deja registro de revisión y cierra como rechazada para exigir nueva versión.
            nuevo_estado = "rechazada"

        conexion.execute(
            "UPDATE teacher_availability SET estado = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (nuevo_estado, availability_id),
        )
        conexion.execute(
            """
            INSERT INTO teacher_availability_reviews (
                availability_id, reviewer_user_id, decision, rol_revisor, observaciones
            )
            VALUES (?, ?, ?, 'administrador', ?)
            """,
            (availability_id, actor_id, decision, observaciones),
        )
        registrar_auditoria(
            conexion, actor_id, "docentes", "revisar_disponibilidad",
            "teacher_availability", availability_id, institucion_id=institucion_id,
            valor_anterior={"estado": prop["estado"]},
            valor_nuevo={"decision": decision, "estado": nuevo_estado},
            motivo=observaciones,
        )
        conexion.commit()
        return jsonify({"mensaje": f"Revisión registrada: {decision}."}), 200
    finally:
        conexion.close()


# ============================================================
# ASIGNACIONES DOCENTES Y DETECCIÓN DE CONFLICTOS
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/asignaciones", methods=["GET", "POST"])
@bp_requiere_sesion
def asignaciones_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            params = [institucion_id]
            filtro_doc = ""
            if miembro["rol"] != "administrador":
                filtro_doc = " AND (ta.docente_user_id = ? OR EXISTS (SELECT 1 FROM teacher_substitutions ts WHERE ts.assignment_id = ta.id AND ts.suplente_user_id = ? AND ts.estado = 'activa'))"
                params.extend([user_id, user_id])

            filas = conexion.execute(
                f"""
                SELECT
                    ta.*,
                    p.nombre AS periodo_nombre,
                    g.nivel, g.grado_anio, g.seccion,
                    ca.nombre AS area_nombre,
                    pr.nombres AS docente_nombres,
                    pr.apellidos AS docente_apellidos,
                    pr.cedula AS docente_cedula
                FROM teacher_assignments ta
                INNER JOIN academic_periods p ON p.id = ta.academic_period_id
                INNER JOIN academic_groups g ON g.id = ta.group_id
                INNER JOIN curriculum_areas ca ON ca.id = ta.curriculum_area_id
                INNER JOIN user_profiles pr ON pr.user_id = ta.docente_user_id
                WHERE ta.institucion_id = ?{filtro_doc}
                ORDER BY ta.estado, g.nivel, g.grado_anio, g.seccion
                """,
                params,
            ).fetchall()

            return jsonify({"asignaciones": [dict(f) for f in filas]}), 200

        # POST
        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador puede crear asignaciones."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            periodo_id = int(datos.get("academic_period_id"))
            group_id = int(datos.get("group_id"))
            area_id = int(datos.get("curriculum_area_id"))
            docente_id = int(datos.get("docente_user_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Período, grupo, área y docente son obligatorios."}), 400

        # Verificar que el docente sea miembro activo de la institución.
        doc_m = conexion.execute(
            "SELECT 1 FROM institution_members WHERE institucion_id = ? AND user_id = ? AND estado = 'activo'",
            (institucion_id, docente_id),
        ).fetchone()
        if not doc_m:
            return jsonify({"error": "El docente no es miembro activo de esta institución."}), 400

        dia = datos.get("dia_semana")
        hi = str(datos.get("hora_inicio", "")).strip() or None
        hf = str(datos.get("hora_fin", "")).strip() or None
        try:
            if dia not in (None, ""):
                dia = int(dia)
                if dia < 1 or dia > 7:
                    raise ValueError("El día debe estar entre 1 y 7.")
            else:
                dia = None
            if hi or hf:
                hi = validar_hora_hhmm(hi, "hora inicial")
                hf = validar_hora_hhmm(hf, "hora final")
                if hi >= hf:
                    raise ValueError("La hora final debe ser posterior a la inicial.")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        # Detectar solapamientos horarios del docente incluso en otras instituciones (privacidad mínima: no expone nombres de terceros).
        alertas = []
        if dia and hi and hf:
            existentes = conexion.execute(
                """
                SELECT ta.dia_semana, ta.hora_inicio, ta.hora_fin, ta.institucion_id,
                       ca.nombre AS area_nombre
                FROM teacher_assignments ta
                INNER JOIN curriculum_areas ca ON ca.id = ta.curriculum_area_id
                WHERE ta.docente_user_id = ? AND ta.estado = 'activa'
                  AND ta.dia_semana = ? AND ta.hora_inicio IS NOT NULL
                """,
                (docente_id, dia),
            ).fetchall()
            lista_franjas = [
                {
                    "dia_semana": dia,
                    "hora_inicio": hi,
                    "hora_fin": hf,
                    "detalle": "Nueva asignación",
                }
            ]
            for ex in existentes:
                lista_franjas.append({
                    "dia_semana": ex["dia_semana"],
                    "hora_inicio": ex["hora_inicio"],
                    "hora_fin": ex["hora_fin"],
                    "detalle": ex["area_nombre"] if ex["institucion_id"] == institucion_id else "Otra asignación activa",
                })
            conflictos = detectar_solapamientos_horario(lista_franjas)
            if conflictos and not datos.get("permitir_solapamiento"):
                return jsonify({
                    "error": "El docente ya tiene una asignación que se solapa con ese horario.",
                    "conflictos": conflictos,
                }), 409
            if conflictos:
                alertas.append("Asignación registrada con advertencia de solapamiento horario.")

        # Calcular carga semanal acumulada
        horas_sem = datos.get("horas_semanales")
        if horas_sem not in (None, ""):
            horas_sem = float(horas_sem)
            if horas_sem <= 0:
                return jsonify({"error": "Las horas semanales deben ser positivas."}), 400
        else:
            horas_sem = None

        cursor = conexion.execute(
            """
            INSERT INTO teacher_assignments (
                institucion_id, academic_period_id, group_id, curriculum_area_id,
                docente_user_id, dia_semana, hora_inicio, hora_fin, horas_semanales,
                rol_asignacion, estado, observaciones, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'activa', ?, ?)
            """,
            (
                institucion_id, periodo_id, group_id, area_id,
                docente_id, dia, hi, hf, horas_sem,
                str(datos.get("rol_asignacion", "titular")).strip(),
                str(datos.get("observaciones", "")).strip() or None,
                user_id,
            ),
        )
        asig_id = cursor.lastrowid
        registrar_auditoria(
            conexion, user_id, "docentes", "crear_asignacion",
            "teacher_assignments", asig_id, institucion_id=institucion_id,
            valor_nuevo={"docente_user_id": docente_id, "group_id": group_id, "area_id": area_id},
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Asignación registrada correctamente.",
            "assignment_id": asig_id,
            "alertas": alertas,
        }), 201
    finally:
        conexion.close()


# ============================================================
# SUSTITUCIONES DOCENTES (preservan autoría histórica)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/sustituciones", methods=["GET", "POST"])
@bp_requiere_sesion
def sustituciones_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            if miembro["rol"] == "administrador":
                filas = conexion.execute(
                    """
                    SELECT
                        ts.*,
                        pt.nombres AS titular_nombres, pt.apellidos AS titular_apellidos,
                        ps.nombres AS suplente_nombres, ps.apellidos AS suplente_apellidos,
                        ca.nombre AS area_nombre, g.grado_anio, g.seccion, g.nivel
                    FROM teacher_substitutions ts
                    INNER JOIN teacher_assignments ta ON ta.id = ts.assignment_id
                    INNER JOIN curriculum_areas ca ON ca.id = ta.curriculum_area_id
                    INNER JOIN academic_groups g ON g.id = ta.group_id
                    INNER JOIN user_profiles pt ON pt.user_id = ts.titular_user_id
                    INNER JOIN user_profiles ps ON ps.user_id = ts.suplente_user_id
                    WHERE ts.institucion_id = ?
                    ORDER BY ts.id DESC
                    """,
                    (institucion_id,),
                ).fetchall()
            else:
                filas = conexion.execute(
                    """
                    SELECT
                        ts.*,
                        pt.nombres AS titular_nombres, pt.apellidos AS titular_apellidos,
                        ps.nombres AS suplente_nombres, ps.apellidos AS suplente_apellidos,
                        ca.nombre AS area_nombre, g.grado_anio, g.seccion, g.nivel
                    FROM teacher_substitutions ts
                    INNER JOIN teacher_assignments ta ON ta.id = ts.assignment_id
                    INNER JOIN curriculum_areas ca ON ca.id = ta.curriculum_area_id
                    INNER JOIN academic_groups g ON g.id = ta.group_id
                    INNER JOIN user_profiles pt ON pt.user_id = ts.titular_user_id
                    INNER JOIN user_profiles ps ON ps.user_id = ts.suplente_user_id
                    WHERE ts.institucion_id = ?
                      AND (ts.titular_user_id = ? OR ts.suplente_user_id = ?)
                    ORDER BY ts.id DESC
                    """,
                    (institucion_id, user_id, user_id),
                ).fetchall()
            return jsonify({"sustituciones": [dict(f) for f in filas]}), 200

        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede autorizar sustituciones."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            assignment_id = int(datos.get("assignment_id"))
            suplente_id = int(datos.get("suplente_user_id"))
            fi = validar_fecha_iso(datos.get("fecha_inicio"), "fecha de inicio")
            ff = datos.get("fecha_fin")
            if ff:
                ff = validar_fecha_iso(ff, "fecha de fin")
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

        tipo = str(datos.get("tipo", "temporal")).strip()
        motivo = str(datos.get("motivo", "")).strip()
        if tipo not in ("temporal", "definitiva"):
            return jsonify({"error": "Tipo de sustitución inválido (temporal/definitiva)."}), 400
        if not motivo:
            return jsonify({"error": "El motivo de la sustitución es obligatorio."}), 400

        asig = conexion.execute(
            "SELECT * FROM teacher_assignments WHERE id = ? AND institucion_id = ?",
            (assignment_id, institucion_id),
        ).fetchone()
        if not asig:
            return jsonify({"error": "Asignación no encontrada."}), 404
        if suplente_id == asig["docente_user_id"]:
            return jsonify({"error": "El docente suplente no puede ser el mismo titular."}), 400

        sup_m = conexion.execute(
            "SELECT 1 FROM institution_members WHERE institucion_id = ? AND user_id = ? AND estado = 'activo'",
            (institucion_id, suplente_id),
        ).fetchone()
        if not sup_m:
            return jsonify({"error": "El docente suplente debe ser miembro activo de la institución."}), 400

        cursor = conexion.execute(
            """
            INSERT INTO teacher_substitutions (
                assignment_id, institucion_id, titular_user_id, suplente_user_id,
                tipo, fecha_inicio, fecha_fin, motivo, autorizado_por, estado
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'activa')
            """,
            (
                assignment_id, institucion_id, asig["docente_user_id"], suplente_id,
                tipo, fi, ff or None, motivo, user_id,
            ),
        )
        sub_id = cursor.lastrowid
        if tipo == "definitiva":
            conexion.execute(
                "UPDATE teacher_assignments SET estado = 'sustituida', actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
                (assignment_id,),
            )

        registrar_auditoria(
            conexion, user_id, "docentes", "registrar_sustitucion",
            "teacher_substitutions", sub_id, institucion_id=institucion_id,
            valor_nuevo={
                "assignment_id": assignment_id,
                "titular_user_id": asig["docente_user_id"],
                "suplente_user_id": suplente_id,
                "tipo": tipo,
            },
            motivo=motivo,
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Sustitución registrada. La autoría histórica del docente titular permanece intacta.",
            "substitution_id": sub_id,
        }), 201
    finally:
        conexion.close()


# ============================================================
# HISTORIAL PROFESIONAL CRONOLÓGICO DEL DOCENTE
# ============================================================

@bp.route("/api/docente/historial", methods=["GET"])
@bp_requiere_sesion
def historial_profesional_docente():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        eventos = []

        for r in conexion.execute(
            "SELECT nivel_academico, titulo_obtenido, institucion, anio_inicio, anio_culminacion, creado_en FROM academic_qualifications WHERE user_id = ?",
            (user_id,),
        ).fetchall():
            eventos.append({
                "fecha": r["creado_en"],
                "tipo": "Formación académica",
                "titulo": r["titulo_obtenido"],
                "detalle": f"{r['nivel_academico']} · {r['institucion']}",
            })

        for r in conexion.execute(
            "SELECT cargo, institucion, fecha_ingreso, fecha_culminacion, actualmente_trabaja FROM teacher_experience WHERE user_id = ?",
            (user_id,),
        ).fetchall():
            estado_lab = "Actual" if r["actualmente_trabaja"] else (r["fecha_culminacion"] or "")
            eventos.append({
                "fecha": r["fecha_ingreso"],
                "tipo": "Experiencia profesional",
                "titulo": r["cargo"],
                "detalle": f"{r['institucion']} · {r['fecha_ingreso']} - {estado_lab}",
            })

        for r in conexion.execute(
            """
            SELECT ta.creado_en, i.nombre AS institucion, g.nivel, g.grado_anio, g.seccion,
                   ca.nombre AS area, ta.estado, ta.rol_asignacion
            FROM teacher_assignments ta
            INNER JOIN instituciones i ON i.id = ta.institucion_id
            INNER JOIN academic_groups g ON g.id = ta.group_id
            INNER JOIN curriculum_areas ca ON ca.id = ta.curriculum_area_id
            WHERE ta.docente_user_id = ?
            """,
            (user_id,),
        ).fetchall():
            eventos.append({
                "fecha": r["creado_en"],
                "tipo": "Asignación",
                "titulo": f"{r['area']} · {r['nivel']} {r['grado_anio']} {r['seccion']}",
                "detalle": f"{r['institucion']} · {r['rol_asignacion']} ({r['estado']})",
            })

        for r in conexion.execute(
            """
            SELECT ts.fecha_inicio, ts.tipo, ts.motivo, ts.titular_user_id, i.nombre AS institucion
            FROM teacher_substitutions ts
            INNER JOIN instituciones i ON i.id = ts.institucion_id
            WHERE ts.titular_user_id = ? OR ts.suplente_user_id = ?
            """,
            (user_id, user_id),
        ).fetchall():
            rol_s = "Sustituido" if r["titular_user_id"] == user_id else "Suplente"
            eventos.append({
                "fecha": r["fecha_inicio"],
                "tipo": f"Sustitución ({rol_s})",
                "titulo": f"{r['tipo'].capitalize()} · {r['institucion']}",
                "detalle": r["motivo"],
            })

        eventos.sort(key=lambda e: e["fecha"] or "", reverse=True)
        return jsonify({"historial": eventos}), 200
    finally:
        conexion.close()
