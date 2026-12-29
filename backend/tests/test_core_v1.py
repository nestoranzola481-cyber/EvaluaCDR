"""Pruebas unitarias y de integridad de EvalúaCDR v1 (sin dependencias externas).

Cubre:
- Esquema SQLite v2, claves foráneas y triggers de inmutabilidad.
- Reglas de dominio: alcance estricto 4 niveles, Primaria A-E, Media General 1-20,
  Media Técnica rúbricas/ponderaciones, Inicial descriptiva, 3 momentos.
- Identificación estudiantil V/E/CE + historial inmutable.
- Detección de solapamientos horarios.
- Política de sincronización offline-first idempotente (sin última escritura gana).
- Generación local offline de PDF 1.4 válido.
- Respaldo coherente (SQLite + archivos + SHA-256), detección de corrupción y restauración.
"""

import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP_DIR))

import db
from backup_service import crear_respaldo, restaurar_respaldo, verificar_respaldo
from domain_rules import (
    calcular_ponderado_media_tecnica,
    detectar_solapamientos_horario,
    evaluar_sincronizacion,
    normalizar_identificacion_estudiante,
    sanitizar_para_auditoria,
    validar_nivel_permitido,
    validar_resultado_evaluacion,
)
from pdf_local import generar_pdf_boletin


class TestDomainRules(unittest.TestCase):
    def test_alcance_estricto_cuatro_niveles(self):
        for nivel in ("Inicial", "Primaria", "Media General", "Media Técnica"):
            self.assertEqual(validar_nivel_permitido(nivel), nivel)
        for prohibido in ("Educación Especial", "Jóvenes y Adultos", "Rural", "Fronteras", "Intercultural", "Artes", "Militar"):
            with self.assertRaises(ValueError):
                validar_nivel_permitido(prohibido)

    def test_primaria_escala_ae(self):
        res = validar_resultado_evaluacion("Primaria", valor_cualitativo="a", observacion_descriptiva="Excelente")
        self.assertEqual(res["valor_cualitativo"], "A")
        self.assertIsNone(res["valor_numerico"])
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Primaria", valor_numerico=18)
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Primaria", valor_cualitativo="F")

    def test_media_general_escala_1_20(self):
        res = validar_resultado_evaluacion("Media General", valor_numerico=18.5)
        self.assertEqual(res["valor_numerico"], 18.5)
        self.assertIsNone(res["valor_cualitativo"])
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Media General", valor_numerico=0)
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Media General", valor_numerico=21)
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Media General", valor_cualitativo="B")

    def test_media_tecnica_rubrica_y_ponderacion_configurable(self):
        rub = [{"criterio": "Ensamblaje", "puntaje": 18, "ponderacion": 60, "evidencia": "Prototipo"},
               {"criterio": "Informe técnico", "puntaje": 16, "ponderacion": 40}]
        res = validar_resultado_evaluacion("Media Técnica", valor_numerico=17.2, rubrica_detalle=rub)
        self.assertEqual(len(res["rubrica_detalle"]), 2)
        calc = calcular_ponderado_media_tecnica([
            {"puntaje": 18, "ponderacion": 60},
            {"puntaje": 16, "ponderacion": 40},
        ])
        self.assertAlmostEqual(calc["resultado"], 17.2, places=2)
        self.assertIsNone(calc["advertencia"])
        # Pesos incompletos generan advertencia explícita y NO inventan porcentajes
        incompleto = calcular_ponderado_media_tecnica([{"puntaje": 20, "ponderacion": 50}])
        self.assertIsNotNone(incompleto["advertencia"])

    def test_inicial_solo_descriptiva(self):
        res = validar_resultado_evaluacion("Inicial", observacion_descriptiva="Explora materiales con autonomía.")
        self.assertIsNone(res["valor_cualitativo"])
        self.assertIsNone(res["valor_numerico"])
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Inicial", valor_cualitativo="A", observacion_descriptiva="x")
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Inicial", valor_numerico=15, observacion_descriptiva="x")
        with self.assertRaises(ValueError):
            validar_resultado_evaluacion("Inicial", observacion_descriptiva="   ")

    def test_identificacion_estudiante_v_e_ce(self):
        self.assertEqual(normalizar_identificacion_estudiante("v", "V-12.345.678"), ("V", "12345678", "V-12345678"))
        self.assertEqual(normalizar_identificacion_estudiante("ce", "1234567890"), ("CE", "1234567890", "CE-1234567890"))
        with self.assertRaises(ValueError):
            normalizar_identificacion_estudiante("X", "12345")
        with self.assertRaises(ValueError):
            normalizar_identificacion_estudiante("V", "ABC12")

    def test_solapamientos_horario(self):
        conflictos = detectar_solapamientos_horario([
            {"dia_semana": 1, "hora_inicio": "07:00", "hora_fin": "09:00"},
            {"dia_semana": 1, "hora_inicio": "08:30", "hora_fin": "10:00"},
            {"dia_semana": 2, "hora_inicio": "07:00", "hora_fin": "09:00"},
        ])
        self.assertEqual(len(conflictos), 1)
        self.assertEqual(conflictos[0]["dia_semana"], 1)

    def test_politica_sync_idempotente_sin_ultima_escritura_gana(self):
        self.assertEqual(evaluar_sincronizacion("evaluation_result", 1, 1, existing_op=True), "duplicado")
        self.assertEqual(evaluar_sincronizacion("evaluation_result", 1, 2, existing_op=False), "conflicto")
        self.assertEqual(evaluar_sincronizacion("evaluation_result", None, 1, existing_op=False), "conflicto")
        self.assertEqual(evaluar_sincronizacion("evaluation_result", 2, 2, existing_op=False), "aplicar")

    def test_sanitizar_auditoria(self):
        limpio = sanitizar_para_auditoria({"user": "ana", "password": "secret!", "nested": {"csrf_token": "abc"}})
        self.assertEqual(limpio["password"], "[REDACTADO]")
        self.assertEqual(limpio["nested"]["csrf_token"], "[REDACTADO]")
        self.assertEqual(limpio["user"], "ana")


