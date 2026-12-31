import json
import os
import secrets
import sqlite3
import re
import uuid
from functools import wraps

from pathlib import Path
from datetime import date, datetime, timedelta

from flask import (
    Flask,
    g,
    render_template,
    jsonify,
    request,
    session,
    send_file
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

import db
from db import conectar, inicializar_db
from security import (
    buscar_usuario_por_identificador,
    crear_api_session,
    extraer_bearer_token,
    login_bloqueado_por_intentos,
    obtener_o_crear_csrf_token,
    registrar_auditoria,
    registrar_login_attempt,
    resolver_usuario_por_bearer,
    revocar_api_session,
    validar_csrf_si_aplica,
)
from domain_rules import anio_actual_ve, hoy_ve, mes_actual_ve, validar_fecha_iso
from modules import (
    boletines as mod_boletines,
    docentes_extra as mod_docentes_extra,
    estudiantes as mod_estudiantes,
    evaluacion as mod_evaluacion,
    gobierno_institucional as mod_gobierno,
    institucion_extra as mod_institucion_extra,
    recursos as mod_recursos,
    sistema as mod_sistema,
)

app = Flask(
    __name__,
    template_folder="../../frontend",
    static_folder="../../frontend",
    static_url_path="/static"
)


def _cargar_o_crear_secret_key():
    env_key = os.environ.get("EVALUACDR_SECRET_KEY", "").strip()
    if env_key:
        return env_key
    ruta = Path(db.DATA_DIR) / "secret_key"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if not ruta.exists():
        # Arranque limpio seguro en instalaciones nuevas (APK/EXE/piloto)
        generada = secrets.token_hex(32)
        ruta.write_text(generada, encoding="utf-8")
        try:
            os.chmod(ruta, 0o600)
        except OSError:
            pass
        return generada
    return ruta.read_text(encoding="utf-8").strip()


# Clave secreta privada de EvalúaCDR
SECRET_KEY_PATH = Path(db.DATA_DIR) / "secret_key"

app.config.update(
    SECRET_KEY=_cargar_o_crear_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("EVALUACDR_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    SEND_FILE_MAX_AGE_DEFAULT=0,
)


_ORIGENES_CORS_BASE = {
    "https://localhost",
    "http://localhost",
    "capacitor://localhost",
}


def _origen_cors_permitido(origen):
    if not origen:
        return False
    if origen in _ORIGENES_CORS_BASE:
        return True
    extras = {
        o.strip()
        for o in os.environ.get("EVALUACDR_CORS_ORIGINS", "").split(",")
        if o.strip()
    }
    return origen in extras


@app.before_request
def _proteger_csrf():
    if request.method == "OPTIONS" and request.path.startswith("/api/"):
        return ("", 204)

    g.auth_via_bearer = False
    bearer = extraer_bearer_token()
    if bearer:
        uid = resolver_usuario_por_bearer(bearer)
        if uid:
            g.auth_via_bearer = True
            session["user_id"] = uid

    return validar_csrf_si_aplica()


_orig_save_session = app.session_interface.save_session


def _save_session_sin_cookie_en_bearer(flask_app, sess, response):
    if g.get("auth_via_bearer") and request.path not in ("/api/login", "/api/logout", "/api/setup/propietario"):
        return
    return _orig_save_session(flask_app, sess, response)


app.session_interface.save_session = _save_session_sin_cookie_en_bearer


@app.after_request
def _cabeceras_seguridad(respuesta):
    respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
    respuesta.headers.setdefault("X-Frame-Options", "DENY")
    respuesta.headers.setdefault("Referrer-Policy", "same-origin")
    if request.path in ("/", "/sw.js", "/manifest.json") or request.path.startswith("/static/js/") or request.path.startswith("/static/css/"):
        respuesta.headers["Cache-Control"] = "no-cache, must-revalidate"
    if g.get("auth_via_bearer") and request.path not in ("/api/login", "/api/logout", "/api/setup/propietario"):
        respuesta.headers.pop("Set-Cookie", None)
    origen = request.headers.get("Origin", "")
    if request.path.startswith("/api/") and _origen_cors_permitido(origen):
        respuesta.headers["Access-Control-Allow-Origin"] = origen
        respuesta.headers["Vary"] = "Origin"
        respuesta.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-CSRF-Token, X-Client-Op-Id"
        respuesta.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        respuesta.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return respuesta


app.register_blueprint(mod_institucion_extra.bp)
app.register_blueprint(mod_docentes_extra.bp)
app.register_blueprint(mod_estudiantes.bp)
app.register_blueprint(mod_evaluacion.bp)
app.register_blueprint(mod_boletines.bp)
app.register_blueprint(mod_gobierno.bp)
app.register_blueprint(mod_recursos.bp)
app.register_blueprint(mod_sistema.bp)

# Almacenamiento privado de documentos del docente
RUTA_DOCUMENTOS_DOCENTE = (
    Path(db.DATA_DIR) / "documentos" / "docentes"
)

EXTENSIONES_DOCUMENTOS_PERMITIDAS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png"
}


def validar_firma_documento(archivo):
    """Comprueba que la firma interna coincida con la extensión."""

    if not archivo or not getattr(archivo, "filename", None):
        return None

    extension = Path(archivo.filename).suffix.lower()

    if extension not in EXTENSIONES_DOCUMENTOS_PERMITIDAS:
        return None

    flujo = getattr(archivo, "stream", None)

    if flujo is None:
        return None

    try:
        flujo.seek(0)
        firma = flujo.read(8)
        flujo.seek(0)
    except (AttributeError, OSError):
        return None

    if extension == ".pdf" and firma.startswith(b"%PDF-"):
        return "application/pdf"

    if extension in (".jpg", ".jpeg") and firma.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if extension == ".png" and firma == b"\x89PNG\r\n\x1a\n":
        return "image/png"

    return None


# Catálogo geográfico reutilizable de Venezuela
RUTA_CATALOGO_VENEZUELA = (
    Path(__file__).resolve().parents[2]
    / "catalogs"
    / "venezuela_catalogo.json"
)


RUTA_CATALOGO_TELEFONIA = (
    Path(__file__).resolve().parents[2]
    / "catalogs"
    / "telefonia_venezuela.json"
)


@app.route("/api/catalogos/telefonia", methods=["GET"])
def catalogo_telefonia():
    if not RUTA_CATALOGO_TELEFONIA.is_file():
        return jsonify({
            "error": "No se encontró el catálogo telefónico."
        }), 500

    try:
        with RUTA_CATALOGO_TELEFONIA.open(
            encoding="utf-8"
        ) as archivo:
            catalogo = json.load(archivo)

        return jsonify(catalogo), 200

    except (OSError, json.JSONDecodeError):
        return jsonify({
            "error": "No se pudo leer el catálogo telefónico."
        }), 500


@app.route("/api/catalogos/venezuela", methods=["GET"])
def catalogo_venezuela():
    if not RUTA_CATALOGO_VENEZUELA.is_file():
        return jsonify({
            "error": "No se encontró el catálogo geográfico."
        }), 500

    try:
        with RUTA_CATALOGO_VENEZUELA.open(
            encoding="utf-8"
        ) as archivo:
            catalogo = json.load(archivo)

        return jsonify(catalogo), 200

    except (OSError, json.JSONDecodeError):
        return jsonify({
            "error": "No se pudo leer el catálogo geográfico."
        }), 500

# Crear la tabla si todavía no existe
inicializar_db()


@app.errorhandler(413)
def archivo_demasiado_grande(error):
    return jsonify({
        "error": "El archivo supera el límite permitido de 10 MB."
    }), 413


def requiere_sesion(funcion):
    @wraps(funcion)
    def envoltura(*args, **kwargs):
        user_id = session.get("user_id")

        if not user_id:
            return jsonify({
                "error": "Debes iniciar sesión para continuar."
            }), 401

        conexion = conectar()

        try:
            usuario = conexion.execute(
                """
                SELECT id
                FROM users
                WHERE id = ? AND estado = 'activo'
                """,
                (user_id,)
            ).fetchone()
        finally:
            conexion.close()

        if usuario is None:
            session.clear()
            return jsonify({
                "error": "La sesión no es válida o la cuenta no está activa."
            }), 401

        return funcion(*args, **kwargs)

    return envoltura


def usuario_tiene_rol_plataforma(user_id, roles):
    """Comprueba permisos vigentes y cuenta activa en SQLite."""

    if not roles:
        return False

    conexion = conectar()

    try:
        roles_consulta = (
            tuple(roles)
            if "superadmin" in roles
            else (*roles, "superadmin")
        )

        marcadores = ",".join("?" for _ in roles_consulta)
        consulta = f"""
            SELECT 1
            FROM platform_admins pa
            INNER JOIN users u
                ON u.id = pa.user_id
            WHERE pa.user_id = ?
              AND u.estado = 'activo'
              AND pa.estado = 'activo'
              AND pa.rol IN ({marcadores})
            LIMIT 1
        """

        resultado = conexion.execute(
            consulta,
            (user_id, *roles_consulta)
        ).fetchone()

        return resultado is not None

    finally:
        conexion.close()


def obtener_roles_plataforma(user_id, conexion):
    """Obtiene los roles activos y los permisos efectivos de plataforma."""

    registros = conexion.execute("""
        SELECT rol
        FROM platform_admins
        WHERE user_id = ?
          AND estado = 'activo'
        ORDER BY rol
    """, (user_id,)).fetchall()

    roles_plataforma = [
        registro["rol"]
        for registro in registros
    ]

    permisos_plataforma = list(roles_plataforma)

    # El superadministrador hereda la gestión del calendario.
    if (
        "superadmin" in roles_plataforma
        and "calendar_manager" not in permisos_plataforma
    ):
        permisos_plataforma.append("calendar_manager")

    return {
        "roles_plataforma": roles_plataforma,
        "permisos_plataforma": permisos_plataforma
    }
def requiere_permiso_plataforma(*roles):
    """Protege rutas que requieren permisos administrativos."""

    roles_validos = (
        "superadmin",
        "calendar_manager"
    )

    configuracion_valida = (
        bool(roles)
        and all(rol in roles_validos for rol in roles)
    )

    def decorador(funcion):

        @wraps(funcion)
        def envoltura(*args, **kwargs):

            user_id = session.get("user_id")

            if not user_id:
                return jsonify({
                    "error": "Debes iniciar sesión."
                }), 401

            if not configuracion_valida:
                return jsonify({
                    "error": "Configuración de permisos inválida."
                }), 403

            if usuario_tiene_rol_plataforma(user_id, roles):
                return funcion(*args, **kwargs)

            return jsonify({
                "error": "No tienes permisos para esta operación."
            }), 403

        return envoltura

    return decorador

@app.route("/api/instituciones/<int:institucion_id>", methods=["GET"])
@requiere_sesion
def obtener_institucion(institucion_id):
    conexion = conectar()

    try:
        registro = conexion.execute("""
            SELECT
                i.id,
                i.nombre,
                i.codigo,
                i.tipo_gestion,
                i.pais,
                i.estado,
                i.municipio,
                i.parroquia,
                i.telefono,
                i.correo,
                i.niveles,
                i.creado_en,
                im.rol AS rol_usuario,
                im.estado AS estado_vinculacion
            FROM instituciones i
            INNER JOIN institution_members im
                ON im.institucion_id = i.id
            WHERE i.id = ?
              AND im.user_id = ?
              AND im.estado = 'activo'
        """, (
            institucion_id,
            session.get("user_id")
        )).fetchone()

        if registro is None:
            return jsonify({
                "error": "No se encontró la institución solicitada."
            }), 404

        institucion = dict(registro)

        institucion["niveles"] = json.loads(
            institucion["niveles"]
        )

        return jsonify(institucion)

    finally:
        conexion.close()


def otorgar_rol_plataforma(
    user_id,
    rol,
    ejecutado_por,
    observaciones=None
):
    """Otorga o reactiva un permiso administrativo y registra su historial."""

    roles_validos = (
        "superadmin",
        "calendar_manager"
    )
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id <= 0
        or isinstance(ejecutado_por, bool)
        or not isinstance(ejecutado_por, int)
        or ejecutado_por <= 0
    ):
        return False, "Los identificadores de usuario no son válidos."
    if rol not in roles_validos:
        return False, "El rol solicitado no es válido."

    conexion = None

    try:
        conexion = conectar()
        conexion.execute("BEGIN IMMEDIATE")

        destinatario = conexion.execute("""
            SELECT id
            FROM users
            WHERE id = ?
              AND estado = 'activo'
        """, (user_id,)).fetchone()

        if destinatario is None:
            conexion.rollback()
            return False, "El usuario destinatario no existe o no está activo."

        otorgante = conexion.execute("""
            SELECT id
            FROM users
            WHERE id = ?
              AND estado = 'activo'
        """, (ejecutado_por,)).fetchone()

        if otorgante is None:
            conexion.rollback()
            return False, "El usuario que concede el permiso no está activo."

        autorizacion = conexion.execute("""
            SELECT 1
            FROM platform_admins
            WHERE user_id = ?
              AND rol = 'superadmin'
              AND estado = 'activo'
        """, (ejecutado_por,)).fetchone()

        if autorizacion is None:
            conexion.rollback()
            return False, "No tienes autorización para otorgar permisos."

        existente = conexion.execute("""
            SELECT id, estado
            FROM platform_admins
            WHERE user_id = ?
              AND rol = ?
        """, (user_id, rol)).fetchone()

        if existente is not None and existente["estado"] == "activo":
            conexion.rollback()
            return False, "El usuario ya tiene este permiso activo."

        if existente is None:
            cursor = conexion.execute("""
                INSERT INTO platform_admins (
                    user_id,
                    rol,
                    estado,
                    granted_by,
                    granted_at,
                    revoked_at,
                    observaciones
                )
                VALUES (
                    ?, ?, 'activo', ?, CURRENT_TIMESTAMP, NULL, ?
                )
            """, (
                user_id,
                rol,
                ejecutado_por,
                observaciones
            ))

            permiso_id = cursor.lastrowid

        else:
            permiso_id = existente["id"]

            conexion.execute("""
                UPDATE platform_admins
                SET
                    estado = 'activo',
                    granted_by = ?,
                    granted_at = CURRENT_TIMESTAMP,
                    revoked_at = NULL,
                    observaciones = ?
                WHERE id = ?
            """, (
                ejecutado_por,
                observaciones,
                permiso_id
            ))

        conexion.execute("""
            INSERT INTO platform_admin_events (
                platform_admin_id,
                user_id,
                rol,
                accion,
                ejecutado_por,
                origen,
                observaciones
            )
            VALUES (?, ?, ?, 'otorgado', ?, 'plataforma', ?)
        """, (
            permiso_id,
            user_id,
            rol,
            ejecutado_por,
            observaciones
        ))

        conexion.commit()
        return True, "Permiso otorgado correctamente."

    except sqlite3.Error:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        app.logger.exception(
            "Error al otorgar un permiso administrativo."
        )
        return False, "No fue posible otorgar el permiso."

    finally:
        if conexion is not None:
            conexion.close()


