"""Servicios transversales: documentación operativa, sync offline, respaldos, cuentas y auditoría."""

import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, jsonify, request, send_file, session
from werkzeug.security import check_password_hash, generate_password_hash

import db
import storage_service
from db import conectar
from backup_service import crear_respaldo, sha256_archivo, verificar_respaldo
from domain_rules import evaluar_sincronizacion
from security import (
    bp_requiere_plataforma,
    bp_requiere_sesion,
    buscar_usuario_por_identificador,
    crear_api_session,
    obtener_membresia,
    obtener_o_crear_csrf_token,
    registrar_auditoria,
    tiene_rol_plataforma,
)

bp = Blueprint("sistema", __name__)


def _dir_docs_operativos():
    ruta = Path(db.DATA_DIR) / "documentos" / "operativos"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _dir_respaldos():
    ruta = Path(db.DATA_DIR) / "backups_sistema"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _validar_firma(archivo):
    ext = Path(archivo.filename or "").suffix.lower()
    if ext not in (".pdf", ".jpg", ".jpeg", ".png"):
        return None
    archivo.stream.seek(0)
    firma = archivo.stream.read(8)
    archivo.stream.seek(0)
    if ext == ".pdf" and firma.startswith(b"%PDF-"):
        return "application/pdf"
    if ext in (".jpg", ".jpeg") and firma.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if ext == ".png" and firma == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


# ============================================================
# DOCUMENTACIÓN OPERATIVA v1 (sin Centro de Recursos / Biblioteca)
# ============================================================

@bp.route("/api/instituciones/<int:institucion_id>/documentacion", methods=["GET", "POST"])
@bp_requiere_sesion
def documentacion_operativa(institucion_id):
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
                    SELECT id, alcance, student_id, categoria, titulo, descripcion,
                           emisor, fecha_documento, nombre_archivo, tipo_mime,
                           tamano_bytes, sha256, version_number, estado, creado_en
                    FROM operational_documents
                    WHERE institucion_id = ?
                    ORDER BY id DESC
                    """,
                    (institucion_id,),
                ).fetchall()
            else:
                filas = conexion.execute(
                    """
                    SELECT id, alcance, student_id, categoria, titulo, descripcion,
                           emisor, fecha_documento, nombre_archivo, tipo_mime,
                           tamano_bytes, sha256, version_number, estado, creado_en
                    FROM operational_documents
                    WHERE institucion_id = ?
                      AND alcance IN ('institucional', 'plantilla_interna')
                    ORDER BY id DESC
                    """,
                    (institucion_id,),
                ).fetchall()
            return jsonify({"documentos": [dict(f) for f in filas]}), 200

        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede subir documentación operativa."}), 403

        archivo = request.files.get("archivo")
        if not archivo or not archivo.filename:
            return jsonify({"error": "Debes adjuntar un archivo PDF, JPG, JPEG o PNG."}), 400
        mime = _validar_firma(archivo)
        if not mime:
            return jsonify({"error": "Formato no válido o firma binaria no coincide (solo PDF/JPG/JPEG/PNG)."}), 400

        titulo = str(request.form.get("titulo", "")).strip()
        alcance = str(request.form.get("alcance", "institucional")).strip()
        categoria = str(request.form.get("categoria", "operativo")).strip()
        if not titulo or alcance not in ("institucional", "estudiantil", "plantilla_interna"):
            return jsonify({"error": "Título y alcance válido son obligatorios."}), 400

        ext = Path(archivo.filename).suffix.lower()
        guardado = f"{uuid.uuid4().hex}{ext}"
        carpeta = _dir_docs_operativos() / str(institucion_id)
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / guardado
        archivo.save(destino)
        tam = destino.stat().st_size
        if tam == 0 or tam > 10 * 1024 * 1024:
            destino.unlink(missing_ok=True)
            return jsonify({"error": "El archivo debe pesar entre 1 byte y 10 MB."}), 400

        digest = sha256_archivo(destino)
        student_id = request.form.get("student_id")
        student_id = int(student_id) if student_id else None

        cur = conexion.execute(
            """
            INSERT INTO operational_documents (
                institucion_id, alcance, student_id, categoria, titulo, descripcion,
                emisor, fecha_documento, nombre_archivo, archivo_guardado,
                tipo_mime, tamano_bytes, sha256, subido_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id, alcance, student_id, categoria, titulo,
                str(request.form.get("descripcion", "")).strip() or None,
                str(request.form.get("emisor", "")).strip() or None,
                str(request.form.get("fecha_documento", "")).strip() or None,
                Path(archivo.filename).name, guardado, mime, tam, digest, user_id,
            ),
        )
        doc_id = cur.lastrowid
        registrar_auditoria(
            conexion, user_id, "documentacion", "subir_documento_operativo",
            "operational_documents", doc_id, institucion_id=institucion_id,
            valor_nuevo={"titulo": titulo, "alcance": alcance, "sha256": digest[:16]},
        )
        conexion.commit()
        return jsonify({"mensaje": "Documento operativo almacenado.", "document_id": doc_id}), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/documentacion/<int:doc_id>/descargar", methods=["GET"])
