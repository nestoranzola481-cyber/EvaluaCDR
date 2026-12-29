"""Motor RBAC configurable con alcances explícitos, cargos, delegaciones y soporte temporal.

IMPORTANTE: Este catálogo de roles, cargos y permisos es una PROPUESTA DE ARQUITECTURA
DE SOFTWARE para apoyar la organización escolar configurable de EvalúaCDR.
No constituye una obligación legal venezolana ni sustituye nombramientos oficiales.
"""

from datetime import date

# Catálogo atómico de permisos (separación estricta registrar / revisar / aprobar / cerrar / rectificar)
PERMISOS_CATALOGO = [
    ("institucion.ver", "institucion", "Consultar ficha y contexto de la institución."),
    ("institucion.editar", "institucion", "Editar datos generales de la institución."),
    ("miembros.ver", "institucion", "Consultar miembros vinculados a la institución."),
    ("miembros.gestionar", "institucion", "Vincular, suspender o reactivar miembros institucionales."),
    ("cargos.gestionar", "gobierno", "Configurar cargos, nombramientos, vigencias y permisos locales."),
    ("delegaciones.gestionar", "gobierno", "Emitir o revocar delegaciones temporales acotadas."),
    ("soporte.autorizar", "gobierno", "Autorizar o revocar accesos temporales de soporte técnico."),
    ("periodos.ver", "calendario", "Consultar períodos académicos y calendarios aplicables."),
    ("periodos.gestionar", "calendario", "Crear, actualizar o cerrar períodos académicos."),
    ("eventos.gestionar", "calendario", "Crear o eliminar eventos locales institucionales."),
    ("grupos.ver", "estudiantes", "Consultar grupos y secciones del ámbito autorizado."),
    ("grupos.gestionar", "estudiantes", "Crear o editar grupos y secciones."),
    ("estudiantes.ver", "estudiantes", "Consultar nómina básica de estudiantes autorizados."),
    ("estudiantes.matricular", "estudiantes", "Inscribir estudiantes y registrar movimientos de matrícula."),
    ("estudiantes.identificacion_editar", "estudiantes", "Actualizar cédula/C.E. vigente conservando historial."),
    ("estudiantes.historial_ver", "estudiantes", "Consultar identificaciones anteriores y representantes."),
    ("estudiantes.ver_propios", "estudiantes", "Consultar únicamente su propio expediente académico."),
    ("representantes.ver_vinculados", "estudiantes", "Consultar únicamente estudiantes con representación verificada."),
    ("curriculo.gestionar", "evaluacion", "Configurar áreas curriculares y rúbricas técnicas."),
    ("momentos.renombrar", "evaluacion", "Renombrar los 3 espacios evaluativos (Momento/Lapso/Período)."),
    ("momentos.cerrar", "evaluacion", "Cambiar fechas, cerrar o reabrir momentos pedagógicos."),
    ("evaluacion.ver", "evaluacion", "Consultar actividades y resultados del ámbito autorizado."),
    ("evaluacion.planificar", "evaluacion", "Crear actividades e instrumentos evaluativos."),
    ("evaluacion.registrar", "evaluacion", "Registrar o actualizar resultados en momentos abiertos."),
    ("evaluacion.revisar", "evaluacion", "Revisar evidencias y seguimiento sin alterar notas finales."),
    ("evaluacion.rectificar", "evaluacion", "Ejecutar rectificaciones auditadas sobre resultados cerrados."),
    ("boletines.ver", "boletines", "Consultar o descargar boletines de su ámbito autorizado."),
    ("boletines.emitir", "boletines", "Emitir o rectificar versiones de boletines."),
    ("boletines.ver_propios", "boletines", "Consultar únicamente sus boletines publicados."),
    ("documentacion.ver_institucional", "documentacion", "Consultar documentos institucionales y plantillas."),
    ("documentacion.ver_estudiantil", "documentacion", "Consultar documentos estudiantiles restringidos."),
    ("documentacion.subir", "documentacion", "Subir documentación operativa institucional o estudiantil."),
    ("disponibilidad.proponer", "docentes", "Proponer franjas de disponibilidad docente."),
    ("disponibilidad.revisar", "docentes", "Aprobar, rechazar o pedir cambios en disponibilidad."),
    ("asignaciones.ver", "docentes", "Consultar asignaciones docentes."),
    ("asignaciones.gestionar", "docentes", "Crear o modificar asignaciones docentes."),
    ("sustituciones.gestionar", "docentes", "Registrar sustituciones preservando autoría histórica."),
    ("auditoria.ver_institucional", "auditoria", "Consultar el registro inmutable de auditoría institucional."),
    ("consejos.participar", "participacion", "Consultar y aportar actas/acuerdos en espacios de participación."),
    ("solicitudes.tramitar", "administracion", "Registrar y dar seguimiento a solicitudes y constancias."),
]

