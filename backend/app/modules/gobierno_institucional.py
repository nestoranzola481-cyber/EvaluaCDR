"""Blueprint de Gobierno Institucional, Cargos, Roles Funcionales, Alcances, Delegaciones, Soporte y Consejos.

Distingue explícitamente:
- Gobierno de plataforma (`superadmin`, `calendar_manager`)
- Gobierno institucional autónomo (cargos configurables, roles funcionales ≠ cargo, alcances y delegaciones)
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, session

from db import conectar
from domain_rules import sanitizar_para_auditoria, validar_fecha_iso
from rbac import (
    CARGOS_REFERENCIA,
    calcular_permisos_efectivos,
    registrar_auditoria_institucional,
    tiene_permiso,
)
from security import (
    bp_requiere_sesion,
    obtener_membresia,
    registrar_auditoria,
    tiene_rol_plataforma,
)

bp = Blueprint("gobierno_institucional", __name__)


@bp.route("/api/gobierno/catalogo-roles", methods=["GET"])
@bp_requiere_sesion
def catalogo_roles_referencia():
    """Devuelve plantillas de referencia de roles/permisos (propuesta arquitectónica, no norma legal)."""
    conexion = conectar()
    try:
        roles = [dict(r) for r in conexion.execute("SELECT * FROM roles ORDER BY code").fetchall()]
        perms = [dict(p) for p in conexion.execute("SELECT * FROM permissions ORDER BY modulo, code").fetchall()]
        rp = conexion.execute("SELECT role_code, permission_code FROM role_permissions").fetchall()
        por_rol = {}
        for row in rp:
            por_rol.setdefault(row["role_code"], []).append(row["permission_code"])
        for r in roles:
            r["permisos"] = sorted(por_rol.get(r["code"], []))
        return jsonify({
            "aviso": "Propuesta de arquitectura funcional de software. No constituye obligación legal venezolana ni sustituye nombramientos oficiales.",
            "roles": roles,
            "permisos": perms,
            "cargos_referencia": [
                {"codigo": c[0], "nombre": c[1], "tipo": c[2], "es_oficial_ref": bool(c[3]), "default_role_code": c[4]}
                for c in CARGOS_REFERENCIA
            ],
        }), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/mi-entorno", methods=["GET"])
@bp_requiere_sesion
def mi_entorno_institucional(institucion_id):
    """Genera dinámicamente el entorno de trabajo del usuario según permisos efectivos en esta institución."""
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        ctx = calcular_permisos_efectivos(conexion, user_id, institucion_id)
        if not ctx["autorizado"]:
            return jsonify({"error": "No tienes membresía activa en esta institución."}), 404
        inst = conexion.execute(
            "SELECT id, nombre, codigo FROM instituciones WHERE id = ?",
            (institucion_id,),
        ).fetchone()
        return jsonify({
            "institucion": dict(inst) if inst else None,
            "entorno": ctx,
            "nota_seguridad": "La visibilidad de módulos es solo ayuda visual; toda operación se valida en el servidor.",
        }), 200
    finally:
        conexion.close()


# ============================================================
# CARGOS CONFIGURABLES (referencia vs interno_configurado)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/cargos", methods=["GET", "POST"])
@bp_requiere_sesion
def cargos_institucion(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            filas = conexion.execute(
                "SELECT * FROM institution_positions WHERE institucion_id = ? ORDER BY tipo, nombre",
                (institucion_id,),
            ).fetchall()
            return jsonify({"cargos": [dict(f) for f in filas]}), 200

        if not tiene_permiso(conexion, actor_id, institucion_id, "cargos.gestionar"):
            return jsonify({"error": "No tienes permiso para configurar cargos en esta institución."}), 403

        datos = request.get_json(silent=True) or {}
        if datos.get("cargar_referencia"):
            creados = 0
            for codigo, nombre, tipo, es_of, def_role in CARGOS_REFERENCIA:
                cur = conexion.execute(
                    """
                    INSERT OR IGNORE INTO institution_positions (
                        institucion_id, codigo, nombre, descripcion, tipo, es_oficial, default_role_code, creado_por
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        institucion_id, codigo, nombre,
                        "Cargo de referencia configurable; no presume obligatoriedad legal.",
                        tipo, es_of, def_role, actor_id,
                    ),
                )
                creados += cur.rowcount
            registrar_auditoria_institucional(
                conexion, institucion_id, actor_id, "gobierno", "cargar_cargos_referencia",
                "institution_positions", None, detalle_json=json.dumps({"creados": creados}),
            )
            conexion.commit()
            return jsonify({"mensaje": f"Se habilitaron {creados} cargo(s) de referencia."}), 201

        codigo = str(datos.get("codigo", "")).strip().lower().replace(" ", "_")
        nombre = str(datos.get("nombre", "")).strip()
        tipo = str(datos.get("tipo", "interno_configurado")).strip()
        default_role = str(datos.get("default_role_code", "")).strip() or None
        if not codigo or not nombre:
            return jsonify({"error": "Código y nombre del cargo son obligatorios."}), 400
        if tipo not in ("referencia", "interno_configurado"):
            return jsonify({"error": "Tipo de cargo inválido."}), 400
        if default_role:
            existe_rol = conexion.execute("SELECT 1 FROM roles WHERE code = ?", (default_role,)).fetchone()
            if not existe_rol:
                return jsonify({"error": "El rol funcional indicado no existe (no puede elevarse a superadmin)."}), 400

        cur = conexion.execute(
            """
            INSERT INTO institution_positions (
                institucion_id, codigo, nombre, descripcion, tipo, es_oficial, default_role_code, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id, codigo, nombre,
                str(datos.get("descripcion", "")).strip() or None,
                tipo,
                1 if datos.get("es_oficial") else 0,
                default_role,
                actor_id,
            ),
        )
        pos_id = cur.lastrowid
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "gobierno", "crear_cargo",
            "institution_positions", pos_id,
            detalle_json=json.dumps({"codigo": codigo, "nombre": nombre, "tipo": tipo}, ensure_ascii=False),
        )
        conexion.commit()
        return jsonify({"mensaje": "Cargo institucional registrado.", "position_id": pos_id}), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Ya existe un cargo con ese código en la institución."}), 409
    finally:
        conexion.close()


# ============================================================
# NOMBRAMIENTOS, VIGENCIAS Y ALCANCES (cargo ≠ permiso)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/nombramientos", methods=["GET", "POST"])
@bp_requiere_sesion
def nombramientos_institucion(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            if not tiene_permiso(conexion, actor_id, institucion_id, "miembros.ver"):
                return jsonify({"error": "No tienes permisos para consultar nombramientos."}), 403
            filas = conexion.execute(
                """
                SELECT
                    ra.*,
                    ip.nombre AS cargo_nombre, ip.tipo AS cargo_tipo, ip.es_oficial,
                    r.nombre AS rol_nombre,
                    im.user_id,
                    p.cedula, p.nombres, p.apellidos
                FROM institution_role_assignments ra
                INNER JOIN institution_members im ON im.id = ra.membership_id
                INNER JOIN user_profiles p ON p.user_id = im.user_id
                INNER JOIN roles r ON r.code = ra.role_code
                LEFT JOIN institution_positions ip ON ip.id = ra.position_id
                WHERE ra.institucion_id = ?
                ORDER BY CASE ra.estado WHEN 'activo' THEN 0 ELSE 1 END, ra.id DESC
                """,
                (institucion_id,),
            ).fetchall()
            salida = []
            for f in filas:
                d = dict(f)
                d["scopes"] = [
                    dict(s) for s in conexion.execute(
                        "SELECT scope_tipo, scope_id, observaciones FROM user_permission_scopes WHERE institucion_id = ? AND user_id = ? AND role_code = ? AND activo = 1",
                        (institucion_id, f["user_id"], f["role_code"]),
                    ).fetchall()
                ]
                salida.append(d)
            return jsonify({"nombramientos": salida}), 200

        if not tiene_permiso(conexion, actor_id, institucion_id, "cargos.gestionar"):
            return jsonify({"error": "No tienes permiso para asignar cargos o roles funcionales."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            membership_id = int(datos.get("membership_id"))
            fecha_inicio = validar_fecha_iso(datos.get("fecha_inicio"), "fecha de inicio")
            fecha_fin = datos.get("fecha_fin")
            if fecha_fin:
                fecha_fin = validar_fecha_iso(fecha_fin, "fecha de fin")
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400

        if fecha_fin and fecha_fin < fecha_inicio:
            return jsonify({"error": "La fecha de fin no puede ser anterior a la fecha de inicio."}), 400

        mem_obj = conexion.execute(
            "SELECT id, user_id FROM institution_members WHERE id = ? AND institucion_id = ?",
            (membership_id, institucion_id),
        ).fetchone()
        if not mem_obj:
            return jsonify({"error": "Membresía no encontrada en esta institución."}), 404

        role_code = str(datos.get("role_code", "")).strip()
        existe_rol = conexion.execute("SELECT 1 FROM roles WHERE code = ?", (role_code,)).fetchone()
        if not existe_rol:
            return jsonify({"error": "Rol funcional inválido."}), 400

        position_id = datos.get("position_id")
        if position_id not in (None, ""):
            position_id = int(position_id)
            pos = conexion.execute(
                "SELECT id FROM institution_positions WHERE id = ? AND institucion_id = ?",
                (position_id, institucion_id),
            ).fetchone()
            if not pos:
                return jsonify({"error": "El cargo no pertenece a esta institución."}), 400
        else:
            position_id = None

        cur = conexion.execute(
            """
            INSERT INTO institution_role_assignments (
                membership_id, institucion_id, position_id, role_code,
                referencia_nombramiento, autoridad_aprobadora,
                fecha_inicio, fecha_fin, estado, motivo_cambio, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'activo', ?, ?)
            """,
            (
                membership_id, institucion_id, position_id, role_code,
                str(datos.get("referencia_nombramiento", "")).strip() or None,
                str(datos.get("autoridad_aprobadora", "")).strip() or None,
                fecha_inicio, fecha_fin or None,
                str(datos.get("motivo", "")).strip() or None,
                actor_id,
            ),
        )
        asig_id = cur.lastrowid

        # Alcances explícitos opcionales (ej. grupo/área/nivel/estudiante)
        scopes = datos.get("scopes") or []
        for sc in scopes:
            s_tipo = str(sc.get("scope_tipo", "")).strip()
            s_id = str(sc.get("scope_id", "")).strip()
            if s_tipo in ("institucion", "nivel", "grupo", "area", "periodo", "estudiante") and s_id:
                conexion.execute(
                    """
                    INSERT INTO user_permission_scopes (
                        institucion_id, user_id, role_code, scope_tipo, scope_id, observaciones, creado_por
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (institucion_id, mem_obj["user_id"], role_code, s_tipo, s_id, sc.get("observaciones"), actor_id),
                )

        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "gobierno", "crear_nombramiento",
            "institution_role_assignments", asig_id,
            alcance=f"role={role_code}",
            motivo=str(datos.get("motivo", "")).strip() or None,
            detalle_json=json.dumps(sanitizar_para_auditoria({
                "membership_id": membership_id, "role_code": role_code,
                "fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin,
                "total_scopes": len(scopes),
            }), ensure_ascii=False),
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Nombramiento registrado; entorno y permisos efectivos recalculados.",
            "assignment_id": asig_id,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/nombramientos/<int:assignment_id>", methods=["PUT"])
@bp_requiere_sesion
def actualizar_nombramiento(institucion_id, assignment_id):
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    conexion = conectar()
    try:
        if not tiene_permiso(conexion, actor_id, institucion_id, "cargos.gestionar"):
            return jsonify({"error": "No tienes permisos para modificar o revocar nombramientos."}), 403

        actual = conexion.execute(
            "SELECT * FROM institution_role_assignments WHERE id = ? AND institucion_id = ?",
            (assignment_id, institucion_id),
        ).fetchone()
        if not actual:
            return jsonify({"error": "Nombramiento no encontrado."}), 404

        nuevo_estado = str(datos.get("estado", actual["estado"])).strip()
        if nuevo_estado not in ("activo", "suspendido", "vencido", "revocado"):
            return jsonify({"error": "Estado inválido."}), 400
        motivo = str(datos.get("motivo", "")).strip() or None
        fecha_fin = datos.get("fecha_fin", actual["fecha_fin"])
        if fecha_fin:
            try:
                fecha_fin = validar_fecha_iso(fecha_fin, "fecha de fin")
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

        conexion.execute(
            """
            UPDATE institution_role_assignments
            SET estado = ?, fecha_fin = ?, motivo_cambio = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND institucion_id = ?
            """,
            (nuevo_estado, fecha_fin, motivo, assignment_id, institucion_id),
        )
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "gobierno", "actualizar_nombramiento",
            "institution_role_assignments", assignment_id,
            motivo=motivo,
            detalle_json=json.dumps({"estado_anterior": actual["estado"], "estado_nuevo": nuevo_estado}),
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Nombramiento actualizado. El historial y autorías anteriores permanecen intactos.",
        }), 200
    finally:
        conexion.close()


