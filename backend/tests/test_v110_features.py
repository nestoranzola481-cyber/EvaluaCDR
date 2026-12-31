"""Pruebas v1.1.0: sin fechas futuras, CRUD/Archivados/Eliminar/Recuperar en Enlaces y
Centro de Recursos Profesor Gil Pereira, IPASME/Miranda/Patria y semilla Marco Legal PDF."""

import io
import os
import sqlite3
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
import sys

BACKEND_APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(BACKEND_APP))


class TestV110Features(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ec_v110_")
        os.environ["EVALUACDR_DATA_DIR"] = self.tmp.name
        os.environ["EVALUACDR_SECRET_KEY"] = "test-secret-v110-key-not-for-prod"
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

        from domain_rules import hoy_ve
        self.hoy = hoy_ve()
        self.manana = (self.hoy + timedelta(days=1)).isoformat()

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
        return {"Authorization": f"Bearer {r.get_json()['auth_token']}"}

    def test_enlaces_sin_fecha_futura_crud_archivar_recuperar_eliminar(self):
        hdr = self._crear_superadmin()

        # Enlaces base incluyen IPASME, Miranda y Sistema Patria
        rl = self.client.get("/api/enlaces-oficiales", headers=hdr)
        self.assertEqual(rl.status_code, 200)
        urls = {e["url"] for e in rl.get_json()["enlaces"]}
        for esperada in (
            "http://ipasme.gob.ve",
            "http://www.miranda.gob.ve",
            "https://www.patria.org.ve",
            "https://unem.edu.ve",
            "https://upel.edu.ve",
        ):
            self.assertIn(esperada, urls)

        # Rechazar fecha futura y fecha anterior a 1900 en creación
        bad = self.client.post("/api/plataforma/enlaces-oficiales", json={
            "titulo": "Enlace futuro",
            "organismo": "OTRO",
            "url": "https://ejemplo-prueba.gob.ve",
            "fecha_verificacion": self.manana,
        }, headers=hdr)
        self.assertEqual(bad.status_code, 400)
        self.assertIn("día actual", bad.get_json()["error"])

        bad_old = self.client.post("/api/plataforma/enlaces-oficiales", json={
            "titulo": "Enlace antiguo",
            "organismo": "OTRO",
            "url": "https://ejemplo-prueba-old.gob.ve",
            "fecha_verificacion": "1899-12-31",
        }, headers=hdr)
        self.assertEqual(bad_old.status_code, 400)
        self.assertIn("1900-01-01", bad_old.get_json()["error"])

        # Crear válido con fecha de hoy
        ok = self.client.post("/api/plataforma/enlaces-oficiales", json={
            "titulo": "CDCE Prueba",
            "organismo": "ZONA_CDCE",
            "url": "https://ejemplo-prueba.gob.ve",
            "fecha_verificacion": self.hoy.isoformat(),
        }, headers=hdr)
        self.assertEqual(ok.status_code, 201)
        lid = ok.get_json()["id"]

        # Rechazar fecha futura en edición
        bad_edit = self.client.put(f"/api/plataforma/enlaces-oficiales/{lid}", json={
            "fecha_verificacion": "2027-12-30",
        }, headers=hdr)
        self.assertEqual(bad_edit.status_code, 400)

        # Editar válido
        ed = self.client.put(f"/api/plataforma/enlaces-oficiales/{lid}", json={
            "titulo": "CDCE Prueba Editado",
        }, headers=hdr)
        self.assertEqual(ed.status_code, 200)

        # Archivar y verificar que aparece en Archivados
        self.assertEqual(self.client.delete(f"/api/plataforma/enlaces-oficiales/{lid}", headers=hdr).status_code, 200)
        arch = self.client.get("/api/enlaces-oficiales?estado=archivado", headers=hdr).get_json()["enlaces"]
        self.assertEqual([e["id"] for e in arch], [lid])

        # Intentar recrear URL archivada informa dónde está
        dup = self.client.post("/api/plataforma/enlaces-oficiales", json={
            "titulo": "Duplicado",
            "organismo": "ZONA_CDCE",
            "url": "https://ejemplo-prueba.gob.ve",
        }, headers=hdr)
        self.assertEqual(dup.status_code, 409)
        self.assertIn("Archivados", dup.get_json()["error"])

        # Recuperar
        self.assertEqual(self.client.put(f"/api/plataforma/enlaces-oficiales/{lid}", json={"estado": "activo"}, headers=hdr).status_code, 200)

        # Eliminar definitivamente y volver a crear la misma URL
        self.assertEqual(self.client.delete(f"/api/plataforma/enlaces-oficiales/{lid}?permanente=1", headers=hdr).status_code, 200)
        ok2 = self.client.post("/api/plataforma/enlaces-oficiales", json={
            "titulo": "CDCE Recreado",
            "organismo": "ZONA_CDCE",
            "url": "https://ejemplo-prueba.gob.ve",
            "fecha_verificacion": self.hoy.isoformat(),
        }, headers=hdr)
        self.assertEqual(ok2.status_code, 201)

    def test_validacion_fecha_futura_formacion_y_documento_docente(self):
        hdr = self._crear_superadmin()

        # Formación académica rechaza año futuro (y valida que no exista NameError de anio_validado)
        rf = self.client.post("/api/docente/formacion", json={
            "nivel_academico": "Universitario",
            "titulo_obtenido": "Licenciado",
            "institucion": "UPEL",
            "estado_estudio": "culminado",
            "anio_inicio": self.hoy.year + 1,
        }, headers=hdr)
        self.assertEqual(rf.status_code, 400)

        # Documento docente rechaza fecha_emision futura pero permite fecha_vencimiento futura
        pdf = b"%PDF-1.4\n%%EOF\n"
        bad_doc = self.client.post("/api/docente/documentos", data={
            "categoria": "academicos",
            "tipo_documento": "Título",
            "nombre_documento": "Prueba futuro",
            "fecha_emision": self.manana,
            "archivo": (io.BytesIO(pdf), "t.pdf"),
        }, content_type="multipart/form-data", headers=hdr)
        self.assertEqual(bad_doc.status_code, 400)
        self.assertIn("emisión", bad_doc.get_json()["error"])

        ok_doc = self.client.post("/api/docente/documentos", data={
            "categoria": "academicos",
            "tipo_documento": "Constancia",
            "nombre_documento": "Prueba vencimiento futuro OK",
            "fecha_emision": self.hoy.isoformat(),
            "fecha_vencimiento": self.manana,
            "archivo": (io.BytesIO(pdf), "c.pdf"),
        }, content_type="multipart/form-data", headers=hdr)
        self.assertEqual(ok_doc.status_code, 201, ok_doc.get_data(as_text=True))

    def test_centro_gil_pereira_semilla_y_crud_completo(self):
        hdr = self._crear_superadmin()

        cat_resp = self.client.get("/api/recursos/categorias", headers=hdr)
        self.assertEqual(cat_resp.status_code, 200)
        self.assertEqual(cat_resp.get_json()["nombre_centro"], "Centro de Recursos Profesor Gil Pereira")

        recs = self.client.get("/api/recursos?categoria=marco-legal", headers=hdr).get_json()["recursos"]
        # 7 PDFs reales verificados + 4 enlaces oficiales de referencia
        self.assertEqual(len(recs), 11)
        pdfs = [r for r in recs if r["tipo_recurso"] == "archivo_pdf"]
        self.assertEqual(len(pdfs), 7)

        # Descargar uno de los PDFs sembrados (LOE 2009)
        loe = next(r for r in pdfs if "Educación (2009)" in r["titulo"])
        dl = self.client.get(f"/api/recursos/{loe['id']}/ver", headers=hdr)
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.data.startswith(b"%PDF-"))
        dl.close()

        # Editar, archivar, recuperar y eliminar definitivamente un recurso sembrado
        self.assertEqual(self.client.put(f"/api/recursos/{loe['id']}", json={"fuente_oficial": "G.O. N° 5.929 Ext. verificada"}, headers=hdr).status_code, 200)
        self.assertEqual(self.client.put(f"/api/recursos/{loe['id']}/revisar", json={"accion": "archivar"}, headers=hdr).status_code, 200)

        arch = self.client.get("/api/recursos?estado=archivado", headers=hdr).get_json()["recursos"]
        self.assertEqual(len(arch), 1)

        self.assertEqual(self.client.put(f"/api/recursos/{loe['id']}/revisar", json={"accion": "recuperar"}, headers=hdr).status_code, 200)
        self.assertEqual(len(self.client.get("/api/recursos?estado=archivado", headers=hdr).get_json()["recursos"]), 0)

        # Eliminar definitivamente y confirmar que NO reaparece ni en archivados ni tras re-consultar (no re-siembra)
        self.assertEqual(self.client.delete(f"/api/recursos/{loe['id']}", headers=hdr).status_code, 200)
        self.assertEqual(len(self.client.get("/api/recursos?estado=archivado", headers=hdr).get_json()["recursos"]), 0)
        self.assertEqual(len(self.client.get("/api/recursos?categoria=marco-legal", headers=hdr).get_json()["recursos"]), 10)

        # Verificar que auditoría resource_events sigue intacta e inmutable
        con = self.db.conectar()
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("DELETE FROM resource_events WHERE resource_id = ?", (loe["id"],))
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()