# Roles funcionales reutilizables (cargo ≠ permiso)
ROLES_CATALOGO = [
    ("direccion", "Dirección (referencia)", "Máxima autoridad institucional en el modelo de referencia.", 1),
    ("subdireccion", "Subdirección (referencia)", "Apoyo directivo y supervisión según delegación o suplencia vigente.", 1),
    ("coordinacion_academica", "Coordinación académica", "Seguimiento pedagógico limitado a su ámbito asignado.", 1),
    ("coordinacion_evaluacion", "Coordinación de evaluación", "Seguimiento evaluativo y consolidación sin rectificación directa.", 1),
    ("coordinacion_seccional", "Coordinación seccional / año", "Seguimiento de secciones, docentes y estudiantes asignados.", 1),
    ("coordinacion_departamento", "Coordinación de departamento / área", "Seguimiento de docentes y actividades de su área.", 1),
    ("coordinacion_especialidad", "Coordinación de especialidad técnica", "Seguimiento de especialidades, talleres y evidencias de Media Técnica.", 1),
    ("coordinacion_laboratorio", "Coordinación de laboratorio / taller", "Organización de prácticas, disponibilidad y recursos asignados.", 1),
    ("coordinacion_convivencia", "Coordinación de convivencia estudiantil", "Seguimiento de incidencias y actuaciones autorizadas.", 1),
    ("secretaria", "Secretaría académica", "Matrícula, constancias y archivo; sin facultad para alterar notas.", 1),
    ("control_estudios", "Control de estudios", "Verificación de registros y consolidación; sin rectificación silenciosa.", 1),
    ("administracion_institucional", "Administración institucional", "Gestión administrativa sin acceso general a notas o datos sensibles.", 1),
    ("docente", "Docente", "Planificación, evaluación y expediente sobre grupos autorizados.", 1),
    ("estudiante", "Estudiante", "Consulta exclusiva de su propia trayectoria y boletines publicados.", 1),
    ("representante", "Representante", "Consulta exclusiva de representados con vínculo verificado y vigente.", 1),
    ("consejo_participacion", "Consejo educativo / estudiantil", "Espacio de actas, convocatorias y acuerdos; sin permisos administrativos.", 1),
]

# Permisos asignados por plantilla funcional
TODOS_LOS_PERMISOS_DIRECCION = [
    "institucion.ver", "institucion.editar",
    "miembros.ver", "miembros.gestionar",
    "cargos.gestionar", "delegaciones.gestionar", "soporte.autorizar",
    "periodos.ver", "periodos.gestionar", "eventos.gestionar",
    "grupos.ver", "grupos.gestionar",
    "estudiantes.ver", "estudiantes.matricular", "estudiantes.identificacion_editar", "estudiantes.historial_ver",
    "curriculo.gestionar", "momentos.renombrar", "momentos.cerrar",
    "evaluacion.ver", "evaluacion.planificar", "evaluacion.registrar", "evaluacion.revisar", "evaluacion.rectificar",
    "boletines.ver", "boletines.emitir",
    "documentacion.ver_institucional", "documentacion.ver_estudiantil", "documentacion.subir",
    "disponibilidad.proponer", "disponibilidad.revisar",
    "asignaciones.ver", "asignaciones.gestionar", "sustituciones.gestionar",
    "auditoria.ver_institucional", "consejos.participar", "solicitudes.tramitar",
]

