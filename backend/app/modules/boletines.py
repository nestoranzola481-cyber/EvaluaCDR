"""Módulo Boletines e informes: consolidación por nivel, 3 momentos, versionado y PDF offline."""

import hashlib
import io
import json
from datetime import datetime

from flask import Blueprint, jsonify, request, send_file, session

from db import conectar
from pdf_local import generar_pdf_boletin
from security import bp_requiere_sesion, docente_autorizado_en_grupo, obtener_membresia, registrar_auditoria

bp = Blueprint("boletines", __name__)

ETIQUETAS_ESCALA = {
    "Inicial": "Descriptiva cualitativa (escala oficial pendiente de validación)",
    "Primaria": "Cualitativa A-E",
    "Media General": "Cuantitativa 1-20",
    "Media Técnica": "Cuantitativa 1-20 + rúbricas técnicas",
}


def _construir_snapshot(conexion, institucion_id, student_id, group_id, period_id, version_number, estado, actor_id, motivo_rectificacion=None):
    inst = conexion.execute("SELECT id, nombre, codigo FROM instituciones WHERE id = ?", (institucion_id,)).fetchone()
    est = conexion.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    grp = conexion.execute("SELECT * FROM academic_groups WHERE id = ? AND institucion_id = ?", (group_id, institucion_id)).fetchone()
    per = conexion.execute("SELECT * FROM academic_periods WHERE id = ? AND institucion_id = ?", (period_id, institucion_id)).fetchone()
    mat = conexion.execute(
        "SELECT numero_lista FROM student_enrollments WHERE student_id = ? AND group_id = ? AND institucion_id = ?",
        (student_id, group_id, institucion_id),
    ).fetchone()
    actor = conexion.execute("SELECT nombres, apellidos FROM user_profiles WHERE user_id = ?", (actor_id,)).fetchone()

    momentos_db = conexion.execute(
        "SELECT numero_momento, nombre, estado FROM pedagogical_moments WHERE academic_period_id = ? AND institucion_id = ? ORDER BY numero_momento",
        (period_id, institucion_id),
    ).fetchall()
    if len(momentos_db) == 3:
        momentos = [{"numero": m["numero_momento"], "nombre": m["nombre"], "estado": m["estado"]} for m in momentos_db]
    else:
        momentos = [
            {"numero": 1, "nombre": "Momento 1", "estado": "abierto"},
            {"numero": 2, "nombre": "Momento 2", "estado": "abierto"},
            {"numero": 3, "nombre": "Momento 3", "estado": "abierto"},
        ]

    # Agrupar resultados por área y momento (1, 2, 3)
    filas = conexion.execute(
        """
        SELECT
            ca.id AS area_id,
            ca.nombre AS area_nombre,
            pm.numero_momento,
            er.valor_cualitativo,
            er.valor_numerico,
            er.observacion_descriptiva,
            er.rubrica_detalle_json
        FROM evaluation_results er
        INNER JOIN evaluation_activities ea ON ea.id = er.activity_id
        INNER JOIN curriculum_areas ca ON ca.id = ea.curriculum_area_id
        INNER JOIN pedagogical_moments pm ON pm.id = ea.moment_id
        WHERE er.student_id = ? AND ea.group_id = ? AND ea.academic_period_id = ? AND er.institucion_id = ?
        ORDER BY ca.nombre, pm.numero_momento, er.id
        """,
        (student_id, group_id, period_id, institucion_id),
    ).fetchall()

    por_area = {}
    for f in filas:
        entry = por_area.setdefault(f["area_id"], {
            "area": f["area_nombre"],
            "momentos": {},
            "valores_num": [],
            "letras": [],
            "observaciones": [],
            "criterios_tecnicos": [],
        })
        num_m = str(f["numero_momento"])
        if grp["nivel"] == "Inicial":
            obs_prev = entry["momentos"].get(num_m, {}).get("observacion", "")
            txt = f["observacion_descriptiva"] or ""
            entry["momentos"][num_m] = {
                "observacion": (obs_prev + " " + txt).strip() if obs_prev else txt
            }
        elif grp["nivel"] == "Primaria":
            entry["momentos"][num_m] = {"valor": f["valor_cualitativo"]}
            if f["valor_cualitativo"]:
                entry["letras"].append(f["valor_cualitativo"])
            if f["observacion_descriptiva"]:
                entry["observaciones"].append(f["observacion_descriptiva"])
        else:
            entry["momentos"].setdefault(num_m, {"valores": []})
            if f["valor_numerico"] is not None:
                entry["momentos"][num_m]["valores"].append(f["valor_numerico"])
                entry["valores_num"].append(f["valor_numerico"])
            if f["observacion_descriptiva"]:
                entry["observaciones"].append(f["observacion_descriptiva"])
            if f["rubrica_detalle_json"]:
                entry["criterios_tecnicos"].extend(json.loads(f["rubrica_detalle_json"]))

    areas_salida = []
    for data in por_area.values():
        resumen = None
        if grp["nivel"] == "Primaria":
            # No se promedia numéricamente: se muestra la última valoración literal registrada.
            resumen = data["letras"][-1] if data["letras"] else None
        elif grp["nivel"] in ("Media General", "Media Técnica"):
            for m_key, m_obj in list(data["momentos"].items()):
                vals = m_obj.get("valores", [])
                data["momentos"][m_key] = {"valor": round(sum(vals) / len(vals), 2) if vals else None}
            if data["valores_num"]:
                resumen = round(sum(data["valores_num"]) / len(data["valores_num"]), 2)

        areas_salida.append({
            "area": data["area"],
            "momentos": data["momentos"],
            "resumen": resumen,
            "observacion": " | ".join(data["observaciones"][:3]) if data["observaciones"] else None,
            "criterios_tecnicos": data["criterios_tecnicos"][:8] if grp["nivel"] == "Media Técnica" else [],
        })

    snapshot = {
        "institucion": {
            "id": inst["id"],
            "nombre": inst["nombre"],
            "codigo": inst["codigo"],
        },
        "estudiante": {
            "id": est["id"],
            "nombre_completo": f"{est['nombres']} {est['apellidos']}",
            "identificacion_vigente": est["identificacion_vigente"],
            "numero_lista": mat["numero_lista"] if mat else None,
        },
        "contexto": {
            "nivel": grp["nivel"],
            "grado_anio": grp["grado_anio"],
            "seccion": grp["seccion"],
            "mencion": grp["mencion"],
            "periodo_nombre": per["nombre"],
            "escala_etiqueta": ETIQUETAS_ESCALA.get(grp["nivel"], grp["nivel"]),
        },
        "momentos": momentos,
        "areas": areas_salida,
        "version_number": version_number,
        "estado": estado,
        "motivo_rectificacion": motivo_rectificacion,
        "emitido_por_nombre": f"{actor['nombres']} {actor['apellidos']}" if actor else "Usuario autorizado",
        "emitido_en": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    raw = json.dumps(snapshot, ensure_ascii=False, sort_keys=True).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    snapshot["sha256_parcial"] = sha
    return snapshot, sha, grp["nivel"]


@bp.route("/api/instituciones/<int:institucion_id>/boletines", methods=["GET", "POST"])
@bp_requiere_sesion
def boletines_institucion(institucion_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404

        if request.method == "GET":
            group_id = request.args.get("group_id")
            params = [institucion_id]
            filtro = ""
            if group_id:
                filtro = " AND rc.group_id = ?"
                params.append(int(group_id))
            if miembro["rol"] != "administrador":
                filtro += """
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
                params.extend([actor_id, actor_id, actor_id])
            filas = conexion.execute(
                f"""
                SELECT
                    rc.id, rc.academic_period_id, rc.group_id, rc.student_id,
                    rc.nivel, rc.version_number, rc.estado, rc.sha256,
                    rc.motivo_rectificacion, rc.emitido_en,
                    s.identificacion_vigente, s.nombres, s.apellidos,
                    g.grado_anio, g.seccion, p.nombre AS periodo_nombre
                FROM report_cards rc
                INNER JOIN students s ON s.id = rc.student_id
                INNER JOIN academic_groups g ON g.id = rc.group_id
                INNER JOIN academic_periods p ON p.id = rc.academic_period_id
                WHERE rc.institucion_id = ?{filtro}
                ORDER BY rc.id DESC
                """,
                params,
            ).fetchall()
            return jsonify({"boletines": [dict(f) for f in filas]}), 200

        # POST: emitir nueva versión (o rectificación) del boletín
        if miembro["rol"] != "administrador":
            return jsonify({"error": "Solo el administrador institucional puede emitir o rectificar boletines."}), 403

        datos = request.get_json(silent=True) or {}
        try:
            student_id = int(datos.get("student_id"))
            group_id = int(datos.get("group_id"))
            period_id = int(datos.get("academic_period_id"))
        except (TypeError, ValueError):
            return jsonify({"error": "Estudiante, grupo y período son obligatorios."}), 400

        motivo_rect = str(datos.get("motivo_rectificacion", "")).strip() or None
        previo = conexion.execute(
            """
            SELECT MAX(version_number) AS v
            FROM report_cards
            WHERE institucion_id = ? AND academic_period_id = ? AND student_id = ?
            """,
            (institucion_id, period_id, student_id),
        ).fetchone()["v"] or 0

        if previo > 0 and not motivo_rect:
            return jsonify({"error": "Para reemitir/rectificar un boletín existente debes indicar el motivo."}), 400

        version = previo + 1
        estado = "rectificado" if previo > 0 else "emitido"
        snapshot, sha, nivel = _construir_snapshot(
            conexion, institucion_id, student_id, group_id, period_id,
            version, estado, actor_id, motivo_rect,
        )

        cur = conexion.execute(
            """
            INSERT INTO report_cards (
                institucion_id, academic_period_id, group_id, student_id,
                nivel, version_number, estado, snapshot_json, sha256,
                motivo_rectificacion, emitido_por
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                institucion_id, period_id, group_id, student_id,
                nivel, version, estado,
                json.dumps(snapshot, ensure_ascii=False), sha, motivo_rect, actor_id,
            ),
        )
        rc_id = cur.lastrowid
        registrar_auditoria(
            conexion, actor_id, "boletines", f"emitir_boletin_v{version}",
            "report_cards", rc_id, institucion_id=institucion_id,
            valor_nuevo={"student_id": student_id, "version": version, "estado": estado, "sha256": sha[:16]},
            motivo=motivo_rect,
        )
        conexion.commit()
        return jsonify({
            "mensaje": f"Boletín versión #{version} ({estado}) emitido correctamente.",
            "report_card_id": rc_id,
            "version_number": version,
            "sha256": sha,
            "snapshot": snapshot,
        }), 201
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/boletines/<int:report_card_id>", methods=["GET"])
@bp_requiere_sesion
def obtener_boletin(institucion_id, report_card_id):
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        rc = conexion.execute(
            "SELECT * FROM report_cards WHERE id = ? AND institucion_id = ?",
            (report_card_id, institucion_id),
        ).fetchone()
        if not rc:
            return jsonify({"error": "Boletín no encontrado."}), 404
        autorizado, _ = docente_autorizado_en_grupo(conexion, actor_id, institucion_id, rc["group_id"])
        if not autorizado:
            return jsonify({"error": "No tienes permiso para acceder a este boletín."}), 403
        return jsonify({
            "id": rc["id"],
            "version_number": rc["version_number"],
            "estado": rc["estado"],
            "sha256": rc["sha256"],
            "snapshot": json.loads(rc["snapshot_json"]),
        }), 200
    finally:
        conexion.close()


@bp.route("/api/instituciones/<int:institucion_id>/boletines/<int:report_card_id>/pdf", methods=["GET"])
@bp_requiere_sesion
def descargar_boletin_pdf(institucion_id, report_card_id):
    """Genera y devuelve el PDF local 100% offline del boletín versionado."""
    actor_id = session.get("user_id")
    conexion = conectar()
    try:
        miembro = obtener_membresia(conexion, institucion_id, actor_id)
        if not miembro:
            return jsonify({"error": "No tienes acceso a esta institución."}), 404
        rc = conexion.execute(
            "SELECT * FROM report_cards WHERE id = ? AND institucion_id = ?",
            (report_card_id, institucion_id),
        ).fetchone()
        if not rc:
            return jsonify({"error": "Boletín no encontrado."}), 404
        autorizado, _ = docente_autorizado_en_grupo(conexion, actor_id, institucion_id, rc["group_id"])
        if not autorizado:
            return jsonify({"error": "No tienes permiso para descargar este boletín."}), 403

        snapshot = json.loads(rc["snapshot_json"])
        pdf_bytes = generar_pdf_boletin(snapshot)
        nombre_id = snapshot.get("estudiante", {}).get("identificacion_vigente", "estudiante")
        nombre_archivo = f"Boletin_{nombre_id}_v{rc['version_number']}.pdf"
        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=nombre_archivo,
            max_age=0,
        )
    finally:
        conexion.close()
