"""Pruebas end-to-end HTTP completas con Flask test_client (requiere Flask/Werkzeug)."""

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))


class TestEvaluaCDRE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import flask  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Flask no instalado en este entorno.")

        cls.tmp = tempfile.TemporaryDirectory(prefix="evaluacdr_e2e_")
        os.environ["EVALUACDR_DATA_DIR"] = cls.tmp.name
        os.environ["EVALUACDR_DEBUG"] = "0"

        import db
        db.DATA_DIR = Path(cls.tmp.name)
        db.DB_PATH = db.DATA_DIR / "evaluacdr.db"
        db.inicializar_db()

        import app as flask_app_mod
        import bootstrap_owner
        flask_app_mod.RUTA_DOCUMENTOS_DOCENTE = db.DATA_DIR / "documentos" / "docentes"
        bootstrap_owner.crear_propietario(
            "owner@evaluacdr.test", "V-10000001", "Néstor", "Propietario", "ClaveSegura2026!"
        )
        cls.app = flask_app_mod.app
        cls.app.config["TESTING"] = True

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tmp"):
            cls.tmp.cleanup()

    def _login(self, client, identificador, password):
        r = client.post("/api/login", json={"identificador": identificador, "password": password})
        return r

    def _headers(self, token):
        return {"X-CSRF-Token": token}

    def test_flujo_completo_v1(self):
        c_owner = self.app.test_client()
        c_doc = self.app.test_client()
        c_ext = self.app.test_client()

        # 1. Endpoints públicos y shell
        self.assertEqual(c_owner.get("/").status_code, 200)
        self.assertEqual(c_owner.get("/manifest.json").status_code, 200)
        self.assertEqual(c_owner.get("/sw.js").status_code, 200)
        self.assertEqual(c_owner.get("/api/estado").get_json()["version"], "1.0.9")
        self.assertEqual(len(c_owner.get("/api/catalogos/venezuela").get_json()["estados"]), 24)
        self.assertEqual(c_owner.get("/api/catalogos/telefonia").status_code, 200)

        # 2. Registro de docente y usuario externo (pendientes por defecto)
        r_reg = c_doc.post("/api/registro", json={
            "cedula": "V-20000002", "nombres": "Ana", "apellidos": "Docente",
            "correo": "ana@evaluacdr.test", "password": "ClaveDocente2026!",
            "confirmar_password": "ClaveDocente2026!",
        })
        self.assertEqual(r_reg.status_code, 201)
        doc_uid = r_reg.get_json()["id"]

        r_reg2 = c_ext.post("/api/registro", json={
            "cedula": "V-30000003", "nombres": "Luis", "apellidos": "Externo",
            "correo": "luis@evaluacdr.test", "password": "ClaveExterno2026!",
            "confirmar_password": "ClaveExterno2026!",
        })
        self.assertEqual(r_reg2.status_code, 201)
        ext_uid = r_reg2.get_json()["id"]

        # 3. Rate limit en login (5 fallos -> 429)
        for _ in range(5):
            r_bad = c_ext.post("/api/login", json={"identificador": "ratelimit@evaluacdr.test", "password": "mal"})
            self.assertEqual(r_bad.status_code, 401)
        self.assertEqual(
            c_ext.post("/api/login", json={"identificador": "ratelimit@evaluacdr.test", "password": "mal"}).status_code,
            429,
        )

        # 4. Login propietario y validación CSRF
        r_own = self._login(c_owner, "owner@evaluacdr.test", "ClaveSegura2026!")
        self.assertEqual(r_own.status_code, 200)
        tok_own = r_own.get_json()["csrf_token"]
        self.assertTrue(tok_own)

        # Sin CSRF debe rechazar 403
        self.assertEqual(c_owner.post("/api/instituciones", json={}).status_code, 403)

        # Activar docente y usuario externo desde consola plataforma
        self.assertEqual(
            c_owner.put(f"/api/plataforma/usuarios/{doc_uid}/estado", json={"estado": "activo"}, headers=self._headers(tok_own)).status_code,
            200,
        )
        self.assertEqual(
            c_owner.put(f"/api/plataforma/usuarios/{ext_uid}/estado", json={"estado": "activo"}, headers=self._headers(tok_own)).status_code,
            200,
        )

        # 5. Recuperación de contraseña con token temporal
        r_tok = c_owner.post(f"/api/plataforma/usuarios/{ext_uid}/token-recuperacion", headers=self._headers(tok_own))
        self.assertEqual(r_tok.status_code, 201)
        codigo = r_tok.get_json()["codigo_temporal"]
        self.assertEqual(
            c_ext.post("/api/restablecer-clave", json={
                "codigo": codigo, "nueva_password": "NuevaClave2026!", "confirmar_password": "NuevaClave2026!"
            }).status_code,
            200,
        )
        # Reuso del mismo código debe fallar
        self.assertEqual(
            c_ext.post("/api/restablecer-clave", json={
                "codigo": codigo, "nueva_password": "OtraClave2026!", "confirmar_password": "OtraClave2026!"
            }).status_code,
            400,
        )

        # 6. Calendario oficial publicado (por superadmin heredando calendar_manager)
        cal_id = c_owner.post("/api/calendarios", json={
            "jurisdiccion": "nacional", "anio_escolar": "2026-2027", "nombre": "Calendario Nacional Prueba"
        }, headers=self._headers(tok_own)).get_json()["calendar_id"]
        ver_id = c_owner.post(f"/api/calendarios/{cal_id}/versiones", json={
            "nombre_version": "Resolución Oficial Prueba", "tipo_fuente": "ministerio",
            "organismo_emisor": "MPPE", "fuente_oficial": "Gaceta Oficial Prueba",
            "fecha_inicio_vigencia": "2026-09-01", "fecha_fin_vigencia": "2027-07-31",
        }, headers=self._headers(tok_own)).get_json()["version_id"]
        self.assertEqual(
            c_owner.put(f"/api/calendarios/versiones/{ver_id}/estado", json={"estado": "publicado"}, headers=self._headers(tok_own)).status_code,
            200,
        )

        # 7. Institución, período, evento y aislamiento multiinstitucional
        r_inst = c_owner.post("/api/instituciones", json={
            "nombre": "U.E. Piloto Venezuela", "codigo": "OD-E2E-1", "tipo_gestion": "Pública",
            "pais": "Venezuela", "estado": "Distrito Capital", "municipio": "Libertador",
            "niveles": ["Inicial", "Primaria", "Media General", "Media Técnica"],
        }, headers=self._headers(tok_own))
        self.assertEqual(r_inst.status_code, 201)
        inst_id = r_inst.get_json()["id"]

        # Usuario externo NO debe poder leer la institución de owner
        r_ext_log = self._login(c_ext, "luis@evaluacdr.test", "NuevaClave2026!")
        self.assertEqual(r_ext_log.status_code, 200)
        self.assertEqual(c_ext.get(f"/api/instituciones/{inst_id}").status_code, 404)
        self.assertEqual(c_ext.get(f"/api/instituciones/{inst_id}/estudiantes").status_code, 404)

        # Vincular docente
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/miembros", json={
                "identificador": "V-20000002", "rol": "docente", "estado": "activo"
            }, headers=self._headers(tok_own)).status_code,
            201,
        )

        # Período académico dentro de versión publicada
        r_per = c_owner.post(f"/api/instituciones/{inst_id}/periodos", json={
            "calendar_version_id": ver_id, "nombre": "Año Escolar 2026-2027",
            "tipo": "anual", "fecha_inicio": "2026-09-15", "fecha_fin": "2027-07-15",
        }, headers=self._headers(tok_own))
        self.assertEqual(r_per.status_code, 201)
        per_id = r_per.get_json()["periodo_id"]

        # 8. Tres momentos: docente PUEDE renombrar (Lapso/Período/Momento), NO cerrar
        r_doc_log = self._login(c_doc, "ana@evaluacdr.test", "ClaveDocente2026!")
        tok_doc = r_doc_log.get_json()["csrf_token"]
        momentos = c_doc.get(f"/api/instituciones/{inst_id}/periodos/{per_id}/momentos").get_json()["momentos"]
        self.assertEqual(len(momentos), 3)
        m1_id = momentos[0]["id"]

        self.assertEqual(
            c_doc.put(f"/api/instituciones/{inst_id}/momentos/{m1_id}", json={"nombre": "Primer Lapso"}, headers=self._headers(tok_doc)).status_code,
            200,
        )
        # Docente no puede cerrar momento
        self.assertEqual(
            c_doc.put(f"/api/instituciones/{inst_id}/momentos/{m1_id}", json={"estado": "cerrado"}, headers=self._headers(tok_doc)).status_code,
            403,
        )

        # 9. Disponibilidad docente -> aprobar por admin
        r_disp = c_doc.post(f"/api/instituciones/{inst_id}/mi-disponibilidad", json={
            "academic_period_id": per_id,
            "franjas": [{"dia_semana": 1, "hora_inicio": "07:00", "hora_fin": "12:00", "tipo_actividad": "docencia", "turno": "manana"}],
        }, headers=self._headers(tok_doc))
        self.assertEqual(r_disp.status_code, 201)
        avail_id = r_disp.get_json()["availability_id"]
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/disponibilidades/{avail_id}/revisar", json={"decision": "aprobada"}, headers=self._headers(tok_own)).status_code,
            200,
        )

        # 10. Grupo (Primaria), currículo, asignación, estudiante (CE -> V con historial)
        grp_id = c_owner.post(f"/api/instituciones/{inst_id}/grupos", json={
            "academic_period_id": per_id, "nivel": "Primaria", "grado_anio": "5° Grado", "seccion": "A",
        }, headers=self._headers(tok_own)).get_json()["group_id"]
        # Nivel excluido rechazado
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/grupos", json={
                "academic_period_id": per_id, "nivel": "Educación Especial", "grado_anio": "1°", "seccion": "A",
            }, headers=self._headers(tok_own)).status_code,
            400,
        )
        area_id = c_owner.post(f"/api/instituciones/{inst_id}/curriculo", json={
            "nivel": "Primaria", "nombre": "Matemática",
        }, headers=self._headers(tok_own)).get_json()["area_id"]
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/asignaciones", json={
                "academic_period_id": per_id, "group_id": grp_id, "curriculum_area_id": area_id,
                "docente_user_id": doc_uid, "dia_semana": 1, "hora_inicio": "07:00", "hora_fin": "09:00",
            }, headers=self._headers(tok_own)).status_code,
            201,
        )
        # Solapamiento horario debe dar 409
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/asignaciones", json={
                "academic_period_id": per_id, "group_id": grp_id, "curriculum_area_id": area_id,
                "docente_user_id": doc_uid, "dia_semana": 1, "hora_inicio": "08:00", "hora_fin": "10:00",
            }, headers=self._headers(tok_own)).status_code,
            409,
        )

        # Inscribir estudiante con CE y luego actualizar a V
        r_est = c_owner.post(f"/api/instituciones/{inst_id}/estudiantes", json={
            "tipo_identificacion": "CE", "numero_identificacion": "11612345678",
            "nombres": "Carlos", "apellidos": "Pérez", "group_id": grp_id, "numero_lista": 1,
        }, headers=self._headers(tok_own))
        self.assertEqual(r_est.status_code, 201)
        stu_id = r_est.get_json()["student_id"]
        self.assertEqual(
            c_owner.put(f"/api/instituciones/{inst_id}/estudiantes/{stu_id}/identificacion", json={
                "tipo_identificacion": "V", "numero_identificacion": "32123456", "motivo": "Cedulación oficial",
            }, headers=self._headers(tok_own)).status_code,
            200,
        )
        hist = c_owner.get(f"/api/instituciones/{inst_id}/estudiantes/{stu_id}/historial").get_json()
        self.assertEqual(len(hist["identificaciones_anteriores"]), 1)

        # 11. Evaluación Primaria A-E + cierre + rectificación inmutable
        act_id = c_doc.post(f"/api/instituciones/{inst_id}/actividades", json={
            "group_id": grp_id, "moment_id": m1_id, "curriculum_area_id": area_id, "titulo": "Diagnóstico",
        }, headers=self._headers(tok_doc)).get_json()["activity_id"]
        # Nota numérica en Primaria rechazada
        self.assertEqual(
            c_doc.post(f"/api/instituciones/{inst_id}/actividades/{act_id}/resultados", json={
                "resultados": [{"student_id": stu_id, "valor_numerico": 18}],
            }, headers=self._headers(tok_doc)).status_code,
            400,
        )
        # Escala A-E aceptada
        self.assertEqual(
            c_doc.post(f"/api/instituciones/{inst_id}/actividades/{act_id}/resultados", json={
                "resultados": [{"student_id": stu_id, "valor_cualitativo": "B", "observacion_descriptiva": "Buen avance."}],
            }, headers=self._headers(tok_doc)).status_code,
            200,
        )
        res_id = c_doc.get(f"/api/instituciones/{inst_id}/actividades/{act_id}/resultados").get_json()["resultados"][0]["result_id"]

        # Admin cierra el momento -> docente no puede sobreescribir silenciosamente
        self.assertEqual(
            c_owner.put(f"/api/instituciones/{inst_id}/momentos/{m1_id}", json={"estado": "cerrado"}, headers=self._headers(tok_own)).status_code,
            200,
        )
        self.assertEqual(
            c_doc.post(f"/api/instituciones/{inst_id}/actividades/{act_id}/resultados", json={
                "resultados": [{"student_id": stu_id, "valor_cualitativo": "A"}],
            }, headers=self._headers(tok_doc)).status_code,
            409,
        )
        # Rectificación formal por admin
        self.assertEqual(
            c_owner.post(f"/api/instituciones/{inst_id}/resultados/{res_id}/rectificar", json={
                "valor_cualitativo": "A", "observacion_descriptiva": "Evidencia verificada.", "motivo": "Revisión de portafolio",
            }, headers=self._headers(tok_own)).status_code,
            200,
        )

        # 12. Boletín versionado + PDF local real offline
        r_bol = c_owner.post(f"/api/instituciones/{inst_id}/boletines", json={
            "student_id": stu_id, "group_id": grp_id, "academic_period_id": per_id,
        }, headers=self._headers(tok_own))
        self.assertEqual(r_bol.status_code, 201)
        bol_id = r_bol.get_json()["report_card_id"]
        r_pdf = c_owner.get(f"/api/instituciones/{inst_id}/boletines/{bol_id}/pdf")
        self.assertEqual(r_pdf.status_code, 200)
        self.assertEqual(r_pdf.mimetype, "application/pdf")
        self.assertTrue(r_pdf.data.startswith(b"%PDF-1.4"))
        self.assertIn(b"Primer Lapso", r_pdf.data)

        # 13. Documentación operativa (magic bytes + acceso estudiantil restringido)
        r_doc_bad = c_owner.post(
            f"/api/instituciones/{inst_id}/documentacion",
            data={"titulo": "Falso", "alcance": "institucional", "archivo": (io.BytesIO(b"no-pdf"), "fake.pdf")},
            headers=self._headers(tok_own),
            content_type="multipart/form-data",
        )
        self.assertEqual(r_doc_bad.status_code, 400)
        r_doc_ok = c_owner.post(
            f"/api/instituciones/{inst_id}/documentacion",
            data={"titulo": "Expediente", "alcance": "estudiantil", "archivo": (io.BytesIO(b"%PDF-1.4 ok"), "exp.pdf")},
            headers=self._headers(tok_own),
            content_type="multipart/form-data",
        )
        self.assertEqual(r_doc_ok.status_code, 201)
        doc_op_id = r_doc_ok.get_json()["document_id"]
        # Docente no descarga documento estudiantil restringido
        self.assertEqual(c_doc.get(f"/api/instituciones/{inst_id}/documentacion/{doc_op_id}/descargar").status_code, 403)
        self.assertEqual(c_owner.get(f"/api/instituciones/{inst_id}/documentacion/{doc_op_id}/descargar").status_code, 200)

        # 14. Sync idempotente y conflictos aislados
        r_sync = c_doc.post("/api/sync/cola", json={"operaciones": [
            {"client_op_id": "op-1", "entity_type": "evaluation_result", "operation": "update", "base_version": 1, "server_version": 2, "institucion_id": inst_id, "payload": {"nota": "A"}},
            {"client_op_id": "op-1", "entity_type": "evaluation_result", "operation": "update", "base_version": 1, "server_version": 2, "institucion_id": inst_id, "payload": {"nota": "A"}},
        ]}, headers=self._headers(tok_doc))
        self.assertEqual(r_sync.status_code, 200)
        estados = [x["estado"] for x in r_sync.get_json()["resultados"]]
        self.assertEqual(estados, ["conflicto", "duplicado_ignorado"])
        # Externo no ve el conflicto de otra institución
        self.assertEqual(len(c_ext.get("/api/sync/conflictos").get_json()["conflictos"]), 0)

        # 15. KPIs reales y respaldos coherentes
        resumen = c_owner.get(f"/api/instituciones/{inst_id}/resumen").get_json()
        self.assertEqual(resumen["kpis"]["estudiantes_registrados"], 1)
        self.assertEqual(resumen["kpis"]["boletines_emitidos"], 1)

        r_bkp = c_owner.post("/api/plataforma/respaldos/crear", headers=self._headers(tok_own))
        self.assertEqual(r_bkp.status_code, 201)
        nombre_bkp = r_bkp.get_json()["respaldo"]["archivo"]
        r_ver = c_owner.post(f"/api/plataforma/respaldos/{nombre_bkp}/verificar", headers=self._headers(tok_own))
        self.assertTrue(r_ver.get_json()["valido"])
        self.assertEqual(c_owner.get(f"/api/plataforma/respaldos/{nombre_bkp}/descargar").status_code, 200)

        # 16. Comunicados y notificaciones del superadmin (con fuente oficial obligatoria)
        # Docente no puede publicar comunicados
        self.assertEqual(
            c_doc.post("/api/plataforma/comunicados", json={
                "titulo": "No permitido", "mensaje": "Intento docente",
            }, headers=self._headers(tok_doc)).status_code,
            403,
        )
        # Aviso oficial sin fuente debe rechazarse
        self.assertEqual(
            c_owner.post("/api/plataforma/comunicados", json={
                "titulo": "Resolución", "mensaje": "Detalle", "tipo": "aviso_oficial_referencia",
            }, headers=self._headers(tok_own)).status_code,
            400,
        )
        # Publicación válida con fuente oficial
        r_com = c_owner.post("/api/plataforma/comunicados", json={
            "titulo": "Orientaciones Pedagógicas",
            "mensaje": "Favor revisar el cronograma oficial vigente.",
            "tipo": "aviso_oficial_referencia",
            "prioridad": "importante",
            "audiencia": "todos",
            "fuente_oficial": "Circular MPPE de prueba",
        }, headers=self._headers(tok_own))
        self.assertEqual(r_com.status_code, 201)
        com_id = r_com.get_json()["comunicado_id"]

        # Solo administradores: docente no la ve
        c_owner.post("/api/plataforma/comunicados", json={
            "titulo": "Solo Admins", "mensaje": "Interno", "audiencia": "administradores",
        }, headers=self._headers(tok_own))

        notif_doc = c_doc.get("/api/notificaciones").get_json()
        self.assertEqual(notif_doc["no_leidas"], 1)
        self.assertEqual(notif_doc["notificaciones"][0]["titulo"], "Orientaciones Pedagógicas")
        self.assertEqual(
            c_doc.post(f"/api/notificaciones/{com_id}/leer", headers=self._headers(tok_doc)).status_code,
            200,
        )
        self.assertEqual(c_doc.get("/api/notificaciones").get_json()["no_leidas"], 0)
        self.assertEqual(
            c_owner.put(f"/api/plataforma/comunicados/{com_id}/archivar", headers=self._headers(tok_own)).status_code,
            200,
        )
        self.assertEqual(len(c_doc.get("/api/notificaciones").get_json()["notificaciones"]), 0)