ROLE_PERMISSIONS_MAP = {
    "direccion": TODOS_LOS_PERMISOS_DIRECCION,
    "subdireccion": [
        "institucion.ver", "miembros.ver", "periodos.ver", "grupos.ver",
        "estudiantes.ver", "evaluacion.ver", "evaluacion.revisar",
        "boletines.ver", "documentacion.ver_institucional",
        "disponibilidad.proponer", "asignaciones.ver", "consejos.participar",
        "solicitudes.tramitar", "auditoria.ver_institucional",
    ],
    "coordinacion_academica": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "evaluacion.ver", "evaluacion.revisar", "boletines.ver",
        "documentacion.ver_institucional", "asignaciones.ver",
        "disponibilidad.proponer", "consejos.participar",
    ],
    "coordinacion_evaluacion": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "evaluacion.ver", "evaluacion.revisar", "boletines.ver",
        "documentacion.ver_institucional", "asignaciones.ver",
        "disponibilidad.proponer",
    ],
    "coordinacion_seccional": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "evaluacion.ver", "evaluacion.revisar", "boletines.ver",
        "documentacion.ver_institucional", "asignaciones.ver",
        "disponibilidad.proponer", "consejos.participar",
    ],
    "coordinacion_departamento": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "evaluacion.ver", "evaluacion.revisar", "asignaciones.ver",
        "disponibilidad.proponer",
    ],
    "coordinacion_especialidad": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "evaluacion.ver", "evaluacion.revisar", "boletines.ver",
        "documentacion.ver_institucional", "asignaciones.ver",
        "disponibilidad.proponer",
    ],
    "coordinacion_laboratorio": [
        "institucion.ver", "periodos.ver", "grupos.ver",
        "evaluacion.ver", "evaluacion.revisar", "asignaciones.ver",
        "disponibilidad.proponer",
    ],
    "coordinacion_convivencia": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "solicitudes.tramitar", "consejos.participar",
    ],
    "secretaria": [
        "institucion.ver", "periodos.ver", "grupos.ver",
        "estudiantes.ver", "estudiantes.matricular", "estudiantes.historial_ver",
        "documentacion.ver_institucional", "documentacion.ver_estudiantil", "documentacion.subir",
        "solicitudes.tramitar", "boletines.ver",
    ],
    "control_estudios": [
        "institucion.ver", "periodos.ver", "grupos.ver",
        "estudiantes.ver", "estudiantes.historial_ver",
        "evaluacion.ver", "evaluacion.revisar", "boletines.ver",
        "documentacion.ver_institucional", "solicitudes.tramitar",
    ],
    "administracion_institucional": [
        # Acceso mínimo: NO incluye notas, expedientes estudiantiles sensibles ni rectificación.
        "institucion.ver", "miembros.ver", "periodos.ver",
        "documentacion.ver_institucional", "solicitudes.tramitar", "asignaciones.ver",
    ],
    "docente": [
        "institucion.ver", "periodos.ver", "grupos.ver", "estudiantes.ver",
        "momentos.renombrar", "evaluacion.ver", "evaluacion.planificar", "evaluacion.registrar",
        "boletines.ver", "documentacion.ver_institucional",
        "disponibilidad.proponer", "asignaciones.ver", "consejos.participar",
    ],
    "estudiante": [
        "institucion.ver", "periodos.ver", "estudiantes.ver_propios",
        "boletines.ver_propios", "consejos.participar",
    ],
    "representante": [
        "institucion.ver", "periodos.ver", "representantes.ver_vinculados",
        "solicitudes.tramitar", "consejos.participar",
    ],
    "consejo_participacion": [
        "institucion.ver", "consejos.participar",
    ],
}

CARGOS_REFERENCIA = [
    ("director", "Director / Directora", "referencia", 1, "direccion"),
    ("subdirector", "Subdirector / Subdirectora", "referencia", 1, "subdireccion"),
    ("coord_academica", "Coordinador(a) Académico(a)", "referencia", 1, "coordinacion_academica"),
    ("coord_evaluacion", "Coordinador(a) de Evaluación", "referencia", 1, "coordinacion_evaluacion"),
    ("coord_seccional", "Coordinador(a) Seccional / Año", "referencia", 1, "coordinacion_seccional"),
    ("coord_departamento", "Coordinador(a) de Departamento / Área", "referencia", 1, "coordinacion_departamento"),
    ("coord_especialidad", "Coordinador(a) de Especialidad Técnica", "referencia", 1, "coordinacion_especialidad"),
    ("coord_laboratorio", "Coordinador(a) de Laboratorio / Taller", "referencia", 1, "coordinacion_laboratorio"),
    ("coord_convivencia", "Coordinador(a) de Convivencia", "referencia", 1, "coordinacion_convivencia"),
    ("secretaria", "Secretaría Académica", "referencia", 0, "secretaria"),
    ("control_estudios", "Control de Estudios", "referencia", 0, "control_estudios"),
    ("administracion", "Personal Administrativo", "referencia", 0, "administracion_institucional"),
    ("docente_aula", "Docente de Aula", "referencia", 1, "docente"),
    ("estudiante", "Estudiante", "referencia", 0, "estudiante"),
    ("representante", "Representante Legal", "referencia", 0, "representante"),
    ("consejo_educativo", "Vocero de Consejo Educativo / Estudiantil", "referencia", 0, "consejo_participacion"),
]


