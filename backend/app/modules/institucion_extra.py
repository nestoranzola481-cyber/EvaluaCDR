"""Mi institución (extensión): miembros, calendarios oficiales, eventos locales y KPIs reales."""

import json
import sqlite3
from datetime import date

from flask import Blueprint, jsonify, request, session

from db import conectar
from domain_rules import validar_fecha_iso
from security import (
    bp_requiere_plataforma,
    bp_requiere_sesion,
    obtener_membresia,
    registrar_auditoria,
    tiene_rol_plataforma,
)

bp = Blueprint("institucion_extra", __name__)


# ============================================================
# RESUMEN / DASHBOARD REAL DE LA INSTITUCIÓN
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/resumen", methods=["GET"])
@bp_requiere_sesion
def resumen_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        estudiantes = conexion.execute(
            """
            SELECT COUNT(DISTINCT student_id) AS total
            FROM student_enrollments
            WHERE institucion_id = ? AND estado = 'activo'
            """,
            (institucion_id,),
        ).fetchone()["total"]

        docentes = conexion.execute(
            """
            SELECT COUNT(*) AS total
            FROM institution_members
            WHERE institucion_id = ? AND estado = 'activo' AND rol = 'docente'
            """,
            (institucion_id,),
        ).fetchone()["total"]

        grupos = conexion.execute(
            """
            SELECT COUNT(*) AS total
            FROM academic_groups
            WHERE institucion_id = ? AND estado = 'activo'
            """,
            (institucion_id,),
        ).fetchone()["total"]

        boletines = conexion.execute(
            """
            SELECT COUNT(*) AS total
            FROM report_cards
            WHERE institucion_id = ? AND estado IN ('emitido', 'rectificado')
            """,
            (institucion_id,),
        ).fetchone()["total"]

        disponibilidades_pendientes = 0
        if miembro["rol"] == "administrador":
            disponibilidades_pendientes = conexion.execute(
                """
                SELECT COUNT(*) AS total
                FROM teacher_availability
                WHERE institucion_id = ? AND estado = 'pendiente'
                """,
                (institucion_id,),
            ).fetchone()["total"]

        conflictos_sync = conexion.execute(
            """
            SELECT COUNT(*) AS total
            FROM sync_conflicts
            WHERE institucion_id = ? AND estado = 'abierto'
            """,
            (institucion_id,),
        ).fetchone()["total"]

        actividades_db = conexion.execute(
            """
            SELECT
                a.id,
                a.modulo,
                a.accion,
                a.entidad,
                a.motivo,
                a.creado_en,
                p.nombres,
                p.apellidos
            FROM audit_logs a
            LEFT JOIN user_profiles p ON p.user_id = a.actor_user_id
            WHERE a.institucion_id = ?
            ORDER BY a.id DESC
            LIMIT 8
            """,
            (institucion_id,),
        ).fetchall()

        actividad_reciente = [
            {
                "id": f["id"],
                "modulo": f["modulo"],
                "accion": f["accion"],
                "entidad": f["entidad"],
                "motivo": f["motivo"],
                "actor": f"{f['nombres'] or ''} {f['apellidos'] or ''}".strip() or "Sistema",
                "creado_en": f["creado_en"],
            }
            for f in actividades_db
        ]

        return jsonify({
            "institucion": {
                "id": miembro["institucion_id"],
                "nombre": miembro["institucion_nombre"],
                "codigo": miembro["institucion_codigo"],
                "rol_usuario": miembro["rol"],
                "niveles": json.loads(miembro["niveles"]),
            },
            "kpis": {
                "estudiantes_registrados": estudiantes,
                "docentes_activos": docentes,
                "grupos_cursos": grupos,
                "boletines_emitidos": boletines,
            },
            "alertas": {
                "disponibilidades_pendientes": disponibilidades_pendientes,
                "conflictos_sync": conflictos_sync,
            },
            "actividad_reciente": actividad_reciente,
        }), 200
    finally:
        conexion.close()