def revocar_rol_plataforma(
    user_id,
    rol,
    ejecutado_por,
    observaciones=None
):
    """Revoca un permiso sin eliminar su historial."""

    roles_validos = (
        "superadmin",
        "calendar_manager"
    )
    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id <= 0
        or isinstance(ejecutado_por, bool)
        or not isinstance(ejecutado_por, int)
        or ejecutado_por <= 0
    ):
        return False, "Los identificadores de usuario no son válidos."
    if rol not in roles_validos:
        return False, "El rol solicitado no es válido."

    conexion = None

    try:
        conexion = conectar()
        conexion.execute("BEGIN IMMEDIATE")

        otorgante = conexion.execute("""
            SELECT id
            FROM users
            WHERE id = ?
              AND estado = 'activo'
        """, (ejecutado_por,)).fetchone()

        if otorgante is None:
            conexion.rollback()
            return False, "El usuario que ejecuta la operación no está activo."

        autorizacion = conexion.execute("""
            SELECT 1
            FROM platform_admins
            WHERE user_id = ?
              AND rol = 'superadmin'
              AND estado = 'activo'
        """, (ejecutado_por,)).fetchone()

        if autorizacion is None:
            conexion.rollback()
            return False, "No tienes autorización para revocar permisos."

        permiso = conexion.execute("""
            SELECT id
            FROM platform_admins
            WHERE user_id = ?
              AND rol = ?
              AND estado = 'activo'
        """, (user_id, rol)).fetchone()

        if permiso is None:
            conexion.rollback()
            return False, "El usuario no tiene ese permiso activo."

        if rol == "superadmin":

            if user_id == ejecutado_por:
                conexion.rollback()
                return False, (
                    "No puedes revocar tu propio permiso de superadministrador."
                )

            cantidad = conexion.execute("""
                SELECT COUNT(*)
                FROM platform_admins pa
                JOIN users u ON u.id = pa.user_id
                WHERE pa.rol = 'superadmin'
                  AND pa.estado = 'activo'
                  AND u.estado = 'activo'
            """).fetchone()[0]

            if cantidad <= 1:
                conexion.rollback()
                return False, (
                    "No se puede revocar el último superadministrador activo."
                )

        cursor = conexion.execute("""
            UPDATE platform_admins
            SET
                estado = 'inactivo',
                revoked_at = CURRENT_TIMESTAMP,
                observaciones = ?
            WHERE id = ?
              AND estado = 'activo'
        """, (
            observaciones,
            permiso["id"]
        ))

        if cursor.rowcount != 1:
            conexion.rollback()
            return False, "No se pudo actualizar el estado del permiso."

        conexion.execute("""
            INSERT INTO platform_admin_events (
                platform_admin_id,
                user_id,
                rol,
                accion,
                ejecutado_por,
                origen,
                observaciones
            )
            VALUES (?, ?, ?, 'revocado', ?, 'plataforma', ?)
        """, (
            permiso["id"],
            user_id,
            rol,
            ejecutado_por,
            observaciones
        ))

        conexion.commit()
        return True, "Permiso revocado correctamente."

    except sqlite3.Error:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        app.logger.exception(
            "Error al revocar un permiso administrativo."
        )
        return False, "No fue posible revocar el permiso."

    finally:
        if conexion is not None:
            conexion.close()

@app.route("/api/plataforma/administradores", methods=["POST"])
@requiere_sesion
@requiere_permiso_plataforma("superadmin")
def conceder_administrador_plataforma():
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({
            "error": "Se requiere un objeto JSON válido."
        }), 400

    user_id = datos.get("user_id")
    rol = datos.get("rol")
    observaciones = datos.get("observaciones")

    if (
        not isinstance(user_id, int)
        or isinstance(user_id, bool)
        or user_id <= 0
    ):
        return jsonify({
            "error": "El identificador del usuario no es válido."
        }), 400

    if rol not in ("superadmin", "calendar_manager"):
        return jsonify({
            "error": "El rol de plataforma no es válido."
        }), 400

    if observaciones is not None:
        if not isinstance(observaciones, str) or len(observaciones) > 1000:
            return jsonify({
                "error": "Las observaciones deben ser texto de hasta 1000 caracteres."
            }), 400

        observaciones = observaciones.strip() or None

    ejecutado_por = session.get("user_id")

    correcto, mensaje = otorgar_rol_plataforma(
        user_id,
        rol,
        ejecutado_por,
        observaciones
    )

    if not correcto:
        return jsonify({"error": mensaje}), 400

    return jsonify({
        "mensaje": mensaje,
        "user_id": user_id,
        "rol": rol
    }), 201


@app.route("/api/plataforma/administradores/<int:user_id>/<rol>",
    methods=["DELETE"]
)
@requiere_sesion
@requiere_permiso_plataforma("superadmin")
def revocar_administrador_plataforma(user_id, rol):
    datos = request.get_json(silent=True)

    if datos is not None and not isinstance(datos, dict):
        return jsonify({
            "error": "El cuerpo de la solicitud debe ser un objeto JSON."
        }), 400

    observaciones = datos.get("observaciones") if datos else None

    if observaciones is not None:
        if not isinstance(observaciones, str) or len(observaciones) > 1000:
            return jsonify({
                "error": "Las observaciones deben ser texto de hasta 1000 caracteres."
            }), 400

        observaciones = observaciones.strip() or None

    ejecutado_por = session.get("user_id")

    correcto, mensaje = revocar_rol_plataforma(
        user_id,
        rol,
        ejecutado_por,
        observaciones
    )

    if not correcto:
        return jsonify({"error": mensaje}), 400

    return jsonify({
        "mensaje": mensaje,
        "user_id": user_id,
        "rol": rol
    }), 200


@app.route("/api/plataforma/administradores/historial", methods=["GET"])
@requiere_sesion
@requiere_permiso_plataforma("superadmin")
def consultar_historial_administradores():

    try:
        limite = int(request.args.get("limite", 100))
        desde = int(request.args.get("desde", 0))
    except (TypeError, ValueError):
        return jsonify({
            "error": "Los parámetros de paginación deben ser números enteros."
        }), 400

    if limite < 1 or limite > 500 or desde < 0:
        return jsonify({
            "error": "Límite o desplazamiento fuera del rango permitido."
        }), 400

    conexion = conectar()

    try:
        total = conexion.execute("""
            SELECT COUNT(*)
            FROM platform_admin_events
        """).fetchone()[0]

        registros = conexion.execute("""
            SELECT
                e.id AS evento_id,
                e.platform_admin_id AS permiso_id,
                e.user_id,
                u.email AS usuario_email,
                p.nombres AS usuario_nombres,
                p.apellidos AS usuario_apellidos,
                e.rol,
                e.accion,
                e.ejecutado_por,
                ejecutor.email AS ejecutor_email,
                pe.nombres AS ejecutor_nombres,
                pe.apellidos AS ejecutor_apellidos,
                e.origen,
                e.observaciones,
                e.creado_en
            FROM platform_admin_events e
            INNER JOIN users u
                ON u.id = e.user_id
            LEFT JOIN user_profiles p
                ON p.user_id = u.id
            LEFT JOIN users ejecutor
                ON ejecutor.id = e.ejecutado_por
            LEFT JOIN user_profiles pe
                ON pe.user_id = ejecutor.id
            ORDER BY e.id DESC
            LIMIT ? OFFSET ?
        """, (limite, desde)).fetchall()

        return jsonify({
            "total": total,
            "limite": limite,
            "desde": desde,
            "eventos": [
                dict(registro) for registro in registros
            ]
        }), 200

    finally:
        conexion.close()


@app.route("/api/plataforma/administradores", methods=["GET"])
@requiere_sesion
@requiere_permiso_plataforma("superadmin")
def listar_administradores_plataforma():
    conexion = conectar()

    try:
        registros = conexion.execute("""
            SELECT
                pa.id AS permiso_id,
                u.id AS user_id,
                u.email,
                u.estado AS estado_cuenta,
                p.nombres,
                p.apellidos,
                pa.rol,
                pa.estado AS estado_permiso,
                pa.granted_at,
                pa.revoked_at
            FROM platform_admins pa
            INNER JOIN users u
                ON u.id = pa.user_id
            LEFT JOIN user_profiles p
                ON p.user_id = u.id
            ORDER BY u.id, pa.rol
        """).fetchall()

        return jsonify({
            "administradores": [
                dict(registro) for registro in registros
            ]
        }), 200

    finally:
        conexion.close()

@app.route("/api/docente/perfil", methods=["GET"])
@requiere_sesion
def obtener_perfil_docente():
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        perfil = conexion.execute("""
            SELECT
                p.cedula,
                u.email,
                p.nombres,
                p.apellidos,
                p.fecha_nacimiento,
                p.nacionalidad,
                p.sexo,
                p.telefono_principal,
                p.telefono_secundario,
                p.direccion,
                p.estado,
                p.municipio,
                p.parroquia
            FROM user_profiles p
            INNER JOIN users u
                ON u.id = p.user_id
            WHERE p.user_id = ?
        """, (user_id,)).fetchone()

        if perfil is None:
            return jsonify({
                "error": "No se encontró el expediente personal."
            }), 404

        return jsonify({
            "perfil": dict(perfil)
        }), 200

    finally:
        conexion.close()


