"""Módulo Estudiantes: identidad vigente (cédula o C.E.) + historial, grupos, matrícula y representantes.

Alcance estricto v1: Inicial, Primaria, Media General, Media Técnica.
"""

import sqlite3
from datetime import date

from flask import Blueprint, jsonify, request, session

from db import conectar
from domain_rules import (
    MOVIMIENTOS_MATRICULA,
    normalizar_identificacion_estudiante,
    validar_fecha_iso,
    validar_nivel_permitido,
)
from security import bp_requiere_sesion, obtener_membresia, registrar_auditoria

bp = Blueprint("estudiantes", __name__)


# ============================================================
# GRUPOS / SECCIONES (solo los 4 niveles permitidos)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/grupos", methods=["GET", "POST"])
@bp_requiere_sesion
def grupos_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            periodo_id = request.args.get("academic_period_id")
            params = [institucion_id]
            filtro = ""
            if periodo_id:
                filtro = " AND g.academic_period_id = ?"
                params.append(int(periodo_id))

            filas = conexion.execute(
                f"""
                SELECT
                    g.*,
                    p.nombre AS periodo_nombre,
                    pr.nombres AS guia_nombres,
                    pr.apellidos AS guia_apellidos,
                    (SELECT COUNT(*) FROM student_enrollments se WHERE se.group_id = g.id AND se.estado = 'activo') AS total_estudiantes
                FROM academic_groups g
                INNER JOIN academic_periods p ON p.id = g.academic_period_id
                LEFT JOIN user_profiles pr ON pr.user_id = g.docente_guia_user_id
                WHERE g.institucion_id = ?{filtro}
                ORDER BY g.nivel, g.grado_anio, g.seccion
                """,
                params,
            ).fetchall()
            return jsonify({"grupos": [dict(f) for f in filas]}), 200

        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede crear grupos o secciones."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            periodo_id = int(datos.get("academic_period_id"))
            nivel = validar_nivel_permitido(datos.get("nivel"))
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

        grado_anio = str(datos.get("grado_anio", "")).strip()
        seccion = str(datos.get("seccion", "")).strip().upper()
        turno = str(datos.get("turno", "manana")).strip()
        if not grado_anio or not seccion:
            return jsonify({"error": "Grado/año y sección son obligatorios."}), 400
        if turno not in ("manana", "tarde", "noche", "mixto"):
            return jsonify({"error": "Turno inválido."}), 400

        periodo = conexion.execute(
            "SELECT id FROM academic_periods WHERE id = ? AND institucion_id = ?",
            (periodo_id, institucion_id),
        ).fetchone()
        if not periodo:
            return jsonify({"error": "El período indicado no pertenece a esta institución."}), 404

        mencion = str(datos.get("mencion", "")).strip() or None
        guia_id = datos.get("docente_guia_user_id")
        guia_id = int(guia_id) if guia_id not in (None, "") else None
        capacidad = datos.get("capacidad")
        capacidad = int(capacidad) if capacidad not in (None, "") else None

        cursor = conexion.execute(
            """
            INSERT INTO academic_groups (
                institucion_id, academic_period_id, nivel, grado_anio, seccion,
                mencion, turno, docente_guia_user_id, capacidad, estado, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'activo', ?)
            """,
            (institucion_id, periodo_id, nivel, grado_anio, seccion, mencion, turno, guia_id, capacidad, user_id),
        )
        group_id = cursor.lastrowid
        registrar_auditoria(
            conexion, user_id, "estudiantes", "crear_grupo",
            "academic_groups", group_id, institucion_id=institucion_id,
            valor_nuevo={"nivel": nivel, "grado_anio": grado_anio, "seccion": seccion},
        )
        conexion.commit()
        return jsonify({"mensaje": "Grupo/sección creado correctamente.", "group_id": group_id}), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Ya existe un grupo con ese nivel, grado/año y sección en el período."}), 409
    finally:
        conexion.close()


