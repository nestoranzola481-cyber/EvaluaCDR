"""Módulo Centro de Recursos Profesor Gil Pereira (Biblioteca) y Directorio de Enlaces Oficiales."""

import io
import sqlite3
import uuid
from pathlib import Path
from flask import Blueprint, jsonify, request, send_file, session

import storage_service
from db import conectar
from domain_rules import hoy_ve, validar_fecha_iso
from security import (
    bp_requiere_plataforma,
    bp_requiere_sesion,
    registrar_auditoria,
    tiene_rol_plataforma,
)

bp = Blueprint("recursos", __name__)

ORGANISMOS_VALIDOS = (
    "MPPE",
    "ZONA_CDCE",
    "MPPPST",
    "UNEM",
    "UPEL",
    "GACETA_LEGAL",
    "OTRO",
)

SUBCATEGORIAS_LEGALES = (
    "Ley Orgánica de Educación (2009)",
    "Reglamento General de la LOE",
    "Ley Orgánica de Procedimientos Administrativos (LOPA)",
    "Ley Orgánica de los Consejos Comunales",
    "Constitución de la República Bolivariana de Venezuela (CRBV)",
    "LOPNNA",
    "Normativa y ordenanzas municipales",
    "Resoluciones y corresponsabilidad institucional",
    "Educación Integral de la Sexualidad (EIS)",
    "Otra normativa",
)

MAX_RECURSO_BYTES = 20 * 1024 * 1024

# Catálogo base verificado: 7 PDFs reales verificados (%PDF-) + 4 enlaces oficiales de referencia
# para textos cuyo servidor PDF bloquea descarga automatizada (403/HTML).
SEMILLA_MARCO_LEGAL = [
    {
        "archivo": "loe_2009_go_5929.pdf",
        "subcategoria": "Ley Orgánica de Educación (2009)",
        "titulo": "Ley Orgánica de Educación (2009) — G.O. N° 5.929 Ext.",
        "descripcion": "Texto íntegro de la Ley Orgánica de Educación de la República Bolivariana de Venezuela (15 de agosto de 2009).",
        "fuente_oficial": "Gaceta Oficial N° 5.929 Extraordinario (UNESCO SITEAL)",
        "version_etiqueta": "2009",
    },
    {
        "archivo": "reglamento_loe_reforma_go_5662.pdf",
        "subcategoria": "Reglamento General de la LOE",
        "titulo": "Reforma Parcial del Reglamento General de la LOE — G.O. N° 5.662 Ext.",
        "descripcion": "Decreto N° 2.585 (24 de septiembre de 2003), vigente en todo lo que no contradiga la LOE 2009.",
        "fuente_oficial": "Gaceta Oficial N° 5.662 Extraordinario (24/09/2003)",
        "version_etiqueta": "2003",
    },
    {
        "archivo": "consejos_comunales_cgr.pdf",
        "subcategoria": "Ley Orgánica de los Consejos Comunales",
        "titulo": "Ley Orgánica de los Consejos Comunales — G.O. N° 39.335",
        "descripcion": "Organización, conformación y funcionamiento de los consejos comunales y participación comunitaria.",
        "fuente_oficial": "Contraloría General de la República (G.O. N° 39.335, 28/12/2009)",
        "version_etiqueta": "2009",
    },
    {
        "archivo": "crbv_1999_es_fao.pdf",
        "subcategoria": "Constitución de la República Bolivariana de Venezuela (CRBV)",
        "titulo": "Constitución de la República Bolivariana de Venezuela (CRBV)",
        "descripcion": "Carta Magna de 1999 (G.O. N° 36.860) con referencia constitucional en materia educativa y derechos fundamentales.",
        "fuente_oficial": "Gaceta Oficial N° 36.860 / Enmienda N° 1 G.O. N° 5.908 Ext. (FAOLEX)",
        "version_etiqueta": "1999-2009",
    },
    {
        "archivo": "loppm_2010_go_6015.pdf",
        "subcategoria": "Normativa y ordenanzas municipales",
        "titulo": "Ley Orgánica del Poder Público Municipal (LOPPM) — G.O. N° 6.015 Ext.",
        "descripcion": "Marco legal nacional de los municipios; cada ordenanza municipal específica depende de la alcaldía correspondiente.",
        "fuente_oficial": "Contraloría del Estado Monagas (G.O. N° 6.015 Ext., 28/12/2010)",
        "version_etiqueta": "2010",
    },
    {
        "archivo": "resolucion_058_go_40029.pdf",
        "subcategoria": "Resoluciones y corresponsabilidad institucional",
        "titulo": "Resolución DM/N° 058 — Consejos Educativos (Padres, Representantes y Comunidad)",
        "descripcion": "Normativa y procedimiento para conformar y operar los Consejos Educativos y la corresponsabilidad institucional en Educación Básica.",
        "fuente_oficial": "MPPE — Gaceta Oficial N° 40.029 (16/10/2012) · Civilis DD.HH.",
        "version_etiqueta": "2012",
    },
    {
        "archivo": "convencion_derechos_ninez_unicef.pdf",
        "subcategoria": "LOPNNA",
        "titulo": "Convención sobre los Derechos de la Niñez (Base Doctrinal de la LOPNNA)",
        "descripcion": "Instrumento internacional base de la doctrina de protección integral consagrada en la LOPNNA.",
        "fuente_oficial": "UNICEF Venezuela",
        "version_etiqueta": "Referencia",
    },
    {
        "enlace": "https://www.oas.org/dil/esp/Ley_Organica_de_Procedimientos_Administrativos_Venezuela.pdf",
        "subcategoria": "Ley Orgánica de Procedimientos Administrativos (LOPA)",
        "titulo": "Ley Orgánica de Procedimientos Administrativos (LOPA) — G.O. N° 2.818 Ext.",
        "descripcion": "Actos administrativos, expedientes, plazos y recursos en la Administración Pública (enlace oficial directo al PDF).",
        "fuente_oficial": "Gaceta Oficial N° 2.818 Extraordinario (01/07/1981) · Repositorio OEA",
        "version_etiqueta": "1981",
    },
    {
        "enlace": "https://www.refworld.org.es/pdfref/14180.pdf",
        "subcategoria": "LOPNNA",
        "titulo": "LOPNNA — Ley Orgánica para la Protección de Niños, Niñas y Adolescentes",
        "descripcion": "Texto de referencia en PDF (G.O. N° 5.859 Ext. de 2007; reforma parcial posterior en G.O. N° 6.185 Ext. de 2015).",
        "fuente_oficial": "Gaceta Oficial N° 5.859 Extraordinario (10/12/2007) · Refworld ACNUR",
        "version_etiqueta": "2007",
    },
    {
        "enlace": "https://venezuela.justia.com/federales/reglamentos/reglamento-general-de-la-ley-organica-de-educacion/",
        "subcategoria": "Reglamento General de la LOE",
        "titulo": "Reglamento General de la LOE (Texto base Decreto N° 313, G.O. N° 36.787)",
        "descripcion": "Consulta estructurada por títulos y artículos del reglamento base de 1999 (complementa la reforma parcial de 2003).",
        "fuente_oficial": "Gaceta Oficial N° 36.787 (15/09/1999) · Justia Venezuela",
        "version_etiqueta": "1999",
    },
    {
        "enlace": "https://www.cenamec.gob.ve/seccion/investigacion-y-formacion/sexualidad",
        "subcategoria": "Educación Integral de la Sexualidad (EIS)",
        "titulo": "Educación Integral de la Sexualidad (EIS) — Ref. Resolución N° DM-0004 (G.O. N° 42.063)",
        "descripcion": "Orientaciones oficiales sobre Educación Integral de la Sexualidad en Educación Básica vinculadas a la Resolución DM-0004 (05/02/2021) y plan PRETA.",
        "fuente_oficial": "MPPE / CENAMEC · Gaceta Oficial N° 42.063 (05/02/2021)",
        "version_etiqueta": "2021",
    },
]