@app.route("/api/docente/perfil", methods=["PUT"])
@requiere_sesion
def actualizar_perfil_docente():
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    campos = {
        "nombres": 100,
        "apellidos": 100,
        "fecha_nacimiento": 10,
        "nacionalidad": 60,
        "sexo": 30,
        "telefono_principal": 30,
        "telefono_secundario": 30,
        "direccion": 250,
        "estado": 100,
        "municipio": 100,
        "parroquia": 100
    }

    valores = {}

    for campo, limite in campos.items():
        valor = datos.get(campo, "")

        if not isinstance(valor, str):
            return jsonify({
                "error": f"El campo {campo} debe ser texto."
            }), 400

        valor = valor.strip()

        if len(valor) > limite:
            return jsonify({
                "error": f"El campo {campo} supera el límite permitido."
            }), 400

        valores[campo] = valor or None

    if not valores["nombres"] or not valores["apellidos"]:
        return jsonify({
            "error": "Los nombres y apellidos son obligatorios."
        }), 400

    fecha = valores["fecha_nacimiento"]

    if fecha:
        try:
            from datetime import date

            fecha_validada = date.fromisoformat(fecha)

            if fecha_validada < date(1900, 1, 1):
                return jsonify({
                    "error": "La fecha de nacimiento no puede ser anterior al 1900-01-01."
                }), 400

            if fecha_validada > hoy_ve():
                return jsonify({
                    "error": f"La fecha de nacimiento no puede ser posterior al día actual ({hoy_ve().isoformat()})."
                }), 400

        except ValueError:
            return jsonify({
                "error": "La fecha de nacimiento no es válida."
            }), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            UPDATE user_profiles
            SET
                nombres = ?,
                apellidos = ?,
                fecha_nacimiento = ?,
                nacionalidad = ?,
                sexo = ?,
                telefono_principal = ?,
                telefono_secundario = ?,
                direccion = ?,
                estado = ?,
                municipio = ?,
                parroquia = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE user_id = ?
            """,
            (
                valores["nombres"],
                valores["apellidos"],
                valores["fecha_nacimiento"],
                valores["nacionalidad"],
                valores["sexo"],
                valores["telefono_principal"],
                valores["telefono_secundario"],
                valores["direccion"],
                valores["estado"],
                valores["municipio"],
                valores["parroquia"],
                user_id
            )
        )

        if cursor.rowcount == 0:
            conexion.rollback()
            return jsonify({
                "error": "No se encontró el expediente personal."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Datos personales actualizados correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible actualizar los datos personales."
        }), 500

    finally:
        conexion.close()


def validar_datos_formacion(datos):
    if not isinstance(datos, dict):
        return None, "Los datos enviados no son válidos."

    campos = {
        "nivel_academico": 60,
        "titulo_obtenido": 150,
        "institucion": 150,
        "mencion": 150,
        "pais": 80
    }

    valores = {}

    for campo, limite in campos.items():
        valor = datos.get(campo, "")

        if not isinstance(valor, str):
            return None, f"El campo {campo} debe ser texto."

        valor = valor.strip()

        if len(valor) > limite:
            return None, f"El campo {campo} supera el límite permitido."

        valores[campo] = valor

    if not valores["nivel_academico"]:
        return None, "El nivel académico es obligatorio."

    if not valores["titulo_obtenido"]:
        return None, "El título obtenido es obligatorio."

    if not valores["institucion"]:
        return None, "La institución educativa es obligatoria."

    valores["pais"] = valores["pais"] or "Venezuela"

    estado = datos.get("estado_estudio", "culminado")

    if estado not in ("en_curso", "culminado"):
        return None, "El estado de los estudios no es válido."

    valores["estado_estudio"] = estado

    for campo in ("anio_inicio", "anio_culminacion"):
        anio = datos.get(campo)

        if anio in ("", None):
            valores[campo] = None
            continue

        if isinstance(anio, bool) or not isinstance(anio, int):
            return None, f"El campo {campo} debe ser un año válido."

        if anio < 1900 or anio > anio_actual_ve():
            return None, f"El año de {campo} no puede ser posterior al año actual ({anio_actual_ve()})."

        valores[campo] = anio

    inicio = valores["anio_inicio"]
    culminacion = valores["anio_culminacion"]

    if inicio and culminacion and inicio > culminacion:
        return None, "El año de inicio no puede superar el de culminación."

    if estado == "en_curso" and culminacion is not None:
        return None, "Un estudio en curso no debe tener año de culminación."

    return valores, None


@app.route("/api/docente/formacion", methods=["GET"])
@requiere_sesion
def listar_formacion_docente():
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        registros = conexion.execute(
            """
            SELECT *
            FROM academic_qualifications
            WHERE user_id = ?
            ORDER BY
                COALESCE(anio_culminacion, anio_inicio, 0) DESC,
                id DESC
            """,
            (user_id,)
        ).fetchall()

        return jsonify({
            "formaciones": [dict(registro) for registro in registros]
        }), 200

    finally:
        conexion.close()


@app.route("/api/docente/formacion", methods=["POST"])
@requiere_sesion
def crear_formacion_docente():
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_formacion(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            INSERT INTO academic_qualifications (
                user_id,
                nivel_academico,
                titulo_obtenido,
                institucion,
                mencion,
                pais,
                anio_inicio,
                anio_culminacion,
                estado_estudio
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                valores["nivel_academico"],
                valores["titulo_obtenido"],
                valores["institucion"],
                valores["mencion"] or None,
                valores["pais"],
                valores["anio_inicio"],
                valores["anio_culminacion"],
                valores["estado_estudio"]
            )
        )

        conexion.commit()

        return jsonify({
            "mensaje": "Formación académica registrada correctamente.",
            "id": cursor.lastrowid
        }), 201

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible registrar la formación académica."
        }), 500

    finally:
        conexion.close()


@app.route("/api/docente/formacion/<int:formacion_id>", methods=["PUT"])
@requiere_sesion
def actualizar_formacion_docente(formacion_id):
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_formacion(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            UPDATE academic_qualifications
            SET
                nivel_academico = ?,
                titulo_obtenido = ?,
                institucion = ?,
                mencion = ?,
                pais = ?,
                anio_inicio = ?,
                anio_culminacion = ?,
                estado_estudio = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                valores["nivel_academico"],
                valores["titulo_obtenido"],
                valores["institucion"],
                valores["mencion"] or None,
                valores["pais"],
                valores["anio_inicio"],
                valores["anio_culminacion"],
                valores["estado_estudio"],
                formacion_id,
                user_id
            )
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa formación académica."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Formación académica actualizada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible actualizar la formación académica."
        }), 500

    finally:
        conexion.close()


@app.route("/api/docente/formacion/<int:formacion_id>", methods=["DELETE"])
@requiere_sesion
def eliminar_formacion_docente(formacion_id):
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            DELETE FROM academic_qualifications
            WHERE id = ? AND user_id = ?
            """,
            (formacion_id, user_id)
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa formación académica."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Formación académica eliminada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible eliminar la formación académica."
        }), 500

    finally:
        conexion.close()

def validar_datos_competencia(datos):
    if not isinstance(datos, dict):
        return None, "Los datos enviados no son válidos."

    categorias = (
        "especialidad",
        "pedagogica",
        "tecnologica",
        "actualizacion"
    )

    niveles = (
        "basico",
        "intermedio",
        "avanzado"
    )

    categoria = datos.get("categoria", "")

    if not isinstance(categoria, str) or categoria not in categorias:
        return None, "La categoría seleccionada no es válida."

    campos = {
        "nombre": 150,
        "descripcion": 500,
        "entidad_emisora": 150
    }

    valores = {"categoria": categoria}

    for campo, limite in campos.items():
        valor = datos.get(campo, "")

        if not isinstance(valor, str):
            return None, f"El campo {campo} debe ser texto."

        valor = valor.strip()

        if len(valor) > limite:
            return None, f"El campo {campo} supera el límite permitido."

        valores[campo] = valor

    if not valores["nombre"]:
        return None, "El nombre de la especialidad o competencia es obligatorio."

    nivel = datos.get("nivel_dominio", "")

    if nivel in ("", None):
        valores["nivel_dominio"] = None
    elif isinstance(nivel, str) and nivel in niveles:
        valores["nivel_dominio"] = nivel
    else:
        return None, "El nivel de dominio no es válido."

    anio = datos.get("fecha_obtencion")

    if anio in ("", None):
        valores["fecha_obtencion"] = None
    else:
        if isinstance(anio, bool):
            return None, "El año de obtención no es válido."

        if isinstance(anio, int):
            anio_validado = anio
        elif (
            isinstance(anio, str)
            and len(anio) == 4
            and anio.isascii()
            and anio.isdigit()
        ):
            anio_validado = int(anio)
        else:
            return None, "El año de obtención no es válido."

        if anio_validado < 1900 or anio_validado > anio_actual_ve():
            return None, f"El año de obtención no puede ser posterior al año actual ({anio_actual_ve()})."

        valores["fecha_obtencion"] = str(anio_validado)

    return valores, None

# Consultar competencias del docente
@app.route("/api/docente/competencias", methods=["GET"])
@requiere_sesion
def listar_competencias_docente():
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        registros = conexion.execute(
            """
            SELECT *
            FROM teacher_competencies
            WHERE user_id = ?
            ORDER BY
                COALESCE(fecha_obtencion, '') DESC,
                id DESC
            """,
            (user_id,)
        ).fetchall()

        return jsonify({
            "competencias": [dict(registro) for registro in registros]
        }), 200

    finally:
        conexion.close()


# Registrar una competencia
@app.route("/api/docente/competencias", methods=["POST"])
@requiere_sesion
def crear_competencia_docente():
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_competencia(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            INSERT INTO teacher_competencies (
                user_id,
                categoria,
                nombre,
                descripcion,
                nivel_dominio,
                entidad_emisora,
                fecha_obtencion
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                valores["categoria"],
                valores["nombre"],
                valores["descripcion"] or None,
                valores["nivel_dominio"],
                valores["entidad_emisora"] or None,
                valores["fecha_obtencion"]
            )
        )

        conexion.commit()

        return jsonify({
            "mensaje": "Competencia registrada correctamente.",
            "id": cursor.lastrowid
        }), 201

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible registrar la competencia."
        }), 500

    finally:
        conexion.close()


# Actualizar una competencia
@app.route("/api/docente/competencias/<int:competencia_id>", methods=["PUT"])
@requiere_sesion
def actualizar_competencia_docente(competencia_id):
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_competencia(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            UPDATE teacher_competencies
            SET
                categoria = ?,
                nombre = ?,
                descripcion = ?,
                nivel_dominio = ?,
                entidad_emisora = ?,
                fecha_obtencion = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                valores["categoria"],
                valores["nombre"],
                valores["descripcion"] or None,
                valores["nivel_dominio"],
                valores["entidad_emisora"] or None,
                valores["fecha_obtencion"],
                competencia_id,
                user_id
            )
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa competencia."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Competencia actualizada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible actualizar la competencia."
        }), 500

    finally:
        conexion.close()