# ============================================================
# MIEMBROS Y ROLES INSTITUCIONALES
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/miembros", methods=["GET"])
@bp_requiere_sesion
def listar_miembros(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede gestionar miembros."}), 403

        filas = conexion.execute(
            """
            SELECT
                im.id AS membership_id,
                im.user_id,
                im.rol,
                im.estado,
                im.fecha_ingreso,
                im.creado_en,
                p.cedula,
                p.nombres,
                p.apellidos,
                u.email,
                u.estado AS estado_cuenta
            FROM institution_members im
            INNER JOIN users u ON u.id = im.user_id
            INNER JOIN user_profiles p ON p.user_id = im.user_id
            WHERE im.institucion_id = ?
            ORDER BY im.rol, p.apellidos, p.nombres
            """,
            (institucion_id,),
        ).fetchall()

        return jsonify({"miembros": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/miembros", methods=["POST"])
@bp_requiere_sesion
def vincular_miembro(institucion_id):
    datos = request.get_json(silent=True) or {}
    identificador = str(datos.get("identificador", "")).strip()
    rol = str(datos.get("rol", "docente")).strip()
    estado = str(datos.get("estado", "activo")).strip()

    if not identificador:
        return jsonify({"error": "Debes indicar el correo o cédula del usuario."}), 400
    if rol not in ("administrador", "docente"):
        return jsonify({"error": "Rol institucional inválido."}), 400
    if estado not in ("pendiente", "activo", "suspendido", "inactivo"):
        return jsonify({"error": "Estado de membresía inválido."}), 400

    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        if miembro["rol"] != "administrador":
            return jsonify({"error": "No tienes permisos para vincular miembros."}), 403

        usuario = conexion.execute(
            """
            SELECT u.id, u.email, p.cedula, p.nombres, p.apellidos
            FROM users u
            INNER JOIN user_profiles p ON p.user_id = u.id
            WHERE u.email = ? COLLATE NOCASE OR p.cedula = ? COLLATE NOCASE
            LIMIT 1
            """,
            (identificador, identificador),
        ).fetchone()

        if not usuario:
            return jsonify({"error": "No se encontró una cuenta registrada con ese identificador."}), 404

        cursor = conexion.execute(
            """
            INSERT INTO institution_members (user_id, institucion_id, estado, rol, fecha_ingreso)
            VALUES (?, ?, ?, ?, date('now'))
            """,
            (usuario["id"], institucion_id, estado, rol),
        )
        membership_id = cursor.lastrowid
        registrar_auditoria(
            conexion,
            actor_id,
            "institucion",
            "vincular_miembro",
            "institution_members",
            membership_id,
            institucion_id=institucion_id,
            valor_nuevo={"user_id": usuario["id"], "rol": rol, "estado": estado},
            motivo=str(datos.get("motivo", "")).strip() or None,
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Miembro vinculado correctamente.",
            "membership_id": membership_id,
        }), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Este usuario ya está vinculado a la institución."}), 409
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/miembros/<int:membership_id>", methods=["PUT"])
@bp_requiere_sesion
def actualizar_miembro(institucion_id, membership_id):
    datos = request.get_json(silent=True) or {}
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        if miembro["rol"] != "administrador":
            return jsonify({"error": "No tienes permisos para modificar miembros."}), 403

        objetivo = conexion.execute(
            "SELECT * FROM institution_members WHERE id = ? AND institucion_id = ?",
            (membership_id, institucion_id),
        ).fetchone()
        if not objetivo:
            return jsonify({"error": "Membresía no encontrada."}), 404

        nuevo_rol = str(datos.get("rol", objetivo["rol"])).strip()
        nuevo_estado = str(datos.get("estado", objetivo["estado"])).strip()
        if nuevo_rol not in ("administrador", "docente"):
            return jsonify({"error": "Rol inválido."}), 400
        if nuevo_estado not in ("pendiente", "activo", "suspendido", "inactivo"):
            return jsonify({"error": "Estado inválido."}), 400

        # Proteger que siempre quede al menos un administrador activo.
        if objetivo["rol"] == "administrador" and objetivo["estado"] == "activo":
            if nuevo_rol != "administrador" or nuevo_estado != "activo":
                admins_activos = conexion.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM institution_members
                    WHERE institucion_id = ? AND rol = 'administrador' AND estado = 'activo'
                    """,
                    (institucion_id,),
                ).fetchone()["total"]
                if admins_activos <= 1:
                    return jsonify({
                        "error": "La institución debe conservar al menos un administrador activo."
                    }), 409

        conexion.execute(
            """
            UPDATE institution_members
            SET rol = ?, estado = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND institucion_id = ?
            """,
            (nuevo_rol, nuevo_estado, membership_id, institucion_id),
        )
        registrar_auditoria(
            conexion,
            actor_id,
            "institucion",
            "actualizar_miembro",
            "institution_members",
            membership_id,
            institucion_id=institucion_id,
            valor_anterior={"rol": objetivo["rol"], "estado": objetivo["estado"]},
            valor_nuevo={"rol": nuevo_rol, "estado": nuevo_estado},
            motivo=str(datos.get("motivo", "")).strip() or None,
        )
        conexion.commit()
        return jsonify({"mensaje": "Membresía actualizada correctamente."}), 200
    finally:
        conexion.close()


# ============================================================
# EVENTOS INSTITUCIONALES LOCALES + CALENDARIO COMBINADO
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/eventos", methods=["GET"])
@bp_requiere_sesion
def listar_eventos_institucion(institucion_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        filas = conexion.execute(
            """
            SELECT e.*, p.nombre AS periodo_nombre
            FROM institution_calendar_events e
            LEFT JOIN academic_periods p ON p.id = e.academic_period_id
            WHERE e.institucion_id = ?
            ORDER BY e.fecha_inicio ASC, e.id DESC
            """,
            (institucion_id,),
        ).fetchall()
        return jsonify({"eventos": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/eventos", methods=["POST"])
@bp_requiere_sesion
def crear_evento_institucion(institucion_id):
    datos = request.get_json(silent=True) or {}
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede crear eventos locales."}), 403

        nombre = str(datos.get("nombre", "")).strip()
        categoria = str(datos.get("categoria", "actividad_academica")).strip()
        efecto_laboral = str(datos.get("efecto_laboral", "informativo")).strip()
        efecto_lectivo = str(datos.get("efecto_lectivo", "informativo")).strip()
        if not nombre:
            return jsonify({"error": "El nombre del evento es obligatorio."}), 400
        if categoria not in (
            "actividad_academica", "actividad_administrativa", "suspension",
            "receso", "vacaciones", "feriado_territorial", "conmemoracion", "otro"
        ):
            return jsonify({"error": "Categoría de evento no válida."}), 400
        if efecto_laboral not in ("no_laborable", "habil", "parcial", "informativo"):
            return jsonify({"error": "Efecto laboral inválido."}), 400
        if efecto_lectivo not in ("no_lectivo", "lectivo", "parcial", "informativo"):
            return jsonify({"error": "Efecto lectivo inválido."}), 400

        try:
            fi = validar_fecha_iso(datos.get("fecha_inicio"), "fecha de inicio")
            ff = validar_fecha_iso(datos.get("fecha_fin") or fi, "fecha de fin")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        if ff < fi:
            return jsonify({"error": "La fecha final no puede ser anterior a la inicial."}), 400

        periodo_id = datos.get("academic_period_id")
        if periodo_id not in (None, ""):
            periodo_id = int(periodo_id)
            per = conexion.execute(
                "SELECT id, fecha_inicio, fecha_fin FROM academic_periods WHERE id = ? AND institucion_id = ?",
                (periodo_id, institucion_id),
            ).fetchone()
            if not per:
                return jsonify({"error": "El período indicado no pertenece a esta institución."}), 400
        else:
            periodo_id = None

        cursor = conexion.execute(
            """
            INSERT INTO institution_calendar_events (
                institucion_id, academic_period_id, nombre, descripcion,
                categoria, fecha_inicio, fecha_fin,
                efecto_laboral, efecto_lectivo, fundamento, fuente, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id,
                periodo_id,
                nombre,
                str(datos.get("descripcion", "")).strip() or None,
                categoria,
                fi,
                ff,
                efecto_laboral,
                efecto_lectivo,
                str(datos.get("fundamento", "")).strip() or None,
                str(datos.get("fuente", "")).strip() or None,
                actor_id,
            ),
        )
        evento_id = cursor.lastrowid
        registrar_auditoria(
            conexion,
            actor_id,
            "institucion",
            "crear_evento",
            "institution_calendar_events",
            evento_id,
            institucion_id=institucion_id,
            valor_nuevo={"nombre": nombre, "fecha_inicio": fi, "fecha_fin": ff, "categoria": categoria},
        )
        conexion.commit()
        return jsonify({"mensaje": "Evento institucional registrado.", "evento_id": evento_id}), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/eventos/<int:evento_id>", methods=["DELETE"])
@bp_requiere_sesion
def eliminar_evento_institucion(institucion_id, evento_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro or miembro["rol"] != "administrador":
            return jsonify({"error": "No tienes permisos para eliminar eventos locales."}), 403
        actual = conexion.execute(
            "SELECT * FROM institution_calendar_events WHERE id = ? AND institucion_id = ?",
            (evento_id, institucion_id),
        ).fetchone()
        if not actual:
            return jsonify({"error": "Evento no encontrado."}), 404
        conexion.execute("DELETE FROM institution_calendar_events WHERE id = ?", (evento_id,))
        registrar_auditoria(
            conexion, actor_id, "institucion", "eliminar_evento",
            "institution_calendar_events", evento_id, institucion_id=institucion_id,
            valor_anterior={"nombre": actual["nombre"], "fecha_inicio": actual["fecha_inicio"]},
        )
        conexion.commit()
        return jsonify({"mensaje": "Evento eliminado."}), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/calendario-eventos", methods=["GET"])
@bp_requiere_sesion
def calendario_combinado(institucion_id):
    """Combina eventos oficiales de los períodos de la institución y sus eventos locales."""
    user_id = session.get("user_id")
    mes = request.args.get("mes")  # YYYY-MM opcional
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        locales = conexion.execute(
            """
            SELECT id, nombre, categoria, fecha_inicio, fecha_fin,
                   efecto_laboral, efecto_lectivo, 'institucional' AS origen_tipo
            FROM institution_calendar_events
            WHERE institucion_id = ?
            ORDER BY fecha_inicio
            """,
            (institucion_id,),
        ).fetchall()

        oficiales = conexion.execute(
            """
            SELECT DISTINCT
                e.id, e.nombre, e.categoria, e.fecha_inicio, e.fecha_fin,
                e.efecto_laboral, e.efecto_lectivo, 'oficial' AS origen_tipo,
                e.fuente, e.fundamento_legal
            FROM national_school_calendar_events e
            INNER JOIN academic_periods p ON p.calendar_version_id = e.calendar_version_id
            WHERE p.institucion_id = ?
            ORDER BY e.fecha_inicio
            """,
            (institucion_id,),
        ).fetchall()

        todos = [dict(r) for r in oficiales] + [dict(r) for r in locales]
        if mes and len(mes) == 7:
            todos = [
                ev for ev in todos
                if ev["fecha_inicio"][:7] <= mes <= ev["fecha_fin"][:7]
            ]
        todos.sort(key=lambda x: x["fecha_inicio"])
        return jsonify({"eventos": todos}), 200
    finally:
        conexion.close()


# ============================================================
# GESTIÓN TÉCNICA DE CALENDARIOS OFICIALES (calendar_manager / superadmin)
# ============================================================

@bp.route("/api/calendarios", methods=["GET"])
@bp_requiere_sesion
def listar_calendarios_oficiales():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        es_gestor = tiene_rol_plataforma(conexion, user_id, ("calendar_manager",))
        cals = conexion.execute(
            """
            SELECT c.*,
                (SELECT COUNT(*) FROM national_school_calendar_versions v WHERE v.calendar_id = c.id) AS total_versiones
            FROM national_school_calendars c
            ORDER BY c.anio_escolar DESC, c.id DESC
            """
        ).fetchall()
        resultado = []
        for c in cals:
            d = dict(c)
            if es_gestor:
                versiones = conexion.execute(
                    """
                    SELECT * FROM national_school_calendar_versions
                    WHERE calendar_id = ?
                    ORDER BY version_number DESC
                    """,
                    (c["id"],),
                ).fetchall()
            else:
                versiones = conexion.execute(
                    """
                    SELECT * FROM national_school_calendar_versions
                    WHERE calendar_id = ? AND estado IN ('publicado', 'sustituido')
                    ORDER BY version_number DESC
                    """,
                    (c["id"],),
                ).fetchall()
            d["versiones"] = [dict(v) for v in versiones]
            if es_gestor or d["versiones"]:
                resultado.append(d)
        return jsonify({"calendarios": resultado}), 200
    finally:
        conexion.close()


@bp.route("/api/calendarios", methods=["POST"])
@bp_requiere_plataforma("calendar_manager")
def crear_calendario_oficial():
    datos = request.get_json(silent=True) or {}
    actor_id = session.get("user_id")
    jurisdiccion = str(datos.get("jurisdiccion", "nacional")).strip()
    anio_escolar = str(datos.get("anio_escolar", "")).strip()
    nombre = str(datos.get("nombre", "")).strip()
    estado = str(datos.get("estado", "")).strip() or None
    municipio = str(datos.get("municipio", "")).strip() or None

    if jurisdiccion not in ("nacional", "estadal", "municipal"):
        return jsonify({"error": "Jurisdicción no válida."}), 400
    if not anio_escolar or not nombre:
        return jsonify({"error": "El año escolar y el nombre del calendario son obligatorios."}), 400

    conexion = conectar()
    try:
        cursor = conexion.execute(
            """
            INSERT INTO national_school_calendars (
                pais, jurisdiccion, estado, municipio, anio_escolar, nombre, descripcion
            )
            VALUES ('Venezuela', ?, ?, ?, ?, ?, ?)
            """,
            (jurisdiccion, estado, municipio, anio_escolar, nombre, str(datos.get("descripcion", "")).strip() or None),
        )
        cal_id = cursor.lastrowid
        registrar_auditoria(
            conexion, actor_id, "calendario", "crear_calendario",
            "national_school_calendars", cal_id,
            valor_nuevo={"jurisdiccion": jurisdiccion, "anio_escolar": anio_escolar, "nombre": nombre},
        )
        conexion.commit()
        return jsonify({"mensaje": "Calendario registrado (sin inventar fechas oficiales).", "calendar_id": cal_id}), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Ya existe un calendario para ese ámbito y año escolar."}), 409
    finally:
        conexion.close()


@bp.route("/api/calendarios/<int:calendar_id>/versiones", methods=["POST"])
@bp_requiere_plataforma("calendar_manager")
def crear_version_calendario(calendar_id):
    datos = request.get_json(silent=True) or {}
    actor_id = session.get("user_id")
    nombre_version = str(datos.get("nombre_version", "")).strip()
    tipo_fuente = str(datos.get("tipo_fuente", "ministerio")).strip()
    organismo_emisor = str(datos.get("organismo_emisor", "")).strip()
    fuente_oficial = str(datos.get("fuente_oficial", "")).strip()
    if not nombre_version or not organismo_emisor or not fuente_oficial:
        return jsonify({
            "error": "Nombre de versión, organismo emisor y fuente oficial verificable son obligatorios."
        }), 400
    if tipo_fuente not in ("ministerio", "gubernamental", "registro_autorizado"):
        return jsonify({"error": "Tipo de fuente inválido."}), 400

    try:
        fiv = validar_fecha_iso(datos.get("fecha_inicio_vigencia"), "fecha inicio vigencia")
        ffv = validar_fecha_iso(datos.get("fecha_fin_vigencia"), "fecha fin vigencia")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if ffv < fiv:
        return jsonify({"error": "La vigencia final no puede ser anterior a la inicial."}), 400

    fp = datos.get("fecha_publicacion")
    if fp:
        try:
            fp = validar_fecha_iso(fp, "fecha de publicación")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    conexion = conectar()
    try:
        cal = conexion.execute("SELECT id FROM national_school_calendars WHERE id = ?", (calendar_id,)).fetchone()
        if not cal:
            return jsonify({"error": "Calendario no encontrado."}), 404

        siguiente = conexion.execute(
            "SELECT COALESCE(MAX(version_number), 0) + 1 AS n FROM national_school_calendar_versions WHERE calendar_id = ?",
            (calendar_id,),
        ).fetchone()["n"]

        cursor = conexion.execute(
            """
            INSERT INTO national_school_calendar_versions (
                calendar_id, version_number, nombre_version, tipo_fuente,
                organismo_emisor, numero_resolucion, fecha_publicacion,
                fecha_inicio_vigencia, fecha_fin_vigencia, fuente_oficial,
                observaciones, estado, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'borrador', ?)
            """,
            (
                calendar_id, siguiente, nombre_version, tipo_fuente,
                organismo_emisor, str(datos.get("numero_resolucion", "")).strip() or None,
                fp or None, fiv, ffv, fuente_oficial,
                str(datos.get("observaciones", "")).strip() or None, actor_id,
            ),
        )
        version_id = cursor.lastrowid
        conexion.execute(
            """
            INSERT INTO national_school_calendar_events_log (
                calendar_id, calendar_version_id, accion, estado_anterior, estado_nuevo,
                ejecutado_por, observaciones
            )
            VALUES (?, ?, 'creado', NULL, 'borrador', ?, ?)
            """,
            (calendar_id, version_id, actor_id, str(datos.get("observaciones", "")).strip() or None),
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Versión creada en borrador. Publícala solo con fuente oficial verificada.",
            "version_id": version_id,
            "version_number": siguiente,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/calendarios/versiones/<int:version_id>/estado", methods=["PUT"])
@bp_requiere_plataforma("calendar_manager")
def cambiar_estado_version_calendario(version_id):
    datos = request.get_json(silent=True) or {}
    nuevo_estado = str(datos.get("estado", "")).strip()
    motivo = str(datos.get("observaciones", "")).strip() or None
    if nuevo_estado not in ("publicado", "sustituido", "archivado"):
        return jsonify({"error": "Estado destino no válido."}), 400

    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        v = conexion.execute("SELECT * FROM national_school_calendar_versions WHERE id = ?", (version_id,)).fetchone()
        if not v:
            return jsonify({"error": "Versión no encontrada."}), 404
        if nuevo_estado == "publicado" and (not v["organismo_emisor"] or not v["fuente_oficial"]):
            return jsonify({
                "error": "No puede publicarse una versión sin organismo emisor y fuente oficial."
            }), 400

        conexion.execute(
            """
            UPDATE national_school_calendar_versions
            SET estado = ?,
                publicado_en = CASE WHEN ? = 'publicado' THEN COALESCE(publicado_en, CURRENT_TIMESTAMP) ELSE publicado_en END
            WHERE id = ?
            """,
            (nuevo_estado, nuevo_estado, version_id),
        )
        conexion.execute(
            """
            INSERT INTO national_school_calendar_events_log (
                calendar_id, calendar_version_id, accion, estado_anterior, estado_nuevo,
                ejecutado_por, observaciones
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (v["calendar_id"], version_id, nuevo_estado, v["estado"], nuevo_estado, actor_id, motivo),
        )
        registrar_auditoria(
            conexion, actor_id, "calendario", "cambiar_estado_version",
            "national_school_calendar_versions", version_id,
            valor_anterior={"estado": v["estado"]}, valor_nuevo={"estado": nuevo_estado}, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": f"Versión actualizada a '{nuevo_estado}'."}), 200
    finally:
        conexion.close()


@bp.route("/api/calendarios/versiones/<int:version_id>/eventos", methods=["GET", "POST"])
@bp_requiere_sesion
def eventos_version_calendario(version_id):
    conexion = conectar()
    try:
        if request.method == "GET":
            filas = conexion.execute(
                "SELECT * FROM national_school_calendar_events WHERE calendar_version_id = ? ORDER BY fecha_inicio",
                (version_id,),
            ).fetchall()
            return jsonify({"eventos": [dict(f) for f in filas]}), 200

        actor_id = session.get("user_id")
        if not tiene_rol_plataforma(conexion, actor_id, ("calendar_manager",)):
            return jsonify({"error": "Requiere permiso calendar_manager o superadmin."}), 403

        v = conexion.execute("SELECT id, estado FROM national_school_calendar_versions WHERE id = ?", (version_id,)).fetchone()
        if not v:
            return jsonify({"error": "Versión no encontrada."}), 404
        if v["estado"] != "borrador":
            return jsonify({"error": "Solo pueden añadirse eventos a versiones en borrador."}), 409

        datos = request.get_json(silent=True) or {}
        nombre = str(datos.get("nombre", "")).strip()
        categoria = str(datos.get("categoria", "feriado")).strip()
        origen = str(datos.get("origen", "ministerio")).strip()
        fuente = str(datos.get("fuente", "")).strip()
        if not nombre or not fuente:
            return jsonify({"error": "Nombre del evento y fuente oficial son obligatorios."}), 400
        try:
            fi = validar_fecha_iso(datos.get("fecha_inicio"), "fecha de inicio")
            ff = validar_fecha_iso(datos.get("fecha_fin") or fi, "fecha de fin")
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        cursor = conexion.execute(
            """
            INSERT INTO national_school_calendar_events (
                calendar_version_id, nombre, descripcion, categoria, origen,
                jurisdiccion, estado, municipio, fecha_inicio, fecha_fin,
                efecto_laboral, efecto_lectivo, fundamento_legal, fuente
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                version_id, nombre, str(datos.get("descripcion", "")).strip() or None,
                categoria, origen, str(datos.get("jurisdiccion", "nacional")).strip(),
                str(datos.get("estado", "")).strip() or None,
                str(datos.get("municipio", "")).strip() or None,
                fi, ff,
                str(datos.get("efecto_laboral", "no_laborable")).strip(),
                str(datos.get("efecto_lectivo", "no_lectivo")).strip(),
                str(datos.get("fundamento_legal", "")).strip() or None,
                fuente,
            ),
        )
        conexion.commit()
        return jsonify({"mensaje": "Evento oficial registrado.", "evento_id": cursor.lastrowid}), 201
    finally:
        conexion.close()