def _dir_semilla_pdfs():
    return Path(__file__).resolve().parents[3] / "catalogs" / "marco_legal_pdfs"


def _registrar_evento_recurso(conexion, resource_id, actor_id, accion, detalle=None):
    conexion.execute(
        """
        INSERT INTO resource_events (resource_id, actor_user_id, accion, detalle)
        VALUES (?, ?, ?, ?)
        """,
        (resource_id, actor_id, accion, detalle),
    )


def _validar_url_https(url):
    u = (url or "").strip()
    return u.startswith("https://") or u.startswith("http://")


def _validar_fecha_verificacion(valor):
    if valor in (None, ""):
        return None
    return validar_fecha_iso(str(valor), "fecha de verificación", permitir_futura=False)


def _actor_semilla_id(conexion):
    fila = conexion.execute(
        """
        SELECT pa.user_id
        FROM platform_admins pa
        INNER JOIN users u ON u.id = pa.user_id
        WHERE pa.rol = 'superadmin' AND pa.estado = 'activo' AND u.estado = 'activo'
        ORDER BY pa.id ASC LIMIT 1
        """
    ).fetchone()
    if fila:
        return fila["user_id"]
    usr = conexion.execute("SELECT id FROM users ORDER BY id ASC LIMIT 1").fetchone()
    return usr["id"] if usr else None


