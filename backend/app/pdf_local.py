"""Generador local de PDF (PDF 1.4) sin dependencias externas.

Permite emitir boletines e informes de EvalúaCDR completamente offline en
Android/Termux, APK y Windows EXE sin depender de internet ni librerías nativas.
"""

import textwrap
from datetime import datetime


def _escapar_pdf_texto(texto):
    """Convierte Unicode español a WinAnsi/latin-1 y escapa caracteres PDF."""
    if texto is None:
        texto = ""
    s = str(texto)
    reemplazos = {
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "•": "-",
        "·": "-",
        "…": "...",
        "º": "o",
        "ª": "a",
    }
    for origen, destino in reemplazos.items():
        s = s.replace(origen, destino)
    raw = s.encode("latin-1", errors="replace").decode("latin-1")
    return raw.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _LienzoPDF:
    """Constructor mínimo de páginas tamaño Carta (612 x 792 pt)."""

    ANCHO = 612
    ALTO = 792
    MARGEN_X = 42
    MARGEN_SUP = 44
    MARGEN_INF = 48

    def __init__(self):
        self.paginas = []
        self.comandos = []
        self.y = self.ALTO - self.MARGEN_SUP
        self.nueva_pagina()

    def nueva_pagina(self):
        if self.comandos:
            self.paginas.append("\n".join(self.comandos))
        self.comandos = []
        self.y = self.ALTO - self.MARGEN_SUP

    def asegurar_espacio(self, alto_necesario):
        if self.y - alto_necesario < self.MARGEN_INF:
            self.nueva_pagina()

    def rect(self, x, y, w, h, rgb_relleno=None, rgb_borde=None, grosor=0.7):
        partes = []
        if rgb_relleno:
            partes.append(f"{rgb_relleno[0]:.3f} {rgb_relleno[1]:.3f} {rgb_relleno[2]:.3f} rg")
        if rgb_borde:
            partes.append(f"{rgb_borde[0]:.3f} {rgb_borde[1]:.3f} {rgb_borde[2]:.3f} RG")
            partes.append(f"{grosor:.2f} w")
        op = "B" if (rgb_relleno and rgb_borde) else ("f" if rgb_relleno else "S")
        partes.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}")
        self.comandos.append(" ".join(partes))

    def linea(self, x1, y1, x2, y2, rgb=(0.80, 0.84, 0.90), grosor=0.6):
        self.comandos.append(
            f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG {grosor:.2f} w "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S"
        )

    def texto(self, x, y, cadena, tam=10, fuente="F1", rgb=(0.08, 0.14, 0.25)):
        esc = _escapar_pdf_texto(cadena)
        self.comandos.append(
            f"BT /{fuente} {tam:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET"
        )

    def compilar(self):
        if self.comandos:
            self.paginas.append("\n".join(self.comandos))

        objetos = []

        def agregar(contenido_bytes):
            objetos.append(contenido_bytes)
            return len(objetos)

        f1 = agregar(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        f2 = agregar(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

        paginas_ids = []
        placeholder_pages = agregar(b"")

        for contenido in self.paginas:
            stream_bytes = contenido.encode("latin-1", errors="replace")
            c_id = agregar(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"\nendstream"
            )
            p_id = agregar(
                f"<< /Type /Page /Parent {placeholder_pages} 0 R "
                f"/MediaBox [0 0 {self.ANCHO} {self.ALTO}] "
                f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> "
                f"/Contents {c_id} 0 R >>".encode("ascii")
            )
            paginas_ids.append(p_id)

        kids = " ".join(f"{pid} 0 R" for pid in paginas_ids)
        objetos[placeholder_pages - 1] = (
            f"<< /Type /Pages /Kids [{kids}] /Count {len(paginas_ids)} >>".encode("ascii")
        )
        catalog_id = agregar(f"<< /Type /Catalog /Pages {placeholder_pages} 0 R >>".encode("ascii"))

        salida = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, cuerpo in enumerate(objetos, 1):
            offsets.append(len(salida))
            salida.extend(f"{idx} 0 obj\n".encode("ascii"))
            salida.extend(cuerpo)
            salida.extend(b"\nendobj\n")

        xref_pos = len(salida)
        salida.extend(f"xref\n0 {len(objetos) + 1}\n".encode("ascii"))
        salida.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            salida.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        salida.extend(
            f"trailer\n<< /Size {len(objetos) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
        )
        return bytes(salida)


def generar_pdf_boletin(snapshot):
    """Construye el PDF de un boletín/informe a partir del snapshot validado.

    Respeta estrictamente las 4 escalas permitidas y los 3 momentos pedagógicos.
    """
    pdf = _LienzoPDF()
    azul = (0.06, 0.15, 0.34)
    azul_real = (0.08, 0.38, 0.90)
    amarillo = (0.98, 0.82, 0.09)
    rojo = (0.81, 0.07, 0.15)
    gris = (0.35, 0.42, 0.52)
    fondo_suave = (0.94, 0.96, 1.0)

    # Franja tricolor venezolana superior + cabecera azul institucional
    w_util = pdf.ANCHO - 2 * pdf.MARGEN_X
    pdf.rect(pdf.MARGEN_X, pdf.y - 6, w_util / 3, 5, rgb_relleno=amarillo)
    pdf.rect(pdf.MARGEN_X + w_util / 3, pdf.y - 6, w_util / 3, 5, rgb_relleno=azul_real)
    pdf.rect(pdf.MARGEN_X + 2 * w_util / 3, pdf.y - 6, w_util / 3, 5, rgb_relleno=rojo)
    pdf.y -= 10

    pdf.rect(pdf.MARGEN_X, pdf.y - 54, w_util, 54, rgb_relleno=azul)
    institucion = snapshot.get("institucion", {})
    pdf.texto(pdf.MARGEN_X + 14, pdf.y - 22, "EVALUACDR - BOLETIN E INFORME ACADEMICO", tam=13, fuente="F2", rgb=(1, 1, 1))
    pdf.texto(
        pdf.MARGEN_X + 14,
        pdf.y - 38,
        f"{institucion.get('nombre', 'Institución educativa')} | Código: {institucion.get('codigo') or 'N/D'}",
        tam=9.5,
        rgb=(0.86, 0.91, 0.98),
    )
    pdf.texto(
        pdf.MARGEN_X + 14,
        pdf.y - 49,
        f"Versión #{snapshot.get('version_number', 1)} | Estado: {str(snapshot.get('estado', 'emitido')).upper()}",
        tam=8,
        rgb=(0.98, 0.88, 0.45),
    )
    pdf.y -= 66

    # Datos del estudiante y contexto
    est = snapshot.get("estudiante", {})
    ctx = snapshot.get("contexto", {})
    pdf.rect(pdf.MARGEN_X, pdf.y - 64, w_util, 64, rgb_relleno=fondo_suave, rgb_borde=(0.78, 0.84, 0.94))
    pdf.texto(pdf.MARGEN_X + 12, pdf.y - 16, f"Estudiante: {est.get('nombre_completo', '')}", tam=10, fuente="F2")
    pdf.texto(pdf.MARGEN_X + 340, pdf.y - 16, f"ID vigente: {est.get('identificacion_vigente', '')}", tam=9.5, fuente="F2", rgb=azul_real)
    pdf.texto(pdf.MARGEN_X + 12, pdf.y - 32, f"Nivel: {ctx.get('nivel', '')} | Grado/Año: {ctx.get('grado_anio', '')} | Sección: {ctx.get('seccion', '')}", tam=9, rgb=gris)
    pdf.texto(pdf.MARGEN_X + 340, pdf.y - 32, f"N.º de lista: {est.get('numero_lista') or '-'}", tam=9, rgb=gris)
    pdf.texto(pdf.MARGEN_X + 12, pdf.y - 48, f"Período: {ctx.get('periodo_nombre', '')} | Escala: {ctx.get('escala_etiqueta', '')}", tam=9, rgb=gris)
    pdf.texto(pdf.MARGEN_X + 340, pdf.y - 48, f"Emitido: {snapshot.get('emitido_en', datetime.now().isoformat()[:16])}", tam=8.5, rgb=gris)
    pdf.y -= 78

    # Nombres configurables de los 3 momentos pedagógicos
    momentos = snapshot.get("momentos", [
        {"numero": 1, "nombre": "Momento 1"},
        {"numero": 2, "nombre": "Momento 2"},
        {"numero": 3, "nombre": "Momento 3"},
    ])
    nivel = ctx.get("nivel", "")

    if nivel == "Inicial":
        pdf.texto(pdf.MARGEN_X, pdf.y, "REGISTRO DESCRIPTIVO DEL DESARROLLO Y APRENDIZAJES", tam=10, fuente="F2", rgb=azul)
        pdf.y -= 16
        for fila in snapshot.get("areas", []):
            pdf.asegurar_espacio(64)
            pdf.texto(pdf.MARGEN_X + 4, pdf.y, fila.get("area", ""), tam=9.5, fuente="F2")
            pdf.y -= 13
            for m in momentos:
                num = str(m.get("numero"))
                texto_m = fila.get("momentos", {}).get(num, {}).get("observacion") or "Sin registro."
                lineas = textwrap.wrap(f"{m.get('nombre')}: {texto_m}", width=96)
                for ln in lineas:
                    pdf.asegurar_espacio(14)
                    pdf.texto(pdf.MARGEN_X + 10, pdf.y, ln, tam=8.5, rgb=gris)
                    pdf.y -= 11
            pdf.linea(pdf.MARGEN_X, pdf.y - 2, pdf.MARGEN_X + w_util, pdf.y - 2)
            pdf.y -= 10
    else:
        # Cabecera de tabla para Primaria (A-E), Media General (1-20) y Media Técnica (1-20 + rúbricas)
        col_area = pdf.MARGEN_X + 6
        col_m1 = pdf.MARGEN_X + 210
        col_m2 = pdf.MARGEN_X + 300
        col_m3 = pdf.MARGEN_X + 390
        col_res = pdf.MARGEN_X + 474

        pdf.rect(pdf.MARGEN_X, pdf.y - 22, w_util, 22, rgb_relleno=azul_real)
        pdf.texto(col_area, pdf.y - 14, "Area / Asignatura", tam=8.5, fuente="F2", rgb=(1, 1, 1))
        for idx, col_x in enumerate((col_m1, col_m2, col_m3)):
            nombre_m = momentos[idx].get("nombre", f"Momento {idx + 1}")[:15] if idx < len(momentos) else f"Momento {idx + 1}"
            pdf.texto(col_x, pdf.y - 14, nombre_m, tam=8, fuente="F2", rgb=(1, 1, 1))
        etiqueta_res = "Síntesis" if nivel == "Primaria" else "Final"
        pdf.texto(col_res, pdf.y - 14, etiqueta_res, tam=8.5, fuente="F2", rgb=(1, 1, 1))
        pdf.y -= 26

        for idx_f, fila in enumerate(snapshot.get("areas", [])):
            pdf.asegurar_espacio(36)
            if idx_f % 2 == 1:
                pdf.rect(pdf.MARGEN_X, pdf.y - 16, w_util, 18, rgb_relleno=(0.96, 0.97, 0.99))
            pdf.texto(col_area, pdf.y - 10, str(fila.get("area", ""))[:36], tam=8.5, fuente="F2")
            ms = fila.get("momentos", {})
            for idx_m, col_x in enumerate((col_m1, col_m2, col_m3)):
                val = ms.get(str(idx_m + 1), {}).get("valor")
                pdf.texto(col_x + 8, pdf.y - 10, "-" if val is None else str(val), tam=8.5)
            pdf.texto(col_res + 6, pdf.y - 10, "-" if fila.get("resumen") is None else str(fila.get("resumen")), tam=8.5, fuente="F2", rgb=azul)
            pdf.y -= 18

            obs_area = fila.get("observacion")
            if obs_area:
                for ln in textwrap.wrap(f"Obs.: {obs_area}", width=98):
                    pdf.asegurar_espacio(12)
                    pdf.texto(col_area + 6, pdf.y - 6, ln, tam=7.5, rgb=gris)
                    pdf.y -= 10

            criterios = fila.get("criterios_tecnicos") or []
            for crit in criterios:
                pdf.asegurar_espacio(12)
                linea_c = f"  * {crit.get('criterio', '')}: {crit.get('puntaje', '-')} ({crit.get('ponderacion', '-')}%)"
                pdf.texto(col_area + 6, pdf.y - 6, linea_c[:98], tam=7.5, rgb=gris)
                pdf.y -= 10

            pdf.linea(pdf.MARGEN_X, pdf.y, pdf.MARGEN_X + w_util, pdf.y)
            pdf.y -= 4

    # Motivo de rectificación si aplica
    if snapshot.get("motivo_rectificacion"):
        pdf.asegurar_espacio(36)
        pdf.y -= 10
        pdf.rect(pdf.MARGEN_X, pdf.y - 26, w_util, 26, rgb_relleno=(1.0, 0.96, 0.88), rgb_borde=(0.88, 0.65, 0.16))
        pdf.texto(
            pdf.MARGEN_X + 10,
            pdf.y - 16,
            f"Rectificación: {str(snapshot['motivo_rectificacion'])[:88]}",
            tam=8,
            rgb=(0.55, 0.35, 0.04),
        )
        pdf.y -= 34

    # Pie normativo obligatorio (no inventa formato oficial)
    pdf.asegurar_espacio(52)
    pdf.y -= 18
    pdf.linea(pdf.MARGEN_X, pdf.y, pdf.MARGEN_X + w_util, pdf.y, rgb=azul_real, grosor=1.0)
    pdf.y -= 14
    pdf.texto(
        pdf.MARGEN_X,
        pdf.y,
        f"Emitido por: {snapshot.get('emitido_por_nombre', 'Usuario autorizado')} | "
        f"Huella SHA-256: {str(snapshot.get('sha256_parcial', ''))[:24]}",
        tam=7.5,
        rgb=gris,
    )
    pdf.y -= 11
    pdf.texto(
        pdf.MARGEN_X,
        pdf.y,
        "Aviso: Modelo operativo interno de EvalúaCDR. Formato oficial, firmas y reglas de promoción "
        "sujetas a validación con la normativa vigente del MPPE.",
        tam=7,
        rgb=gris,
    )

    return pdf.compilar()
