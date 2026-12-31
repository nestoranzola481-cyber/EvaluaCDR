"""Pruebas de aceptación del modelo de gobierno, roles, permisos y aislamiento (v2.2.0)."""

import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))


class TestGobiernoRBAC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import flask  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Flask no instalado.")

        cls.tmp = tempfile.TemporaryDirectory(prefix="evaluacdr_rbac_")
        os.environ["EVALUACDR_DATA_DIR"] = cls.tmp.name
        os.environ["EVALUACDR_DEBUG"] = "0"

        import db
        db.DATA_DIR = Path(cls.tmp.name)
        db.DB_PATH = db.DATA_DIR / "evaluacdr.db"
        db.inicializar_db()

        import app as flask_app_mod
        import bootstrap_owner
        bootstrap_owner.crear_propietario(
            "sa@evaluacdr.test", "V-10000009", "Owner", "Global", "SuperClave2026!"
        )
        cls.app = flask_app_mod.app
        cls.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tmp"):
            cls.tmp.cleanup()

    def _login(self, client, ident, pwd):
        r = client.post("/api/login", json={"identificador": ident, "password": pwd})
        self.assertEqual(r.status_code, 200)
        return r.get_json()["csrf_token"]

    def _crear_usuario_activo(self, owner_c, owner_tok, ced, email, nom, ape, pwd):
        c = self.app.test_client()
        r = c.post("/api/registro", json={
            "cedula": ced, "nombres": nom, "apellidos": ape,
            "correo": email, "password": pwd, "confirmar_password": pwd,
        })
        self.assertEqual(r.status_code, 201)
        uid = r.get_json()["id"]
        owner_c.put(f"/api/plataforma/usuarios/{uid}/estado", json={"estado": "activo"}, headers={"X-CSRF-Token": owner_tok})
        tok = self._login(c, email, pwd)
        return uid, c, tok

    def test_criterios_gobierno_y_aislamiento(self):
        c_sa = self.app.test_client()
        tok_sa = self._login(c_sa, "sa@evaluacdr.test", "SuperClave2026!")

        # 1. Crear dos escuelas independientes (A dirigida por dirA; B dirigida por dirB)
        _, c_dir_a, tok_dir_a = self._crear_usuario_activo(c_sa, tok_sa, "V-20001001", "dira@t.ve", "Dir", "A", "ClaveSegura1!")
        uid_dir_b, c_dir_b, tok_dir_b = self._crear_usuario_activo(c_sa, tok_sa, "V-20001002", "dirb@t.ve", "Dir", "B", "ClaveSegura1!")
        uid_sec, c_sec, tok_sec = self._crear_usuario_activo(c_sa, tok_sa, "V-20001003", "sec@t.ve", "Sec", "Uno", "ClaveSegura1!")
        uid_adm, c_adm, tok_adm = self._crear_usuario_activo(c_sa, tok_sa, "V-20001004", "adm@t.ve", "Adm", "Uno", "ClaveSegura1!")
        uid_coord, c_coord, tok_coord = self._crear_usuario_activo(c_sa, tok_sa, "V-20001005", "coord@t.ve", "Coord", "MT", "ClaveSegura1!")
        uid_cons, c_cons, tok_cons = self._crear_usuario_activo(c_sa, tok_sa, "V-20001006", "cons@t.ve", "Cons", "Edu", "ClaveSegura1!")
        uid_doc, c_doc, tok_doc = self._crear_usuario_activo(c_sa, tok_sa, "V-20001007", "doc@t.ve", "Doc", "Dos", "ClaveSegura1!")

        inst_a = c_dir_a.post("/api/instituciones", json={
            "nombre": "Escuela A", "tipo_gestion": "Pública", "niveles": ["Primaria", "Media Técnica"],
        }, headers={"X-CSRF-Token": tok_dir_a}).get_json()["id"]
        inst_b = c_dir_b.post("/api/instituciones", json={
            "nombre": "Escuela B", "tipo_gestion": "Pública", "niveles": ["Media General"],
        }, headers={"X-CSRF-Token": tok_dir_b}).get_json()["id"]

        # 2. Superadmin NO entra automáticamente a Escuela A como autoridad académica
        self.assertEqual(c_sa.get(f"/api/instituciones/{inst_a}/mi-entorno").status_code, 404)
        self.assertEqual(c_sa.post(f"/api/instituciones/{inst_a}/cargos", json={"codigo": "x", "nombre": "X"}, headers={"X-CSRF-Token": tok_sa}).status_code, 404)

        # 3. Misma cuenta (dirA) vinculada en Escuela B solo como docente
        c_dir_b.post(f"/api/instituciones/{inst_b}/miembros", json={"identificador": "V-20001001", "rol": "docente"}, headers={"X-CSRF-Token": tok_dir_b})
        ent_a = c_dir_a.get(f"/api/instituciones/{inst_a}/mi-entorno").get_json()["entorno"]
        ent_b = c_dir_a.get(f"/api/instituciones/{inst_b}/mi-entorno").get_json()["entorno"]
        self.assertIn("direccion", ent_a["roles"])
        self.assertIn("docente", ent_b["roles"])
        self.assertNotIn("direccion", ent_b["roles"])

        # 4. Cargar catálogo de cargos de referencia en Escuela A y comprobar separación
        r_ref = c_dir_a.post(f"/api/instituciones/{inst_a}/cargos", json={"cargar_referencia": True}, headers={"X-CSRF-Token": tok_dir_a})
        self.assertEqual(r_ref.status_code, 201)
        cargos = {c["codigo"]: c["id"] for c in c_dir_a.get(f"/api/instituciones/{inst_a}/cargos").get_json()["cargos"]}
        self.assertIn("secretaria", cargos)

        # Vincular secretaria, administrativo, coordinador MT, consejo y docente (rol legacy 'docente')
        def vinc(ident):
            return c_dir_a.post(f"/api/instituciones/{inst_a}/miembros", json={"identificador": ident, "rol": "docente"}, headers={"X-CSRF-Token": tok_dir_a}).get_json()["membership_id"]

        m_sec = vinc("V-20001003")
        m_adm = vinc("V-20001004")
        m_coord = vinc("V-20001005")
        m_cons = vinc("V-20001006")
        vinc("V-20001007")
        c_dir_b.post(f"/api/instituciones/{inst_b}/miembros", json={"identificador": "V-20001007", "rol": "docente"}, headers={"X-CSRF-Token": tok_dir_b})

        from domain_rules import hoy_ve
        hoy_d = hoy_ve()
        hoy = hoy_d.isoformat()
        ayer = (hoy_d - timedelta(days=1)).isoformat()

        # Nombramientos diferenciados
        c_dir_a.post(f"/api/instituciones/{inst_a}/nombramientos", json={
            "membership_id": m_sec, "position_id": cargos["secretaria"], "role_code": "secretaria", "fecha_inicio": hoy,
        }, headers={"X-CSRF-Token": tok_dir_a})
        c_dir_a.post(f"/api/instituciones/{inst_a}/nombramientos", json={
            "membership_id": m_adm, "position_id": cargos["administracion"], "role_code": "administracion_institucional", "fecha_inicio": hoy,
        }, headers={"X-CSRF-Token": tok_dir_a})
        c_dir_a.post(f"/api/instituciones/{inst_a}/nombramientos", json={
            "membership_id": m_coord, "position_id": cargos["coord_especialidad"], "role_code": "coordinacion_especialidad",
            "fecha_inicio": hoy, "scopes": [{"scope_tipo": "grupo", "scope_id": "10"}],
        }, headers={"X-CSRF-Token": tok_dir_a})
        c_dir_a.post(f"/api/instituciones/{inst_a}/nombramientos", json={
            "membership_id": m_cons, "position_id": cargos["consejo_educativo"], "role_code": "consejo_participacion", "fecha_inicio": hoy,
        }, headers={"X-CSRF-Token": tok_dir_a})

        # 5. Validar permisos efectivos y principio de mínimo privilegio
        import db
        import rbac
        conn = db.conectar()
        try:
            # Secretaría matricula y tramita, NO registra ni rectifica notas
            self.assertTrue(rbac.tiene_permiso(conn, uid_sec, inst_a, "estudiantes.matricular"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_sec, inst_a, "evaluacion.registrar"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_sec, inst_a, "evaluacion.rectificar"))

            # Administrativo NO accede a evaluaciones ni a expedientes estudiantiles sensibles
            self.assertTrue(rbac.tiene_permiso(conn, uid_adm, inst_a, "solicitudes.tramitar"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_adm, inst_a, "evaluacion.ver"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_adm, inst_a, "estudiantes.ver"))

            # Coordinador MT limitado EXCLUSIVAMENTE al grupo 10
            self.assertTrue(rbac.tiene_permiso(conn, uid_coord, inst_a, "evaluacion.revisar", "grupo", "10"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_coord, inst_a, "evaluacion.revisar", "grupo", "99"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_coord, inst_a, "evaluacion.rectificar"))

            # Consejo educativo participa en actas pero NO tiene permisos académicos ni administrativos
            self.assertTrue(rbac.tiene_permiso(conn, uid_cons, inst_a, "consejos.participar"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_cons, inst_a, "estudiantes.ver"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_cons, inst_a, "evaluacion.registrar"))
            self.assertFalse(rbac.tiene_permiso(conn, uid_cons, inst_a, "cargos.gestionar"))
        finally:
            conn.close()

        # 6. Consejo registra acta vía API; soporte temporal autorizado y revocado
        self.assertEqual(
            c_cons.post(f"/api/instituciones/{inst_a}/consejos", json={
                "tipo_consejo": "consejo_educativo", "tipo_registro": "acta",
                "titulo": "Asamblea", "contenido": "Acuerdo comunitario.", "fecha_registro": hoy,
            }, headers={"X-CSRF-Token": tok_cons}).status_code,
            201,
        )
        # Consejo NO puede ver auditoría institucional
        self.assertEqual(c_cons.get(f"/api/instituciones/{inst_a}/auditoria").status_code, 403)
        # Dirección SÍ puede ver auditoría institucional y autorizar soporte temporal
        self.assertEqual(c_dir_a.get(f"/api/instituciones/{inst_a}/auditoria").status_code, 200)
        sa_id = c_sa.get("/api/sesion").get_json()["usuario"]["id"]
        r_sup = c_dir_a.post(f"/api/instituciones/{inst_a}/soporte-accesos", json={
            "operator_user_id": sa_id, "ticket_ref": "TK-001",
            "alcance": "revision_tecnica_sync", "motivo": "Incidencia reportada", "horas_vigencia": 2,
        }, headers={"X-CSRF-Token": tok_dir_a})
        self.assertEqual(r_sup.status_code, 201)
        grant_id = r_sup.get_json()["grant_id"]
        self.assertEqual(c_dir_a.put(f"/api/instituciones/{inst_a}/soporte-accesos/{grant_id}/revocar", headers={"X-CSRF-Token": tok_dir_a}).status_code, 200)

        # 7. Nombramiento vencido revoca permisos inmediatamente sin borrar historial
        asig_venc = c_dir_a.post(f"/api/instituciones/{inst_a}/nombramientos", json={
            "membership_id": m_adm, "position_id": cargos["secretaria"], "role_code": "secretaria",
            "fecha_inicio": "2025-01-01", "fecha_fin": ayer,
        }, headers={"X-CSRF-Token": tok_dir_a}).get_json()["assignment_id"]
        self.assertTrue(asig_venc > 0)
        conn = db.conectar()
        try:
            self.assertFalse(rbac.tiene_permiso(conn, uid_adm, inst_a, "estudiantes.matricular"))
            # Auditoría institucional es inmutable (trigger)
            import sqlite3
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM institution_audit_events WHERE institucion_id = ?", (inst_a,))
        finally:
            conn.close()

        # 8. Advertencia cruzada de horario al proponer disponibilidad sin revelar nombre de Escuela B
        cal_id = c_sa.post("/api/calendarios", json={"jurisdiccion": "nacional", "anio_escolar": "2026-2027", "nombre": "Cal"}, headers={"X-CSRF-Token": tok_sa}).get_json()["calendar_id"]
        ver_id = c_sa.post(f"/api/calendarios/{cal_id}/versiones", json={
            "nombre_version": "v1", "tipo_fuente": "ministerio", "organismo_emisor": "MPPE",
            "fuente_oficial": "Oficial", "fecha_inicio_vigencia": "2026-09-01", "fecha_fin_vigencia": "2027-07-31",
        }, headers={"X-CSRF-Token": tok_sa}).get_json()["version_id"]
        c_sa.put(f"/api/calendarios/versiones/{ver_id}/estado", json={"estado": "publicado"}, headers={"X-CSRF-Token": tok_sa})

        per_a = c_dir_a.post(f"/api/instituciones/{inst_a}/periodos", json={
            "calendar_version_id": ver_id, "nombre": "PA", "fecha_inicio": "2026-09-15", "fecha_fin": "2027-07-15",
        }, headers={"X-CSRF-Token": tok_dir_a}).get_json()["periodo_id"]
        per_b = c_dir_b.post(f"/api/instituciones/{inst_b}/periodos", json={
            "calendar_version_id": ver_id, "nombre": "PB", "fecha_inicio": "2026-09-15", "fecha_fin": "2027-07-15",
        }, headers={"X-CSRF-Token": tok_dir_b}).get_json()["periodo_id"]
        grp_b = c_dir_b.post(f"/api/instituciones/{inst_b}/grupos", json={
            "academic_period_id": per_b, "nivel": "Media General", "grado_anio": "1° Año", "seccion": "A",
        }, headers={"X-CSRF-Token": tok_dir_b}).get_json()["group_id"]
        area_b = c_dir_b.post(f"/api/instituciones/{inst_b}/curriculo", json={"nivel": "Media General", "nombre": "Lengua"}, headers={"X-CSRF-Token": tok_dir_b}).get_json()["area_id"]
        c_dir_b.post(f"/api/instituciones/{inst_b}/asignaciones", json={
            "academic_period_id": per_b, "group_id": grp_b, "curriculum_area_id": area_b,
            "docente_user_id": uid_doc, "dia_semana": 2, "hora_inicio": "08:00", "hora_fin": "10:00",
        }, headers={"X-CSRF-Token": tok_dir_b})

        r_prop = c_doc.post(f"/api/instituciones/{inst_a}/mi-disponibilidad", json={
            "academic_period_id": per_a,
            "franjas": [{"dia_semana": 2, "hora_inicio": "09:00", "hora_fin": "11:00", "tipo_actividad": "docencia"}],
        }, headers={"X-CSRF-Token": tok_doc})
        self.assertEqual(r_prop.status_code, 201)
        adv = r_prop.get_json().get("advertencias_cruce", [])
        self.assertEqual(len(adv), 1)
        self.assertNotIn("Escuela B", adv[0])

        # Catálogo de roles devuelve aviso de arquitectura vs norma legal
        cat = c_dir_a.get("/api/gobierno/catalogo-roles").get_json()
        self.assertIn("No constituye obligación legal", cat["aviso"])


if __name__ == "__main__":
    unittest.main()
