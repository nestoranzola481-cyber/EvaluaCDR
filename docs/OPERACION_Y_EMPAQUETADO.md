# Operación, Respaldo y Empaquetado (APK / EXE) — EvalúaCDR v1.0

## 1. Arranque local (Termux / Linux / Windows)
```bash
pip install -r requirements.txt
# Opcional: crear el propietario superadmin en una base nueva
python backend/app/bootstrap_owner.py \
  --email propietario@tuinstitucion.edu.ve \
  --cedula V-12345678 \
  --nombres Nombre \
  --apellidos Apellido

# Iniciar servidor local
python desktop_launcher.py
```
Variables de entorno soportadas:
- `EVALUACDR_DATA_DIR`: carpeta privada de datos (por defecto `~/.evaluacdr`).
- `EVALUACDR_HOST` / `EVALUACDR_PORT`: host/puerto (por defecto `127.0.0.1:5000`).
- `EVALUACDR_DEBUG`: `0` por defecto (no activar en piloto/producción).
- `EVALUACDR_COOKIE_SECURE`: `1` cuando se despliegue detrás de HTTPS.
- `EVALUACDR_NO_BROWSER`: `1` para evitar abrir navegador automáticamente.

## 2. Respaldo y restauración (SQLite + documentos + SHA-256)
```bash
python backend/app/backup_cli.py crear
python backend/app/backup_cli.py verificar /ruta/evaluacdr_backup_*.zip
python backend/app/backup_cli.py restaurar /ruta/evaluacdr_backup_*.zip --confirmar-restauracion
```

## 3. Generación de instaladores **EXE** y **APK**
En este entorno Android/Termux no están instalados `java`, `gradle`, `rustc` ni PyInstaller para Windows, por lo que se dejó configurado un pipeline reproducible en [build-release.yml](../.github/workflows/build-release.yml):
1. Subir el repositorio a GitHub y crear un tag `v1.0.0` (o ejecutar `workflow_dispatch`).
2. **Windows EXE**: compila `dist/EvaluaCDR.exe` con PyInstaller usando [EvaluaCDR.spec](../packaging/windows/EvaluaCDR.spec) y [desktop_launcher.py](../desktop_launcher.py).
3. **Android APK**: empaqueta el shell con Capacitor usando [capacitor.config.json](../packaging/android/capacitor.config.json) y genera `app-debug.apk`.
   - **Nota técnica importante sobre APK offline**: el APK Capacitor contiene toda la UI (`frontend/`), caché offline y Service Worker. Para operar con la base SQLite directamente *dentro* del teléfono sin servidor externo, el siguiente paso al compilar en CI es conectar `backend` embebido (ej. Chaquopy/Termux local en `127.0.0.1:5000`) o apuntar el APK al servidor institucional LAN/HTTPS.

## 4. Verificación y pruebas
```bash
python -m py_compile backend/app/app.py backend/app/db.py backend/app/domain_rules.py backend/app/pdf_local.py backend/app/backup_service.py backend/app/security.py backend/app/modules/*.py desktop_launcher.py
node --check frontend/js/api.js
node --check frontend/js/modules_ui.js
node --check frontend/js/app.js
python -m unittest discover -s backend/tests -v
```