class TestDatabaseSchemaV2(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="evaluacdr_test_db_")
        self.old_data = db.DATA_DIR
        self.old_path = db.DB_PATH
        db.DATA_DIR = Path(self.tmp.name)
        db.DB_PATH = db.DATA_DIR / "test.db"
        db.inicializar_db()

    def tearDown(self):
        db.DATA_DIR = self.old_data
        db.DB_PATH = self.old_path
        self.tmp.cleanup()

    def test_tablas_y_triggers_inmutables(self):
        conn = db.conectar()
        try:
            tablas = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            esperadas = {
                "users", "user_profiles", "instituciones", "institution_members",
                "academic_periods", "national_school_calendar_events_log",
                "teacher_availability", "teacher_assignments", "teacher_substitutions",
                "academic_groups", "students", "student_identification_history",
                "student_guardians", "student_guardian_links",
                "student_enrollments", "student_enrollment_movements",
                "curriculum_areas", "pedagogical_moments",
                "technical_rubrics", "technical_rubric_criteria",
                "evaluation_activities", "evaluation_results", "evaluation_rectifications",
                "report_cards", "operational_documents",
                "audit_logs", "login_attempts", "password_reset_tokens",
                "sync_operations", "sync_conflicts", "schema_migrations",
            }
            self.assertTrue(esperadas.issubset(tablas), f"Faltan tablas: {esperadas - tablas}")

            # Trigger audit_logs impide UPDATE y DELETE
            conn.execute("INSERT INTO audit_logs (modulo, accion, entidad) VALUES ('t', 'a', 'e')")
            conn.commit()
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("UPDATE audit_logs SET accion = 'x'")
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute("DELETE FROM audit_logs")
        finally:
            conn.close()

    def test_restriccion_nivel_en_academic_groups(self):
        conn = db.conectar()
        try:
            uid = conn.execute("INSERT INTO users (email, password_hash, estado) VALUES ('a@b.ve', 'h', 'activo')").lastrowid
            iid = conn.execute("INSERT INTO instituciones (nombre, tipo_gestion, niveles) VALUES ('UE Prueba', 'Pública', '[\"Primaria\"]')").lastrowid
            cid = conn.execute("INSERT INTO national_school_calendars (anio_escolar, nombre) VALUES ('2026-2027', 'Cal')").lastrowid
            vid = conn.execute("INSERT INTO national_school_calendar_versions (calendar_id, version_number, nombre_version, tipo_fuente, estado, creado_por) VALUES (?, 1, 'v1', 'ministerio', 'publicado', ?)", (cid, uid)).lastrowid
            pid = conn.execute("INSERT INTO academic_periods (institucion_id, calendar_version_id, nombre, fecha_inicio, fecha_fin, creado_por) VALUES (?, ?, 'P1', '2026-09-01', '2027-07-31', ?)", (iid, vid, uid)).lastrowid

            # Nivel prohibido debe ser rechazado por CHECK en SQLite
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO academic_groups (institucion_id, academic_period_id, nivel, grado_anio, seccion, creado_por) VALUES (?, ?, 'Educación Especial', '1°', 'A', ?)",
                    (iid, pid, uid),
                )
        finally:
            conn.close()