# Eliminar una competencia
@app.route("/api/docente/competencias/<int:competencia_id>", methods=["DELETE"])
@requiere_sesion
def eliminar_competencia_docente(competencia_id):
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            DELETE FROM teacher_competencies
            WHERE id = ? AND user_id = ?
            """,
            (competencia_id, user_id)
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa competencia."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Competencia eliminada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible eliminar la competencia."
        }), 500

    finally:
        conexion.close()

def validar_datos_experiencia(datos):
    if not isinstance(datos, dict):
        return None, "Los datos enviados no son válidos."

    tipos = ("publica", "privada", "otra")
    valores = {}

    campos = {
        "institucion": 150,
        "cargo": 150,
        "nivel_educativo": 100,
        "area_asignatura": 150,
        "funciones": 2000
    }

    for campo, limite in campos.items():
        valor = datos.get(campo, "")

        if not isinstance(valor, str):
            return None, f"El campo {campo} debe ser texto."

        valor = valor.strip()

        if len(valor) > limite:
            return None, f"El campo {campo} supera el límite permitido."

        valores[campo] = valor or None

    if not valores["institucion"]:
        return None, "La institución u organización es obligatoria."

    if not valores["cargo"]:
        return None, "El cargo desempeñado es obligatorio."

    tipo = datos.get("tipo_institucion", "")

    if tipo in ("", None):
        valores["tipo_institucion"] = None
    elif isinstance(tipo, str) and tipo in tipos:
        valores["tipo_institucion"] = tipo
    else:
        return None, "El tipo de institución no es válido."

    actualmente = datos.get("actualmente_trabaja", False)

    if isinstance(actualmente, bool):
        actualmente = int(actualmente)
    elif isinstance(actualmente, int) and actualmente in (0, 1):
        pass
    else:
        return None, "El estado laboral no es válido."

    valores["actualmente_trabaja"] = actualmente

    fecha_ingreso = datos.get("fecha_ingreso")

    def validar_fecha(fecha):
        if not isinstance(fecha, str):
            return False

        try:
            if len(fecha) != 7 or fecha[4] != "-":
                return False

            datetime.strptime(fecha, "%Y-%m")
            return fecha >= "1900-01" and fecha <= mes_actual_ve()
        except ValueError:
            return False

    if not validar_fecha(fecha_ingreso):
        return None, "El mes y año de ingreso no son válidos."

    valores["fecha_ingreso"] = fecha_ingreso

    fecha_culminacion = datos.get("fecha_culminacion")

    if actualmente:
        valores["fecha_culminacion"] = None
    elif fecha_culminacion in ("", None):
        valores["fecha_culminacion"] = None
    else:
        if not validar_fecha(fecha_culminacion):
            return None, "El mes y año de culminación no son válidos."

        if fecha_culminacion < fecha_ingreso:
            return None, "La culminación no puede ser anterior al ingreso."

        valores["fecha_culminacion"] = fecha_culminacion

    return valores, None


# Consultar experiencias profesionales del docente
@app.route("/api/docente/experiencia", methods=["GET"])
@requiere_sesion
def listar_experiencias_docente():
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        registros = conexion.execute(
            """
            SELECT *
            FROM teacher_experience
            WHERE user_id = ?
            ORDER BY fecha_ingreso DESC, id DESC
            """,
            (user_id,)
        ).fetchall()

        return jsonify({
            "experiencias": [dict(registro) for registro in registros]
        }), 200

    finally:
        conexion.close()


# Registrar experiencia profesional
@app.route("/api/docente/experiencia", methods=["POST"])
@requiere_sesion
def crear_experiencia_docente():
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_experiencia(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            INSERT INTO teacher_experience (
                user_id,
                institucion,
                tipo_institucion,
                cargo,
                nivel_educativo,
                area_asignatura,
                fecha_ingreso,
                fecha_culminacion,
                actualmente_trabaja,
                funciones
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                valores["institucion"],
                valores["tipo_institucion"],
                valores["cargo"],
                valores["nivel_educativo"],
                valores["area_asignatura"],
                valores["fecha_ingreso"],
                valores["fecha_culminacion"],
                valores["actualmente_trabaja"],
                valores["funciones"]
            )
        )

        conexion.commit()

        return jsonify({
            "mensaje": "Experiencia profesional registrada correctamente.",
            "id": cursor.lastrowid
        }), 201

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible registrar la experiencia profesional."
        }), 500

    finally:
        conexion.close()


# Actualizar experiencia profesional
@app.route("/api/docente/experiencia/<int:experiencia_id>", methods=["PUT"])
@requiere_sesion
def actualizar_experiencia_docente(experiencia_id):
    user_id = session.get("user_id")
    datos = request.get_json(silent=True) or {}

    valores, error = validar_datos_experiencia(datos)

    if error:
        return jsonify({"error": error}), 400

    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            UPDATE teacher_experience
            SET
                institucion = ?,
                tipo_institucion = ?,
                cargo = ?,
                nivel_educativo = ?,
                area_asignatura = ?,
                fecha_ingreso = ?,
                fecha_culminacion = ?,
                actualmente_trabaja = ?,
                funciones = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                valores["institucion"],
                valores["tipo_institucion"],
                valores["cargo"],
                valores["nivel_educativo"],
                valores["area_asignatura"],
                valores["fecha_ingreso"],
                valores["fecha_culminacion"],
                valores["actualmente_trabaja"],
                valores["funciones"],
                experiencia_id,
                user_id
            )
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa experiencia profesional."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Experiencia profesional actualizada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible actualizar la experiencia profesional."
        }), 500

    finally:
        conexion.close()


# Eliminar experiencia profesional
@app.route("/api/docente/experiencia/<int:experiencia_id>", methods=["DELETE"])
@requiere_sesion
def eliminar_experiencia_docente(experiencia_id):
    user_id = session.get("user_id")
    conexion = conectar()

    try:
        cursor = conexion.execute(
            """
            DELETE FROM teacher_experience
            WHERE id = ? AND user_id = ?
            """,
            (experiencia_id, user_id)
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró esa experiencia profesional."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Experiencia profesional eliminada correctamente."
        }), 200

    except sqlite3.Error:
        conexion.rollback()
        return jsonify({
            "error": "No fue posible eliminar la experiencia profesional."
        }), 500

    finally:
        conexion.close()


@app.route("/manifest.json")
def manifest_pwa():
    return send_file(Path(__file__).resolve().parents[2] / "frontend" / "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    return send_file(Path(__file__).resolve().parents[2] / "frontend" / "sw.js", mimetype="application/javascript")


@app.route("/")
def inicio():
    return render_template("index.html")

@app.route("/api/login", methods=["POST"])
def iniciar_sesion():
    datos = request.get_json(silent=True) or {}

    identificador = str(
        datos.get("identificador", "")
    ).strip()

    password = str(datos.get("password", ""))

    if not identificador or not password:
        return jsonify({
            "error": "Introduce tu correo o cédula y contraseña."
        }), 400

    if login_bloqueado_por_intentos(identificador):
        return jsonify({
            "error": "Demasiados intentos fallidos. Espera unos minutos antes de volver a intentar."
        }), 429

    ip_origen = request.headers.get("X-Forwarded-For", request.remote_addr)
    conexion = conectar()

    try:
        usuario = buscar_usuario_por_identificador(conexion, identificador)

        if usuario is None or not check_password_hash(
            usuario["password_hash"],
            password
        ):
            registrar_login_attempt(identificador, False, ip_origen)
            return jsonify({
                "error": "Credenciales incorrectas."
            }), 401

        if usuario["estado"] != "activo":
            registrar_login_attempt(identificador, False, ip_origen)
            if usuario["estado"] == "pendiente":
                existe_sa = conexion.execute(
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
                if not existe_sa:
                    return jsonify({
                        "error": "Tu cuenta está pendiente de verificación y aún no existe un superadministrador. Usa «Configuración inicial del fundador» para activarla.",
                        "code": "SETUP_REQUERIDO"
                    }), 403
                return jsonify({
                    "error": "Tu cuenta está pendiente de verificación por el superadministrador de la plataforma."
                }), 403
            return jsonify({
                "error": "Tu cuenta no está activa. Contacta al superadministrador."
            }), 403

        registrar_login_attempt(identificador, True, ip_origen)
        origen_cli = str(datos.get("origen_cliente", "app")).strip()[:40] or "app"
        auth_token = crear_api_session(conexion, usuario["id"], origen=origen_cli)
        conexion.commit()
        session.clear()
        session.permanent = True
        session["user_id"] = usuario["id"]
        csrf_token = obtener_o_crear_csrf_token()

        acceso_plataforma = obtener_roles_plataforma(
            usuario["id"],
            conexion
        )

        return jsonify({
            "mensaje": "Inicio de sesión correcto.",
            "csrf_token": csrf_token,
            "auth_token": auth_token,
            "usuario": {
                "id": usuario["id"],
                "nombres": usuario["nombres"],
                "apellidos": usuario["apellidos"],
                "email": usuario["email"],
                "cedula": usuario["cedula"],
                **acceso_plataforma
            }
        }), 200

    finally:
        conexion.close()


@app.route("/api/sesion", methods=["GET"])
def consultar_sesion():
    user_id = session.get("user_id")

    if not user_id:
        return jsonify({
            "autenticado": False
        }), 200

    conexion = conectar()

    try:
        usuario = conexion.execute("""
            SELECT
                u.id,
                u.email,
                u.estado,
                p.cedula,
                p.nombres,
                p.apellidos
            FROM users u
            INNER JOIN user_profiles p
                ON p.user_id = u.id
            WHERE u.id = ?
        """, (user_id,)).fetchone()

        if usuario is None or usuario["estado"] != "activo":
            session.clear()

            return jsonify({
                "autenticado": False
            }), 200

        acceso_plataforma = obtener_roles_plataforma(
            user_id,
            conexion
        )

        csrf_token = obtener_o_crear_csrf_token()
        return jsonify({
            "autenticado": True,
            "csrf_token": csrf_token,
            "usuario": {
                "id": usuario["id"],
                "email": usuario["email"],
                "cedula": usuario["cedula"],
                "nombres": usuario["nombres"],
                "apellidos": usuario["apellidos"],
                **acceso_plataforma
            }
        }), 200

    finally:
        conexion.close()


@app.route("/api/logout", methods=["POST"])
def cerrar_sesion():
    bearer = extraer_bearer_token()
    if bearer:
        revocar_api_session(bearer)
    session.clear()

    return jsonify({
        "mensaje": "Sesión cerrada correctamente."
    }), 200
@app.route("/api/estado")
def estado():
    return jsonify({
        "aplicacion": "EvalúaCDR",
        "version": "1.1.1",
        "estado": "funcionando"
    })

@app.route("/api/registro", methods=["POST"])
def registrar_docente():
    datos = request.get_json(silent=True) or {}

    cedula = str(datos.get("cedula", "")).strip().upper()
    nombres = str(datos.get("nombres", "")).strip()
    apellidos = str(datos.get("apellidos", "")).strip()
    correo = str(datos.get("correo", "")).strip().lower()
    password = str(datos.get("password", ""))
    confirmar = str(datos.get("confirmar_password", ""))

    # Validar campos obligatorios
    if not all([cedula, nombres, apellidos, correo, password, confirmar]):
        return jsonify({
            "error": "Todos los campos son obligatorios."
        }), 400

    # Validar formato básico de cédula
    if not re.fullmatch(r"[A-Z0-9-]{5,20}", cedula):
        return jsonify({
            "error": "La cédula tiene un formato no válido."
        }), 400

    # Validar formato básico de correo
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo):
        return jsonify({
            "error": "Introduce un correo electrónico válido."
        }), 400

    # Validar contraseña
    if len(password) < 10:
        return jsonify({
            "error": "La contraseña debe tener al menos 10 caracteres."
        }), 400

    if password != confirmar:
        return jsonify({
            "error": "Las contraseñas no coinciden."
        }), 400

    conexion = conectar()

    try:
        # Comprobar que no exista la cédula
        existente = conexion.execute(
            "SELECT user_id FROM user_profiles WHERE cedula = ?",
            (cedula,)
        ).fetchone()

        if existente:
            return jsonify({
                "error": "Esta cédula ya tiene un expediente registrado."
            }), 409

        # Comprobar que no exista el correo
        existente = conexion.execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE",
            (correo,)
        ).fetchone()

        if existente:
            return jsonify({
                "error": "Este correo ya está registrado."
            }), 409

        # Proteger la contraseña antes de guardarla
        password_hash = generate_password_hash(password)

        # Crear cuenta y expediente como una sola operación
        with conexion:
            cursor = conexion.execute("""
                INSERT INTO users (email, password_hash, estado)
                VALUES (?, ?, 'pendiente')
            """, (correo, password_hash))

            user_id = cursor.lastrowid

            conexion.execute("""
                INSERT INTO user_profiles (
                    user_id, cedula, nombres, apellidos
                )
                VALUES (?, ?, ?, ?)
            """, (
                user_id,
                cedula,
                nombres,
                apellidos
            ))

        return jsonify({
            "mensaje": "Registro creado. La cuenta está pendiente de verificación.",
            "id": user_id,
            "estado": "pendiente"
        }), 201

    except sqlite3.IntegrityError:
        return jsonify({
            "error": "El correo o la cédula ya están registrados."
        }), 409

    finally:
        conexion.close()
@app.route("/api/instituciones", methods=["GET"])
@requiere_sesion
def listar_instituciones():
    conexion = conectar()

    try:
        registros = conexion.execute("""
            SELECT
                i.id,
                i.nombre,
                i.codigo,
                i.tipo_gestion,
                i.pais,
                i.estado,
                i.municipio,
                i.parroquia,
                i.telefono,
                i.correo,
                i.niveles,
                i.creado_en,
                im.rol AS rol_usuario,
                im.estado AS estado_vinculacion
            FROM instituciones i
            INNER JOIN institution_members im
                ON im.institucion_id = i.id
            WHERE im.user_id = ?
              AND im.estado = 'activo'
            ORDER BY i.nombre
        """, (
            session.get("user_id"),
        )).fetchall()

        instituciones = []

        for registro in registros:
            institucion = dict(registro)
            institucion["niveles"] = json.loads(
                institucion["niveles"]
            )
            instituciones.append(institucion)

        return jsonify(instituciones)

    finally:
        conexion.close()


@app.route("/api/instituciones", methods=["POST"])
@requiere_sesion
def crear_institucion():
    datos = request.get_json(silent=True) or {}

    nombre = str(datos.get("nombre", "")).strip()
    tipo = str(datos.get("tipo_gestion", "")).strip()

    niveles = datos.get("niveles", [])

    tipos_validos = [
        "Pública",
        "Privada",
        "Subvencionada",
        "Otra"
    ]

    niveles_validos = [
        "Inicial",
        "Primaria",
        "Media General",
        "Media Técnica"
    ]

    if not nombre:
        return jsonify({
            "error": "El nombre de la institución es obligatorio."
        }), 400

    if tipo not in tipos_validos:
        return jsonify({
            "error": "Selecciona un tipo de gestión válido."
        }), 400

    if not isinstance(niveles, list) or not niveles:
        return jsonify({
            "error": "Selecciona al menos un nivel educativo."
        }), 400

    if any(nivel not in niveles_validos for nivel in niveles):
        return jsonify({
            "error": "Hay un nivel educativo no válido."
        }), 400

    campos = {
        "codigo": datos.get("codigo"),
        "pais": datos.get("pais") or "Venezuela",
        "estado": datos.get("estado"),
        "municipio": datos.get("municipio"),
        "parroquia": datos.get("parroquia"),
        "telefono": datos.get("telefono"),
        "correo": datos.get("correo")
    }

    # Limpiar espacios y convertir campos vacíos en NULL
    for clave, valor in campos.items():
        if valor is not None:
            valor = str(valor).strip()
        campos[clave] = valor or None

    conexion = conectar()

    try:
        cursor = conexion.execute("""
            INSERT INTO instituciones (
                nombre, codigo, tipo_gestion, pais,
                estado, municipio, parroquia,
                telefono, correo, niveles
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            nombre,
            campos["codigo"],
            tipo,
            campos["pais"],
            campos["estado"],
            campos["municipio"],
            campos["parroquia"],
            campos["telefono"],
            campos["correo"],
            json.dumps(niveles, ensure_ascii=False)
        ))

        nuevo_id = cursor.lastrowid

        # Vincular al usuario que registra como administrador
        conexion.execute("""
            INSERT INTO institution_members (
                user_id,
                institucion_id,
                estado,
                rol,
                fecha_ingreso
            )
            VALUES (?, ?, 'activo', 'administrador', date('now'))
        """, (
            session.get("user_id"),
            nuevo_id
        ))

        conexion.commit()

        return jsonify({
            "mensaje": "Institución registrada correctamente.",
            "id": nuevo_id
        }), 201

    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({
            "error": "Ese código institucional ya está registrado."
        }), 409

    finally:
        conexion.close()


