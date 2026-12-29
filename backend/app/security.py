"""Servicios compartidos de seguridad, autorización y auditoría para blueprints."""

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import g, jsonify, request, session

from db import conectar
from domain_rules import sanitizar_para_auditoria


def obtener_o_crear_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def hash_identificador(texto):
    limpio = (texto or "").strip().casefold()
    return hashlib.sha256(limpio.encode("utf-8")).hexdigest()


def registrar_login_attempt(identificador, exito, ip_origen=None):
    conexion = conectar()
    try:
        conexion.execute(
            """
            INSERT INTO login_attempts (identificador_hash, ip_origen, exito)
            VALUES (?, ?, ?)
            """,
            (hash_identificador(identificador), ip_origen, 1 if exito else 0),
        )
        conexion.commit()
    finally:
        conexion.close()


def login_bloqueado_por_intentos(identificador, max_fallos=5, ventana_minutos=15):
    """Bloquea temporalmente tras N intentos fallidos recientes."""
    conexion = conectar()
    try:
        fila = conexion.execute(
            """
            SELECT COUNT(*) AS fallos
            FROM login_attempts
            WHERE identificador_hash = ?
              AND exito = 0
              AND creado_en >= datetime('now', ?)
            """,
            (hash_identificador(identificador), f"-{int(ventana_minutos)} minutes"),
        ).fetchone()
        return (fila["fallos"] if fila else 0) >= max_fallos
    finally:
        conexion.close()