def asegurar_marco_legal_sembrado(conexion, actor_id=None):
    """Carga idempotentemente los PDFs reales y enlaces verificados del Marco Legal.

    No vuelve a insertar un título si ya existió (incluso si el superadmin lo eliminó después).
    """
    uid = actor_id or _actor_semilla_id(conexion)
    if not uid:
        return 0
    cat = conexion.execute(
        "SELECT id FROM resource_categories WHERE slug = 'marco-legal' LIMIT 1"
    ).fetchone()
    if not cat:
        return 0

    carpeta_pdf = _dir_semilla_pdfs()
    creados = 0
    for item in SEMILLA_MARCO_LEGAL:
        existe = conexion.execute(
            "SELECT 1 FROM resources WHERE titulo = ? LIMIT 1",
            (item["titulo"],),
        ).fetchone()
        if existe:
            continue

        if "archivo" in item:
            ruta = carpeta_pdf / item["archivo"]
            if not ruta.is_file():
                continue
            data = ruta.read_bytes()
            if not data.startswith(b"%PDF-"):
                continue
            clave = f"seed_{item['archivo']}"
            guardado = storage_service.guardar_bytes("recursos", clave, data, "application/pdf")
            cur = conexion.execute(
                """
                INSERT INTO resources (
                    category_id, subcategoria, titulo, descripcion, tipo_recurso,
                    fuente_oficial, enlace_externo, storage_provider, storage_key,
                    nombre_archivo, tipo_mime, tamano_bytes, sha256,
                    version_etiqueta, licencia, estado, propuesto_por,
                    revisado_por, revisado_en
                )
                VALUES (?, ?, ?, ?, 'archivo_pdf', ?, NULL, ?, ?, ?, 'application/pdf', ?, ?, ?, 'Normativa pública de referencia', 'aprobado', ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    cat["id"], item["subcategoria"], item["titulo"], item["descripcion"],
                    item["fuente_oficial"], guardado["storage_provider"], guardado["storage_key"],
                    item["archivo"], guardado["tamano_bytes"], guardado["sha256"],
                    item.get("version_etiqueta"), uid, uid,
                ),
            )
            _registrar_evento_recurso(conexion, cur.lastrowid, uid, "semilla_oficial", item["archivo"])
            creados += 1
        elif "enlace" in item:
            cur = conexion.execute(
                """
                INSERT INTO resources (
                    category_id, subcategoria, titulo, descripcion, tipo_recurso,
                    fuente_oficial, enlace_externo, storage_provider, storage_key,
                    nombre_archivo, tipo_mime, tamano_bytes, sha256,
                    version_etiqueta, licencia, estado, propuesto_por,
                    revisado_por, revisado_en
                )
                VALUES (?, ?, ?, ?, 'enlace_externo', ?, ?, 'local', NULL, NULL, NULL, 0, NULL, ?, 'Referencia oficial externa', 'aprobado', ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    cat["id"], item["subcategoria"], item["titulo"], item["descripcion"],
                    item["fuente_oficial"], item["enlace"], item.get("version_etiqueta"),
                    uid, uid,
                ),
            )
            _registrar_evento_recurso(conexion, cur.lastrowid, uid, "semilla_enlace", item["enlace"])
            creados += 1

    if creados:
        conexion.commit()
    return creados


# ============================================================
# ENLACES OFICIALES (MPPE, IPASME, MPPPST, MIRANDA, PATRIA, UNEM, UPEL...)
# ============================================================

@bp.route("/api/enlaces-oficiales", methods=["GET"])
@bp_requiere_sesion
def listar_enlaces_oficiales():
    organismo = (request.args.get("organismo") or "").strip().upper()
    incluir_archivados = request.args.get("incluir_archivados") == "1"
    solo_archivados = request.args.get("estado") == "archivado"
    conexion = conectar()
    try:
        es_super = tiene_rol_plataforma(conexion, session.get("user_id"), ("superadmin",))
        filtros = []
        params = []
        if es_super and solo_archivados:
            filtros.append("estado = 'archivado'")
        elif not (es_super and incluir_archivados):
            filtros.append("estado = 'activo'")
        if organismo and organismo in ORGANISMOS_VALIDOS:
            filtros.append("organismo = ?")
            params.append(organismo)
        where = f"WHERE {' AND '.join(filtros)}" if filtros else ""
        filas = conexion.execute(
            f"""
            SELECT id, titulo, organismo, url, descripcion, fecha_verificacion, orden, estado, creado_en
            FROM official_links
            {where}
            ORDER BY orden ASC, organismo ASC, titulo ASC
            """,
            params,
        ).fetchall()
        total_arch = 0
        if es_super:
            total_arch = conexion.execute(
                "SELECT COUNT(*) AS total FROM official_links WHERE estado = 'archivado'"
            ).fetchone()["total"]
        return jsonify({
            "enlaces": [dict(f) for f in filas],
            "organismos": list(ORGANISMOS_VALIDOS),
            "total_archivados": total_arch,
            "hoy_ve": hoy_ve().isoformat(),
        }), 200
    finally:
        conexion.close()