@app.route("/api/instituciones/<int:institucion_id>", methods=["PUT"])
@requiere_sesion
def actualizar_institucion(institucion_id):
    datos = request.get_json(silent=True) or {}

    nombre = str(datos.get("nombre", "")).strip()
    tipo = str(datos.get("tipo_gestion", "")).strip()
    niveles = datos.get("niveles", [])

    tipos_validos = [
        "Pública",
        "Privada",
        "Subvencionada",
        "Otra"
    ]

    niveles_validos = [
        "Inicial",
        "Primaria",
        "Media General",
        "Media Técnica"
    ]

    if not nombre:
        return jsonify({
            "error": "El nombre de la institución es obligatorio."
        }), 400

    if tipo not in tipos_validos:
        return jsonify({
            "error": "Selecciona un tipo de gestión válido."
        }), 400

    if not isinstance(niveles, list) or not niveles:
        return jsonify({
            "error": "Selecciona al menos un nivel educativo."
        }), 400

    if any(nivel not in niveles_validos for nivel in niveles):
        return jsonify({
            "error": "Hay un nivel educativo no válido."
        }), 400

    campos = {
        "codigo": datos.get("codigo"),
        "pais": datos.get("pais") or "Venezuela",
        "estado": datos.get("estado"),
        "municipio": datos.get("municipio"),
        "parroquia": datos.get("parroquia"),
        "telefono": datos.get("telefono"),
        "correo": datos.get("correo")
    }

    for clave, valor in campos.items():
        if valor is not None:
            valor = str(valor).strip()
        campos[clave] = valor or None

    conexion = conectar()

    try:
        miembro = conexion.execute("""
            SELECT rol
            FROM institution_members
            WHERE user_id = ?
              AND institucion_id = ?
              AND estado = 'activo'
        """, (
            session.get("user_id"),
            institucion_id
        )).fetchone()

        if miembro is None:
            return jsonify({
                "error": "No tienes acceso a esta institución."
            }), 404

        if miembro["rol"] != "administrador":
            return jsonify({
                "error": "No tienes permisos para editar esta institución."
            }), 403

        cursor = conexion.execute("""
            UPDATE instituciones
            SET
                nombre = ?,
                codigo = ?,
                tipo_gestion = ?,
                pais = ?,
                estado = ?,
                municipio = ?,
                parroquia = ?,
                telefono = ?,
                correo = ?,
                niveles = ?
            WHERE id = ?
        """, (
            nombre,
            campos["codigo"],
            tipo,
            campos["pais"],
            campos["estado"],
            campos["municipio"],
            campos["parroquia"],
            campos["telefono"],
            campos["correo"],
            json.dumps(niveles, ensure_ascii=False),
            institucion_id
        ))

        if cursor.rowcount == 0:
            conexion.rollback()
            return jsonify({
                "error": "No se encontró la institución."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Institución actualizada correctamente.",
            "id": institucion_id
        }), 200

    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({
            "error": "Ese código institucional ya está registrado."
        }), 409

    finally:
        conexion.close()


# ============================================================
# PERÍODOS ACADÉMICOS INSTITUCIONALES
# ============================================================

def obtener_membresia_periodos(conexion, institucion_id):
    return conexion.execute("""
        SELECT
            im.rol,
            i.pais,
            i.estado,
            i.municipio
        FROM institution_members im
        INNER JOIN instituciones i
            ON i.id = im.institucion_id
        WHERE im.institucion_id = ?
          AND im.user_id = ?
          AND im.estado = 'activo'
    """, (
        institucion_id,
        session.get("user_id")
    )).fetchone()


def validar_fecha_periodo(valor):
    if not isinstance(valor, str):
        raise ValueError("Las fechas deben tener formato YYYY-MM-DD.")

    try:
        fecha = date.fromisoformat(valor)
    except ValueError:
        raise ValueError("La fecha no es válida. Utiliza YYYY-MM-DD.")

    if fecha.isoformat() != valor:
        raise ValueError("La fecha debe tener formato YYYY-MM-DD.")

    return fecha


def validar_version_calendario(
    conexion,
    calendar_version_id,
    institucion,
    fecha_inicio,
    fecha_fin,
    exigir_publicada=True
):
    if not isinstance(calendar_version_id, int) or isinstance(
        calendar_version_id, bool
    ):
        raise ValueError("Debes indicar una versión de calendario válida.")

    version = conexion.execute("""
        SELECT
            v.id,
            v.estado AS estado_version,
            v.fecha_inicio_vigencia,
            v.fecha_fin_vigencia,
            c.pais,
            c.jurisdiccion,
            c.estado AS estado_calendario,
            c.municipio AS municipio_calendario
        FROM national_school_calendar_versions v
        INNER JOIN national_school_calendars c
            ON c.id = v.calendar_id
        WHERE v.id = ?
    """, (calendar_version_id,)).fetchone()

    if not version:
        raise ValueError("La versión de calendario indicada no existe.")

    if exigir_publicada and version["estado_version"] != "publicado":
        raise ValueError(
            "Solo puedes utilizar versiones de calendario publicadas."
        )

    def normalizar(valor):
        return (valor or "").strip().casefold()

    if normalizar(version["pais"]) != normalizar(institucion["pais"]):
        raise ValueError(
            "El calendario pertenece a otro país."
        )

    jurisdiccion = version["jurisdiccion"]
    estado_calendario = version["estado_calendario"]
    municipio_calendario = version["municipio_calendario"]

    estado_institucion = institucion["estado"]
    municipio_institucion = institucion["municipio"]

    territorio_valido = False

    if jurisdiccion == "nacional":
        territorio_valido = (
            not normalizar(estado_calendario)
            and not normalizar(municipio_calendario)
        )

    elif jurisdiccion == "estadal":
        territorio_valido = (
            normalizar(estado_calendario)
            == normalizar(estado_institucion)
            and not normalizar(municipio_calendario)
        )

    elif jurisdiccion == "municipal":
        territorio_valido = (
            normalizar(estado_calendario)
            == normalizar(estado_institucion)
            and normalizar(municipio_calendario)
            == normalizar(municipio_institucion)
            and bool(normalizar(municipio_institucion))
        )

    if not territorio_valido:
        raise ValueError(
            "El calendario no corresponde al territorio de la institución."
        )

    inicio_vigencia = version["fecha_inicio_vigencia"]
    fin_vigencia = version["fecha_fin_vigencia"]

    if inicio_vigencia:
        if fecha_inicio < validar_fecha_periodo(inicio_vigencia):
            raise ValueError(
                "El período comienza antes de la vigencia del calendario."
            )

    if fin_vigencia:
        if fecha_fin > validar_fecha_periodo(fin_vigencia):
            raise ValueError(
                "El período termina después de la vigencia del calendario."
            )

    return version


def validar_datos_periodo(datos, actual=None):
    tipos_validos = (
        "anual",
        "semestre",
        "trimestre",
        "lapso",
        "otro"
    )

    codigo = datos.get(
        "codigo",
        actual["codigo"] if actual else None
    )

    nombre = datos.get(
        "nombre",
        actual["nombre"] if actual else None
    )

    tipo = datos.get(
        "tipo",
        actual["tipo"] if actual else "anual"
    )

    fecha_inicio = datos.get(
        "fecha_inicio",
        actual["fecha_inicio"] if actual else None
    )

    fecha_fin = datos.get(
        "fecha_fin",
        actual["fecha_fin"] if actual else None
    )

    observaciones = datos.get(
        "observaciones",
        actual["observaciones"] if actual else None
    )

    if codigo is not None:
        if not isinstance(codigo, str):
            raise ValueError("El código debe ser texto.")

        codigo = codigo.strip() or None

        if codigo and len(codigo) > 50:
            raise ValueError("El código no puede superar 50 caracteres.")

    if not isinstance(nombre, str) or not nombre.strip():
        raise ValueError("El nombre del período es obligatorio.")

    nombre = nombre.strip()

    if len(nombre) > 150:
        raise ValueError("El nombre no puede superar 150 caracteres.")

    if tipo not in tipos_validos:
        raise ValueError("El tipo de período no es válido.")

    inicio = validar_fecha_periodo(fecha_inicio)
    fin = validar_fecha_periodo(fecha_fin)

    if fin < inicio:
        raise ValueError(
            "La fecha final no puede ser anterior a la fecha inicial."
        )

    if observaciones is not None:
        if not isinstance(observaciones, str):
            raise ValueError("Las observaciones deben ser texto.")

        observaciones = observaciones.strip() or None

        if observaciones and len(observaciones) > 2000:
            raise ValueError(
                "Las observaciones no pueden superar 2000 caracteres."
            )

    return {
        "codigo": codigo,
        "nombre": nombre,
        "tipo": tipo,
        "fecha_inicio": inicio.isoformat(),
        "fecha_fin": fin.isoformat(),
        "observaciones": observaciones
    }


# ============================================================
# CALENDARIOS OFICIALES DISPONIBLES PARA UNA INSTITUCIÓN
# ============================================================

@app.route(
    "/api/instituciones/<int:institucion_id>/calendarios-disponibles",
    methods=["GET"]
)
@requiere_sesion
def listar_calendarios_disponibles(institucion_id):
    conexion = conectar()

    try:
        miembro = obtener_membresia_periodos(
            conexion,
            institucion_id
        )

        if not miembro:
            return jsonify({
                "error": "No tienes acceso a esta institución."
            }), 404

        calendarios = conexion.execute("""
            SELECT
                v.id AS calendar_version_id,
                v.version_number,
                v.nombre_version,
                v.tipo_fuente,
                v.organismo_emisor,
                v.numero_resolucion,
                v.fecha_publicacion,
                v.fecha_inicio_vigencia,
                v.fecha_fin_vigencia,
                v.fuente_oficial,
                v.observaciones,
                c.id AS calendar_id,
                c.nombre AS nombre_calendario,
                c.descripcion AS descripcion_calendario,
                c.anio_escolar,
                c.jurisdiccion,
                c.estado AS estado_calendario,
                c.municipio AS municipio_calendario
            FROM national_school_calendar_versions v
            INNER JOIN national_school_calendars c
                ON c.id = v.calendar_id
            WHERE v.estado = 'publicado'
              AND LOWER(TRIM(COALESCE(c.pais, '')))
                  = LOWER(TRIM(COALESCE(?, '')))
              AND (
                    (
                        c.jurisdiccion = 'nacional'
                        AND TRIM(COALESCE(c.estado, '')) = ''
                        AND TRIM(COALESCE(c.municipio, '')) = ''
                    )
                    OR
                    (
                        c.jurisdiccion = 'estadal'
                        AND LOWER(TRIM(COALESCE(c.estado, '')))
                            = LOWER(TRIM(COALESCE(?, '')))
                        AND TRIM(COALESCE(c.municipio, '')) = ''
                    )
                    OR
                    (
                        c.jurisdiccion = 'municipal'
                        AND LOWER(TRIM(COALESCE(c.estado, '')))
                            = LOWER(TRIM(COALESCE(?, '')))
                        AND LOWER(TRIM(COALESCE(c.municipio, '')))
                            = LOWER(TRIM(COALESCE(?, '')))
                        AND TRIM(COALESCE(?, '')) != ''
                    )
              )
            ORDER BY
                c.anio_escolar DESC,
                CASE c.jurisdiccion
                    WHEN 'nacional' THEN 1
                    WHEN 'estadal' THEN 2
                    WHEN 'municipal' THEN 3
                    ELSE 4
                END,
                v.version_number DESC
        """, (
            miembro["pais"],
            miembro["estado"],
            miembro["estado"],
            miembro["municipio"],
            miembro["municipio"]
        )).fetchall()

        return jsonify({
            "total": len(calendarios),
            "calendarios": [
                dict(calendario)
                for calendario in calendarios
            ]
        }), 200

    finally:
        conexion.close()