@bp_requiere_sesion
def descargar_doc_operativo(institucion_id, doc_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, user_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        doc = conexion.execute(
            "SELECT * FROM operational_documents WHERE id = ? AND institucion_id = ?",
            (doc_id, institucion_id),
        ).fetchone()
        if not doc:
            return jsonify({"error": "Documento no encontrado."}), 404
        if doc["alcance"] == "estudiantil" and miembro["rol"] != "administrador":
            return jsonify({"error": "No tienes permisos para descargar documentos estudiantiles restringidos."}), 403

        nombre_fisico = doc["archivo_guardado"]
        if Path(nombre_fisico).name != nombre_fisico:
            return jsonify({"error": "Ubicación inválida."}), 404
        carpeta = (_dir_docs_operativos() / str(institucion_id)).resolve()
        ruta = (carpeta / nombre_fisico).resolve(strict=True)
        if ruta.parent != carpeta or not ruta.is_file():
            return jsonify({"error": "Archivo no disponible."}), 404

        return send_file(
            ruta, mimetype=doc["tipo_mime"], as_attachment=True,
            download_name=doc["nombre_archivo"], max_age=0,
        )
    except (OSError, RuntimeError):
        return jsonify({"error": "Archivo no disponible."}), 404
    finally:
        conexion.close()


# ============================================================
# CONFIGURACIÓN INICIAL DEL PROPIETARIO / SUPERADMIN
# Solo habilitada cuando NO existe ningún superadmin activo.
# ============================================================

def _existe_superadmin_activo(conexion):
    fila = conexion.execute(
        """
        SELECT 1
        FROM platform_admins pa
        INNER JOIN users u ON u.id = pa.user_id
        WHERE pa.rol = 'superadmin'
          AND pa.estado = 'activo'
          AND u.estado = 'activo'
        LIMIT 1
        """
    ).fetchone()
    return fila is not None


@bp.route("/api/setup/estado", methods=["GET"])
def estado_setup_inicial():
    conexion = conectar()
    try:
        requerido = not _existe_superadmin_activo(conexion)
        setup_code = os.environ.get("EVALUACDR_SETUP_CODE", "").strip()
        return jsonify({
            "setup_requerido": requerido,
            "requiere_codigo": bool(setup_code),
        }), 200
    finally:
        conexion.close()


@bp.route("/api/setup/propietario", methods=["POST"])
def configurar_propietario_inicial():
    """Crea o activa la cuenta del fundador como superadmin inicial (solo una vez)."""
    datos = request.get_json(silent=True) or {}
    setup_code_env = os.environ.get("EVALUACDR_SETUP_CODE", "").strip()
    if setup_code_env:
        codigo_enviado = str(datos.get("setup_code", "")).strip()
        if not codigo_enviado or not secrets.compare_digest(codigo_enviado, setup_code_env):
            return jsonify({
                "error": "Código de configuración inicial inválido o ausente."
            }), 403

    modo = str(datos.get("modo", "crear")).strip()
    if modo not in ("crear", "activar_existente"):
        return jsonify({"error": "Modo de configuración inválido."}), 400

    conexion = conectar()
    try:
        # Bloqueo inmediato para evitar que dos solicitudes simultáneas reclamen superadmin.
        conexion.execute("BEGIN IMMEDIATE")

        if _existe_superadmin_activo(conexion):
            conexion.rollback()
            return jsonify({
                "error": "La configuración inicial ya fue completada. Inicia sesión normalmente."
            }), 403

        if modo == "activar_existente":
            identificador = str(datos.get("identificador", "")).strip()
            password = str(datos.get("password", ""))
            if not identificador or not password:
                conexion.rollback()
                return jsonify({"error": "Introduce tu correo o cédula y tu contraseña."}), 400

            usuario = buscar_usuario_por_identificador(conexion, identificador)

            if usuario is None or not check_password_hash(usuario["password_hash"], password):
                conexion.rollback()
                return jsonify({"error": "Credenciales incorrectas."}), 401

            user_id = usuario["id"]
            email = usuario["email"]
            cedula = usuario["cedula"]
            nombres = usuario["nombres"]
            apellidos = usuario["apellidos"]

            conexion.execute(
                "UPDATE users SET estado = 'activo', actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
                (user_id,),
            )
            accion_aud = "setup_propietario_activacion"
            obs_pa = "Activación y titularidad inicial del fundador desde configuración inicial."
        else:
            cedula = str(datos.get("cedula", "")).strip().upper()
            nombres = str(datos.get("nombres", "")).strip()
            apellidos = str(datos.get("apellidos", "")).strip()
            email = str(datos.get("correo", "")).strip().lower()
            password = str(datos.get("password", ""))
            confirmar = str(datos.get("confirmar_password", ""))

            if not all([cedula, nombres, apellidos, email, password, confirmar]):
                conexion.rollback()
                return jsonify({"error": "Todos los campos son obligatorios."}), 400
            if not re.fullmatch(r"[A-Z0-9-]{5,20}", cedula):
                conexion.rollback()
                return jsonify({"error": "La cédula tiene un formato no válido."}), 400
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                conexion.rollback()
                return jsonify({"error": "Introduce un correo electrónico válido."}), 400
            if len(password) < 10:
                conexion.rollback()
                return jsonify({"error": "La contraseña debe tener al menos 10 caracteres."}), 400
            if password != confirmar:
                conexion.rollback()
                return jsonify({"error": "Las contraseñas no coinciden."}), 400

            existente_ced = conexion.execute(
                "SELECT 1 FROM user_profiles WHERE cedula = ?",
                (cedula,),
            ).fetchone()
            existente_mail = conexion.execute(
                "SELECT 1 FROM users WHERE email = ? COLLATE NOCASE",
                (email,),
            ).fetchone()
            if existente_ced or existente_mail:
                conexion.rollback()
                return jsonify({
                    "error": "Esa cuenta ya está registrada. Usa «Activar mi cuenta existente» con tu contraseña."
                }), 409

            cur = conexion.execute(
                "INSERT INTO users (email, password_hash, estado) VALUES (?, ?, 'activo')",
                (email, generate_password_hash(password)),
            )
            user_id = cur.lastrowid
            conexion.execute(
                "INSERT INTO user_profiles (user_id, cedula, nombres, apellidos) VALUES (?, ?, ?, ?)",
                (user_id, cedula, nombres, apellidos),
            )
            accion_aud = "setup_propietario_creacion"
            obs_pa = "Creación inicial del fundador como superadmin."

        pa_row = conexion.execute(
            "SELECT id FROM platform_admins WHERE user_id = ? AND rol = 'superadmin'",
            (user_id,),
        ).fetchone()
        if pa_row:
            pa_id = pa_row["id"]
            conexion.execute(
                "UPDATE platform_admins SET estado = 'activo', revoked_at = NULL, observaciones = ? WHERE id = ?",
                (obs_pa, pa_id),
            )
        else:
            pa_id = conexion.execute(
                """
                INSERT INTO platform_admins (user_id, rol, estado, granted_by, observaciones)
                VALUES (?, 'superadmin', 'activo', NULL, ?)
                """,
                (user_id, obs_pa),
            ).lastrowid

        conexion.execute(
            """
            INSERT INTO platform_admin_events (
                platform_admin_id, user_id, rol, accion, ejecutado_por, origen, observaciones
            )
            VALUES (?, ?, 'superadmin', 'otorgado', NULL, 'bootstrap_local', ?)
            """,
            (pa_id, user_id, obs_pa),
        )
        registrar_auditoria(
            conexion, user_id, "plataforma", accion_aud,
            "users", user_id,
            valor_nuevo={"rol_plataforma": "superadmin", "estado": "activo"},
            motivo=obs_pa,
        )
        auth_token = crear_api_session(conexion, user_id, origen="setup_inicial")
        conexion.commit()

        session.clear()
        session.permanent = True
        session["user_id"] = user_id
        csrf_token = obtener_o_crear_csrf_token()

        return jsonify({
            "mensaje": "Cuenta fundador activada como superadministrador. Ya puedes verificar y activar otros usuarios en Configuración.",
            "csrf_token": csrf_token,
            "auth_token": auth_token,
            "usuario": {
                "id": user_id,
                "email": email,
                "cedula": cedula,
                "nombres": nombres,
                "apellidos": apellidos,
                "roles_plataforma": ["superadmin"],
                "permisos_plataforma": ["superadmin", "calendar_manager"],
            },
        }), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "No fue posible completar la configuración inicial por un conflicto de datos."}), 409
    finally:
        conexion.close()


