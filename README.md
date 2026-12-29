# EvalúaCDR v1.0

Plataforma venezolana de gestión académica institucional y docente (**offline-first**).

## Alcance académico v1.0
- **Educación Inicial**: registro descriptivo continuo (escala oficial sujeta a validación curricular MPPE).
- **Educación Primaria**: escala cualitativa **A–E**.
- **Educación Media General**: escala cuantitativa **1–20**.
- **Educación Media Técnica**: escala cuantitativa **1–20** + rúbricas prácticas y ponderaciones configurables.
- **Tres momentos pedagógicos configurables**: el docente o administrador puede denominarlos *Primer/Segundo/Tercer Momento*, *Lapso*, *Período* o etiqueta personalizada.

## Módulos
- **Inicio**: KPIs reales, actividad auditada, calendario académico real y acceso rápido.
- **Mi institución**: ficha institucional, miembros/roles, calendarios oficiales publicados, períodos y eventos locales.
- **Gestión docente**: expediente único (datos personales, formación, competencias, experiencia, documentos versionados), disponibilidad (propone → revisa → aprueba), asignaciones, sustituciones e historial profesional.
- **Estudiantes**: grupos (4 niveles), matrícula, cédula/C.E. con historial inmutable y movimientos.
- **Evaluación**: currículo configurable, rúbricas técnicas, actividades, resultados por escala, cierre y rectificaciones inmutables.
- **Boletines e informes**: consolidación por 3 momentos, versionado SHA-256 y **PDF 100% local offline**.
- **Documentación operativa v1**: institucional, estudiantil (restringida) y plantillas internas *(Centro de Recursos pospuesto a Etapa 2)*.

## Acceso online (en vivo)
- **URL pública HTTPS (Blitz.cloud):** https://evaluacdr.rapperssocials.prod.page
- **Panel de control / variables de entorno:** https://dashboard.blitz.cloud/apps/ab1fef8d-da84-48ea-8fa8-23773139ae5e?tab=environment

## Despliegue alternativo (Render / Docker)
[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/nestoranzola481-cyber/EvaluaCDR)

Variables de entorno configurables:
- `EVALUACDR_DATA_DIR` (por defecto `~/.evaluacdr`)
- `EVALUACDR_SECRET_KEY` (autogenerada en local si no se define)
- `EVALUACDR_DEBUG=0`
- `EVALUACDR_COOKIE_SECURE=1` en HTTPS

## Instaladores (EXE y APK)
El flujo [`.github/workflows/build-release.yml`](.github/workflows/build-release.yml) ejecuta las pruebas automatizadas, compila **`EvaluaCDR.exe`** (Windows) y **`app-debug.apk`** (Android Capacitor), y al crear un tag `v*` los publica automáticamente en **Releases**.

## Pruebas locales
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s backend/tests -v
python desktop_launcher.py
```