@app.route(
    "/api/instituciones/<int:institucion_id>/periodos",
    methods=["GET"]
)
@requiere_sesion
def listar_periodos_academicos(institucion_id):
    conexion = conectar()

    try:
        miembro = obtener_membresia_periodos(
            conexion,
            institucion_id
        )

        if not miembro:
            return jsonify({
                "error": "No tienes acceso a esta institución."
            }), 404

        registros = conexion.execute("""
            SELECT
                p.*,
                v.nombre_version,
                v.numero_resolucion,
                v.organismo_emisor,
                c.jurisdiccion,
                c.anio_escolar
            FROM academic_periods p
            INNER JOIN national_school_calendar_versions v
                ON v.id = p.calendar_version_id
            INNER JOIN national_school_calendars c
                ON c.id = v.calendar_id
            WHERE p.institucion_id = ?
            ORDER BY p.fecha_inicio DESC, p.id DESC
        """, (institucion_id,)).fetchall()

        return jsonify({
            "total": len(registros),
            "periodos": [dict(registro) for registro in registros]
        }), 200

    finally:
        conexion.close()


@app.route(
    "/api/instituciones/<int:institucion_id>/periodos",
    methods=["POST"]
)
@requiere_sesion
def crear_periodo_academico(institucion_id):
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({
            "error": "Debes enviar un objeto JSON válido."
        }), 400

    conexion = conectar()

    try:
        miembro = obtener_membresia_periodos(
            conexion,
            institucion_id
        )

        if not miembro:
            return jsonify({
                "error": "No tienes acceso a esta institución."
            }), 404

        if miembro["rol"] != "administrador":
            return jsonify({
                "error": "No tienes permiso para crear períodos académicos."
            }), 403

        try:
            periodo = validar_datos_periodo(datos)

            calendar_version_id = datos.get("calendar_version_id")

            validar_version_calendario(
                conexion,
                calendar_version_id,
                miembro,
                date.fromisoformat(periodo["fecha_inicio"]),
                date.fromisoformat(periodo["fecha_fin"])
            )

        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        cursor = conexion.execute("""
            INSERT INTO academic_periods (
                institucion_id,
                calendar_version_id,
                codigo,
                nombre,
                tipo,
                fecha_inicio,
                fecha_fin,
                estado,
                observaciones,
                creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'planificado', ?, ?)
        """, (
            institucion_id,
            calendar_version_id,
            periodo["codigo"],
            periodo["nombre"],
            periodo["tipo"],
            periodo["fecha_inicio"],
            periodo["fecha_fin"],
            periodo["observaciones"],
            session.get("user_id")
        ))

        conexion.commit()

        return jsonify({
            "mensaje": "Período académico creado correctamente.",
            "periodo_id": cursor.lastrowid
        }), 201

    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({
            "error": "No se pudo crear el período. Verifica que el código no esté duplicado."
        }), 409

    finally:
        conexion.close()


@app.route(
    "/api/instituciones/<int:institucion_id>/periodos/<int:periodo_id>",
    methods=["PUT"]
)
@requiere_sesion
def actualizar_periodo_academico(institucion_id, periodo_id):
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({
            "error": "Debes enviar un objeto JSON válido."
        }), 400

    conexion = conectar()

    try:
        miembro = obtener_membresia_periodos(
            conexion,
            institucion_id
        )

        if not miembro:
            return jsonify({
                "error": "No tienes acceso a esta institución."
            }), 404

        if miembro["rol"] != "administrador":
            return jsonify({
                "error": "No tienes permiso para modificar períodos académicos."
            }), 403

        actual = conexion.execute("""
            SELECT *
            FROM academic_periods
            WHERE id = ?
              AND institucion_id = ?
        """, (periodo_id, institucion_id)).fetchone()

        if not actual:
            return jsonify({
                "error": "El período académico no existe en esta institución."
            }), 404

        if actual["estado"] in ("cerrado", "cancelado"):
            return jsonify({
                "error": "No puedes modificar un período cerrado o cancelado."
            }), 409

        try:
            periodo = validar_datos_periodo(datos, actual)

            validar_version_calendario(
                conexion,
                actual["calendar_version_id"],
                miembro,
                date.fromisoformat(periodo["fecha_inicio"]),
                date.fromisoformat(periodo["fecha_fin"]),
                exigir_publicada=False
            )

            nuevo_estado = datos.get("estado", actual["estado"])

            estados_validos = (
                "planificado",
                "activo",
                "cerrado",
                "cancelado"
            )

            if nuevo_estado not in estados_validos:
                raise ValueError("El estado indicado no es válido.")

        except ValueError as error:
            return jsonify({"error": str(error)}), 400

        conexion.execute("""
            UPDATE academic_periods
            SET
                codigo = ?,
                nombre = ?,
                tipo = ?,
                fecha_inicio = ?,
                fecha_fin = ?,
                estado = ?,
                observaciones = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
              AND institucion_id = ?
        """, (
            periodo["codigo"],
            periodo["nombre"],
            periodo["tipo"],
            periodo["fecha_inicio"],
            periodo["fecha_fin"],
            nuevo_estado,
            periodo["observaciones"],
            periodo_id,
            institucion_id
        ))

        conexion.commit()

        return jsonify({
            "mensaje": "Período académico actualizado correctamente."
        }), 200

    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({
            "error": "No se pudo actualizar. Verifica que el código no esté duplicado."
        }), 409

    finally:
        conexion.close()