@bp.route("/api/plataforma/enlaces-oficiales", methods=["POST"])
@bp_requiere_plataforma("superadmin")
def crear_enlace_oficial():
    datos = request.get_json(silent=True) or {}
    titulo = str(datos.get("titulo", "")).strip()
    organismo = str(datos.get("organismo", "OTRO")).strip().upper()
    url = str(datos.get("url", "")).strip()
    descripcion = str(datos.get("descripcion", "")).strip() or None
    orden = int(datos.get("orden", 50) or 50)

    try:
        fecha_verif = _validar_fecha_verificacion(str(datos.get("fecha_verificacion", "")).strip() or None)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    if not titulo or len(titulo) > 160:
        return jsonify({"error": "El título es obligatorio (máx. 160 caracteres)."}), 400
    if organismo not in ORGANISMOS_VALIDOS:
        return jsonify({"error": "Organismo no válido."}), 400
    if not _validar_url_https(url):
        return jsonify({"error": "La URL debe comenzar con https:// o http://."}), 400

    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        existente = conexion.execute(
            "SELECT id, estado FROM official_links WHERE url = ? COLLATE NOCASE",
            (url,),
        ).fetchone()
        if existente:
            if existente["estado"] == "archivado":
                return jsonify({
                    "error": "Esa URL ya existe en la pestaña Archivados. Puedes recuperarla, editarla o eliminarla definitivamente allí."
                }), 409
            return jsonify({"error": "Esa URL ya está activa en el directorio oficial."}), 409

        cur = conexion.execute(
            """
            INSERT INTO official_links (
                titulo, organismo, url, descripcion, fecha_verificacion, orden, estado, creado_por
            )
            VALUES (?, ?, ?, ?, ?, ?, 'activo', ?)
            """,
            (titulo, organismo, url, descripcion, fecha_verif, orden, actor_id),
        )
        link_id = cur.lastrowid
        registrar_auditoria(
            conexion, actor_id, "enlaces_oficiales", "crear_enlace",
            "official_links", link_id,
            valor_nuevo={"titulo": titulo, "organismo": organismo, "url": url, "fecha_verificacion": fecha_verif},
        )
        conexion.commit()
        return jsonify({"mensaje": "Enlace oficial agregado.", "id": link_id}), 201
    except sqlite3.IntegrityError:
        conexion.rollback()
        return jsonify({"error": "Esa URL ya existe en el directorio oficial."}), 409
    finally:
        conexion.close()


