# -*- mode: python ; coding: utf-8 -*-
"""Especificación PyInstaller para generar EvaluaCDR.exe (Windows)."""

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]

datas = [
    (str(ROOT / "frontend"), "frontend"),
    (str(ROOT / "catalogs"), "catalogs"),
    (str(ROOT / "backend" / "app"), "backend/app"),
]

hiddenimports = [
    "flask",
    "werkzeug",
    "jinja2",
    "db",
    "rbac",
    "security",
    "domain_rules",
    "pdf_local",
    "backup_service",
    "storage_service",
    "modules.institucion_extra",
    "modules.docentes_extra",
    "modules.estudiantes",
    "modules.evaluacion",
    "modules.boletines",
    "modules.gobierno_institucional",
    "modules.recursos",
    "modules.sistema",
]

a = Analysis(
    [str(ROOT / "desktop_launcher.py")],
    pathex=[str(ROOT), str(ROOT / "backend" / "app")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="EvaluaCDR",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "frontend" / "assets" / "icons" / "evaluacdr.ico"),
)