def registrar_auditoria(
    conexion,
    actor_user_id,
    modulo,
    accion,
    entidad,
    entidad_id=None,
    institucion_id=None,
    valor_anterior=None,
    valor_nuevo=None,
    motivo=None,
):
    """Inserta un evento inmutable en audit_logs sanitizando claves sensibles."""
    va = json.dumps(sanitizar_para_auditoria(valor_anterior), ensure_ascii=False) if valor_anterior is not None else None
    vn = json.dumps(sanitizar_para_auditoria(valor_nuevo), ensure_ascii=False) if valor_nuevo is not None else None
    conexion.execute(
        """
        INSERT INTO audit_logs (
            actor_user_id, institucion_id, modulo, accion,
            entidad, entidad_id, valor_anterior_json, valor_nuevo_json, motivo
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            actor_user_id,
            institucion_id,
            modulo,
            accion,
            entidad,
            str(entidad_id) if entidad_id is not None else None,
            va,
            vn,
            motivo,
        ),
    )


def usuario_activo_en_db(conexion, user_id):
    if not user_id:
        return False
    fila = conexion.execute(
        "SELECT 1 FROM users WHERE id = ? AND estado = 'activo' LIMIT 1",
        (user_id,),
    ).fetchone()
    return fila is not None


def obtener_membresia(conexion, institucion_id, user_id):
    return conexion.execute(
        """
        SELECT
            im.id AS membership_id,
            im.rol,
            im.estado,
            i.id AS institucion_id,
            i.nombre AS institucion_nombre,
            i.codigo AS institucion_codigo,
            i.pais,
            i.estado AS institucion_estado,
            i.municipio AS institucion_municipio,
            i.niveles
        FROM institution_members im
        INNER JOIN instituciones i ON i.id = im.institucion_id
        WHERE im.institucion_id = ?
          AND im.user_id = ?
          AND im.estado = 'activo'
        """,
        (institucion_id, user_id),
    ).fetchone()


def tiene_rol_plataforma(conexion, user_id, roles):
    if not roles:
        return False
    roles_consulta = tuple(roles) if "superadmin" in roles else (*roles, "superadmin")
    marcadores = ",".join("?" for _ in roles_consulta)
    fila = conexion.execute(
        f"""
        SELECT 1
        FROM platform_admins pa
        INNER JOIN users u ON u.id = pa.user_id
        WHERE pa.user_id = ?
          AND u.estado = 'activo'
          AND pa.estado = 'activo'
          AND pa.rol IN ({marcadores})
        LIMIT 1
        """,
        (user_id, *roles_consulta),
    ).fetchone()
    return fila is not None


def docente_autorizado_en_grupo(conexion, user_id, institucion_id, group_id, curriculum_area_id=None):
    """True si el usuario es admin institucional, docente guía, titular asignado o suplente activo."""
    miembro = obtener_membresia(conexion, institucion_id, user_id)
    if not miembro:
        return False, None
    if miembro["rol"] == "administrador":
        return True, "administrador"

    grupo = conexion.execute(
        "SELECT docente_guia_user_id FROM academic_groups WHERE id = ? AND institucion_id = ?",
        (group_id, institucion_id),
    ).fetchone()
    if grupo and grupo["docente_guia_user_id"] == user_id:
        return True, "docente_guia"

    if curriculum_area_id is not None:
        asig = conexion.execute(
            """
            SELECT 1 FROM teacher_assignments
            WHERE institucion_id = ? AND group_id = ? AND curriculum_area_id = ?
              AND docente_user_id = ? AND estado = 'activa'
            LIMIT 1
            """,
            (institucion_id, group_id, curriculum_area_id, user_id),
        ).fetchone()
        if asig:
            return True, "titular"

        sup = conexion.execute(
            """
            SELECT 1
            FROM teacher_substitutions ts
            INNER JOIN teacher_assignments ta ON ta.id = ts.assignment_id
            WHERE ts.institucion_id = ? AND ta.group_id = ? AND ta.curriculum_area_id = ?
              AND ts.suplente_user_id = ? AND ts.estado = 'activa'
            LIMIT 1
            """,
            (institucion_id, group_id, curriculum_area_id, user_id),
        ).fetchone()
        if sup:
            return True, "suplente"
    else:
        asig = conexion.execute(
            """
            SELECT 1 FROM teacher_assignments
            WHERE institucion_id = ? AND group_id = ?
              AND docente_user_id = ? AND estado = 'activa'
            LIMIT 1
            """,
            (institucion_id, group_id, user_id),
        ).fetchone()
        if asig:
            return True, "titular"

        sup = conexion.execute(
            """
            SELECT 1
            FROM teacher_substitutions ts
            INNER JOIN teacher_assignments ta ON ta.id = ts.assignment_id
            WHERE ts.institucion_id = ? AND ta.group_id = ?
              AND ts.suplente_user_id = ? AND ts.estado = 'activa'
            LIMIT 1
            """,
            (institucion_id, group_id, user_id),
        ).fetchone()
        if sup:
            return True, "suplente"

    return False, None


def bp_requiere_sesion(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            return jsonify({"error": "Debes iniciar sesión para continuar."}), 401
        conexion = conectar()
        try:
            if not usuario_activo_en_db(conexion, user_id):
                session.clear()
                return jsonify({"error": "La sesión no es válida o la cuenta está suspendida."}), 401
        finally:
            conexion.close()
        return fn(*args, **kwargs)
    return wrapper


def bp_requiere_plataforma(*roles):
    def decorador(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user_id = session.get("user_id")
            if not user_id:
                return jsonify({"error": "Debes iniciar sesión."}), 401
            conexion = conectar()
            try:
                if not tiene_rol_plataforma(conexion, user_id, roles):
                    return jsonify({"error": "No tienes permisos de plataforma para esta operación."}), 403
            finally:
                conexion.close()
            return fn(*args, **kwargs)
        return wrapper
    return decorador


def extraer_bearer_token():
    auth = request.headers.get("Authorization", "").strip()
    if auth.lower().startswith("bearer "):
        tok = auth[7:].strip()
        if tok:
            return tok
    return None


def crear_api_session(conexion, user_id, origen="app", dias=30):
    """Emite un token Bearer opaco respaldado en SQLite (solo se guarda su hash SHA-256)."""
    token_plano = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token_plano.encode("utf-8")).hexdigest()
    expira = (datetime.now(timezone.utc) + timedelta(days=int(dias))).strftime("%Y-%m-%d %H:%M:%S")
    conexion.execute(
        """
        INSERT INTO api_sessions (token_hash, user_id, origen, expira_en)
        VALUES (?, ?, ?, ?)
        """,
        (token_hash, user_id, origen, expira),
    )
    return token_plano


def resolver_usuario_por_bearer(token_plano):
    if not token_plano:
        return None
    token_hash = hashlib.sha256(token_plano.encode("utf-8")).hexdigest()
    conexion = conectar()
    try:
        fila = conexion.execute(
            """
            SELECT s.user_id
            FROM api_sessions s
            INNER JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
              AND s.revocado_en IS NULL
              AND s.expira_en >= datetime('now')
              AND u.estado = 'activo'
            LIMIT 1
            """,
            (token_hash,),
        ).fetchone()
        return fila["user_id"] if fila else None
    finally:
        conexion.close()


def revocar_api_session(token_plano):
    if not token_plano:
        return
    token_hash = hashlib.sha256(token_plano.encode("utf-8")).hexdigest()
    conexion = conectar()
    try:
        conexion.execute(
            "UPDATE api_sessions SET revocado_en = CURRENT_TIMESTAMP WHERE token_hash = ? AND revocado_en IS NULL",
            (token_hash,),
        )
        conexion.commit()
    finally:
        conexion.close()


def buscar_usuario_por_identificador(conexion, identificador):
    """Busca por correo o cédula aceptando variantes con/sin guion o prefijo V-/E-."""
    limpio = (identificador or "").strip()
    if not limpio:
        return None
    fila = conexion.execute(
        """
        SELECT
            u.id, u.email, u.password_hash, u.estado,
            p.cedula, p.nombres, p.apellidos
        FROM users u
        INNER JOIN user_profiles p ON p.user_id = u.id
        WHERE u.email = ? COLLATE NOCASE
           OR p.cedula = ? COLLATE NOCASE
        LIMIT 1
        """,
        (limpio, limpio),
    ).fetchone()
    if fila is not None:
        return fila

    compacto = limpio.upper().replace("-", "").replace(" ", "")
    if re.fullmatch(r"\d{5,12}", compacto):
        candidatos = (f"V-{compacto}", f"V{compacto}", f"E-{compacto}", f"E{compacto}", compacto)
    elif re.fullmatch(r"[VE]\d{5,12}", compacto):
        candidatos = (f"{compacto[0]}-{compacto[1:]}", compacto)
    else:
        return None

    marcadores = ",".join("?" for _ in candidatos)
    filas = conexion.execute(
        f"""
        SELECT
            u.id, u.email, u.password_hash, u.estado,
            p.cedula, p.nombres, p.apellidos
        FROM users u
        INNER JOIN user_profiles p ON p.user_id = u.id
        WHERE UPPER(p.cedula) IN ({marcadores})
        LIMIT 2
        """,
        candidatos,
    ).fetchall()
    return filas[0] if len(filas) == 1 else None


def validar_csrf_si_aplica():
    """Exige X-CSRF-Token en métodos mutadores para sesiones de navegador con token emitido."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if g.get("auth_via_bearer"):
        return None
    if request.path in (
        "/api/login",
        "/api/registro",
        "/api/logout",
        "/api/recuperar-clave",
        "/api/restablecer-clave",
        "/api/setup/propietario",
    ):
        return None
    token_sesion = session.get("csrf_token")
    if not token_sesion:
        return None
    token_cabecera = request.headers.get("X-CSRF-Token", "")
    if not token_cabecera or not secrets.compare_digest(token_cabecera, token_sesion):
        return jsonify({"error": "Token de seguridad CSRF inválido o ausente."}), 403
    return None