# ============================================================
# DELEGACIONES LIMITADAS Y TEMPORALES
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/delegaciones", methods=["GET", "POST"])
@bp_requiere_sesion
def delegaciones_institucion(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            filas = conexion.execute(
                """
                SELECT d.*,
                       pd.nombres AS delegante_nombres, pd.apellidos AS delegante_apellidos,
                       pr.nombres AS receptor_nombres, pr.apellidos AS receptor_apellidos
                FROM institution_delegations d
                INNER JOIN user_profiles pd ON pd.user_id = d.delegante_user_id
                INNER JOIN user_profiles pr ON pr.user_id = d.receptor_user_id
                WHERE d.institucion_id = ?
                ORDER BY d.id DESC
                """,
                (institucion_id,),
            ).fetchall()
            return jsonify({"delegaciones": [dict(f) for f in filas]}), 200

        if not tiene_permiso(conexion, actor_id, institucion_id, "delegaciones.gestionar"):
            return jsonify({"error": "No tienes permisos para emitir delegaciones institucionales."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            receptor_id = int(datos.get("receptor_user_id"))
            fi = validar_fecha_iso(datos.get("fecha_inicio"), "fecha de inicio")
            ff = validar_fecha_iso(datos.get("fecha_fin"), "fecha de fin")
        except (TypeError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        if ff < fi:
            return jsonify({"error": "La fecha final no puede ser anterior a la inicial."}), 400
        if receptor_id == actor_id:
            return jsonify({"error": "No puedes delegarte un permiso a ti mismo."}), 400

        perm_code = str(datos.get("permission_code", "")).strip()
        motivo = str(datos.get("motivo", "")).strip()
        if not perm_code or not motivo:
            return jsonify({"error": "Permiso delegado y motivo son obligatorios."}), 400
        if not conexion.execute("SELECT 1 FROM permissions WHERE code = ?", (perm_code,)).fetchone():
            return jsonify({"error": "Permiso inexistente."}), 400

        rec_mem = conexion.execute(
            "SELECT 1 FROM institution_members WHERE institucion_id = ? AND user_id = ? AND estado = 'activo'",
            (institucion_id, receptor_id),
        ).fetchone()
        if not rec_mem:
            return jsonify({"error": "El receptor debe ser miembro activo de la institución."}), 400

        cur = conexion.execute(
            """
            INSERT INTO institution_delegations (
                institucion_id, delegante_user_id, receptor_user_id,
                permission_code, alcance_tipo, alcance_id, motivo,
                fecha_inicio, fecha_fin, estado
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'activo')
            """,
            (
                institucion_id, actor_id, receptor_id, perm_code,
                str(datos.get("alcance_tipo", "institucion")).strip(),
                str(datos.get("alcance_id", "")).strip() or None,
                motivo, fi, ff,
            ),
        )
        did = cur.lastrowid
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "gobierno", "emitir_delegacion",
            "institution_delegations", did, alcance=perm_code, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Delegación temporal registrada.", "delegation_id": did}), 201
    finally:
        conexion.close()


# ============================================================
# SOPORTE TÉCNICO EXCEPCIONAL (temporal, justificado y auditado)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/soporte-accesos", methods=["GET", "POST"])
@bp_requiere_sesion
def soporte_accesos(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        es_super = tiene_rol_plataforma(conexion, actor_id, ("superadmin",))
        puede_autorizar = tiene_permiso(conexion, actor_id, institucion_id, "soporte.autorizar")
        if not puede_autorizar and not es_super:
            return jsonify({"error": "No tienes permisos para consultar accesos de soporte."}), 403

        if request.method == "GET":
            filas = conexion.execute(
                """
                SELECT g.*, po.nombres AS operador_nombres, po.apellidos AS operador_apellidos
                FROM support_access_grants g
                LEFT JOIN user_profiles po ON po.user_id = g.operator_user_id
                WHERE g.institucion_id = ?
                ORDER BY g.id DESC
                """,
                (institucion_id,),
            ).fetchall()
            return jsonify({"accesos_soporte": [dict(f) for f in filas]}), 200

        if not puede_autorizar:
            return jsonify({
                "error": "Solo la autoridad institucional puede autorizar un acceso temporal de soporte técnico."
            }), 403

        datos = request.get_json(silent=True) or {}
        operator_id = int(datos.get("operator_user_id"))
        ticket_ref = str(datos.get("ticket_ref", "")).strip()
        alcance = str(datos.get("alcance", "")).strip()
        motivo = str(datos.get("motivo", "")).strip()
        horas = min(72, max(1, int(datos.get("horas_vigencia", 4))))
        if not ticket_ref or not alcance or not motivo:
            return jsonify({"error": "Ticket, alcance y motivo son obligatorios."}), 400

        expira = (datetime.now(timezone.utc) + timedelta(hours=horas)).strftime("%Y-%m-%d %H:%M:%S")
        cur = conexion.execute(
            """
            INSERT INTO support_access_grants (
                institucion_id, operator_user_id, autorizado_por_institucion,
                ticket_ref, alcance, motivo, expira_en, estado
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'activo')
            """,
            (institucion_id, operator_id, actor_id, ticket_ref, alcance, motivo, expira),
        )
        sid = cur.lastrowid
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "soporte", "autorizar_soporte_temporal",
            "support_access_grants", sid, alcance=alcance, motivo=motivo,
            detalle_json=json.dumps({"ticket_ref": ticket_ref, "expira_en_utc": expira}),
        )
        registrar_auditoria(
            conexion, actor_id, "soporte", "autorizar_soporte_temporal",
            "support_access_grants", sid, institucion_id=institucion_id, motivo=motivo,
        )
        conexion.commit()
        return jsonify({
            "mensaje": f"Acceso excepcional de soporte autorizado por {horas}h (no permite alterar notas ni autorías).",
            "grant_id": sid,
            "expira_en_utc": expira,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/soporte-accesos/<int:grant_id>/revocar", methods=["PUT"])
@bp_requiere_sesion
def revocar_soporte(institucion_id, grant_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        if not tiene_permiso(conexion, actor_id, institucion_id, "soporte.autorizar"):
            return jsonify({"error": "No tienes permisos para revocar accesos de soporte."}), 403
        conexion.execute(
            "UPDATE support_access_grants SET estado = 'revocado', revocado_en = CURRENT_TIMESTAMP WHERE id = ? AND institucion_id = ?",
            (grant_id, institucion_id),
        )
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "soporte", "revocar_soporte_temporal",
            "support_access_grants", grant_id,
        )
        conexion.commit()
        return jsonify({"mensaje": "Acceso temporal de soporte revocado."}), 200
    finally:
        conexion.close()


# ============================================================
# ESPACIO DE PARTICIPACIÓN (CONSEJOS EDUCATIVOS / ESTUDIANTILES)
# Sin permisos administrativos ni de calificaciones
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/consejos", methods=["GET", "POST"])
@bp_requiere_sesion
def consejos_participacion(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        if not tiene_permiso(conexion, actor_id, institucion_id, "consejos.participar"):
            return jsonify({"error": "No tienes acceso al espacio de participación de esta institución."}), 403

        if request.method == "GET":
            filas = conexion.execute(
                """
                SELECT cr.*, p.nombres, p.apellidos
                FROM council_records cr
                LEFT JOIN user_profiles p ON p.user_id = cr.registrado_por
                WHERE cr.institucion_id = ?
                ORDER BY cr.id DESC
                """,
                (institucion_id,),
            ).fetchall()
            return jsonify({"registros": [dict(f) for f in filas]}), 200

        datos = request.get_json(silent=True) or {}
        tipo_consejo = str(datos.get("tipo_consejo", "consejo_educativo")).strip()
        tipo_registro = str(datos.get("tipo_registro", "acta")).strip()
        titulo = str(datos.get("titulo", "")).strip()
        contenido = str(datos.get("contenido", "")).strip()
        if tipo_consejo not in ("consejo_educativo", "consejo_estudiantil", "otro"):
            return jsonify({"error": "Tipo de consejo inválido."}), 400
        if tipo_registro not in ("convocatoria", "acta", "acuerdo", "seguimiento"):
            return jsonify({"error": "Tipo de registro inválido."}), 400
        if not titulo or not contenido:
            return jsonify({"error": "Título y contenido son obligatorios."}), 400
        try:
            fecha_reg = validar_fecha_iso(datos.get("fecha_registro"), "fecha del registro", permitir_futura=False)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        cur = conexion.execute(
            """
            INSERT INTO council_records (
                institucion_id, tipo_consejo, tipo_registro, titulo, contenido, fecha_registro, registrado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (institucion_id, tipo_consejo, tipo_registro, titulo, contenido, fecha_reg, actor_id),
        )
        rid = cur.lastrowid
        registrar_auditoria_institucional(
            conexion, institucion_id, actor_id, "participacion", "crear_registro_consejo",
            "council_records", rid, alcance=tipo_consejo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Registro participativo guardado.", "record_id": rid}), 201
    finally:
        conexion.close()


# ============================================================
# AUDITORÍA INSTITUCIONAL INMUTABLE
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/auditoria", methods=["GET"])
@bp_requiere_sesion
def auditoria_institucional(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        if not tiene_permiso(conexion, actor_id, institucion_id, "auditoria.ver_institucional"):
            return jsonify({"error": "No tienes permiso para consultar la auditoría de esta institución."}), 403
        limite = min(200, max(1, int(request.args.get("limite", 100))))
        filas = conexion.execute(
            """
            SELECT a.*, p.nombres, p.apellidos
            FROM institution_audit_events a
            LEFT JOIN user_profiles p ON p.user_id = a.actor_user_id
            WHERE a.institucion_id = ?
            ORDER BY a.id DESC
            LIMIT ?
            """,
            (institucion_id, limite),
        ).fetchall()
        return jsonify({"eventos": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()