@bp.route("/api/plataforma/enlaces-oficiales/<int:link_id>", methods=["PUT", "DELETE"])
@bp_requiere_plataforma("superadmin")
def gestionar_enlace_oficial(link_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        actual = conexion.execute("SELECT * FROM official_links WHERE id = ?", (link_id,)).fetchone()
        if not actual:
            return jsonify({"error": "Enlace no encontrado."}), 404

        if request.method == "DELETE":
            permanente = request.args.get("permanente") == "1"
            if permanente:
                conexion.execute("DELETE FROM official_links WHERE id = ?", (link_id,))
                registrar_auditoria(
                    conexion, actor_id, "enlaces_oficiales", "eliminar_enlace_permanente",
                    "official_links", link_id,
                    valor_anterior={"titulo": actual["titulo"], "url": actual["url"], "estado": actual["estado"]},
                )
                conexion.commit()
                return jsonify({"mensaje": "Enlace eliminado definitivamente. Ya puedes volver a registrarlo si lo deseas."}), 200

            conexion.execute(
                "UPDATE official_links SET estado = 'archivado', actualizado_en = CURRENT_TIMESTAMP WHERE id = ?",
                (link_id,),
            )
            registrar_auditoria(
                conexion, actor_id, "enlaces_oficiales", "archivar_enlace",
                "official_links", link_id,
                valor_anterior={"estado": actual["estado"]},
                valor_nuevo={"estado": "archivado"},
            )
            conexion.commit()
            return jsonify({"mensaje": "Enlace movido a la pestaña Archivados."}), 200

        datos = request.get_json(silent=True) or {}
        titulo = str(datos.get("titulo", actual["titulo"])).strip()
        organismo = str(datos.get("organismo", actual["organismo"])).strip().upper()
        url = str(datos.get("url", actual["url"])).strip()
        descripcion = str(datos.get("descripcion", actual["descripcion"] or "")).strip() or None
        raw_fv = datos.get("fecha_verificacion", actual["fecha_verificacion"])
        try:
            fecha_verif = _validar_fecha_verificacion(str(raw_fv).strip() if raw_fv not in (None, "") else None)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        estado = str(datos.get("estado", actual["estado"])).strip()

        if not titulo or organismo not in ORGANISMOS_VALIDOS or not _validar_url_https(url):
            return jsonify({"error": "Revisa título, organismo y URL (https:// o http://)."}), 400
        if estado not in ("activo", "archivado"):
            return jsonify({"error": "Estado inválido."}), 400

        duplicado = conexion.execute(
            "SELECT id FROM official_links WHERE url = ? COLLATE NOCASE AND id != ?",
            (url, link_id),
        ).fetchone()
        if duplicado:
            return jsonify({"error": "Ya existe otro enlace registrado con esa misma URL."}), 409

        conexion.execute(
            """
            UPDATE official_links
            SET titulo = ?, organismo = ?, url = ?, descripcion = ?,
                fecha_verificacion = ?, estado = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (titulo, organismo, url, descripcion, fecha_verif, estado, link_id),
        )
        accion = "recuperar_enlace" if actual["estado"] == "archivado" and estado == "activo" else "editar_enlace"
        registrar_auditoria(
            conexion, actor_id, "enlaces_oficiales", accion,
            "official_links", link_id,
            valor_nuevo={"titulo": titulo, "organismo": organismo, "url": url, "estado": estado, "fecha_verificacion": fecha_verif},
        )
        conexion.commit()
        msg = "Enlace recuperado y visible nuevamente." if accion == "recuperar_enlace" else "Enlace actualizado correctamente."
        return jsonify({"mensaje": msg}), 200
    finally:
        conexion.close()


# ============================================================
# CENTRO DE RECURSOS PROFESOR GIL PEREIRA / BIBLIOTECA
# ============================================================

@bp.route("/api/recursos/categorias", methods=["GET"])
@bp_requiere_sesion
def listar_categorias_recursos():
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        asegurar_marco_legal_sembrado(conexion)
        es_super = tiene_rol_plataforma(conexion, user_id, ("superadmin",))
        filas = conexion.execute(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM resources r WHERE r.category_id = c.id AND r.estado = 'aprobado' AND r.eliminado_en IS NULL) AS total_aprobados,
                   (SELECT COUNT(*) FROM resources r WHERE r.category_id = c.id AND r.estado = 'pendiente_revision' AND r.eliminado_en IS NULL) AS total_pendientes,
                   (SELECT COUNT(*) FROM resources r WHERE r.category_id = c.id AND r.estado = 'archivado' AND r.eliminado_en IS NULL) AS total_archivados
            FROM resource_categories c
            WHERE c.activa = 1
            ORDER BY c.orden ASC, c.id ASC
            """
        ).fetchall()
        categorias = []
        for f in filas:
            item = dict(f)
            if not es_super:
                item["total_pendientes"] = 0
                item["total_archivados"] = 0
            categorias.append(item)
        return jsonify({
            "nombre_centro": "Centro de Recursos Profesor Gil Pereira",
            "categorias": categorias,
            "subcategorias_legales": list(SUBCATEGORIAS_LEGALES),
            "es_superadmin": es_super,
            "hoy_ve": hoy_ve().isoformat(),
        }), 200
    finally:
        conexion.close()


@bp.route("/api/recursos", methods=["GET"])
@bp_requiere_sesion
def listar_recursos():
    user_id = session.get("user_id")
    slug = (request.args.get("categoria") or "").strip()
    subcat = (request.args.get("subcategoria") or "").strip()
    estado = (request.args.get("estado") or "").strip()
    q = (request.args.get("q") or "").strip()

    conexion = conectar()
    try:
        asegurar_marco_legal_sembrado(conexion)
        es_super = tiene_rol_plataforma(conexion, user_id, ("superadmin",))
        filtros = ["r.eliminado_en IS NULL"]
        params = []

        if es_super:
            if estado in ("pendiente_revision", "aprobado", "rechazado", "archivado"):
                filtros.append("r.estado = ?")
                params.append(estado)
            elif estado == "todos":
                pass
            else:
                filtros.append("r.estado = 'aprobado'")
        else:
            if estado == "mios":
                filtros.append("r.propuesto_por = ?")
                params.append(user_id)
            else:
                filtros.append("r.estado = 'aprobado'")

        if slug:
            filtros.append("c.slug = ?")
            params.append(slug)
        if subcat:
            filtros.append("r.subcategoria = ?")
            params.append(subcat)
        if q:
            like = f"%{q}%"
            filtros.append("(r.titulo LIKE ? OR r.descripcion LIKE ? OR r.subcategoria LIKE ? OR r.fuente_oficial LIKE ?)")
            params.extend([like, like, like, like])

        where = f"WHERE {' AND '.join(filtros)}"
        filas = conexion.execute(
            f"""
            SELECT r.id, r.category_id, c.slug AS categoria_slug, c.nombre AS categoria_nombre,
                   r.subcategoria, r.titulo, r.descripcion, r.tipo_recurso,
                   r.fuente_oficial, r.enlace_externo, r.storage_provider,
                   r.nombre_archivo, r.tipo_mime, r.tamano_bytes, r.sha256,
                   r.version_etiqueta, r.licencia, r.estado, r.motivo_revision,
                   r.propuesto_por, r.creado_en, r.revisado_en,
                   pr.nombres AS autor_nombres, pr.apellidos AS autor_apellidos
            FROM resources r
            INNER JOIN resource_categories c ON c.id = r.category_id
            LEFT JOIN user_profiles pr ON pr.user_id = r.propuesto_por
            {where}
            ORDER BY CASE r.estado WHEN 'pendiente_revision' THEN 0 WHEN 'aprobado' THEN 1 ELSE 2 END,
                     r.subcategoria ASC, r.id DESC
            """,
            params,
        ).fetchall()
        return jsonify({"recursos": [dict(f) for f in filas]}), 200
    finally:
        conexion.close()


@bp.route("/api/recursos", methods=["POST"])
@bp_requiere_sesion
def crear_recurso():
    user_id = session.get("user_id")
    es_multipart = request.content_type and "multipart/form-data" in request.content_type.lower()
    datos = request.form if es_multipart else (request.get_json(silent=True) or {})

    slug_cat = str(datos.get("categoria_slug", "marco-legal")).strip()
    subcategoria = str(datos.get("subcategoria", "")).strip() or None
    titulo = str(datos.get("titulo", "")).strip()
    descripcion = str(datos.get("descripcion", "")).strip() or None
    tipo_recurso = str(datos.get("tipo_recurso", "archivo_pdf")).strip()
    fuente_oficial = str(datos.get("fuente_oficial", "")).strip() or None
    enlace_externo = str(datos.get("enlace_externo", "")).strip() or None
    version_etiqueta = str(datos.get("version_etiqueta", "")).strip() or None
    licencia = str(datos.get("licencia", "")).strip() or None
    aprobar_ahora = str(datos.get("aprobar_ahora", "0")).strip() in ("1", "true", "on")

    if not titulo or len(titulo) > 200:
        return jsonify({"error": "El título es obligatorio (máx. 200 caracteres)."}), 400
    if tipo_recurso not in ("archivo_pdf", "enlace_externo"):
        return jsonify({"error": "Tipo de recurso inválido."}), 400

    conexion = conectar()
    try:
        es_super = tiene_rol_plataforma(conexion, user_id, ("superadmin",))
        cat = conexion.execute(
            "SELECT * FROM resource_categories WHERE slug = ? AND activa = 1",
            (slug_cat,),
        ).fetchone()
        if not cat:
            return jsonify({"error": "Categoría de recursos no encontrada."}), 404

        if not es_super and not cat["permite_subida_usuarios"]:
            return jsonify({"error": "Esta categoría está reservada actualmente a la curaduría del superadministrador."}), 403

        if tipo_recurso == "enlace_externo":
            if not _validar_url_https(enlace_externo):
                return jsonify({"error": "Introduce un enlace válido que comience con https:// o http://."}), 400
            meta = {
                "storage_provider": "local",
                "storage_key": None,
                "nombre_archivo": None,
                "tipo_mime": None,
                "tamano_bytes": 0,
                "sha256": None,
            }
        else:
            archivo = request.files.get("archivo")
            if not archivo or not archivo.filename:
                return jsonify({"error": "Adjunta un archivo PDF válido."}), 400
            ext = Path(archivo.filename).suffix.lower()
            if ext != ".pdf":
                return jsonify({
                    "error": "En esta etapa solo se admite la subida directa de archivos PDF (ejecutables APK/EXE deshabilitados por seguridad hasta revisión)."
                }), 400
            contenido = archivo.read(MAX_RECURSO_BYTES + 1)
            if len(contenido) > MAX_RECURSO_BYTES:
                return jsonify({"error": "El archivo supera el límite de 20 MB."}), 400
            if not contenido.startswith(b"%PDF-"):
                return jsonify({"error": "El archivo no posee una firma PDF válida (%PDF-)."}), 400

            clave = f"{uuid.uuid4().hex}.pdf"
            guardado = storage_service.guardar_bytes("recursos", clave, contenido, "application/pdf")
            meta = {
                "storage_provider": guardado["storage_provider"],
                "storage_key": guardado["storage_key"],
                "nombre_archivo": Path(archivo.filename).name[:180],
                "tipo_mime": "application/pdf",
                "tamano_bytes": guardado["tamano_bytes"],
                "sha256": guardado["sha256"],
            }

        estado_inicial = "aprobado" if (es_super and aprobar_ahora) else "pendiente_revision"
        cur = conexion.execute(
            """
            INSERT INTO resources (
                category_id, subcategoria, titulo, descripcion, tipo_recurso,
                fuente_oficial, enlace_externo, storage_provider, storage_key,
                nombre_archivo, tipo_mime, tamano_bytes, sha256,
                version_etiqueta, licencia, estado, propuesto_por,
                revisado_por, revisado_en
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    CASE WHEN ? = 'aprobado' THEN CURRENT_TIMESTAMP ELSE NULL END)
            """,
            (
                cat["id"], subcategoria, titulo, descripcion, tipo_recurso,
                fuente_oficial, enlace_externo, meta["storage_provider"], meta["storage_key"],
                meta["nombre_archivo"], meta["tipo_mime"], meta["tamano_bytes"], meta["sha256"],
                version_etiqueta, licencia, estado_inicial, user_id,
                user_id if estado_inicial == "aprobado" else None,
                estado_inicial,
            ),
        )
        rid = cur.lastrowid
        _registrar_evento_recurso(
            conexion, rid, user_id,
            "publicado_directo" if estado_inicial == "aprobado" else "propuesto",
            f"{titulo} ({meta['storage_provider']})",
        )
        registrar_auditoria(
            conexion, user_id, "centro_recursos", "crear_recurso",
            "resources", rid,
            valor_nuevo={"titulo": titulo, "categoria": slug_cat, "estado": estado_inicial, "sha256": (meta["sha256"] or "")[:16]},
        )
        conexion.commit()
        msg = (
            "Recurso publicado en el Centro de Recursos Profesor Gil Pereira."
            if estado_inicial == "aprobado"
            else "Aporte recibido. Queda pendiente de revisión y aprobación del superadministrador."
        )
        return jsonify({"mensaje": msg, "id": rid, "estado": estado_inicial}), 201
    except Exception as exc:
        conexion.rollback()
        return jsonify({"error": f"No se pudo guardar el recurso: {exc}"}), 500
    finally:
        conexion.close()


@bp.route("/api/recursos/<int:resource_id>", methods=["PUT", "DELETE"])
@bp_requiere_plataforma("superadmin")
def editar_o_eliminar_recurso(resource_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        actual = conexion.execute(
            "SELECT * FROM resources WHERE id = ? AND eliminado_en IS NULL",
            (resource_id,),
        ).fetchone()
        if not actual:
            return jsonify({"error": "Recurso no encontrado."}), 404

        if request.method == "DELETE":
            if actual["storage_key"]:
                storage_service.eliminar_bytes("recursos", actual["storage_provider"], actual["storage_key"])
            conexion.execute(
                """
                UPDATE resources
                SET estado = 'archivado', storage_key = NULL,
                    eliminado_en = CURRENT_TIMESTAMP, actualizado_en = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (resource_id,),
            )
            _registrar_evento_recurso(conexion, resource_id, actor_id, "eliminado", f"Eliminado definitivamente: {actual['titulo']}")
            registrar_auditoria(
                conexion, actor_id, "centro_recursos", "recurso_eliminado_definitivo",
                "resources", resource_id,
                valor_anterior={"titulo": actual["titulo"], "estado": actual["estado"]},
            )
            conexion.commit()
            return jsonify({"mensaje": "Recurso eliminado definitivamente (registro histórico preservado en auditoría)."}), 200

        datos = request.get_json(silent=True) or {}
        titulo = str(datos.get("titulo", actual["titulo"])).strip()
        subcategoria = str(datos.get("subcategoria", actual["subcategoria"] or "")).strip() or None
        descripcion = str(datos.get("descripcion", actual["descripcion"] or "")).strip() or None
        fuente_oficial = str(datos.get("fuente_oficial", actual["fuente_oficial"] or "")).strip() or None
        version_etiqueta = str(datos.get("version_etiqueta", actual["version_etiqueta"] or "")).strip() or None
        licencia = str(datos.get("licencia", actual["licencia"] or "")).strip() or None
        enlace_externo = actual["enlace_externo"]
        if actual["tipo_recurso"] == "enlace_externo" and "enlace_externo" in datos:
            enlace_externo = str(datos.get("enlace_externo", "")).strip()
            if not _validar_url_https(enlace_externo):
                return jsonify({"error": "La URL debe comenzar con https:// o http://."}), 400

        cat_id = actual["category_id"]
        slug_cat = str(datos.get("categoria_slug", "")).strip()
        if slug_cat:
            cat = conexion.execute("SELECT id FROM resource_categories WHERE slug = ? AND activa = 1", (slug_cat,)).fetchone()
            if not cat:
                return jsonify({"error": "Categoría inválida."}), 400
            cat_id = cat["id"]

        if not titulo or len(titulo) > 200:
            return jsonify({"error": "El título es obligatorio (máx. 200 caracteres)."}), 400

        conexion.execute(
            """
            UPDATE resources
            SET category_id = ?, subcategoria = ?, titulo = ?, descripcion = ?,
                fuente_oficial = ?, enlace_externo = ?, version_etiqueta = ?,
                licencia = ?, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (cat_id, subcategoria, titulo, descripcion, fuente_oficial, enlace_externo, version_etiqueta, licencia, resource_id),
        )
        _registrar_evento_recurso(conexion, resource_id, actor_id, "editado", titulo)
        registrar_auditoria(
            conexion, actor_id, "centro_recursos", "recurso_editado",
            "resources", resource_id,
            valor_nuevo={"titulo": titulo, "subcategoria": subcategoria, "fuente_oficial": fuente_oficial},
        )
        conexion.commit()
        return jsonify({"mensaje": "Recurso actualizado correctamente."}), 200
    finally:
        conexion.close()


@bp.route("/api/recursos/<int:resource_id>/revisar", methods=["PUT"])
@bp_requiere_plataforma("superadmin")
def revisar_recurso(resource_id):
    datos = request.get_json(silent=True) or {}
    accion = str(datos.get("accion", "")).strip()
    motivo = str(datos.get("motivo", "")).strip() or None
    mapa = {
        "aprobar": "aprobado",
        "recuperar": "aprobado",
        "rechazar": "rechazado",
        "archivar": "archivado",
    }
    if accion not in mapa:
        return jsonify({"error": "Acción inválida (aprobar / recuperar / rechazar / archivar)."}), 400
    if accion == "rechazar" and not motivo:
        return jsonify({"error": "Indica brevemente el motivo del rechazo."}), 400

    nuevo_estado = mapa[accion]
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        actual = conexion.execute(
            "SELECT * FROM resources WHERE id = ? AND eliminado_en IS NULL",
            (resource_id,),
        ).fetchone()
        if not actual:
            return jsonify({"error": "Recurso no encontrado."}), 404
        conexion.execute(
            """
            UPDATE resources
            SET estado = ?, motivo_revision = ?, revisado_por = ?,
                revisado_en = CURRENT_TIMESTAMP, actualizado_en = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (nuevo_estado, motivo, actor_id, resource_id),
        )
        _registrar_evento_recurso(conexion, resource_id, actor_id, accion, motivo)
        registrar_auditoria(
            conexion, actor_id, "centro_recursos", f"recurso_{accion}",
            "resources", resource_id,
            valor_anterior={"estado": actual["estado"]},
            valor_nuevo={"estado": nuevo_estado},
            motivo=motivo,
        )
        conexion.commit()
        msg = "Recurso recuperado y publicado." if accion == "recuperar" else f"Recurso actualizado a '{nuevo_estado}'."
        return jsonify({"mensaje": msg}), 200
    finally:
        conexion.close()


def _servir_recurso_pdf(resource_id, as_attachment=True):
    user_id = session.get("user_id")
    conexion = conectar()
    try:
        es_super = tiene_rol_plataforma(conexion, user_id, ("superadmin",))
        rec = conexion.execute(
            "SELECT * FROM resources WHERE id = ? AND eliminado_en IS NULL",
            (resource_id,),
        ).fetchone()
        if not rec:
            return jsonify({"error": "Recurso no encontrado."}), 404
        if rec["estado"] != "aprobado" and not es_super and rec["propuesto_por"] != user_id:
            return jsonify({"error": "Este recurso aún no está aprobado para consulta pública."}), 403
        if rec["tipo_recurso"] != "archivo_pdf" or not rec["storage_key"]:
            return jsonify({"error": "Este recurso es un enlace externo sin archivo adjunto."}), 400

        contenido = storage_service.leer_bytes("recursos", rec["storage_provider"], rec["storage_key"])
        nombre = rec["nombre_archivo"] or f"recurso_{resource_id}.pdf"
        return send_file(
            io.BytesIO(contenido),
            mimetype=rec["tipo_mime"] or "application/pdf",
            as_attachment=as_attachment,
            download_name=nombre,
            max_age=0,
        )
    except FileNotFoundError:
        return jsonify({"error": "Archivo no disponible en el almacenamiento actual (verifica persistencia)."}), 404
    except Exception:
        return jsonify({"error": "No se pudo recuperar el archivo."}), 500
    finally:
        conexion.close()


@bp.route("/api/recursos/<int:resource_id>/descargar", methods=["GET"])
@bp_requiere_sesion
def descargar_recurso(resource_id):
    return _servir_recurso_pdf(resource_id, as_attachment=True)


@bp.route("/api/recursos/<int:resource_id>/ver", methods=["GET"])
@bp_requiere_sesion
def ver_recurso_inline(resource_id):
    return _servir_recurso_pdf(resource_id, as_attachment=False)