def sembrar_catalogo_rbac(conexion):
    """Idempotente: siembra permisos y plantillas de roles de referencia."""
    for code, modulo, desc in PERMISOS_CATALOGO:
        conexion.execute(
            """
            INSERT OR IGNORE INTO permissions (code, modulo, descripcion)
            VALUES (?, ?, ?)
            """,
            (code, modulo, desc),
        )

    for code, nombre, desc, es_ref in ROLES_CATALOGO:
        conexion.execute(
            """
            INSERT OR IGNORE INTO roles (code, nombre, descripcion, es_referencia_arquitectura)
            VALUES (?, ?, ?, ?)
            """,
            (code, nombre, desc, es_ref),
        )

    for role_code, perms in ROLE_PERMISSIONS_MAP.items():
        for perm_code in perms:
            conexion.execute(
                """
                INSERT OR IGNORE INTO role_permissions (role_code, permission_code)
                VALUES (?, ?)
                """,
                (role_code, perm_code),
            )


def _vigente_hoy(fecha_inicio, fecha_fin):
    hoy = date.today().isoformat()
    if fecha_inicio and hoy < str(fecha_inicio)[:10]:
        return False
    if fecha_fin and hoy > str(fecha_fin)[:10]:
        return False
    return True


def registrar_auditoria_institucional(
    conexion,
    institucion_id,
    actor_user_id,
    modulo,
    accion,
    entidad,
    entidad_id=None,
    alcance=None,
    motivo=None,
    detalle_json=None,
    resultado="ok",
):
    """Inserta un evento inmutable en institution_audit_events."""
    conexion.execute(
        """
        INSERT INTO institution_audit_events (
            institucion_id, actor_user_id, modulo, accion, entidad,
            entidad_id, alcance, motivo, detalle_json, resultado
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            institucion_id,
            actor_user_id,
            modulo,
            accion,
            entidad,
            str(entidad_id) if entidad_id is not None else None,
            alcance,
            motivo,
            detalle_json,
            resultado,
        ),
    )


def calcular_permisos_efectivos(conexion, user_id, institucion_id):
    """Calcula el entorno efectivo del usuario dentro de UNA institución concreta.

    Combina:
    - Estado activo de la cuenta global (`users.estado = 'activo'`)
    - Membresía activa en la institución (`institution_members.estado = 'activo'`)
    - Nombramientos vigentes en `institution_role_assignments` (cargo ≠ permiso)
    - Compatibilidad retroactiva con `institution_members.rol` si no hay nombramientos aún
    - Delegaciones vigentes en `institution_delegations`
    - Alcances explícitos en `user_permission_scopes`
    """
    usuario = conexion.execute(
        "SELECT id, estado FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if not usuario or usuario["estado"] != "activo":
        return {"autorizado": False, "motivo": "cuenta_inactiva", "permisos": [], "roles": [], "cargos": [], "scopes": []}

    membresia = conexion.execute(
        """
        SELECT id, rol, estado
        FROM institution_members
        WHERE user_id = ? AND institucion_id = ? AND estado = 'activo'
        """,
        (user_id, institucion_id),
    ).fetchone()

    if not membresia:
        return {"autorizado": False, "motivo": "sin_membresia_activa", "permisos": [], "roles": [], "cargos": [], "scopes": []}

    asignaciones = conexion.execute(
        """
        SELECT
            ra.id,
            ra.role_code,
            ra.position_id,
            ra.fecha_inicio,
            ra.fecha_fin,
            ra.autoridad_aprobadora,
            ra.estado,
            ip.nombre AS cargo_nombre,
            ip.tipo AS cargo_tipo,
            ip.es_oficial AS cargo_es_oficial
        FROM institution_role_assignments ra
        LEFT JOIN institution_positions ip ON ip.id = ra.position_id
        WHERE ra.membership_id = ?
          AND ra.institucion_id = ?
          AND ra.estado = 'activo'
        """,
        (membresia["id"], institucion_id),
    ).fetchall()

    roles_activos = set()
    cargos_activos = []
    for a in asignaciones:
        if not _vigente_hoy(a["fecha_inicio"], a["fecha_fin"]):
            continue
        if a["role_code"]:
            roles_activos.add(a["role_code"])
        if a["cargo_nombre"]:
            cargos_activos.append({
                "assignment_id": a["id"],
                "cargo": a["cargo_nombre"],
                "tipo": a["cargo_tipo"],
                "es_oficial": bool(a["cargo_es_oficial"]),
                "role_code": a["role_code"],
                "fecha_inicio": a["fecha_inicio"],
                "fecha_fin": a["fecha_fin"],
            })

    # Compatibilidad con membresías previas que aún no tengan nombramiento explícito en la tabla v2.2
    if not asignaciones:
        if membresia["rol"] == "administrador":
            roles_activos.add("direccion")
        elif membresia["rol"] == "docente":
            roles_activos.add("docente")

    permisos = set()
    if roles_activos:
        marcadores = ",".join("?" for _ in roles_activos)
        filas_p = conexion.execute(
            f"""
            SELECT DISTINCT permission_code
            FROM role_permissions
            WHERE role_code IN ({marcadores})
            """,
            tuple(roles_activos),
        ).fetchall()
        permisos.update(r["permission_code"] for r in filas_p)

    # Sumar delegaciones limitadas y vigentes
    delegaciones = conexion.execute(
        """
        SELECT id, permission_code, alcance_tipo, alcance_id, fecha_inicio, fecha_fin, motivo
        FROM institution_delegations
        WHERE institucion_id = ?
          AND receptor_user_id = ?
          AND estado = 'activo'
        """,
        (institucion_id, user_id),
    ).fetchall()
    delegaciones_vigentes = []
    for d in delegaciones:
        if _vigente_hoy(d["fecha_inicio"], d["fecha_fin"]):
            permisos.add(d["permission_code"])
            delegaciones_vigentes.append(dict(d))

    # Alcances explícitos (si hay alcances restringidos en grupo/área/nivel)
    scopes_rows = conexion.execute(
        """
        SELECT id, role_code, scope_tipo, scope_id, observaciones
        FROM user_permission_scopes
        WHERE institucion_id = ? AND user_id = ? AND activo = 1
        """,
        (institucion_id, user_id),
    ).fetchall()
    scopes = [dict(s) for s in scopes_rows]

    # Módulos sugeridos en interfaz (la visibilidad NO otorga permisos en servidor)
    modulos_visibles = ["inicio", "perfil", "notificaciones"]
    if "institucion.ver" in permisos:
        modulos_visibles.append("institucion")
    if permisos & {"disponibilidad.proponer", "disponibilidad.revisar", "asignaciones.ver", "cargos.gestionar"}:
        modulos_visibles.append("docentes")
    if permisos & {"estudiantes.ver", "estudiantes.matricular", "estudiantes.ver_propios", "representantes.ver_vinculados"}:
        modulos_visibles.append("estudiantes")
    if permisos & {"evaluacion.ver", "evaluacion.planificar", "evaluacion.registrar", "evaluacion.revisar", "curriculo.gestionar"}:
        modulos_visibles.append("evaluacion")
    if permisos & {"boletines.ver", "boletines.emitir", "boletines.ver_propios"}:
        modulos_visibles.append("boletines")
    if permisos & {"documentacion.ver_institucional", "documentacion.ver_estudiantil", "documentacion.subir"}:
        modulos_visibles.append("documentos")

    return {
        "autorizado": True,
        "membership_id": membresia["id"],
        "rol_legacy": membresia["rol"],
        "roles": sorted(roles_activos),
        "cargos": cargos_activos,
        "permisos": sorted(permisos),
        "delegaciones": delegaciones_vigentes,
        "scopes": scopes,
        "modulos_visibles": modulos_visibles,
    }


def tiene_permiso(conexion, user_id, institucion_id, permiso, scope_tipo=None, scope_id=None):
    """Comprueba permiso atómico + alcance explícito en servidor."""
    ctx = calcular_permisos_efectivos(conexion, user_id, institucion_id)
    if not ctx["autorizado"]:
        return False
    if permiso not in ctx["permisos"]:
        return False

    # Dirección tiene alcance institucional completo
    if "direccion" in ctx["roles"]:
        return True

    # Si se especificó un recurso/alcance y el usuario tiene scopes definidos para ese tipo,
    # solo se permite acceder a los IDs explícitamente incluidos.
    if scope_tipo and scope_id is not None and ctx["scopes"]:
        mismos_tipo = [s for s in ctx["scopes"] if s["scope_tipo"] == scope_tipo]
        if mismos_tipo:
            return any(str(s["scope_id"]) == str(scope_id) for s in mismos_tipo)

    return True


def soporte_excepcional_vigente(conexion, operator_user_id, institucion_id):
    """Verifica si un operador de plataforma tiene acceso temporal de soporte autorizado."""
    fila = conexion.execute(
        """
        SELECT id, alcance, motivo, ticket_ref, expira_en
        FROM support_access_grants
        WHERE operator_user_id = ?
          AND institucion_id = ?
          AND estado = 'activo'
          AND autorizado_por_institucion IS NOT NULL
          AND expira_en >= datetime('now')
        ORDER BY id DESC
        LIMIT 1
        """,
        (operator_user_id, institucion_id),
    ).fetchone()
    return dict(fila) if fila else None