# ============================================================
# EXPEDIENTES ESTUDIANTILES (cédula o C.E. obligatoria + historial)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/estudiantes", methods=["GET", "POST"])
@bp_requiere_sesion
def estudiantes_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            busqueda = str(request.args.get("q", "")).strip()
            group_id = request.args.get("group_id")
            params = [institucion_id]
            filtros = ""

            if group_id:
                filtros += " AND se.group_id = ?"
                params.append(int(group_id))
            if busqueda:
                like = f"%{busqueda}%"
                filtros += " AND (s.identificacion_vigente LIKE ? OR s.nombres LIKE ? OR s.apellidos LIKE ?)"
                params.extend([like, like, like])

            # Minimización de datos: docentes solo ven grupos autorizados.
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
                    s.id AS student_id,
                    s.tipo_identificacion,
                    s.numero_identificacion,
                    s.identificacion_vigente,
                    s.nombres,
                    s.apellidos,
                    s.fecha_nacimiento,
                    s.sexo,
                    s.nacionalidad,
                    se.id AS enrollment_id,
                    se.group_id,
                    se.academic_period_id,
                    se.numero_lista,
                    se.estado AS estado_matricula,
                    se.fecha_ingreso,
                    g.nivel,
                    g.grado_anio,
                    g.seccion,
                    p.nombre AS periodo_nombre
                FROM student_enrollments se
                INNER JOIN students s ON s.id = se.student_id
                INNER JOIN academic_groups g ON g.id = se.group_id
                INNER JOIN academic_periods p ON p.id = se.academic_period_id
                WHERE se.institucion_id = ?{filtros}
                ORDER BY g.nivel, g.grado_anio, g.seccion,
                         COALESCE(se.numero_lista, 9999), s.apellidos, s.nombres
                """,
                params,
            ).fetchall()
            return jsonify({"estudiantes": [dict(f) for f in filas]}), 200

        # POST: registrar estudiante y matricularlo en un grupo en una sola transacción
        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede registrar y matricular estudiantes."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            tipo_id, num_id, id_vigente = normalizar_identificacion_estudiante(
                datos.get("tipo_identificacion"),
                datos.get("numero_identificacion"),
            )
            group_id = int(datos.get("group_id"))
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

        nombres = str(datos.get("nombres", "")).strip()
        apellidos = str(datos.get("apellidos", "")).strip()
        if not nombres or not apellidos:
            return jsonify({"error": "Nombres y apellidos del estudiante son obligatorios."}), 400

        grupo = conexion.execute(
            "SELECT * FROM academic_groups WHERE id = ? AND institucion_id = ?",
            (group_id, institucion_id),
        ).fetchone()
        if not grupo:
            return jsonify({"error": "El grupo indicado no pertenece a esta institución."}), 404

        fecha_nac = str(datos.get("fecha_nacimiento", "")).strip() or None
        if fecha_nac:
            try:
                fecha_nac = validar_fecha_iso(fecha_nac, "fecha de nacimiento", permitir_futura=False)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

        fecha_ingreso_raw = str(datos.get("fecha_ingreso", "")).strip()
        if fecha_ingreso_raw:
            try:
                fecha_ingreso = validar_fecha_iso(fecha_ingreso_raw, "fecha de ingreso", permitir_futura=False)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        else:
            from domain_rules import hoy_ve
            fecha_ingreso = hoy_ve().isoformat()
        numero_lista = datos.get("numero_lista")
        if numero_lista not in (None, ""):
            numero_lista = int(numero_lista)
            if numero_lista <= 0:
                return jsonify({"error": "El número de lista debe ser mayor a cero."}), 400
        else:
            numero_lista = None

        # Si el estudiante ya existe globalmente por su cédula/C.E., reutilizar expediente sin duplicar.
        existente = conexion.execute(
            "SELECT id FROM students WHERE identificacion_vigente = ?",
            (id_vigente,),
        ).fetchone()

        if existente:
            student_id = existente["id"]
        else:
            cursor = conexion.execute(
                """
                INSERT INTO students (
                    tipo_identificacion, numero_identificacion, identificacion_vigente,
                    nombres, apellidos, fecha_nacimiento, sexo, nacionalidad, creado_por
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tipo_id, num_id, id_vigente, nombres, apellidos, fecha_nac,
                    str(datos.get("sexo", "")).strip() or None,
                    str(datos.get("nacionalidad", "Venezolana")).strip() or "Venezolana",
                    user_id,
                ),
            )
            student_id = cursor.lastrowid

        cur_enr = conexion.execute(
            """
            INSERT INTO student_enrollments (
                student_id, institucion_id, academic_period_id, group_id,
                numero_lista, estado, fecha_ingreso, observaciones, creado_por
            )
            VALUES (?, ?, ?, ?, ?, 'activo', ?, ?, ?)
            """,
            (
                student_id, institucion_id, grupo["academic_period_id"], group_id,
                numero_lista, fecha_ingreso,
                str(datos.get("observaciones", "")).strip() or None, user_id,
            ),
        )
        enrollment_id = cur_enr.lastrowid

        conexion.execute(
            """
            INSERT INTO student_enrollment_movements (
                enrollment_id, student_id, institucion_id, tipo_movimiento,
                grupo_nuevo_id, motivo, fecha_movimiento, ejecutado_por
            )
            VALUES (?, ?, ?, 'inscripcion', ?, ?, ?, ?)
            """,
            (
                enrollment_id, student_id, institucion_id, group_id,
                "Inscripción inicial en el período.", fecha_ingreso, user_id,
            ),
        )

        # Representante opcional si se suministró
        rep = datos.get("representante")
        if isinstance(rep, dict) and rep.get("numero_identificacion"):
            r_tipo = str(rep.get("tipo_identificacion", "V")).strip().upper()
            r_num = str(rep.get("numero_identificacion", "")).strip()
            r_nom = str(rep.get("nombres", "")).strip()
            r_ape = str(rep.get("apellidos", "")).strip()
            if r_tipo in ("V", "E", "P") and r_num and r_nom and r_ape:
                g_row = conexion.execute(
                    "SELECT id FROM student_guardians WHERE tipo_identificacion = ? AND numero_identificacion = ?",
                    (r_tipo, r_num),
                ).fetchone()
                if g_row:
                    guardian_id = g_row["id"]
                else:
                    guardian_id = conexion.execute(
                        """
                        INSERT INTO student_guardians (
                            tipo_identificacion, numero_identificacion, nombres, apellidos,
                            telefono_principal, correo
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            r_tipo, r_num, r_nom, r_ape,
                            str(rep.get("telefono_principal", "")).strip() or None,
                            str(rep.get("correo", "")).strip() or None,
                        ),
                    ).lastrowid
                conexion.execute(
                    """
                    INSERT OR IGNORE INTO student_guardian_links (
                        student_id, guardian_id, institucion_id, parentesco,
                        es_representante_legal, autorizado_consulta, creado_por
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        student_id, guardian_id, institucion_id,
                        str(rep.get("parentesco", "Representante")).strip(),
                        1 if rep.get("es_representante_legal", True) else 0,
                        1 if rep.get("autorizado_consulta", True) else 0,
                        user_id,
                    ),
                )

        registrar_auditoria(
            conexion, user_id, "estudiantes", "inscribir_estudiante",
            "student_enrollments", enrollment_id, institucion_id=institucion_id,
            valor_nuevo={
                "student_id": student_id,
                "identificacion_vigente": id_vigente,
                "group_id": group_id,
                "numero_lista": numero_lista,
            },
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Estudiante registrado y matriculado correctamente.",
            "student_id": student_id,
            "enrollment_id": enrollment_id,
            "identificacion_vigente": id_vigente,
        }), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "El estudiante ya posee matrícula en este período y/o institución."}), 409
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/estudiantes/<int:student_id>/identificacion", methods=["PUT"])
@bp_requiere_sesion
def actualizar_identificacion_estudiante(institucion_id, student_id):
    """Actualiza la identificación vigente preservando la anterior en historial inmutable."""
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    motivo = str(datos.get("motivo", "")).strip()
    if not motivo:
        return jsonify({"error": "Debes indicar el motivo del cambio de identificación."}), 400

    try:
        tipo_n, num_n, id_n = normalizar_identificacion_estudiante(
            datos.get("tipo_identificacion"),
            datos.get("numero_identificacion"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede actualizar identificaciones."}), 403

        inscrito = conexion.execute(
            "SELECT 1 FROM student_enrollments WHERE student_id = ? AND institucion_id = ? LIMIT 1",
            (student_id, institucion_id),
        ).fetchone()
        if not inscrito:
            return jsonify({"error": "El estudiante no pertenece a esta institución."}), 404

        est = conexion.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not est:
            return jsonify({"error": "Estudiante no encontrado."}), 404
        if est["identificacion_vigente"] == id_n:
            return jsonify({"error": "La nueva identificación es igual a la vigente."}), 400

        conexion.execute(
            """
            INSERT INTO student_identification_history (
                student_id, tipo_anterior, numero_anterior, identificacion_anterior,
                tipo_nuevo, numero_nuevo, identificacion_nueva, motivo, cambiado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student_id,
                est["tipo_identificacion"], est["numero_identificacion"], est["identificacion_vigente"],
                tipo_n, num_n, id_n, motivo, actor_id,
            ),
        )
        conexion.execute(
            """
            UPDATE students
            SET tipo_identificacion = ?, numero_identificacion = ?,
                identificacion_vigente = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (tipo_n, num_n, id_n, student_id),
        )
        registrar_auditoria(
            conexion, actor_id, "estudiantes", "actualizar_identificacion",
            "students", student_id, institucion_id=institucion_id,
            valor_anterior={"identificacion_vigente": est["identificacion_vigente"]},
            valor_nuevo={"identificacion_vigente": id_n},
            motivo=motivo,
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Identificación actualizada; el documento anterior quedó resguardado en historial.",
            "identificacion_vigente": id_n,
        }), 200
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Esa identificación ya está asignada a otro estudiante."}), 409
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/estudiantes/<int:student_id>/historial", methods=["GET"])
@bp_requiere_sesion
def historial_estudiante(institucion_id, student_id):
    """Muestra identificaciones anteriores y movimientos de matrícula (solo admin autorizado)."""
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "No tienes permisos para consultar el historial confidencial."}), 403

        inscrito = conexion.execute(
            "SELECT 1 FROM student_enrollments WHERE student_id = ? AND institucion_id = ? LIMIT 1",
            (student_id, institucion_id),
        ).fetchone()
        if not inscrito:
            return jsonify({"error": "Estudiante no encontrado en esta institución."}), 404

        ids = conexion.execute(
            "SELECT * FROM student_identification_history WHERE student_id = ? ORDER BY id DESC",
            (student_id,),
        ).fetchall()
        movs = conexion.execute(
            """
            SELECT m.*, ga.grado_anio AS grado_ant, ga.seccion AS seccion_ant,
                   gn.grado_anio AS grado_nvo, gn.seccion AS seccion_nvo
            FROM student_enrollment_movements m
            LEFT JOIN academic_groups ga ON ga.id = m.grupo_anterior_id
            LEFT JOIN academic_groups gn ON gn.id = m.grupo_nuevo_id
            WHERE m.student_id = ? AND m.institucion_id = ?
            ORDER BY m.id DESC
            """,
            (student_id, institucion_id),
        ).fetchall()
        reps = conexion.execute(
            """
            SELECT gl.parentesco, gl.es_representante_legal, gl.autorizado_consulta,
                   g.tipo_identificacion, g.numero_identificacion, g.nombres, g.apellidos, g.telefono_principal
            FROM student_guardian_links gl
            INNER JOIN student_guardians g ON g.id = gl.guardian_id
            WHERE gl.student_id = ? AND gl.institucion_id = ? AND gl.estado = 'activo'
            """,
            (student_id, institucion_id),
        ).fetchall()

        return jsonify({
            "identificaciones_anteriores": [dict(r) for r in ids],
            "movimientos": [dict(r) for r in movs],
            "representantes": [dict(r) for r in reps],
        }), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/matriculas/<int:enrollment_id>/movimiento", methods=["POST"])
