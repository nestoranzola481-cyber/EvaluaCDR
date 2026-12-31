"""Pruebas v1.0.9: Bearer/CORS APK nativo, cédula flexible, respaldos (.zip/.db/.sha256),
lecturas de comunicados, enlaces oficiales (MPPE/MPPPST/UNEM/UPEL) y Centro de Recursos."""

import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import sys

BACKEND_APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(BACKEND_APP))


class TestV109Features(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ec_v109_")
        os.environ["EVALUACDR_DATA_DIR"] = self.tmp.name
        os.environ["EVALUACDR_SECRET_KEY"] = "test-secret-v109-key-not-for-prod"
        os.environ.pop("STORAGE_BACKEND", None)
        os.environ.pop("EVALUACDR_SETUP_CODE", None)

        import db
        db.DATA_DIR = Path(self.tmp.name)
        db.DB_PATH = Path(self.tmp.name) / "evaluacdr.db"
        db.inicializar_db()

        import app as app_mod
        self.app = app_mod.app
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.db = db

    def tearDown(self):
        self.tmp.cleanup()

    def _crear_superadmin(self):
        r = self.client.post("/api/setup/propietario", json={
            "modo": "crear",
            "cedula": "V-25891165",
            "nombres": "Nestor",
            "apellidos": "Fundador",
            "correo": "fundador@evaluacdr.test",
            "password": "ClaveSegura#2026",
            "confirmar_password": "ClaveSegura#2026",
        })
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def _crear_docente_activo(self, token_sa, cedula="V-30000111", correo="docente@evaluacdr.test"):
        r = self.client.post("/api/registro", json={
            "cedula": cedula,
            "nombres": "Ana",
            "apellidos": "Docente",
            "correo": correo,
            "password": "DocenteClave#2026",
            "confirmar_password": "DocenteClave#2026",
        })
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        uid = r.get_json()["id"]
        ra = self.client.put(
            f"/api/plataforma/usuarios/{uid}/estado",
            json={"estado": "activo"},
            headers={"Authorization": f"Bearer {token_sa}"},
        )
        self.assertEqual(ra.status_code, 200, ra.get_data(as_text=True))
        return uid

    def test_cedula_flexible_bearer_cors_y_logout(self):
        sa = self._crear_superadmin()
        tok = sa["auth_token"]
        self.assertTrue(len(tok) >= 20)

        # Preflight CORS desde origen nativo Capacitor
        opt = self.client.options("/api/sesion", headers={"Origin": "https://localhost"})
        self.assertEqual(opt.status_code, 204)
        self.assertEqual(opt.headers.get("Access-Control-Allow-Origin"), "https://localhost")

        # Nuevo cliente sin cookies: login con cédula sin "V-"
        c2 = self.app.test_client()
        rl = c2.post("/api/login", json={
            "identificador": "25891165",
            "password": "ClaveSegura#2026",
            "origen_cliente": "apk_nativo",
        })
        self.assertEqual(rl.status_code, 200, rl.get_data(as_text=True))
        tok2 = rl.get_json()["auth_token"]

        # Sesión vía Bearer sin CSRF ni cookies
        c3 = self.app.test_client()
        rs = c3.get(
            "/api/sesion",
            headers={"Authorization": f"Bearer {tok2}", "Origin": "https://localhost"},
        )
        self.assertEqual(rs.status_code, 200)
        self.assertTrue(rs.get_json()["autenticado"])
        self.assertIsNone(rs.headers.get("Set-Cookie"))
        self.assertEqual(rs.headers.get("Access-Control-Allow-Origin"), "https://localhost")

        # Logout revoca el token Bearer
        c3.post("/api/logout", headers={"Authorization": f"Bearer {tok2}"})
        rs2 = c3.get("/api/sesion", headers={"Authorization": f"Bearer {tok2}"})
        self.assertFalse(rs2.get_json()["autenticado"])

    def test_respaldos_zip_sqlite_sha256_y_persistencia(self):
        sa = self._crear_superadmin()
        hdr = {"Authorization": f"Bearer {sa['auth_token']}"}

        rp = self.client.get("/api/plataforma/persistencia", headers=hdr)
        self.assertEqual(rp.status_code, 200)
        self.assertEqual(rp.get_json()["archivos"]["proveedor_activo"], "local")

        rc = self.client.post("/api/plataforma/respaldos/crear", headers=hdr)
        self.assertEqual(rc.status_code, 201, rc.get_data(as_text=True))
        nombre = rc.get_json()["respaldo"]["archivo"]

        rz = self.client.get(f"/api/plataforma/respaldos/{nombre}/descargar", headers=hdr)
        self.assertEqual(rz.status_code, 200)
        self.assertEqual(rz.mimetype, "application/zip")
        rz.close()

        rs = self.client.get(f"/api/plataforma/respaldos/{nombre}/sha256", headers=hdr)
        self.assertEqual(rs.status_code, 200)
        self.assertIn(nombre, rs.get_data(as_text=True))
        rs.close()

        rd = self.client.get(f"/api/plataforma/respaldos/{nombre}/sqlite", headers=hdr)
        self.assertEqual(rd.status_code, 200)
        self.assertEqual(rd.mimetype, "application/vnd.sqlite3")
        self.assertTrue(rd.data.startswith(b"SQLite format 3\x00"))
        rd.close()

    def test_enlaces_oficiales_y_lecturas_comunicado(self):
        sa = self._crear_superadmin()
        hdr_sa = {"Authorization": f"Bearer {sa['auth_token']}"}
        self._crear_docente_activo(sa["auth_token"])

        # Enlaces sembrados (incluye UNEM y UPEL)
        re_list = self.client.get("/api/enlaces-oficiales", headers=hdr_sa)
        self.assertEqual(re_list.status_code, 200)
        urls = {e["url"] for e in re_list.get_json()["enlaces"]}
        self.assertIn("https://www.mppe.gob.ve", urls)
        self.assertIn("https://www.mpppst.gob.ve", urls)
        self.assertIn("https://unem.edu.ve", urls)
        self.assertIn("https://upel.edu.ve", urls)

        # Comunicado y seguimiento de lecturas
        rc = self.client.post("/api/plataforma/comunicados", json={
            "titulo": "Prueba de notificación",
            "mensaje": "Mensaje de prueba",
            "tipo": "comunicado_plataforma",
            "prioridad": "importante",
            "audiencia": "todos",
        }, headers=hdr_sa)
        self.assertEqual(rc.status_code, 201)
        cid = rc.get_json()["comunicado_id"]

        # Docente lee comunicado
        cd = self.app.test_client()
        rl = cd.post("/api/login", json={"identificador": "30000111", "password": "DocenteClave#2026"})
        hdr_doc = {"Authorization": f"Bearer {rl.get_json()['auth_token']}"}
        self.assertEqual(cd.post(f"/api/notificaciones/{cid}/leer", headers=hdr_doc).status_code, 200)

        det = self.client.get(f"/api/plataforma/comunicados/{cid}/lecturas", headers=hdr_sa)
        self.assertEqual(det.status_code, 200)
        self.assertEqual(det.get_json()["total_lecturas"], 1)
        self.assertEqual(det.get_json()["lecturas"][0]["email"], "docente@evaluacdr.test")

    def test_centro_recursos_pdf_flujo_aprobacion_e_inmutabilidad(self):
        sa = self._crear_superadmin()
        hdr_sa = {"Authorization": f"Bearer {sa['auth_token']}"}
        self._crear_docente_activo(sa["auth_token"])

        cd = self.app.test_client()
        rl = cd.post("/api/login", json={"identificador": "docente@evaluacdr.test", "password": "DocenteClave#2026"})
        hdr_doc = {"Authorization": f"Bearer {rl.get_json()['auth_token']}"}

        # Categorías sembradas (5)
        cats = cd.get("/api/recursos/categorias", headers=hdr_doc).get_json()["categorias"]
        self.assertEqual(len(cats), 5)

        base_pub = cd.get("/api/recursos?categoria=marco-legal", headers=hdr_doc).get_json()["recursos"]
        base_ids = {r["id"] for r in base_pub}

        # Bloquear archivo falso / ejecutable
        bad = cd.post("/api/recursos", data={
            "categoria_slug": "marco-legal",
            "titulo": "Archivo falso",
            "tipo_recurso": "archivo_pdf",
            "archivo": (io.BytesIO(b"MZfakeexe"), "malware.pdf"),
        }, content_type="multipart/form-data", headers=hdr_doc)
        self.assertEqual(bad.status_code, 400)

        # Subida de PDF válido por docente -> pendiente_revision
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
        ok = cd.post("/api/recursos", data={
            "categoria_slug": "marco-legal",
            "subcategoria": "Ley Orgánica de Educación (2009)",
            "titulo": "LOE 2009 (Prueba)",
            "tipo_recurso": "archivo_pdf",
            "fuente_oficial": "Gaceta Oficial (prueba)",
            "archivo": (io.BytesIO(pdf_bytes), "loe_2009.pdf"),
        }, content_type="multipart/form-data", headers=hdr_doc)
        self.assertEqual(ok.status_code, 201, ok.get_data(as_text=True))
        rid = ok.get_json()["id"]
        self.assertEqual(ok.get_json()["estado"], "pendiente_revision")

        # No visible en listado público aún
        pub = cd.get("/api/recursos?categoria=marco-legal", headers=hdr_doc).get_json()["recursos"]
        self.assertNotIn(rid, {r["id"] for r in pub})

        # Superadmin aprueba
        ra = self.client.put(f"/api/recursos/{rid}/revisar", json={"accion": "aprobar"}, headers=hdr_sa)
        self.assertEqual(ra.status_code, 200)

        # Visible, legible inline (/ver) y descargable (/descargar)
        pub2 = cd.get("/api/recursos?categoria=marco-legal", headers=hdr_doc).get_json()["recursos"]
        self.assertEqual(len(pub2), len(base_ids) + 1)
        self.assertIn(rid, {r["id"] for r in pub2})
        rv = cd.get(f"/api/recursos/{rid}/ver", headers=hdr_doc)
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(rv.mimetype, "application/pdf")
        rv.close()
        rd = cd.get(f"/api/recursos/{rid}/descargar", headers=hdr_doc)
        self.assertEqual(rd.status_code, 200)
        self.assertIn("attachment", rd.headers.get("Content-Disposition", ""))
        rd.close()

        # Auditoría resource_events inmutable
        con = self.db.conectar()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM resource_events WHERE resource_id = ?", (rid,))
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