# ============================================================
# GESTIÓN DE CUENTAS Y RECUPERACIÓN SEGURA (superadmin)
# ============================================================

@bp.route("/api/plataforma/usuarios", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def listar_usuarios_plataforma():
    conexion = conectar()
    try:
        filas = conexion.execute(
            """
            SELECT u.id, u.email, u.estado, u.creado_en,
                   p.cedula, p.nombres, p.apellidos
            FROM users u
            LEFT JOIN user_profiles p ON p.user_id = u.id
            ORDER BY CASE u.estado WHEN 'pendiente' THEN 0 WHEN 'activo' THEN 1 ELSE 2 END,
                     u.id DESC
            """
        ).fetchall()
        lista = [dict(f) for f in filas]
        pendientes = sum(1 for u in lista if u["estado"] == "pendiente")
        return jsonify({"usuarios": lista, "pendientes": pendientes}), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/usuarios/<int:target_user_id>/estado", methods=["PUT"])
@bp_requiere_plataforma("superadmin")
def cambiar_estado_usuario(target_user_id):
    datos = request.get_json(silent=True) or {}
    nuevo_estado = str(datos.get("estado", "")).strip()
    motivo = str(datos.get("motivo", "")).strip() or None
    if nuevo_estado not in ("pendiente", "activo", "suspendido"):
        return jsonify({"error": "Estado inválido."}), 400
    actor_id = session.get("user_id")
    if target_user_id == actor_id and nuevo_estado != "activo":
        return jsonify({"error": "No puedes suspender tu propia cuenta activa."}), 409

    conexion = conectar()
    try:
        actual = conexion.execute("SELECT estado FROM users WHERE id = ?", (target_user_id,)).fetchone()
        if not actual:
            return jsonify({"error": "Usuario no encontrado."}), 404
        conexion.execute(
            "UPDATE users SET estado = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (nuevo_estado, target_user_id),
        )
        registrar_auditoria(
            conexion, actor_id, "plataforma", "cambiar_estado_usuario",
            "users", target_user_id,
            valor_anterior={"estado": actual["estado"]},
            valor_nuevo={"estado": nuevo_estado}, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": f"Cuenta actualizada a '{nuevo_estado}'."}), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/usuarios/<int:target_user_id>/token-recuperacion", methods=["POST"])
@bp_requiere_plataforma("superadmin")
def generar_token_recuperacion(target_user_id):
    """Emite un código temporal de un solo uso (se almacena solo su hash SHA-256)."""
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        existe = conexion.execute("SELECT id FROM users WHERE id = ?", (target_user_id,)).fetchone()
        if not existe:
            return jsonify({"error": "Usuario no encontrado."}), 404
        codigo_plano = secrets.token_urlsafe(12)
        codigo_hash = hashlib.sha256(codigo_plano.encode("utf-8")).hexdigest()
        expira = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        conexion.execute(
            """
            INSERT INTO password_reset_tokens (user_id, token_hash, expira_en, emitido_por)
            VALUES (?, ?, ?, ?)
            """,
            (target_user_id, codigo_hash, expira, actor_id),
        )
        registrar_auditoria(
            conexion, actor_id, "plataforma", "emitir_token_recuperacion",
            "password_reset_tokens", target_user_id, motivo="Emisión de código de recuperación temporal.",
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Código temporal generado (válido por 2 horas, un solo uso). Entrégalo de forma segura al usuario.",
            "codigo_temporal": codigo_plano,
            "expira_en_utc": expira,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/restablecer-clave", methods=["POST"])
def restablecer_clave():
    """Restablece contraseña con código temporal sin revelar si la cuenta existe."""
    datos = request.get_json(silent=True) or {}
    codigo = str(datos.get("codigo", "")).strip()
    nueva = str(datos.get("nueva_password", ""))
    confirmar = str(datos.get("confirmar_password", ""))
    if not codigo or len(nueva) < 10 or nueva != confirmar:
        return jsonify({
            "error": "Verifica el código temporal y que la nueva contraseña tenga al menos 10 caracteres y coincida."
        }), 400

    codigo_hash = hashlib.sha256(codigo.encode("utf-8")).hexdigest()
    conexion = conectar()
    try:
        tok = conexion.execute(
            """
            SELECT * FROM password_reset_tokens
            WHERE token_hash = ? AND usado_en IS NULL AND expira_en >= datetime('now')
            """,
            (codigo_hash,),
        ).fetchone()
        if not tok:
            return jsonify({"error": "Código inválido o vencido."}), 400
        conexion.execute(
            "UPDATE users SET password_hash = ?, actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (generate_password_hash(nueva), tok["user_id"]),
        )
        conexion.execute(
            "UPDATE password_reset_tokens SET usado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (tok["id"],),
        )
        registrar_auditoria(
            conexion, tok["user_id"], "autenticacion", "restablecer_clave",
            "users", tok["user_id"], motivo="Uso exitoso de código temporal de recuperación.",
        )
        conexion.commit()
        return jsonify({"mensaje": "Contraseña actualizada correctamente. Ya puedes iniciar sesión."}), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/auditoria", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def consultar_auditoria():
    conexion = conectar()
    try:
        limite = min(200, max(1, int(request.args.get("limite", 100))))
        filas = conexion.execute(
            """
            SELECT a.*, p.nombres, p.apellidos
            FROM audit_logs a
            LEFT JOIN user_profiles p ON p.user_id = a.actor_user_id
            ORDER BY a.id DESC
            LIMIT ?
            """,
            (limite,),
        ).fetchall()
        return jsonify({"auditoria": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()


# ============================================================
# SINCRONIZACIÓN OFFLINE-FIRST IDEMPOTENTE Y CONFLICTOS
# ============================================================

@bp.route("/api/sync/estado", methods=["GET"])
@bp_requiere_sesion
def estado_sync():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        pendientes = conexion.execute(
            "SELECT COUNT(*) AS total FROM sync_operations WHERE user_id = ? AND estado = 'pendiente'",
            (user_id,),
        ).fetchone()["total"]
        conflictos = conexion.execute(
            """
            SELECT COUNT(*) AS total
            FROM sync_conflicts sc
            WHERE sc.estado = 'abierto'
              AND sc.institucion_id IN (
                  SELECT institucion_id FROM institution_members
                  WHERE user_id = ? AND estado = 'activo'
              )
            """,
            (user_id,),
        ).fetchone()["total"]
        return jsonify({
            "modo": "offline_first_local",
            "operaciones_pendientes": pendientes,
            "conflictos_abiertos": conflictos,
        }), 200
    finally:
        conexion.close()


@bp.route("/api/sync/cola", methods=["GET", "POST"])
@bp_requiere_sesion
def cola_sync():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        if request.method == "GET":
            filas = conexion.execute(
                "SELECT * FROM sync_operations WHERE user_id = ? ORDER BY id DESC LIMIT 100",
                (user_id,),
            ).fetchall()
            return jsonify({"operaciones": [dict(f) for f in filas]}), 200

        datos = request.get_json(silent=True) or {}
        ops = datos.get("operaciones", [datos])
        resultados = []

        for op in ops:
            client_op_id = str(op.get("client_op_id", "")).strip()
            device_id = str(op.get("device_id", "local-web")).strip()
            entity_type = str(op.get("entity_type", "")).strip()
            operation = str(op.get("operation", "update")).strip()
            if not client_op_id or not entity_type or operation not in ("create", "update", "delete"):
                resultados.append({"client_op_id": client_op_id, "estado": "rechazado"})
                continue

            ya = conexion.execute(
                "SELECT id, estado FROM sync_operations WHERE client_op_id = ?",
                (client_op_id,),
            ).fetchone()
            if op.get("institucion_id") is not None:
                m_op = obtener_membresia(conexion, int(op["institucion_id"]), user_id)
                if not m_op:
                    resultados.append({"client_op_id": client_op_id, "estado": "rechazado"})
                    continue
            decision = evaluar_sincronizacion(
                entity_type,
                op.get("base_version"),
                op.get("server_version"),
                existing_op=(ya is not None),
            )
            if decision == "duplicado":
                resultados.append({"client_op_id": client_op_id, "estado": "duplicado_ignorado"})
                continue

            estado_op = "conflicto" if decision == "conflicto" else "sincronizado"
            cur = conexion.execute(
                """
                INSERT INTO sync_operations (
                    client_op_id, device_id, user_id, institucion_id,
                    entity_type, entity_id, operation, base_version, server_version,
                    payload_json, estado, mensaje, procesado_en
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    client_op_id, device_id, user_id, op.get("institucion_id"),
                    entity_type, str(op.get("entity_id", "")) or None,
                    operation, op.get("base_version"), op.get("server_version"),
                    json.dumps(op.get("payload", {}), ensure_ascii=False),
                    estado_op,
                    "Conflicto detectado: revisión manual requerida." if estado_op == "conflicto" else "Operación registrada idempotentemente.",
                ),
            )
            if estado_op == "conflicto":
                conexion.execute(
                    """
                    INSERT INTO sync_conflicts (
                        sync_operation_id, institucion_id, entity_type, entity_id,
                        local_payload_json, server_payload_json, estado
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'abierto')
                    """,
                    (
                        cur.lastrowid, op.get("institucion_id"), entity_type,
                        str(op.get("entity_id", "")) or None,
                        json.dumps(op.get("payload", {}), ensure_ascii=False),
                        json.dumps(op.get("server_payload", {}), ensure_ascii=False),
                    ),
                )
            resultados.append({"client_op_id": client_op_id, "estado": estado_op})

        conexion.commit()
        return jsonify({"resultados": resultados}), 200
    finally:
        conexion.close()


@bp.route("/api/sync/conflictos", methods=["GET"])
@bp_requiere_sesion
def listar_conflictos():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        if tiene_rol_plataforma(conexion, user_id, ("superadmin",)):
            filas = conexion.execute(
                "SELECT * FROM sync_conflicts ORDER BY CASE estado WHEN 'abierto' THEN 0 ELSE 1 END, id DESC LIMIT 100"
            ).fetchall()
        else:
            filas = conexion.execute(
                """
                SELECT sc.*
                FROM sync_conflicts sc
                INNER JOIN institution_members im
                    ON im.institucion_id = sc.institucion_id
                WHERE im.user_id = ? AND im.estado = 'activo'
                ORDER BY CASE sc.estado WHEN 'abierto' THEN 0 ELSE 1 END, sc.id DESC
                LIMIT 100
                """,
                (user_id,),
            ).fetchall()
        return jsonify({"conflictos": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()


@bp.route("/api/sync/conflictos/<int:conflict_id>/resolver", methods=["POST"])
@bp_requiere_sesion
def resolver_conflicto(conflict_id):
    actor_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}
    resolucion = str(datos.get("resolucion", "")).strip()
    motivo = str(datos.get("motivo", "")).strip()
    if resolucion not in ("resuelto_local", "resuelto_servidor", "fusionado") or not motivo:
        return jsonify({"error": "Debes indicar resolución válida y motivo."}), 400

    conexion = conectar()
    try:
        c = conexion.execute("SELECT * FROM sync_conflicts WHERE id = ?", (conflict_id,)).fetchone()
        if not c:
            return jsonify({"error": "Conflicto no encontrado."}), 404
        if c["institucion_id"]:
            m = obtener_membresia(conexion, c["institucion_id"], actor_id)
            if not m or m["rol"] != "administrador":
                return jsonify({"error": "Solo el administrador institucional puede resolver este conflicto."}), 403
        elif not tiene_rol_plataforma(conexion, actor_id, ("superadmin",)):
            return jsonify({"error": "No tienes permisos para resolver este conflicto."}), 403
        conexion.execute(
            """
            UPDATE sync_conflicts
            SET estado = ?, resolucion_motivo = ?, resuelto_por = ?, resuelto_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (resolucion, motivo, actor_id, conflict_id),
        )
        registrar_auditoria(
            conexion, actor_id, "sync", "resolver_conflicto",
            "sync_conflicts", conflict_id, institucion_id=c["institucion_id"],
            valor_nuevo={"resolucion": resolucion}, motivo=motivo,
        )
        conexion.commit()
        return jsonify({"mensaje": "Conflicto resuelto y auditado."}), 200
    finally:
        conexion.close()


# ============================================================
# RESPALDOS COHERENTES (SQLite + archivos + manifiesto SHA-256)
# ============================================================

@bp.route("/api/plataforma/respaldos", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def listar_respaldos():
    carpeta = _dir_respaldos()
    archivos = []
    for p in sorted(carpeta.glob("evaluacdr_backup_*.zip"), reverse=True):
        archivos.append({
            "archivo": p.name,
            "tamano_bytes": p.stat().st_size,
            "sha256": sha256_archivo(p),
        })
    return jsonify({"respaldos": archivos}), 200


@bp.route("/api/plataforma/persistencia", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def consultar_persistencia():
    return jsonify(storage_service.estado_persistencia()), 200


@bp.route("/api/plataforma/respaldos/crear", methods=["POST"])
@bp_requiere_plataforma("superadmin")
def crear_respaldo_api():
    actor_id = session.get("user_id")
    docs_dir = Path(db.DATA_DIR) / "documentos"
    res = crear_respaldo(db.DB_PATH, docs_dir, _dir_respaldos())
    copia_nube = None
    if storage_service.proveedor_activo() != "local":
        try:
            datos_zip = Path(res["ruta"]).read_bytes()
            copia_nube = storage_service.guardar_bytes("respaldos", res["archivo"], datos_zip, "application/zip")
        except Exception as exc:
            copia_nube = {"error": str(exc)}
    conexion = conectar()
    try:
        registrar_auditoria(
            conexion, actor_id, "respaldos", "crear_respaldo",
            "backup_zip", res["archivo"],
            valor_nuevo={"tamano_bytes": res["tamano_bytes"], "sha256": res["sha256"][:16]},
        )
        conexion.commit()
    finally:
        conexion.close()
    return jsonify({
        "mensaje": "Respaldo creado con manifiesto SHA-256.",
        "respaldo": res,
        "copia_nube": copia_nube,
    }), 201


def _ruta_respaldo_valida(nombre_archivo):
    if Path(nombre_archivo).name != nombre_archivo or not nombre_archivo.endswith(".zip"):
        return None
    carpeta = _dir_respaldos().resolve()
    ruta = (carpeta / nombre_archivo).resolve(strict=False)
    if ruta.parent != carpeta or not ruta.is_file():
        return None
    return ruta


@bp.route("/api/plataforma/respaldos/<nombre_archivo>/verificar", methods=["POST"])
@bp_requiere_plataforma("superadmin")
def verificar_respaldo_api(nombre_archivo):
    ruta = _ruta_respaldo_valida(nombre_archivo)
    if not ruta:
        return jsonify({"error": "Respaldo no encontrado o nombre inválido."}), 404
    return jsonify(verificar_respaldo(ruta)), 200


@bp.route("/api/plataforma/respaldos/<nombre_archivo>/descargar", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def descargar_respaldo_api(nombre_archivo):
    ruta = _ruta_respaldo_valida(nombre_archivo)
    if not ruta:
        return jsonify({"error": "Respaldo no encontrado o nombre inválido."}), 404
    return send_file(
        ruta,
        mimetype="application/zip",
        as_attachment=True,
        download_name=nombre_archivo,
        max_age=0,
    )


@bp.route("/api/plataforma/respaldos/<nombre_archivo>/sha256", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def descargar_respaldo_sha256(nombre_archivo):
    ruta = _ruta_respaldo_valida(nombre_archivo)
    if not ruta:
        return jsonify({"error": "Respaldo no encontrado o nombre inválido."}), 404
    digest = sha256_archivo(ruta)
    contenido = f"{digest}  {nombre_archivo}\n".encode("utf-8")
    return send_file(
        io.BytesIO(contenido),
        mimetype="text/plain; charset=utf-8",
        as_attachment=True,
        download_name=f"{nombre_archivo}.sha256",
        max_age=0,
    )


@bp.route("/api/plataforma/respaldos/<nombre_archivo>/sqlite", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def descargar_respaldo_sqlite(nombre_archivo):
    ruta = _ruta_respaldo_valida(nombre_archivo)
    if not ruta:
        return jsonify({"error": "Respaldo no encontrado o nombre inválido."}), 404
    try:
        with zipfile.ZipFile(ruta, "r") as zf:
            if "database/evaluacdr.db" not in zf.namelist():
                return jsonify({"error": "El respaldo no contiene database/evaluacdr.db."}), 404
            db_bytes = zf.read("database/evaluacdr.db")
        nombre_db = f"{Path(nombre_archivo).stem}.db"
        return send_file(
            io.BytesIO(db_bytes),
            mimetype="application/vnd.sqlite3",
            as_attachment=True,
            download_name=nombre_db,
            max_age=0,
        )
    except zipfile.BadZipFile:
        return jsonify({"error": "El archivo de respaldo está dañado."}), 500


# ============================================================
# COMUNICADOS Y NOTIFICACIONES DE PLATAFORMA (SUPERADMIN)
# ============================================================

@bp.route("/api/notificaciones", methods=["GET"])
@bp_requiere_sesion
def listar_notificaciones():
    """Devuelve comunicados publicados aplicables al usuario y su conteo de no leídas."""
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        es_super = tiene_rol_plataforma(conexion, user_id, ("superadmin",))
        roles_inst = {
            r["rol"] for r in conexion.execute(
                "SELECT DISTINCT rol FROM institution_members WHERE user_id = ? AND estado = 'activo'",
                (user_id,),
            ).fetchall()
        }

        audiencias = ["todos"]
        if es_super or "administrador" in roles_inst:
            audiencias.append("administradores")
        if es_super or "docente" in roles_inst or not roles_inst:
            audiencias.append("docentes")

        marcadores = ",".join("?" for _ in audiencias)
        filas = conexion.execute(
            f"""
            SELECT
                pa.id, pa.titulo, pa.mensaje, pa.tipo, pa.prioridad,
                pa.audiencia, pa.fuente_oficial, pa.enlace_referencia,
                pa.estado, pa.creado_en,
                pr.nombres AS autor_nombres, pr.apellidos AS autor_apellidos,
                CASE WHEN par.leido_en IS NOT NULL THEN 1 ELSE 0 END AS leida,
                par.leido_en
            FROM platform_announcements pa
            LEFT JOIN user_profiles pr ON pr.user_id = pa.publicado_por
            LEFT JOIN platform_announcement_reads par
                ON par.announcement_id = pa.id AND par.user_id = ?
            WHERE pa.estado = 'publicado'
              AND pa.audiencia IN ({marcadores})
            ORDER BY CASE pa.prioridad WHEN 'urgente' THEN 0 WHEN 'importante' THEN 1 ELSE 2 END,
                     pa.id DESC
            LIMIT 80
            """,
            (user_id, *audiencias),
        ).fetchall()

        lista = [dict(f) for f in filas]
        no_leidas = sum(1 for item in lista if not item["leida"])

        return jsonify({
            "notificaciones": lista,
            "no_leidas": no_leidas,
        }), 200
    finally:
        conexion.close()


@bp.route("/api/notificaciones/<int:announcement_id>/leer", methods=["POST"])
@bp_requiere_sesion
def marcar_notificacion_leida(announcement_id):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        existe = conexion.execute(
            "SELECT id FROM platform_announcements WHERE id = ? AND estado = 'publicado'",
            (announcement_id,),
        ).fetchone()
        if not existe:
            return jsonify({"error": "Notificación no encontrada."}), 404
        conexion.execute(
            "INSERT OR IGNORE INTO platform_announcement_reads (announcement_id, user_id) VALUES (?, ?)",
            (announcement_id, user_id),
        )
        conexion.commit()
        return jsonify({"mensaje": "Notificación marcada como leída."}), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/comunicados", methods=["GET", "POST"])
@bp_requiere_plataforma("superadmin")
def gestionar_comunicados_plataforma():
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        if request.method == "GET":
            filas = conexion.execute(
                """
                SELECT pa.*,
                       (SELECT COUNT(*) FROM platform_announcement_reads r WHERE r.announcement_id = pa.id) AS lecturas
                FROM platform_announcements pa
                ORDER BY pa.id DESC
                LIMIT 100
                """
            ).fetchall()
            return jsonify({"comunicados": [dict(f) for f in filas]}), 200

        datos = request.get_json(silent=True) or {}
        titulo = str(datos.get("titulo", "")).strip()
        mensaje = str(datos.get("mensaje", "")).strip()
        tipo = str(datos.get("tipo", "comunicado_plataforma")).strip()
        prioridad = str(datos.get("prioridad", "normal")).strip()
        audiencia = str(datos.get("audiencia", "todos")).strip()
        fuente_oficial = str(datos.get("fuente_oficial", "")).strip() or None
        enlace_referencia = str(datos.get("enlace_referencia", "")).strip() or None

        if not titulo or len(titulo) > 160:
            return jsonify({"error": "El título es obligatorio (máx. 160 caracteres)."}), 400
        if not mensaje or len(mensaje) > 4000:
            return jsonify({"error": "El mensaje es obligatorio (máx. 4000 caracteres)."}), 400
        if tipo not in ("comunicado_plataforma", "aviso_oficial_referencia", "actualizacion", "alerta_sistema"):
            return jsonify({"error": "Tipo de comunicado inválido."}), 400
        if prioridad not in ("normal", "importante", "urgente"):
            return jsonify({"error": "Prioridad inválida."}), 400
        if audiencia not in ("todos", "administradores", "docentes"):
            return jsonify({"error": "Audiencia inválida."}), 400

        # Gobernanza EvalúaCDR: todo aviso basado en decisión oficial del Estado debe citar fuente verificable.
        if tipo == "aviso_oficial_referencia" and not fuente_oficial:
            return jsonify({
                "error": "Los avisos oficiales de referencia deben indicar la fuente o resolución verificable (MPPE / Gaceta Oficial)."
            }), 400

        if enlace_referencia and not (enlace_referencia.startswith("https://") or enlace_referencia.startswith("http://")):
            return jsonify({"error": "El enlace de referencia debe comenzar con https:// o http://."}), 400

        cur = conexion.execute(
            """
            INSERT INTO platform_announcements (
                titulo, mensaje, tipo, prioridad, audiencia,
                fuente_oficial, enlace_referencia, estado, publicado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'publicado', ?)
            """,
            (
                titulo, mensaje, tipo, prioridad, audiencia,
                fuente_oficial, enlace_referencia, actor_id,
            ),
        )
        cid = cur.lastrowid
        registrar_auditoria(
            conexion, actor_id, "plataforma", "publicar_comunicado",
            "platform_announcements", cid,
            valor_nuevo={"titulo": titulo, "tipo": tipo, "prioridad": prioridad, "audiencia": audiencia},
        )
        conexion.commit()
        return jsonify({
            "mensaje": "Comunicado publicado y enviado a las notificaciones de la audiencia seleccionada.",
            "comunicado_id": cid,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/plataforma/comunicados/<int:comunicado_id>/lecturas", methods=["GET"])
@bp_requiere_plataforma("superadmin")
def detalle_lecturas_comunicado(comunicado_id):
    conexion = conectar()
    try:
        com = conexion.execute(
            "SELECT id, titulo, audiencia, estado, creado_en FROM platform_announcements WHERE id = ?",
            (comunicado_id,),
        ).fetchone()
        if not com:
            return jsonify({"error": "Comunicado no encontrado."}), 404
        filas = conexion.execute(
            """
            SELECT r.user_id, r.leido_en, u.email, p.cedula, p.nombres, p.apellidos
            FROM platform_announcement_reads r
            INNER JOIN users u ON u.id = r.user_id
            LEFT JOIN user_profiles p ON p.user_id = r.user_id
            WHERE r.announcement_id = ?
            ORDER BY r.leido_en DESC
            """,
            (comunicado_id,),
        ).fetchall()
        total_activos = conexion.execute(
            "SELECT COUNT(*) AS total FROM users WHERE estado = 'activo'"
        ).fetchone()["total"]
        return jsonify({
            "comunicado": dict(com),
            "lecturas": [dict(f) for f in filas],
            "total_lecturas": len(filas),
            "total_usuarios_activos": total_activos,
        }), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/comunicados/<int:comunicado_id>/archivar", methods=["PUT"])
@bp_requiere_plataforma("superadmin")
def archivar_comunicado(comunicado_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        actual = conexion.execute(
            "SELECT * FROM platform_announcements WHERE id = ?",
            (comunicado_id,),
        ).fetchone()
        if not actual:
            return jsonify({"error": "Comunicado no encontrado."}), 404
        conexion.execute(
            "UPDATE platform_announcements SET estado = 'archivado', archivado_en = CURRENT_TIMESTAMP WHERE id = ?",
            (comunicado_id,),
        )
        registrar_auditoria(
            conexion, actor_id, "plataforma", "archivar_comunicado",
            "platform_announcements", comunicado_id,
            valor_anterior={"estado": actual["estado"]},
            valor_nuevo={"estado": "archivado"},
        )
        conexion.commit()
        return jsonify({"mensaje": "Comunicado archivado (historial preservado)."}), 200
    finally:
        conexion.close()