# Registrar un documento en el expediente personal del docente
@app.route("/api/docente/documentos", methods=["POST"])
@requiere_sesion
def crear_documento_docente():
    user_id = session.get("user_id")

    archivo = request.files.get("archivo")

    if not archivo or not archivo.filename:
        return jsonify({"error": "Debes seleccionar un archivo."}), 400

    # Validar el nombre original sin permitir rutas suministradas.
    nombre_archivo = Path(
        archivo.filename.replace("\\", "/")
    ).name.strip()

    nombre_archivo = re.sub(r"[\x00-\x1f\x7f]", "", nombre_archivo)

    if not nombre_archivo or len(nombre_archivo) > 180:
        return jsonify({"error": "El nombre del archivo no es válido."}), 400

    extension = Path(nombre_archivo).suffix.lower()

    if extension not in EXTENSIONES_DOCUMENTOS_PERMITIDAS:
        return jsonify({"error": "Formato de archivo no permitido."}), 400

    # Validar tamaño real del archivo.
    try:
        archivo.stream.seek(0, 2)
        tamano_bytes = archivo.stream.tell()
        archivo.stream.seek(0)
    except (AttributeError, OSError):
        return jsonify({"error": "No se pudo leer el archivo."}), 400

    if tamano_bytes <= 0:
        return jsonify({"error": "El archivo está vacío."}), 400

    if tamano_bytes > 10 * 1024 * 1024:
        return jsonify({"error": "El archivo supera el límite de 10 MB."}), 413

    tipo_mime = validar_firma_documento(archivo)

    if tipo_mime is None:
        return jsonify({
            "error": "El contenido del archivo no coincide con su formato."
        }), 400

    # Validar metadatos.
    datos = request.form

    categorias = {
        "academicos",
        "formacion",
        "experiencia",
        "identificacion",
        "laborales",
        "reconocimientos",
        "certificaciones",
        "complementarios"
    }

    tipos_copia = {
        "original",
        "copia_simple",
        "legalizada",
        "apostillada"
    }

    categoria = datos.get("categoria", "").strip()
    tipo_documento = datos.get("tipo_documento", "").strip()
    nombre_documento = datos.get("nombre_documento", "").strip()
    entidad_emisora = datos.get("entidad_emisora", "").strip() or None
    numero_documento = datos.get("numero_documento", "").strip() or None
    tipo_copia = datos.get("tipo_copia", "").strip() or None
    observaciones = datos.get("observaciones", "").strip() or None
    fecha_emision = datos.get("fecha_emision", "").strip() or None
    fecha_vencimiento = datos.get("fecha_vencimiento", "").strip() or None

    if categoria not in categorias:
        return jsonify({"error": "La categoría del documento no es válida."}), 400

    if not tipo_documento or len(tipo_documento) > 100:
        return jsonify({"error": "Indica un tipo de documento válido."}), 400

    if not nombre_documento or len(nombre_documento) > 200:
        return jsonify({"error": "Indica un nombre de documento válido."}), 400

    if tipo_copia is not None and tipo_copia not in tipos_copia:
        return jsonify({"error": "El tipo de copia no es válido."}), 400

    if entidad_emisora and len(entidad_emisora) > 200:
        return jsonify({"error": "La entidad emisora es demasiado larga."}), 400

    if numero_documento and len(numero_documento) > 100:
        return jsonify({"error": "El número de documento es demasiado largo."}), 400

    if observaciones and len(observaciones) > 2000:
        return jsonify({"error": "Las observaciones superan el límite permitido."}), 400

    fechas = {}

    for campo, valor in (
        ("fecha_emision", fecha_emision),
        ("fecha_vencimiento", fecha_vencimiento)
    ):
        if valor is None:
            fechas[campo] = None
            continue

        try:
            fecha = datetime.strptime(valor, "%Y-%m-%d").date()

            if fecha.isoformat() != valor:
                raise ValueError

            if fecha < date(1900, 1, 1):
                return jsonify({
                    "error": f"La fecha de {campo.replace('_', ' ')} no puede ser anterior al 1900-01-01."
                }), 400

            if campo == "fecha_emision" and fecha > hoy_ve():
                return jsonify({
                    "error": f"La fecha de emisión no puede ser posterior al día actual ({hoy_ve().isoformat()})."
                }), 400

            fechas[campo] = valor

        except ValueError:
            return jsonify({
                "error": "Las fechas deben tener el formato AAAA-MM-DD."
            }), 400

    if (
        fechas["fecha_emision"]
        and fechas["fecha_vencimiento"]
        and fechas["fecha_vencimiento"] < fechas["fecha_emision"]
    ):
        return jsonify({
            "error": "La fecha de vencimiento no puede ser anterior a la emisión."
        }), 400

    # Nombre físico aleatorio y carpeta privada por usuario.
    archivo_guardado = f"{uuid.uuid4().hex}{extension}"
    directorio_usuario = RUTA_DOCUMENTOS_DOCENTE / str(user_id)
    ruta_destino = directorio_usuario / archivo_guardado

    conexion = None
    archivo_guardado_fisicamente = False

    try:
        directorio_usuario.mkdir(parents=True, exist_ok=True)

        archivo.stream.seek(0)
        archivo.save(ruta_destino)
        archivo_guardado_fisicamente = True

        conexion = conectar()

        cursor = conexion.execute(
            """
            INSERT INTO teacher_documents (
                user_id,
                categoria,
                tipo_documento,
                nombre_documento,
                entidad_emisora,
                numero_documento,
                fecha_emision,
                fecha_vencimiento,
                tipo_copia,
                nombre_archivo,
                archivo_guardado,
                ruta_archivo,
                tipo_mime,
                tamano_bytes,
                observaciones
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                categoria,
                tipo_documento,
                nombre_documento,
                entidad_emisora,
                numero_documento,
                fechas["fecha_emision"],
                fechas["fecha_vencimiento"],
                tipo_copia,
                nombre_archivo,
                archivo_guardado,
                str(ruta_destino),
                tipo_mime,
                tamano_bytes,
                observaciones
            )
        )

        conexion.commit()

        return jsonify({
            "mensaje": "Documento registrado correctamente.",
            "id": cursor.lastrowid,
            "nombre_documento": nombre_documento
        }), 201

    except (sqlite3.Error, OSError):
        if conexion is not None:
            conexion.rollback()

        if archivo_guardado_fisicamente:
            try:
                ruta_destino.unlink(missing_ok=True)
            except OSError:
                app.logger.exception(
                    "No se pudo limpiar un archivo tras fallar su registro."
                )

        return jsonify({
            "error": "No fue posible guardar el documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()



# Consultar los documentos del expediente personal del docente
@app.route("/api/docente/documentos", methods=["GET"])
@requiere_sesion
def listar_documentos_docente():
    user_id = session.get("user_id")
    conexion = None

    try:
        conexion = conectar()

        documentos = conexion.execute(
            """
            SELECT
                id,
                categoria,
                tipo_documento,
                nombre_documento,
                entidad_emisora,
                numero_documento,
                fecha_emision,
                fecha_vencimiento,
                tipo_copia,
                nombre_archivo,
                tipo_mime,
                tamano_bytes,
                estado,
                observaciones,
                creado_en,
                actualizado_en
            FROM teacher_documents
            WHERE user_id = ?
            ORDER BY creado_en DESC, id DESC
            """,
            (user_id,)
        ).fetchall()

        return jsonify({
            "documentos": [dict(documento) for documento in documentos],
            "total": len(documentos)
        }), 200

    except sqlite3.Error:
        app.logger.exception(
            "Error al consultar documentos del docente."
        )
        return jsonify({
            "error": "No fue posible consultar los documentos."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()


# Descargar un documento perteneciente al docente autenticado
@app.route(
    "/api/docente/documentos/<int:documento_id>/descargar",
    methods=["GET"]
)
@requiere_sesion
def descargar_documento_docente(documento_id):
    user_id = session.get("user_id")
    conexion = None

    try:
        conexion = conectar()

        documento = conexion.execute(
            """
            SELECT
                archivo_guardado,
                nombre_archivo,
                tipo_mime
            FROM teacher_documents
            WHERE id = ? AND user_id = ?
            """,
            (documento_id, user_id)
        ).fetchone()

    except sqlite3.Error:
        app.logger.exception(
            "Error al consultar un documento para descarga."
        )
        return jsonify({
            "error": "No fue posible localizar el documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()

    if documento is None:
        return jsonify({
            "error": "El documento no existe o no tienes permiso para acceder."
        }), 404

    nombre_fisico = documento["archivo_guardado"]

    # Impedir que un nombre almacenado pueda salir de la carpeta del usuario.
    if Path(nombre_fisico).name != nombre_fisico:
        return jsonify({
            "error": "La ubicación del documento no es válida."
        }), 404

    try:
        directorio_usuario = (
            RUTA_DOCUMENTOS_DOCENTE / str(user_id)
        ).resolve()

        ruta_archivo = (
            directorio_usuario / nombre_fisico
        ).resolve(strict=True)

        if (
            ruta_archivo.parent != directorio_usuario
            or not ruta_archivo.is_file()
        ):
            return jsonify({
                "error": "El archivo solicitado no está disponible."
            }), 404

    except (OSError, RuntimeError):
        return jsonify({
            "error": "El archivo solicitado no está disponible."
        }), 404

    return send_file(
        ruta_archivo,
        mimetype=documento["tipo_mime"],
        as_attachment=True,
        download_name=documento["nombre_archivo"],
        conditional=True,
        max_age=0
    )



# Editar los metadatos de un documento del expediente docente


# Consultar el historial de versiones de un documento del docente
@app.route(
    "/api/docente/documentos/<int:documento_id>/versiones",
    methods=["GET"]
)
@requiere_sesion
def listar_versiones_documento_docente(documento_id):
    user_id = session.get("user_id")
    conexion = None

    try:
        conexion = conectar()

        documento = conexion.execute("""
            SELECT id
            FROM teacher_documents
            WHERE id = ? AND user_id = ?
        """, (documento_id, user_id)).fetchone()

        if documento is None:
            return jsonify({
                "error": "El documento no existe o no tienes permiso para acceder."
            }), 404

        filas = conexion.execute("""
            SELECT
                id,
                document_id,
                version_number,
                categoria,
                tipo_documento,
                nombre_documento,
                entidad_emisora,
                numero_documento,
                fecha_emision,
                fecha_vencimiento,
                tipo_copia,
                observaciones,
                nombre_archivo,
                tipo_mime,
                tamano_bytes,
                motivo_sustitucion,
                reemplazado_en
            FROM teacher_document_versions
            WHERE document_id = ? AND user_id = ?
            ORDER BY version_number DESC
        """, (documento_id, user_id)).fetchall()

        versiones = [dict(fila) for fila in filas]

        return jsonify({
            "versiones": versiones,
            "total": len(versiones)
        }), 200

    except sqlite3.Error:
        app.logger.exception(
            "Error al consultar el historial de versiones de un documento."
        )
        return jsonify({
            "error": "No fue posible consultar el historial del documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()



# Eliminar individualmente una versión histórica de un documento docente
@app.route(
    "/api/docente/documentos/<int:documento_id>/versiones/<int:version_id>",
    methods=["DELETE"]
)
@requiere_sesion
def eliminar_version_documento_docente(documento_id, version_id):
    user_id = session.get("user_id")
    conexion = None
    archivos_movidos = []
    carpeta_temporal = None

    def restaurar_archivo():
        for temporal, original in reversed(archivos_movidos):
            try:
                if temporal.exists():
                    temporal.rename(original)
            except OSError:
                app.logger.exception(
                    "No fue posible restaurar una versión histórica."
                )

        if carpeta_temporal is not None:
            try:
                carpeta_temporal.rmdir()
            except OSError:
                pass

    try:
        conexion = conectar()
        conexion.execute("BEGIN IMMEDIATE")

        version = conexion.execute("""
            SELECT v.archivo_guardado
            FROM teacher_document_versions AS v
            INNER JOIN teacher_documents AS d
                ON d.id = v.document_id
            WHERE
                v.id = ?
                AND v.document_id = ?
                AND v.user_id = ?
                AND d.user_id = ?
        """, (
            version_id,
            documento_id,
            user_id,
            user_id
        )).fetchone()

        if version is None:
            conexion.rollback()
            return jsonify({
                "error": "La versión no existe o no tienes permiso para eliminarla."
            }), 404

        nombre_fisico = version["archivo_guardado"]

        if not nombre_fisico or Path(nombre_fisico).name != nombre_fisico:
            conexion.rollback()
            return jsonify({
                "error": "La ubicación del archivo histórico no es válida."
            }), 500

        directorio_usuario = (
            RUTA_DOCUMENTOS_DOCENTE / str(user_id)
        ).resolve()

        origen = directorio_usuario / nombre_fisico

        if origen.is_symlink():
            conexion.rollback()
            return jsonify({
                "error": "Se encontró un archivo con una ubicación no segura."
            }), 500

        ruta_archivo = origen.resolve(strict=True)

        if (
            ruta_archivo.parent != directorio_usuario
            or not ruta_archivo.is_file()
        ):
            conexion.rollback()
            return jsonify({
                "error": "El archivo histórico no está disponible."
            }), 404

        carpeta_temporal = (
            directorio_usuario / (".papelera-" + uuid.uuid4().hex)
        )
        carpeta_temporal.mkdir(mode=0o700)

        destino = carpeta_temporal / ruta_archivo.name
        ruta_archivo.rename(destino)
        archivos_movidos.append((destino, ruta_archivo))

        cursor = conexion.execute("""
            DELETE FROM teacher_document_versions
            WHERE
                id = ?
                AND document_id = ?
                AND user_id = ?
        """, (version_id, documento_id, user_id))

        if cursor.rowcount != 1:
            raise sqlite3.Error(
                "No se pudo confirmar la eliminación de la versión."
            )

        conexion.commit()

    except sqlite3.Error:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivo()

        app.logger.exception(
            "Error de base de datos al eliminar una versión histórica."
        )
        return jsonify({
            "error": "No fue posible eliminar la versión histórica."
        }), 500

    except (OSError, RuntimeError):
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivo()

        app.logger.exception(
            "Error de almacenamiento al eliminar una versión histórica."
        )
        return jsonify({
            "error": "No fue posible completar la eliminación del archivo histórico."
        }), 500

    except Exception:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivo()

        app.logger.exception(
            "Error inesperado al eliminar una versión histórica."
        )
        return jsonify({
            "error": "Ocurrió un error al eliminar la versión histórica."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()

    # La transacción fue confirmada: eliminar el archivo temporal.
    try:
        for temporal, original in archivos_movidos:
            temporal.unlink(missing_ok=True)

        if carpeta_temporal is not None:
            carpeta_temporal.rmdir()

    except OSError:
        app.logger.exception(
            "La versión fue eliminada, pero quedó una limpieza pendiente "
            "en la papelera privada."
        )

    return jsonify({
        "mensaje": "La versión histórica fue eliminada correctamente.",
        "documento_id": documento_id,
        "version_id": version_id
    }), 200


# Descargar una versión histórica de un documento del docente
@app.route(
    "/api/docente/documentos/<int:documento_id>/versiones/<int:version_id>/descargar",
    methods=["GET"]
)
@requiere_sesion
def descargar_version_documento_docente(documento_id, version_id):
    user_id = session.get("user_id")
    conexion = None

    try:
        conexion = conectar()

        version = conexion.execute("""
            SELECT
                v.archivo_guardado,
                v.nombre_archivo,
                v.tipo_mime
            FROM teacher_document_versions AS v
            INNER JOIN teacher_documents AS d
                ON d.id = v.document_id
            WHERE
                v.id = ?
                AND v.document_id = ?
                AND v.user_id = ?
                AND d.user_id = ?
        """, (
            version_id,
            documento_id,
            user_id,
            user_id
        )).fetchone()

    except sqlite3.Error:
        app.logger.exception(
            "Error al consultar una versión histórica para descarga."
        )
        return jsonify({
            "error": "No fue posible localizar la versión solicitada."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()

    if version is None:
        return jsonify({
            "error": "La versión no existe o no tienes permiso para acceder."
        }), 404

    nombre_fisico = version["archivo_guardado"]

    if Path(nombre_fisico).name != nombre_fisico:
        return jsonify({
            "error": "La ubicación de la versión no es válida."
        }), 404

    try:
        directorio_usuario = (
            RUTA_DOCUMENTOS_DOCENTE / str(user_id)
        ).resolve()

        ruta_archivo = (
            directorio_usuario / nombre_fisico
        ).resolve(strict=True)

        if (
            ruta_archivo.parent != directorio_usuario
            or not ruta_archivo.is_file()
        ):
            return jsonify({
                "error": "El archivo histórico no está disponible."
            }), 404

    except (OSError, RuntimeError):
        return jsonify({
            "error": "El archivo histórico no está disponible."
        }), 404

    return send_file(
        ruta_archivo,
        mimetype=version["tipo_mime"],
        as_attachment=True,
        download_name=version["nombre_archivo"],
        conditional=True,
        max_age=0
    )

@app.route(
    "/api/docente/documentos/<int:documento_id>",
    methods=["PUT"]
)
@requiere_sesion
def actualizar_documento_docente(documento_id):
    user_id = session.get("user_id")
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({"error": "Los datos enviados no son válidos."}), 400

    categorias = {
        "academicos", "formacion", "experiencia", "identificacion",
        "laborales", "reconocimientos", "certificaciones", "complementarios"
    }

    tipos_copia = {
        "original", "copia_simple", "legalizada", "apostillada"
    }

    campos_texto = {
        "categoria": (100, True),
        "tipo_documento": (100, True),
        "nombre_documento": (200, True),
        "entidad_emisora": (200, False),
        "numero_documento": (100, False),
        "tipo_copia": (30, False),
        "observaciones": (2000, False),
        "fecha_emision": (10, False),
        "fecha_vencimiento": (10, False)
    }

    valores = {}

    for campo, (limite, obligatorio) in campos_texto.items():
        valor = datos.get(campo, "")

        if valor is None and not obligatorio:
            valor = ""

        if not isinstance(valor, str):
            return jsonify({
                "error": f"El campo {campo} debe ser texto."
            }), 400

        valor = valor.strip()

        if obligatorio and not valor:
            return jsonify({
                "error": f"El campo {campo} es obligatorio."
            }), 400

        if len(valor) > limite:
            return jsonify({
                "error": f"El campo {campo} supera la longitud permitida."
            }), 400

        valores[campo] = valor or None

    if valores["categoria"] not in categorias:
        return jsonify({"error": "La categoría no es válida."}), 400

    if valores["tipo_copia"] and valores["tipo_copia"] not in tipos_copia:
        return jsonify({"error": "El tipo de copia no es válido."}), 400

    for campo in ("fecha_emision", "fecha_vencimiento"):
        valor = valores[campo]

        if valor is None:
            continue

        try:
            fecha = datetime.strptime(valor, "%Y-%m-%d").date()

            if fecha.isoformat() != valor:
                raise ValueError

            if fecha < date(1900, 1, 1):
                return jsonify({
                    "error": f"La fecha de {campo.replace('_', ' ')} no puede ser anterior al 1900-01-01."
                }), 400

            if campo == "fecha_emision" and fecha > hoy_ve():
                return jsonify({
                    "error": f"La fecha de emisión no puede ser posterior al día actual ({hoy_ve().isoformat()})."
                }), 400

        except ValueError:
            return jsonify({
                "error": "Las fechas deben tener el formato AAAA-MM-DD."
            }), 400

    if (
        valores["fecha_emision"]
        and valores["fecha_vencimiento"]
        and valores["fecha_vencimiento"] < valores["fecha_emision"]
    ):
        return jsonify({
            "error": "El vencimiento no puede ser anterior a la emisión."
        }), 400

    conexion = None

    try:
        conexion = conectar()

        cursor = conexion.execute(
            """
            UPDATE teacher_documents
            SET
                categoria = ?,
                tipo_documento = ?,
                nombre_documento = ?,
                entidad_emisora = ?,
                numero_documento = ?,
                fecha_emision = ?,
                fecha_vencimiento = ?,
                tipo_copia = ?,
                observaciones = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                valores["categoria"],
                valores["tipo_documento"],
                valores["nombre_documento"],
                valores["entidad_emisora"],
                valores["numero_documento"],
                valores["fecha_emision"],
                valores["fecha_vencimiento"],
                valores["tipo_copia"],
                valores["observaciones"],
                documento_id,
                user_id
            )
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró ese documento."
            }), 404

        conexion.commit()

        return jsonify({
            "mensaje": "Documento actualizado correctamente."
        }), 200

    except sqlite3.Error:
        if conexion is not None:
            conexion.rollback()

        app.logger.exception("Error al actualizar documento docente.")

        return jsonify({
            "error": "No fue posible actualizar el documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()


# Eliminar permanentemente un documento y todas sus versiones
@app.route(
    "/api/docente/documentos/<int:documento_id>",
    methods=["DELETE"]
)
@requiere_sesion
def eliminar_documento_docente(documento_id):
    user_id = session.get("user_id")
    conexion = None
    archivos_movidos = []
    carpeta_temporal = None

    def restaurar_archivos():
        for temporal, original in reversed(archivos_movidos):
            try:
                if temporal.exists():
                    temporal.rename(original)
            except OSError:
                app.logger.exception(
                    "No fue posible restaurar un archivo durante la eliminación."
                )

        if carpeta_temporal is not None:
            try:
                carpeta_temporal.rmdir()
            except OSError:
                pass

    try:
        conexion = conectar()
        conexion.execute("BEGIN IMMEDIATE")

        documento = conexion.execute("""
            SELECT archivo_guardado
            FROM teacher_documents
            WHERE id = ? AND user_id = ?
        """, (documento_id, user_id)).fetchone()

        if documento is None:
            conexion.rollback()
            return jsonify({
                "error": "El documento no existe o no tienes permiso para eliminarlo."
            }), 404

        versiones = conexion.execute("""
            SELECT archivo_guardado
            FROM teacher_document_versions
            WHERE document_id = ? AND user_id = ?
        """, (documento_id, user_id)).fetchall()

        nombres = list(dict.fromkeys(
            [documento["archivo_guardado"]]
            + [version["archivo_guardado"] for version in versiones]
        ))

        directorio_usuario = (
            RUTA_DOCUMENTOS_DOCENTE / str(user_id)
        ).resolve()

        rutas_originales = []

        for nombre in nombres:
            if not nombre or Path(nombre).name != nombre:
                conexion.rollback()
                return jsonify({
                    "error": "Se encontró una ubicación de archivo no válida."
                }), 500

            origen = directorio_usuario / nombre

            if origen.is_symlink():
                conexion.rollback()
                return jsonify({
                    "error": "Se encontró un archivo con una ubicación no segura."
                }), 500

            ruta_archivo = origen.resolve(strict=True)

            if (
                ruta_archivo.parent != directorio_usuario
                or not ruta_archivo.is_file()
            ):
                conexion.rollback()
                return jsonify({
                    "error": "Uno de los archivos del documento no está disponible."
                }), 404

            rutas_originales.append(ruta_archivo)

        carpeta_temporal = (
            directorio_usuario / (".papelera-" + uuid.uuid4().hex)
        )
        carpeta_temporal.mkdir(mode=0o700)

        for ruta_original in rutas_originales:
            destino = carpeta_temporal / ruta_original.name
            ruta_original.rename(destino)
            archivos_movidos.append((destino, ruta_original))

        cursor = conexion.execute("""
            DELETE FROM teacher_documents
            WHERE id = ? AND user_id = ?
        """, (documento_id, user_id))

        if cursor.rowcount != 1:
            raise sqlite3.Error(
                "No se pudo confirmar la eliminación del documento."
            )

        conexion.commit()

    except sqlite3.Error:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivos()

        app.logger.exception(
            "Error de base de datos al eliminar un documento docente."
        )
        return jsonify({
            "error": "No fue posible eliminar el documento."
        }), 500

    except (OSError, RuntimeError):
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivos()

        app.logger.exception(
            "Error de almacenamiento al eliminar un documento docente."
        )
        return jsonify({
            "error": "No fue posible completar la eliminación de los archivos."
        }), 500

    except Exception:
        if conexion is not None and conexion.in_transaction:
            conexion.rollback()

        restaurar_archivos()

        app.logger.exception(
            "Error inesperado al eliminar un documento docente."
        )
        return jsonify({
            "error": "Ocurrió un error al eliminar el documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()

    # La transacción ya fue confirmada: ahora se eliminan los archivos temporales.
    try:
        for temporal, original in archivos_movidos:
            temporal.unlink(missing_ok=True)

        if carpeta_temporal is not None:
            carpeta_temporal.rmdir()

    except OSError:
        app.logger.exception(
            "El documento fue eliminado, pero quedó una limpieza pendiente "
            "en la papelera privada."
        )

    return jsonify({
        "mensaje": "El documento y todas sus versiones fueron eliminados.",
        "documento_id": documento_id
    }), 200


# Archivar o restaurar un documento del expediente docente
@app.route(
    "/api/docente/documentos/<int:documento_id>/estado",
    methods=["PATCH"]
)
@requiere_sesion
def cambiar_estado_documento_docente(documento_id):
    user_id = session.get("user_id")
    datos = request.get_json(silent=True)

    if not isinstance(datos, dict):
        return jsonify({"error": "Los datos enviados no son válidos."}), 400

    estado = datos.get("estado")

    if estado not in ("activo", "archivado"):
        return jsonify({
            "error": "El estado debe ser activo o archivado."
        }), 400

    conexion = None

    try:
        conexion = conectar()

        cursor = conexion.execute(
            """
            UPDATE teacher_documents
            SET
                estado = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (estado, documento_id, user_id)
        )

        if cursor.rowcount == 0:
            return jsonify({
                "error": "No se encontró ese documento."
            }), 404

        conexion.commit()

        mensaje = (
            "Documento archivado correctamente."
            if estado == "archivado"
            else "Documento restaurado correctamente."
        )

        return jsonify({"mensaje": mensaje}), 200

    except sqlite3.Error:
        if conexion is not None:
            conexion.rollback()

        app.logger.exception("Error al cambiar estado del documento.")

        return jsonify({
            "error": "No fue posible cambiar el estado del documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()



# Sustituir el archivo vigente y conservar su versión anterior
@app.route(
    "/api/docente/documentos/<int:documento_id>/sustituir",
    methods=["POST"]
)
@requiere_sesion
def sustituir_documento_docente(documento_id):
    user_id = session.get("user_id")
    archivo = request.files.get("archivo")

    if not archivo or not archivo.filename:
        return jsonify({
            "error": "Debes seleccionar el nuevo archivo."
        }), 400

    nombre_archivo = Path(
        archivo.filename.replace("\\", "/")
    ).name.strip()

    nombre_archivo = re.sub(
        r"[\x00-\x1f\x7f]", "", nombre_archivo
    )

    if not nombre_archivo or len(nombre_archivo) > 180:
        return jsonify({
            "error": "El nombre del archivo no es válido."
        }), 400

    extension = Path(nombre_archivo).suffix.lower()

    if extension not in EXTENSIONES_DOCUMENTOS_PERMITIDAS:
        return jsonify({
            "error": "Formato de archivo no permitido."
        }), 400

    try:
        archivo.stream.seek(0, 2)
        tamano_bytes = archivo.stream.tell()
        archivo.stream.seek(0)
    except (AttributeError, OSError):
        return jsonify({
            "error": "No se pudo leer el archivo."
        }), 400

    if tamano_bytes <= 0:
        return jsonify({"error": "El archivo está vacío."}), 400

    if tamano_bytes > 10 * 1024 * 1024:
        return jsonify({
            "error": "El archivo supera el límite de 10 MB."
        }), 413

    tipo_mime = validar_firma_documento(archivo)

    if tipo_mime is None:
        return jsonify({
            "error": "El contenido del archivo no coincide con su formato."
        }), 400

    motivo = request.form.get("motivo_sustitucion", "").strip()

    if len(motivo) > 500:
        return jsonify({
            "error": "El motivo de sustitución supera 500 caracteres."
        }), 400

    directorio_usuario = RUTA_DOCUMENTOS_DOCENTE / str(user_id)

    archivo_guardado = f"{uuid.uuid4().hex}{extension}"
    ruta_nueva = directorio_usuario / archivo_guardado

    conexion = None
    archivo_nuevo_guardado = False

    try:
        directorio_usuario.mkdir(parents=True, exist_ok=True)

        conexion = conectar()
        conexion.execute("BEGIN IMMEDIATE")

        documento = conexion.execute(
            """
            SELECT *
            FROM teacher_documents
            WHERE id = ? AND user_id = ?
            """,
            (documento_id, user_id)
        ).fetchone()

        if documento is None:
            return jsonify({
                "error": "No se encontró ese documento."
            }), 404

        nombre_anterior = documento["archivo_guardado"]

        if (
            not nombre_anterior
            or Path(nombre_anterior).name != nombre_anterior
        ):
            return jsonify({
                "error": "La ubicación del documento anterior no es válida."
            }), 409

        ruta_anterior = (
            directorio_usuario / nombre_anterior
        ).resolve()

        if (
            ruta_anterior.parent != directorio_usuario.resolve()
            or not ruta_anterior.is_file()
        ):
            return jsonify({
                "error": "No se encontró el archivo vigente. No se realizó la sustitución."
            }), 409

        version = conexion.execute(
            """
            SELECT COALESCE(MAX(version_number), 0) + 1
            FROM teacher_document_versions
            WHERE document_id = ? AND user_id = ?
            """,
            (documento_id, user_id)
        ).fetchone()[0]

        archivo.stream.seek(0)
        archivo.save(ruta_nueva)
        archivo_nuevo_guardado = True

        conexion.execute(
            """
            INSERT INTO teacher_document_versions (
                document_id,
                user_id,
                version_number,
                categoria,
                tipo_documento,
                nombre_documento,
                entidad_emisora,
                numero_documento,
                fecha_emision,
                fecha_vencimiento,
                tipo_copia,
                observaciones,
                nombre_archivo,
                archivo_guardado,
                ruta_archivo,
                tipo_mime,
                tamano_bytes,
                motivo_sustitucion
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                documento_id,
                user_id,
                version,
                documento["categoria"],
                documento["tipo_documento"],
                documento["nombre_documento"],
                documento["entidad_emisora"],
                documento["numero_documento"],
                documento["fecha_emision"],
                documento["fecha_vencimiento"],
                documento["tipo_copia"],
                documento["observaciones"],
                documento["nombre_archivo"],
                documento["archivo_guardado"],
                str(ruta_anterior),
                documento["tipo_mime"],
                documento["tamano_bytes"],
                motivo or None
            )
        )

        conexion.execute(
            """
            UPDATE teacher_documents
            SET
                nombre_archivo = ?,
                archivo_guardado = ?,
                ruta_archivo = ?,
                tipo_mime = ?,
                tamano_bytes = ?,
                actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (
                nombre_archivo,
                archivo_guardado,
                str(ruta_nueva),
                tipo_mime,
                tamano_bytes,
                documento_id,
                user_id
            )
        )

        conexion.commit()

        return jsonify({
            "mensaje": "Documento sustituido correctamente.",
            "version_anterior_guardada": version,
            "nombre_archivo": nombre_archivo
        }), 200

    except (sqlite3.Error, OSError):
        if conexion is not None:
            conexion.rollback()

        if archivo_nuevo_guardado:
            try:
                ruta_nueva.unlink(missing_ok=True)
            except OSError:
                app.logger.exception(
                    "No se pudo limpiar el archivo de una sustitución fallida."
                )

        app.logger.exception(
            "Error al sustituir documento docente."
        )

        return jsonify({
            "error": "No fue posible sustituir el documento."
        }), 500

    finally:
        if conexion is not None:
            conexion.close()


if __name__ == "__main__":
    app.run(
        host=os.environ.get("EVALUACDR_HOST", "127.0.0.1"),
        port=int(os.environ.get("EVALUACDR_PORT", "5000")),
        debug=os.environ.get("EVALUACDR_DEBUG", "0") == "1"
    )