@bp_requiere_sesion
def registrar_movimiento_matricula(institucion_id, enrollment_id):
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    tipo = str(datos.get("tipo_movimiento", "")).strip()
    motivo = str(datos.get("motivo", "")).strip() or None
    if tipo not in MOVIMIENTOS_MATRICULA:
        return jsonify({"error": "Tipo de movimiento inválido."}), 400

    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede registrar movimientos."}), 403

        mat = conexion.execute(
            "SELECT * FROM student_enrollments WHERE id = ? AND institucion_id = ?",
            (enrollment_id, institucion_id),
        ).fetchone()
        if not mat:
            return jsonify({"error": "Matrícula no encontrada."}), 404

        grupo_nuevo_id = mat["group_id"]
        nuevo_estado = mat["estado"]
        fecha_egreso = mat["fecha_egreso"]
        fecha_mov_raw = str(datos.get("fecha_movimiento", "")).strip()
        if fecha_mov_raw:
            try:
                fecha_mov = validar_fecha_iso(fecha_mov_raw, "fecha de movimiento", permitir_futura=False)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        else:
            from domain_rules import hoy_ve
            fecha_mov = hoy_ve().isoformat()

        if tipo == "cambio_grupo":
            grupo_nuevo_id = int(datos.get("grupo_nuevo_id"))
            gn = conexion.execute(
                "SELECT id FROM academic_groups WHERE id = ? AND institucion_id = ?",
                (grupo_nuevo_id, institucion_id),
            ).fetchone()
            if not gn:
                return jsonify({"error": "Grupo destino inválido."}), 404
        elif tipo == "retiro":
            nuevo_estado = "retirado"
            fecha_egreso = fecha_mov
        elif tipo == "traslado_salida":
            nuevo_estado = "trasladado"
            fecha_egreso = fecha_mov
        elif tipo in ("reincorporacion", "traslado_entrada"):
            nuevo_estado = "activo"
            fecha_egreso = None

        numero_lista = datos.get("numero_lista", mat["numero_lista"])
        if numero_lista not in (None, ""):
            numero_lista = int(numero_lista)
        else:
            numero_lista = None

        conexion.execute(
            """
            UPDATE student_enrollments
            SET group_id = ?, estado = ?, fecha_egreso = ?, numero_lista = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (grupo_nuevo_id, nuevo_estado, fecha_egreso, numero_lista, enrollment_id),
        )
        conexion.execute(
            """
            INSERT INTO student_enrollment_movements (
                enrollment_id, student_id, institucion_id, tipo_movimiento,
                grupo_anterior_id, grupo_nuevo_id, motivo, fecha_movimiento, ejecutado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                enrollment_id, mat["student_id"], institucion_id, tipo,
                mat["group_id"], grupo_nuevo_id, motivo, fecha_mov, actor_id,
            ),
        )
        registrar_auditoria(
            conexion, actor_id, "estudiantes", f"movimiento_{tipo}",
            "student_enrollments", enrollment_id, institucion_id=institucion_id,
            valor_anterior={"group_id": mat["group_id"], "estado": mat["estado"]},
            valor_nuevo={"group_id": grupo_nuevo_id, "estado": nuevo_estado, "numero_lista": numero_lista},
            motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Movimiento de matrícula registrado."}), 200
    finally:
        conexion.close()