class TestSetupPropietarioInicial(unittest.TestCase):
    def setUp(self):
        try:
            import flask  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Flask no instalado en este entorno.")

        self.tmp = tempfile.TemporaryDirectory(prefix="evaluacdr_setup_")
        import db
        import app as flask_app_mod

        self.old_data = db.DATA_DIR
        self.old_path = db.DB_PATH
        self.old_code = os.environ.pop("EVALUACDR_SETUP_CODE", None)

        db.DATA_DIR = Path(self.tmp.name)
        db.DB_PATH = db.DATA_DIR / "evaluacdr.db"
        db.inicializar_db()
        self.app = flask_app_mod.app
        self.app.config["TESTING"] = True

    def tearDown(self):
        import db
        db.DATA_DIR = self.old_data
        db.DB_PATH = self.old_path
        if self.old_code is not None:
            os.environ["EVALUACDR_SETUP_CODE"] = self.old_code
        else:
            os.environ.pop("EVALUACDR_SETUP_CODE", None)
        self.tmp.cleanup()

    def test_activar_cuenta_pendiente_como_fundador_una_sola_vez(self):
        c = self.app.test_client()
        # 1. Al inicio no hay superadmin -> setup requerido
        st = c.get("/api/setup/estado").get_json()
        self.assertTrue(st["setup_requerido"])
        self.assertFalse(st["requiere_codigo"])

        # 2. Usuario se registra normal -> queda pendiente
        r_reg = c.post("/api/registro", json={
            "cedula": "V-11223344", "nombres": "Fundador", "apellidos": "Uno",
            "correo": "fundador@evaluacdr.ve", "password": "ClaveFundador2026!",
            "confirmar_password": "ClaveFundador2026!",
        })
        self.assertEqual(r_reg.status_code, 201)

        # 3. Intentar login avisa SETUP_REQUERIDO
        r_log = c.post("/api/login", json={"identificador": "fundador@evaluacdr.ve", "password": "ClaveFundador2026!"})
        self.assertEqual(r_log.status_code, 403)
        self.assertEqual(r_log.get_json().get("code"), "SETUP_REQUERIDO")

        # 4. Contraseña incorrecta NO permite robar la cuenta pendiente
        r_bad = c.post("/api/setup/propietario", json={
            "modo": "activar_existente", "identificador": "fundador@evaluacdr.ve", "password": "otra",
        })
        self.assertEqual(r_bad.status_code, 401)

        # 5. Contraseña correcta activa y promueve a superadmin e inicia sesión
        r_ok = c.post("/api/setup/propietario", json={
            "modo": "activar_existente", "identificador": "fundador@evaluacdr.ve", "password": "ClaveFundador2026!",
        })
        self.assertEqual(r_ok.status_code, 201)
        tok = r_ok.get_json()["csrf_token"]
        self.assertIn("superadmin", r_ok.get_json()["usuario"]["roles_plataforma"])

        # 6. Ya NO se permite repetir setup nunca más
        self.assertFalse(c.get("/api/setup/estado").get_json()["setup_requerido"])
        r_again = c.post("/api/setup/propietario", json={
            "modo": "crear", "cedula": "V-99999999", "nombres": "Otro", "apellidos": "Intento",
            "correo": "otro@evaluacdr.ve", "password": "ClaveLarga2026!", "confirmar_password": "ClaveLarga2026!",
        })
        self.assertEqual(r_again.status_code, 403)

        # 7. Próximo usuario registrado sí queda pendiente y el fundador lo aprueba
        c2 = self.app.test_client()
        u2_id = c2.post("/api/registro", json={
            "cedula": "V-55667788", "nombres": "Docente", "apellidos": "Nuevo",
            "correo": "docnuevo@evaluacdr.ve", "password": "ClaveDocNuevo2026!",
            "confirmar_password": "ClaveDocNuevo2026!",
        }).get_json()["id"]
        r_l2 = c2.post("/api/login", json={"identificador": "docnuevo@evaluacdr.ve", "password": "ClaveDocNuevo2026!"})
        self.assertEqual(r_l2.status_code, 403)
        self.assertNotEqual(r_l2.get_json().get("code"), "SETUP_REQUERIDO")

        usuarios = c.get("/api/plataforma/usuarios").get_json()
        self.assertEqual(usuarios["pendientes"], 1)
        self.assertEqual(usuarios["usuarios"][0]["id"], u2_id)
        self.assertEqual(
            c.put(f"/api/plataforma/usuarios/{u2_id}/estado", json={"estado": "activo"}, headers={"X-CSRF-Token": tok}).status_code,
            200,
        )
        self.assertEqual(
            c2.post("/api/login", json={"identificador": "docnuevo@evaluacdr.ve", "password": "ClaveDocNuevo2026!"}).status_code,
            200,
        )

    def test_crear_fundador_con_codigo_setup_obligatorio(self):
        os.environ["EVALUACDR_SETUP_CODE"] = "CLAVE-INSTALACION-99"
        c = self.app.test_client()
        self.assertTrue(c.get("/api/setup/estado").get_json()["requiere_codigo"])

        base_payload = {
            "modo": "crear", "cedula": "V-12340000", "nombres": "Néstor", "apellidos": "Fundador",
            "correo": "nestor@evaluacdr.ve", "password": "SuperClave2026!", "confirmar_password": "SuperClave2026!",
        }
        # Sin código o código erróneo -> 403
        self.assertEqual(c.post("/api/setup/propietario", json=base_payload).status_code, 403)
        self.assertEqual(c.post("/api/setup/propietario", json={**base_payload, "setup_code": "MAL"}).status_code, 403)
        # Con código correcto -> 201
        self.assertEqual(c.post("/api/setup/propietario", json={**base_payload, "setup_code": "CLAVE-INSTALACION-99"}).status_code, 201)


if __name__ == "__main__":
    unittest.main()
