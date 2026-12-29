# EvalúaCDR — Estado de Auditoría Actualizado (v1.0)

Fecha: 2026-12-28
Snapshot de respaldo previo: `backups/snapshot_20261228_222954/`

## Clasificación actualizada de requisitos

| Módulo / Requisito | Estado | Evidencia / Archivos |
|---|---|---|
| Alcance estricto v1: Inicial, Primaria, Media General, Media Técnica | **IMPLEMENTADO** | `CHECK` en `db.py`, `domain_rules.py`, UI y pruebas en `backend/tests/test_core_v1.py`. |
| Escala Primaria `A–E`, Media General `1–20`, Media Técnica `1–20` + rúbricas/ponderaciones configurables | **IMPLEMENTADO** | `domain_rules.py`, `modules/evaluacion.py`, `modules/boletines.py`. |
| Educación Inicial (descriptiva; escala oficial sin inventar) | **PENDIENTE DE VALIDACIÓN** (flujo descriptivo **IMPLEMENTADO**) | Solo permite observaciones descriptivas hasta validación curricular MPPE. |
| Tres momentos pedagógicos | **IMPLEMENTADO** (etiquetas por defecto configurables; nombres oficiales **PENDIENTE DE VALIDACIÓN**) | Tabla `pedagogical_moments` y endpoints `/momentos`. |
| Marco legal venezolano (Constitución, LOE, LOPNNA, Delitos Informáticos, Infogobierno, Mensajes de Datos) | **PENDIENTE DE VALIDACIÓN** | Requiere verificación en Gaceta Oficial y revisión legal antes de usar datos reales. |
| Mi institución: ficha, miembros/roles, calendarios oficiales, períodos, eventos, KPIs | **IMPLEMENTADO** (API + UI; pruebas Flask completas **NO VERIFICADO** aquí por ausencia de Flask en AntiGem) | `app.py`, `modules/institucion_extra.py`, `frontend/js/modules_ui.js`. |
| Gestión docente: perfil, formación, competencias, experiencia, documentos versionados | **IMPLEMENTADO** | `app.py`, `frontend/js/app.js`. |
| Gestión docente: disponibilidad, asignaciones, sustituciones, historial | **IMPLEMENTADO** (API + UI) | `modules/docentes_extra.py`, `frontend/js/modules_ui.js`. |
| Estudiantes: cédula/C.E., historial inmutable, matrícula, movimientos, representantes, grupos | **IMPLEMENTADO** (API + UI) | `modules/estudiantes.py`, `frontend/js/modules_ui.js`. |
| Evaluación: actividades, resultados por nivel, cierre y rectificaciones inmutables | **IMPLEMENTADO** (API + UI) | `modules/evaluacion.py`, `frontend/js/modules_ui.js`. |
| Boletines e informes: 3 momentos, versionado, SHA-256 y PDF 100% local offline | **IMPLEMENTADO** (PDF verificado por prueba unitaria; formato oficial MPPE **PENDIENTE DE VALIDACIÓN**) | `pdf_local.py`, `modules/boletines.py`. |
| Documentación operativa v1 (sin Centro de Recursos) | **IMPLEMENTADO** | `modules/sistema.py`, `frontend/js/modules_ui.js`. |
| Centro de Recursos / Biblioteca | **PROPUESTO** (Etapa 2) | Excluido expresamente de v1. |
| Seguridad: CSRF, rate-limit en `/api/login`, cookies/debug por env, headers, auditoría inmutable, tokens de recuperación con hash, `secret_key` autogenerado | **IMPLEMENTADO** | `security.py`, `app.py`, `db.py`, `modules/sistema.py`. |
| Offline-first y sync idempotente (sin «última escritura gana») | **IMPLEMENTADO** (backend + Service Worker + UI de estado/conflictos) | `domain_rules.py`, `modules/sistema.py`, `frontend/sw.js`. |
| Respaldos coherentes (SQLite + docs + manifiesto SHA-256) y restauración | **IMPLEMENTADO** (verificado en prueba unitaria) | `backup_service.py`, `backup_cli.py`, `modules/sistema.py`. |
| Empaquetado **EXE** (Windows) y **APK** (Android) | **CONFIGURADO** (pendiente ejecutar en CI con Windows/Java/Gradle) | `desktop_launcher.py`, `packaging/windows/EvaluaCDR.spec`, `packaging/android/capacitor.config.json`, `.github/workflows/build-release.yml`. |

## Depuración aplicada a las maquetas visuales
Se conservó la identidad visual solicitada (paleta azul institucional + acento tricolor discreto, logo vectorial propio `logo-evaluacdr.svg`, login dividido, sidebar azul oscuro, 4 KPIs de colores, 4 modalidades permitidas, calendario y navegación móvil) y se eliminaron los datos mezclados de IA:
- Eliminados: red social en "Mi perfil" (seguidores, siguiendo, me gusta, publicaciones), chat/mensajería ("Comunidad Hip-Hop"), botones OAuth (Google/Microsoft/Apple), fechas repetidas en calendario y boletín de 2 trimestres.
- Corregido: boletín y evaluación estrictamente con **3 momentos pedagógicos configurables**; calendario generado con aritmética real de `Date`; 6 `confirm()` y 1 `alert()` nativos reemplazados por modales/toasts propios (`ecConfirm`, `ecToast`).