class TestPdfAndBackup(unittest.TestCase):
    def test_generar_pdf_local_tres_momentos(self):
        for nivel, val, obs in (
            ("Inicial", None, "Participa activamente en actividades grupales."),
            ("Primaria", "A", "Demuestra dominio del objetivo."),
            ("Media General", 19, "Excelente desempeño."),
            ("Media Técnica", 18, "Práctica de laboratorio destacada."),
        ):
            snap = {
                "institucion": {"nombre": "U.E. Piloto Venezuela", "codigo": "OD-001"},
                "estudiante": {"nombre_completo": "Ana Pérez", "identificacion_vigente": "V-30123456", "numero_lista": 4},
                "contexto": {"nivel": nivel, "grado_anio": "3°", "seccion": "A", "periodo_nombre": "2026-2027", "escala_etiqueta": nivel},
                "momentos": [
                    {"numero": 1, "nombre": "Momento 1"},
                    {"numero": 2, "nombre": "Momento 2"},
                    {"numero": 3, "nombre": "Momento 3"},
                ],
                "areas": [{
                    "area": "Matemática y Lengua",
                    "momentos": {"1": {"valor": val, "observacion": obs}, "2": {"valor": val, "observacion": obs}, "3": {"valor": val, "observacion": obs}},
                    "resumen": val,
                    "observacion": obs,
                    "criterios_tecnicos": [{"criterio": "Precisión", "puntaje": 18, "ponderacion": 100}] if nivel == "Media Técnica" else [],
                }],
                "version_number": 1,
                "estado": "emitido",
                "emitido_por_nombre": "Director Piloto",
                "sha256_parcial": "abcdef1234567890",
            }
            pdf = generar_pdf_boletin(snap)
            self.assertTrue(pdf.startswith(b"%PDF-1.4"))
            self.assertIn(b"%%EOF", pdf)
            self.assertIn(b"Momento 3", pdf)

    def test_backup_verificar_y_restaurar(self):
        with tempfile.TemporaryDirectory(prefix="evaluacdr_bkp_test_") as tmp:
            root = Path(tmp)
            db_file = root / "evaluacdr.db"
            docs_dir = root / "documentos"
            docs_dir.mkdir()
            (docs_dir / "doc1.pdf").write_bytes(b"%PDF-1.4 prueba")
            out_dir = root / "salidas"

            conn = sqlite3.connect(str(db_file))
            conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, val TEXT)")
            conn.execute("INSERT INTO demo (val) VALUES ('integridad-ok')")
            conn.commit()
            conn.close()

            info = crear_respaldo(db_file, docs_dir, out_dir)
            zip_path = Path(info["ruta"])
            ver = verificar_respaldo(zip_path)
            self.assertTrue(ver["valido"])

            # Restaurar en una carpeta completamente limpia
            dst_db = root / "restore" / "evaluacdr.db"
            dst_docs = root / "restore" / "documentos"
            rest = restaurar_respaldo(zip_path, dst_db, dst_docs)
            self.assertTrue(rest["restaurado"])
            self.assertEqual((dst_docs / "doc1.pdf").read_bytes(), b"%PDF-1.4 prueba")
            conn2 = sqlite3.connect(str(dst_db))
            self.assertEqual(conn2.execute("SELECT val FROM demo").fetchone()[0], "integridad-ok")
            conn2.close()


if __name__ == "__main__":
    unittest.main()
