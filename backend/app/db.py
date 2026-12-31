from pathlib import Path
import os
import sqlite3

# La base de datos se guarda en el espacio privado de Termux (o EVALUACDR_DATA_DIR)
DATA_DIR = Path(os.environ.get("EVALUACDR_DATA_DIR", str(Path.home() / ".evaluacdr")))
DB_PATH = DATA_DIR / "evaluacdr.db"


def conectar():
    ruta_db = Path(DB_PATH)
    ruta_db.parent.mkdir(parents=True, exist_ok=True)

    conexion = sqlite3.connect(ruta_db, timeout=10)
    conexion.row_factory = sqlite3.Row

    # Activar la protección de relaciones entre tablas y modo offline seguro
    conexion.execute("PRAGMA foreign_keys = ON")
    conexion.execute("PRAGMA busy_timeout = 5000")
    try:
        conexion.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass

    return conexion


def inicializar_db():
    conexion = conectar()

    try:
        # Tabla de instituciones (se conserva su estructura)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS instituciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                codigo TEXT UNIQUE,
                tipo_gestion TEXT NOT NULL,
                pais TEXT NOT NULL DEFAULT 'Venezuela',
                estado TEXT,
                municipio TEXT,
                parroquia TEXT,
                telefono TEXT,
                correo TEXT,
                niveles TEXT NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Cuenta de acceso del usuario
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'pendiente'
                    CHECK (estado IN (
                        'pendiente',
                        'activo',
                        'suspendido'
                    )),
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT
            )
        """)

        # Expediente personal único del docente
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY,
                cedula TEXT NOT NULL UNIQUE,
                nombres TEXT NOT NULL,
                apellidos TEXT NOT NULL,
                fecha_nacimiento TEXT,
                nacionalidad TEXT DEFAULT 'Venezolana',
                sexo TEXT,
                telefono_principal TEXT,
                telefono_secundario TEXT,
                direccion TEXT,
                estado TEXT,
                municipio TEXT,
                parroquia TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        # Relación entre docentes e instituciones
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,

                estado TEXT NOT NULL DEFAULT 'pendiente'
                    CHECK (estado IN (
                        'pendiente',
                        'activo',
                        'suspendido',
                        'inactivo'
                    )),

                rol TEXT NOT NULL DEFAULT 'docente'
                    CHECK (rol IN (
                        'administrador',
                        'docente'
                    )),

                fecha_ingreso TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,

                UNIQUE (user_id, institucion_id),

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (institucion_id)
                    REFERENCES instituciones(id)
                    ON DELETE CASCADE
            )
        """)
        # Migración: incorporar roles a instituciones existentes
        columnas = {
            fila["name"]
            for fila in conexion.execute(
                "PRAGMA table_info(institution_members)"
            )
        }

        if "rol" not in columnas:
            conexion.execute("""
                ALTER TABLE institution_members
                ADD COLUMN rol TEXT NOT NULL DEFAULT 'docente'
                CHECK (rol IN ('administrador', 'docente'))
            """)
        # Índices para agilizar las consultas de pertenencia
        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_institution_members_user
            ON institution_members(user_id)
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_institution_members_institucion
            ON institution_members(institucion_id)
        """)


        # Formación académica del docente
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS academic_qualifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                nivel_academico TEXT NOT NULL,
                titulo_obtenido TEXT NOT NULL,
                institucion TEXT NOT NULL,
                mencion TEXT,
                pais TEXT NOT NULL DEFAULT 'Venezuela',
                anio_inicio INTEGER,
                anio_culminacion INTEGER,
                estado_estudio TEXT NOT NULL DEFAULT 'culminado'
                    CHECK (estado_estudio IN (
                        'en_curso',
                        'culminado'
                    )),
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_academic_qualifications_user
            ON academic_qualifications(user_id)
        """)

        # Especialidades y competencias profesionales del docente
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_competencies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                categoria TEXT NOT NULL
                    CHECK (categoria IN (
                        'especialidad',
                        'pedagogica',
                        'tecnologica',
                        'actualizacion'
                    )),
                nombre TEXT NOT NULL,
                descripcion TEXT,
                nivel_dominio TEXT
                    CHECK (
                        nivel_dominio IS NULL OR
                        nivel_dominio IN (
                            'basico',
                            'intermedio',
                            'avanzado'
                        )
                    ),
                entidad_emisora TEXT,
                fecha_obtencion TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_competencies_user
            ON teacher_competencies(user_id)
        """)

        # Experiencia profesional del docente
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_experience (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                institucion TEXT NOT NULL,
                tipo_institucion TEXT
                    CHECK (
                        tipo_institucion IS NULL OR
                        tipo_institucion IN ('publica', 'privada', 'otra')
                    ),
                cargo TEXT NOT NULL,
                nivel_educativo TEXT,
                area_asignatura TEXT,
                fecha_ingreso TEXT NOT NULL,
                fecha_culminacion TEXT,
                actualmente_trabaja INTEGER NOT NULL DEFAULT 0
                    CHECK (actualmente_trabaja IN (0, 1)),
                funciones TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                CHECK (
                    actualmente_trabaja = 0 OR
                    fecha_culminacion IS NULL
                ),
                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_experience_user
            ON teacher_experience(user_id)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,

                categoria TEXT NOT NULL
                    CHECK (categoria IN (
                        'academicos',
                        'formacion',
                        'experiencia',
                        'identificacion',
                        'laborales',
                        'reconocimientos',
                        'certificaciones',
                        'complementarios'
                    )),

                tipo_documento TEXT NOT NULL,
                nombre_documento TEXT NOT NULL,
                entidad_emisora TEXT,
                numero_documento TEXT,

                fecha_emision TEXT,
                fecha_vencimiento TEXT,

                tipo_copia TEXT
                    CHECK (
                        tipo_copia IS NULL OR
                        tipo_copia IN (
                            'original',
                            'copia_simple',
                            'legalizada',
                            'apostillada'
                        )
                    ),

                nombre_archivo TEXT NOT NULL,
                archivo_guardado TEXT NOT NULL UNIQUE,
                ruta_archivo TEXT NOT NULL UNIQUE,
                tipo_mime TEXT NOT NULL,
                tamano_bytes INTEGER NOT NULL
                    CHECK (tamano_bytes > 0),

                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'archivado')),

                observaciones TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_documents_user
            ON teacher_documents(user_id)
        """)

        # Historial de versiones de los documentos del docente
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_document_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                version_number INTEGER NOT NULL,

                categoria TEXT NOT NULL,
                tipo_documento TEXT NOT NULL,
                nombre_documento TEXT NOT NULL,
                entidad_emisora TEXT,
                numero_documento TEXT,
                fecha_emision TEXT,
                fecha_vencimiento TEXT,
                tipo_copia TEXT,
                observaciones TEXT,

                nombre_archivo TEXT NOT NULL,
                archivo_guardado TEXT NOT NULL UNIQUE,
                ruta_archivo TEXT NOT NULL UNIQUE,
                tipo_mime TEXT NOT NULL,
                tamano_bytes INTEGER NOT NULL
                    CHECK (tamano_bytes > 0),

                motivo_sustitucion TEXT,
                reemplazado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE (document_id, version_number),

                FOREIGN KEY (document_id)
                    REFERENCES teacher_documents(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_document_versions_user
            ON teacher_document_versions(user_id, document_id)
        """)

        # ============================================================
        # ADMINISTRACIÓN DE PLATAFORMA
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS platform_admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                rol TEXT NOT NULL
                    CHECK (rol IN (
                        'superadmin',
                        'calendar_manager'
                    )),
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'inactivo')),
                granted_by INTEGER,
                granted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revoked_at TEXT,
                observaciones TEXT,

                UNIQUE (user_id, rol),

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (granted_by)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # HISTORIAL DE ADMINISTRACIÓN DE PLATAFORMA
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS platform_admin_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform_admin_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                rol TEXT NOT NULL
                    CHECK (rol IN (
                        'superadmin',
                        'calendar_manager'
                    )),
                accion TEXT NOT NULL
                    CHECK (accion IN (
                        'otorgado',
                        'revocado'
                    )),
                ejecutado_por INTEGER,
                origen TEXT NOT NULL
                    CHECK (origen IN (
                        'bootstrap_local',
                        'plataforma'
                    )),
                observaciones TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (platform_admin_id)
                    REFERENCES platform_admins(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (ejecutado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # Impedir modificaciones del historial
        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS
            proteger_platform_admin_events_update
            BEFORE UPDATE ON platform_admin_events
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'El historial administrativo no puede modificarse.'
                );
            END
        """)

        # Impedir eliminaciones del historial
        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS
            proteger_platform_admin_events_delete
            BEFORE DELETE ON platform_admin_events
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'El historial administrativo no puede eliminarse.'
                );
            END
        """)

        # ============================================================
        # REGLAS RECURRENTES DEL CALENDARIO NACIONAL
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS national_calendar_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                descripcion TEXT,

                jurisdiccion TEXT NOT NULL DEFAULT 'nacional'
                    CHECK (jurisdiccion IN (
                        'nacional',
                        'estadal',
                        'municipal'
                    )),

                estado TEXT,
                municipio TEXT,

                tipo_recurrencia TEXT NOT NULL
                    CHECK (tipo_recurrencia IN (
                        'fecha_fija',
                        'desplazamiento_pascua',
                        'manual'
                    )),

                mes INTEGER
                    CHECK (mes IS NULL OR mes BETWEEN 1 AND 12),

                dia INTEGER
                    CHECK (dia IS NULL OR dia BETWEEN 1 AND 31),

                desplazamiento_dias INTEGER,

                efecto_laboral TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_laboral IN (
                        'no_laborable',
                        'habil',
                        'parcial',
                        'informativo'
                    )),

                efecto_lectivo TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_lectivo IN (
                        'no_lectivo',
                        'lectivo',
                        'parcial',
                        'informativo'
                    )),

                fundamento_legal TEXT,
                fuente_oficial TEXT,

                vigente_desde TEXT,
                vigente_hasta TEXT,

                activo INTEGER NOT NULL DEFAULT 1
                    CHECK (activo IN (0, 1)),

                creado_por INTEGER,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,

                CHECK (
                    vigente_hasta IS NULL
                    OR vigente_desde IS NULL
                    OR vigente_hasta >= vigente_desde
                ),

                CHECK (
                    (tipo_recurrencia = 'fecha_fija'
                        AND mes IS NOT NULL
                        AND dia IS NOT NULL
                        AND desplazamiento_dias IS NULL)
                    OR
                    (tipo_recurrencia = 'desplazamiento_pascua'
                        AND desplazamiento_dias IS NOT NULL
                        AND mes IS NULL
                        AND dia IS NULL)
                    OR
                    (tipo_recurrencia = 'manual')
                ),

                FOREIGN KEY (creado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # IDENTIDAD DEL CALENDARIO ESCOLAR NACIONAL
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS national_school_calendars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pais TEXT NOT NULL DEFAULT 'Venezuela',
                jurisdiccion TEXT NOT NULL DEFAULT 'nacional'
                    CHECK (jurisdiccion IN (
                        'nacional',
                        'estadal',
                        'municipal'
                    )),
                estado TEXT,
                municipio TEXT,
                anio_escolar TEXT NOT NULL,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                UNIQUE (
                    pais,
                    jurisdiccion,
                    estado,
                    municipio,
                    anio_escolar
                )
            )
        """)

        # ============================================================
        # VERSIONES OFICIALES DEL CALENDARIO ESCOLAR
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS national_school_calendar_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                calendar_id INTEGER NOT NULL,
                version_number INTEGER NOT NULL
                    CHECK (version_number > 0),

                nombre_version TEXT NOT NULL,

                tipo_fuente TEXT NOT NULL
                    CHECK (tipo_fuente IN (
                        'ministerio',
                        'gubernamental',
                        'registro_autorizado'
                    )),

                organismo_emisor TEXT,
                numero_resolucion TEXT,
                fecha_publicacion TEXT,
                fecha_inicio_vigencia TEXT,
                fecha_fin_vigencia TEXT,

                fuente_oficial TEXT,
                observaciones TEXT,

                estado TEXT NOT NULL DEFAULT 'borrador'
                    CHECK (estado IN (
                        'borrador',
                        'publicado',
                        'sustituido',
                        'archivado'
                    )),

                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                publicado_en TEXT,

                UNIQUE (calendar_id, version_number),

                FOREIGN KEY (calendar_id)
                    REFERENCES national_school_calendars(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (creado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT,

                CHECK (
                    fecha_fin_vigencia IS NULL
                    OR fecha_inicio_vigencia IS NULL
                    OR fecha_fin_vigencia >= fecha_inicio_vigencia
                )
            )
        """)

        # ============================================================
        # EVENTOS DEL CALENDARIO NACIONAL Y TERRITORIAL
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS national_school_calendar_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                calendar_version_id INTEGER NOT NULL,

                nombre TEXT NOT NULL,
                descripcion TEXT,

                categoria TEXT NOT NULL
                    CHECK (categoria IN (
                        'feriado',
                        'receso',
                        'vacaciones',
                        'inicio_clases',
                        'fin_clases',
                        'actividad_academica',
                        'actividad_administrativa',
                        'suspension',
                        'conmemoracion',
                        'otro'
                    )),

                origen TEXT NOT NULL
                    CHECK (origen IN (
                        'regla_nacional',
                        'ministerio',
                        'gobierno_nacional',
                        'gobierno_estadal',
                        'gobierno_municipal',
                        'registro_autorizado'
                    )),

                jurisdiccion TEXT NOT NULL DEFAULT 'nacional'
                    CHECK (jurisdiccion IN (
                        'nacional',
                        'estadal',
                        'municipal'
                    )),

                estado TEXT,
                municipio TEXT,

                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT NOT NULL,

                efecto_laboral TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_laboral IN (
                        'no_laborable',
                        'habil',
                        'parcial',
                        'informativo'
                    )),

                efecto_lectivo TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_lectivo IN (
                        'no_lectivo',
                        'lectivo',
                        'parcial',
                        'informativo'
                    )),

                fundamento_legal TEXT,
                fuente TEXT,
                regla_id INTEGER,

                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CHECK (date(fecha_inicio) IS NOT NULL),
                CHECK (date(fecha_fin) IS NOT NULL),
                CHECK (fecha_fin >= fecha_inicio),

                FOREIGN KEY (calendar_version_id)
                    REFERENCES national_school_calendar_versions(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (regla_id)
                    REFERENCES national_calendar_rules(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # HISTORIAL INMUTABLE DE VERSIONES DEL CALENDARIO
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS national_school_calendar_events_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                calendar_id INTEGER NOT NULL,
                calendar_version_id INTEGER NOT NULL,

                accion TEXT NOT NULL
                    CHECK (accion IN (
                        'creado',
                        'publicado',
                        'sustituido',
                        'archivado'
                    )),

                estado_anterior TEXT,
                estado_nuevo TEXT,

                ejecutado_por INTEGER NOT NULL,
                observaciones TEXT,

                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (calendar_id)
                    REFERENCES national_school_calendars(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (calendar_version_id)
                    REFERENCES national_school_calendar_versions(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (ejecutado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # PERÍODOS ACADÉMICOS INSTITUCIONALES
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS academic_periods (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                calendar_version_id INTEGER NOT NULL,

                codigo TEXT,
                nombre TEXT NOT NULL,

                tipo TEXT NOT NULL DEFAULT 'anual'
                    CHECK (tipo IN (
                        'anual',
                        'semestre',
                        'trimestre',
                        'lapso',
                        'otro'
                    )),

                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT NOT NULL,

                estado TEXT NOT NULL DEFAULT 'planificado'
                    CHECK (estado IN (
                        'planificado',
                        'activo',
                        'cerrado',
                        'cancelado'
                    )),

                observaciones TEXT,
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,

                UNIQUE (id, institucion_id),
                UNIQUE (institucion_id, codigo),

                CHECK (date(fecha_inicio) IS NOT NULL),
                CHECK (date(fecha_fin) IS NOT NULL),
                CHECK (fecha_fin >= fecha_inicio),

                FOREIGN KEY (institucion_id)
                    REFERENCES instituciones(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (calendar_version_id)
                    REFERENCES national_school_calendar_versions(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (creado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # EVENTOS PROPIOS DE CADA INSTITUCIÓN
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_calendar_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER,

                nombre TEXT NOT NULL,
                descripcion TEXT,

                categoria TEXT NOT NULL
                    CHECK (categoria IN (
                        'actividad_academica',
                        'actividad_administrativa',
                        'suspension',
                        'receso',
                        'vacaciones',
                        'feriado_territorial',
                        'conmemoracion',
                        'otro'
                    )),

                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT NOT NULL,

                efecto_laboral TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_laboral IN (
                        'no_laborable',
                        'habil',
                        'parcial',
                        'informativo'
                    )),

                efecto_lectivo TEXT NOT NULL DEFAULT 'informativo'
                    CHECK (efecto_lectivo IN (
                        'no_lectivo',
                        'lectivo',
                        'parcial',
                        'informativo'
                    )),

                fundamento TEXT,
                fuente TEXT,

                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CHECK (date(fecha_inicio) IS NOT NULL),
                CHECK (date(fecha_fin) IS NOT NULL),
                CHECK (fecha_fin >= fecha_inicio),

                FOREIGN KEY (institucion_id)
                    REFERENCES instituciones(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (creado_por)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # Índice único requerido para validar membresía e institución
        conexion.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_institution_members_id_institucion
            ON institution_members(id, institucion_id)
        """)

        # ============================================================
        # PROPUESTAS Y VERSIONES DE DISPONIBILIDAD DOCENTE
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_availability (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                membership_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,

                version_number INTEGER NOT NULL
                    CHECK (version_number > 0),

                estado TEXT NOT NULL DEFAULT 'pendiente'
                    CHECK (estado IN (
                        'pendiente',
                        'aprobada',
                        'rechazada',
                        'sustituida',
                        'cancelada'
                    )),

                observaciones_docente TEXT,

                submitted_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT,

                UNIQUE (
                    membership_id,
                    academic_period_id,
                    version_number
                ),

                FOREIGN KEY (membership_id, institucion_id)
                    REFERENCES institution_members(id, institucion_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # INTERVALOS HORARIOS DE DISPONIBILIDAD
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_availability_slots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                availability_id INTEGER NOT NULL,

                dia_semana INTEGER NOT NULL
                    CHECK (dia_semana BETWEEN 1 AND 7),

                hora_inicio TEXT NOT NULL,
                hora_fin TEXT NOT NULL,

                tipo_actividad TEXT NOT NULL DEFAULT 'docencia'
                    CHECK (tipo_actividad IN (
                        'docencia',
                        'planificacion',
                        'coordinacion',
                        'administrativa',
                        'cualquier_actividad'
                    )),

                turno TEXT
                    CHECK (
                        turno IS NULL
                        OR turno IN (
                            'manana',
                            'tarde',
                            'noche',
                            'mixto'
                        )
                    ),

                observaciones TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                CHECK (time(hora_inicio) IS NOT NULL),
                CHECK (time(hora_fin) IS NOT NULL),
                CHECK (hora_inicio < hora_fin),

                FOREIGN KEY (availability_id)
                    REFERENCES teacher_availability(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # HISTORIAL DE REVISIONES DE DISPONIBILIDAD
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_availability_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                availability_id INTEGER NOT NULL,

                reviewer_user_id INTEGER NOT NULL,

                decision TEXT NOT NULL
                    CHECK (decision IN (
                        'aprobada',
                        'rechazada',
                        'solicitar_cambios'
                    )),

                rol_revisor TEXT NOT NULL DEFAULT 'administrador'
                    CHECK (rol_revisor IN (
                        'administrador',
                        'superadmin'
                    )),

                observaciones TEXT,
                reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (availability_id)
                    REFERENCES teacher_availability(id)
                    ON DELETE RESTRICT,

                FOREIGN KEY (reviewer_user_id)
                    REFERENCES users(id)
                    ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # ÍNDICES DE CALENDARIOS Y PERÍODOS
        # ============================================================

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_calendar_versions_calendar
            ON national_school_calendar_versions(calendar_id, estado)
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_calendar_events_version_dates
            ON national_school_calendar_events(
                calendar_version_id,
                fecha_inicio,
                fecha_fin
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_academic_periods_institucion
            ON academic_periods(institucion_id, estado)
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_institution_calendar_events_period
            ON institution_calendar_events(
                institucion_id,
                academic_period_id,
                fecha_inicio
            )
        """)

        # ============================================================
        # ÍNDICES DE DISPONIBILIDAD Y REVISIONES
        # ============================================================

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_availability_membership_period
            ON teacher_availability(
                membership_id,
                academic_period_id,
                estado
            )
        """)

        conexion.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_teacher_availability_one_approved
            ON teacher_availability(
                membership_id,
                academic_period_id
            )
            WHERE estado = 'aprobada'
        """)

        conexion.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_teacher_availability_one_pending
            ON teacher_availability(
                membership_id,
                academic_period_id
            )
            WHERE estado = 'pendiente'
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_availability_slots_schedule
            ON teacher_availability_slots(
                availability_id,
                dia_semana,
                hora_inicio
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_teacher_availability_reviews_history
            ON teacher_availability_reviews(
                availability_id,
                reviewed_at
            )
        """)

        conexion.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_national_calendars_unique_scope
            ON national_school_calendars(
                pais,
                jurisdiccion,
                IFNULL(estado, ''),
                IFNULL(municipio, ''),
                anio_escolar
            )
        """)

        # ============================================================
        # MIGRACIÓN v2 (ADITIVA — NO MODIFICA NI BORRA DATOS PREVIOS)
        # ============================================================

        # Proteger historial de versiones del calendario oficial
        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS
            proteger_calendar_events_log_update
            BEFORE UPDATE ON national_school_calendar_events_log
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'El historial del calendario oficial no puede modificarse.'
                );
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS
            proteger_calendar_events_log_delete
            BEFORE DELETE ON national_school_calendar_events_log
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'El historial del calendario oficial no puede eliminarse.'
                );
            END
        """)

        # Control de versiones de esquema
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                descripcion TEXT NOT NULL,
                aplicada_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Auditoría general inmutable (sin contraseñas ni tokens)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor_user_id INTEGER,
                institucion_id INTEGER,
                modulo TEXT NOT NULL,
                accion TEXT NOT NULL,
                entidad TEXT NOT NULL,
                entidad_id TEXT,
                valor_anterior_json TEXT,
                valor_nuevo_json TEXT,
                motivo TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (actor_user_id)
                    REFERENCES users(id)
                    ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id)
                    REFERENCES instituciones(id)
                    ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_audit_logs_update
            BEFORE UPDATE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'El registro de auditoría es inmutable.');
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_audit_logs_delete
            BEFORE DELETE ON audit_logs
            BEGIN
                SELECT RAISE(ABORT, 'El registro de auditoría es inmutable.');
            END
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_logs_institucion_fecha
            ON audit_logs(institucion_id, creado_en DESC)
        """)

        # Control persistente de intentos de acceso (rate limiting)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                identificador_hash TEXT NOT NULL,
                ip_origen TEXT,
                exito INTEGER NOT NULL CHECK (exito IN (0, 1)),
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_login_attempts_lookup
            ON login_attempts(identificador_hash, creado_en DESC)
        """)

        # Tokens de recuperación de contraseña (almacenados como hash)
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS password_reset_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                expira_en TEXT NOT NULL,
                usado_en TEXT,
                emitido_por INTEGER,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (emitido_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # ESTUDIANTES, GRUPOS, MATRÍCULA Y REPRESENTANTES
        # Alcance estricto v1: Inicial, Primaria, Media General, Media Técnica
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS academic_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                nivel TEXT NOT NULL
                    CHECK (nivel IN (
                        'Inicial',
                        'Primaria',
                        'Media General',
                        'Media Técnica'
                    )),
                grado_anio TEXT NOT NULL,
                seccion TEXT NOT NULL,
                mencion TEXT,
                turno TEXT NOT NULL DEFAULT 'manana'
                    CHECK (turno IN ('manana', 'tarde', 'noche', 'mixto')),
                docente_guia_user_id INTEGER,
                capacidad INTEGER CHECK (capacidad IS NULL OR capacidad > 0),
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'cerrado', 'archivado')),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                UNIQUE (id, institucion_id),
                UNIQUE (institucion_id, academic_period_id, nivel, grado_anio, seccion),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (docente_guia_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_academic_groups_inst_period
            ON academic_groups(institucion_id, academic_period_id, nivel)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo_identificacion TEXT NOT NULL
                    CHECK (tipo_identificacion IN ('V', 'E', 'CE')),
                numero_identificacion TEXT NOT NULL,
                identificacion_vigente TEXT NOT NULL UNIQUE,
                nombres TEXT NOT NULL,
                apellidos TEXT NOT NULL,
                fecha_nacimiento TEXT,
                sexo TEXT,
                nacionalidad TEXT NOT NULL DEFAULT 'Venezolana',
                estado_registro TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado_registro IN ('activo', 'inactivo')),
                requiere_atencion_confidencial INTEGER NOT NULL DEFAULT 0
                    CHECK (requiere_atencion_confidencial IN (0, 1)),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                UNIQUE (tipo_identificacion, numero_identificacion),
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # Historial inmutable de identificaciones previas del estudiante
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS student_identification_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                tipo_anterior TEXT NOT NULL CHECK (tipo_anterior IN ('V', 'E', 'CE')),
                numero_anterior TEXT NOT NULL,
                identificacion_anterior TEXT NOT NULL,
                tipo_nuevo TEXT NOT NULL CHECK (tipo_nuevo IN ('V', 'E', 'CE')),
                numero_nuevo TEXT NOT NULL,
                identificacion_nueva TEXT NOT NULL,
                motivo TEXT NOT NULL,
                cambiado_por INTEGER NOT NULL,
                cambiado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (cambiado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_student_id_history_update
            BEFORE UPDATE ON student_identification_history
            BEGIN
                SELECT RAISE(ABORT, 'El historial de identificación no puede modificarse.');
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_student_id_history_delete
            BEFORE DELETE ON student_identification_history
            BEGIN
                SELECT RAISE(ABORT, 'El historial de identificación no puede eliminarse.');
            END
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS student_guardians (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo_identificacion TEXT NOT NULL CHECK (tipo_identificacion IN ('V', 'E', 'P')),
                numero_identificacion TEXT NOT NULL,
                nombres TEXT NOT NULL,
                apellidos TEXT NOT NULL,
                telefono_principal TEXT,
                correo TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                UNIQUE (tipo_identificacion, numero_identificacion)
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS student_guardian_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                guardian_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                parentesco TEXT NOT NULL,
                es_representante_legal INTEGER NOT NULL DEFAULT 0
                    CHECK (es_representante_legal IN (0, 1)),
                autorizado_consulta INTEGER NOT NULL DEFAULT 0
                    CHECK (autorizado_consulta IN (0, 1)),
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'inactivo')),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (student_id, guardian_id, institucion_id),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (guardian_id) REFERENCES student_guardians(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # Matrícula independiente de identidad; número de lista operativo
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS student_enrollments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                numero_lista INTEGER CHECK (numero_lista IS NULL OR numero_lista > 0),
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'trasladado', 'retirado', 'egresado')),
                fecha_ingreso TEXT NOT NULL,
                fecha_egreso TEXT,
                observaciones TEXT,
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                UNIQUE (student_id, institucion_id, academic_period_id),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (group_id, institucion_id)
                    REFERENCES academic_groups(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_enrollments_group_estado
            ON student_enrollments(group_id, estado, numero_lista)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS student_enrollment_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enrollment_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                tipo_movimiento TEXT NOT NULL
                    CHECK (tipo_movimiento IN (
                        'inscripcion',
                        'traslado_entrada',
                        'traslado_salida',
                        'retiro',
                        'reincorporacion',
                        'cambio_grupo'
                    )),
                grupo_anterior_id INTEGER,
                grupo_nuevo_id INTEGER,
                motivo TEXT,
                fecha_movimiento TEXT NOT NULL,
                ejecutado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (enrollment_id) REFERENCES student_enrollments(id) ON DELETE RESTRICT,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (grupo_anterior_id) REFERENCES academic_groups(id) ON DELETE RESTRICT,
                FOREIGN KEY (grupo_nuevo_id) REFERENCES academic_groups(id) ON DELETE RESTRICT,
                FOREIGN KEY (ejecutado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # CURRÍCULO CONFIGURABLE, ASIGNACIONES Y SUSTITUCIONES DOCENTES
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS curriculum_areas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                nivel TEXT NOT NULL
                    CHECK (nivel IN (
                        'Inicial',
                        'Primaria',
                        'Media General',
                        'Media Técnica'
                    )),
                grado_anio TEXT,
                mencion TEXT,
                codigo TEXT,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                version_curricular TEXT NOT NULL DEFAULT '1.0',
                fuente_referencia TEXT,
                activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                curriculum_area_id INTEGER NOT NULL,
                docente_user_id INTEGER NOT NULL,
                dia_semana INTEGER CHECK (dia_semana IS NULL OR dia_semana BETWEEN 1 AND 7),
                hora_inicio TEXT,
                hora_fin TEXT,
                horas_semanales REAL CHECK (horas_semanales IS NULL OR horas_semanales > 0),
                rol_asignacion TEXT NOT NULL DEFAULT 'titular'
                    CHECK (rol_asignacion IN ('titular', 'suplente', 'apoyo')),
                estado TEXT NOT NULL DEFAULT 'activa'
                    CHECK (estado IN ('activa', 'sustituida', 'finalizada')),
                observaciones TEXT,
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                CHECK (
                    (hora_inicio IS NULL AND hora_fin IS NULL)
                    OR (hora_inicio IS NOT NULL AND hora_fin IS NOT NULL AND hora_inicio < hora_fin)
                ),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (group_id, institucion_id)
                    REFERENCES academic_groups(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (curriculum_area_id) REFERENCES curriculum_areas(id) ON DELETE RESTRICT,
                FOREIGN KEY (docente_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_teacher_assignments_docente
            ON teacher_assignments(docente_user_id, academic_period_id, estado)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS teacher_substitutions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                titular_user_id INTEGER NOT NULL,
                suplente_user_id INTEGER NOT NULL,
                tipo TEXT NOT NULL CHECK (tipo IN ('temporal', 'definitiva')),
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT,
                motivo TEXT NOT NULL,
                autorizado_por INTEGER NOT NULL,
                estado TEXT NOT NULL DEFAULT 'activa'
                    CHECK (estado IN ('activa', 'finalizada', 'cancelada')),
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK (titular_user_id != suplente_user_id),
                CHECK (fecha_fin IS NULL OR fecha_fin >= fecha_inicio),
                FOREIGN KEY (assignment_id) REFERENCES teacher_assignments(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (titular_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (suplente_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (autorizado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # EVALUACIÓN (3 MOMENTOS CONFIGURABLES, 4 NIVELES Y RÚBRICAS MT)
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS pedagogical_moments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                numero_momento INTEGER NOT NULL CHECK (numero_momento IN (1, 2, 3)),
                nombre TEXT NOT NULL,
                fecha_inicio TEXT,
                fecha_fin TEXT,
                estado TEXT NOT NULL DEFAULT 'abierto'
                    CHECK (estado IN ('abierto', 'cerrado')),
                cerrado_por INTEGER,
                cerrado_en TEXT,
                actualizado_en TEXT,
                UNIQUE (academic_period_id, numero_momento),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (cerrado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS technical_rubrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                curriculum_area_id INTEGER,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                version TEXT NOT NULL DEFAULT '1.0',
                activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (curriculum_area_id) REFERENCES curriculum_areas(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS technical_rubric_criteria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rubric_id INTEGER NOT NULL,
                criterio TEXT NOT NULL,
                descripcion_niveles TEXT,
                ponderacion REAL NOT NULL CHECK (ponderacion >= 0 AND ponderacion <= 100),
                puntaje_maximo REAL NOT NULL DEFAULT 20 CHECK (puntaje_maximo > 0 AND puntaje_maximo <= 20),
                orden INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (rubric_id) REFERENCES technical_rubrics(id) ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS evaluation_activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                moment_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                curriculum_area_id INTEGER NOT NULL,
                rubric_id INTEGER,
                titulo TEXT NOT NULL,
                descripcion TEXT,
                instrumento TEXT NOT NULL DEFAULT 'registro_descriptivo',
                indicadores TEXT,
                escala_tipo TEXT NOT NULL
                    CHECK (escala_tipo IN (
                        'inicial_descriptiva',
                        'primaria_ae',
                        'media_general_1_20',
                        'media_tecnica_rubrica'
                    )),
                ponderacion REAL CHECK (ponderacion IS NULL OR (ponderacion >= 0 AND ponderacion <= 100)),
                fecha_actividad TEXT,
                estado TEXT NOT NULL DEFAULT 'abierta'
                    CHECK (estado IN ('abierta', 'cerrada')),
                creado_por INTEGER NOT NULL,
                registrado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (moment_id) REFERENCES pedagogical_moments(id) ON DELETE RESTRICT,
                FOREIGN KEY (group_id, institucion_id)
                    REFERENCES academic_groups(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (curriculum_area_id) REFERENCES curriculum_areas(id) ON DELETE RESTRICT,
                FOREIGN KEY (rubric_id) REFERENCES technical_rubrics(id) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (registrado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_eval_activities_ctx
            ON evaluation_activities(institucion_id, group_id, moment_id, curriculum_area_id)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS evaluation_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                activity_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                escala_tipo TEXT NOT NULL
                    CHECK (escala_tipo IN (
                        'inicial_descriptiva',
                        'primaria_ae',
                        'media_general_1_20',
                        'media_tecnica_rubrica'
                    )),
                valor_cualitativo TEXT
                    CHECK (valor_cualitativo IS NULL OR valor_cualitativo IN ('A', 'B', 'C', 'D', 'E')),
                valor_numerico REAL
                    CHECK (valor_numerico IS NULL OR (valor_numerico >= 1 AND valor_numerico <= 20)),
                observacion_descriptiva TEXT,
                evidencia_ref TEXT,
                rubrica_detalle_json TEXT,
                contexto_snapshot_json TEXT,
                estado TEXT NOT NULL DEFAULT 'registrado'
                    CHECK (estado IN ('borrador', 'registrado', 'cerrado')),
                autor_user_id INTEGER NOT NULL,
                registrado_por INTEGER NOT NULL,
                fecha_evaluacion TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                UNIQUE (activity_id, student_id),
                FOREIGN KEY (activity_id) REFERENCES evaluation_activities(id) ON DELETE RESTRICT,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (autor_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (registrado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # Rectificaciones auditadas inmutables sobre resultados evaluativos
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS evaluation_rectifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                result_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                valor_anterior_json TEXT NOT NULL,
                valor_nuevo_json TEXT NOT NULL,
                motivo TEXT NOT NULL,
                autor_user_id INTEGER NOT NULL,
                autorizado_por INTEGER,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (result_id) REFERENCES evaluation_results(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (autor_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (autorizado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_eval_rectifications_update
            BEFORE UPDATE ON evaluation_rectifications
            BEGIN
                SELECT RAISE(ABORT, 'El historial de rectificaciones es inmutable.');
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_eval_rectifications_delete
            BEFORE DELETE ON evaluation_rectifications
            BEGIN
                SELECT RAISE(ABORT, 'El historial de rectificaciones es inmutable.');
            END
        """)

        # ============================================================
        # BOLETINES E INFORMES VERSIONADOS
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS report_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                academic_period_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                nivel TEXT NOT NULL
                    CHECK (nivel IN (
                        'Inicial',
                        'Primaria',
                        'Media General',
                        'Media Técnica'
                    )),
                version_number INTEGER NOT NULL CHECK (version_number > 0),
                estado TEXT NOT NULL DEFAULT 'emitido'
                    CHECK (estado IN ('borrador', 'emitido', 'rectificado', 'anulado')),
                snapshot_json TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                motivo_rectificacion TEXT,
                emitido_por INTEGER NOT NULL,
                emitido_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (institucion_id, academic_period_id, student_id, version_number),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (academic_period_id, institucion_id)
                    REFERENCES academic_periods(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (group_id, institucion_id)
                    REFERENCES academic_groups(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (emitido_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # DOCUMENTACIÓN OPERATIVA (NO CENTRO DE RECURSOS)
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS operational_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                alcance TEXT NOT NULL CHECK (alcance IN ('institucional', 'estudiantil', 'plantilla_interna')),
                student_id INTEGER,
                categoria TEXT NOT NULL,
                titulo TEXT NOT NULL,
                descripcion TEXT,
                emisor TEXT,
                fecha_documento TEXT,
                nombre_archivo TEXT NOT NULL,
                archivo_guardado TEXT NOT NULL UNIQUE,
                tipo_mime TEXT NOT NULL,
                tamano_bytes INTEGER NOT NULL CHECK (tamano_bytes > 0),
                sha256 TEXT NOT NULL,
                version_number INTEGER NOT NULL DEFAULT 1,
                estado TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo', 'archivado')),
                subido_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT,
                FOREIGN KEY (subido_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # SINCRONIZACIÓN OFFLINE-FIRST IDEMPOTENTE Y CONFLICTOS
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS sync_operations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_op_id TEXT NOT NULL UNIQUE,
                device_id TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                institucion_id INTEGER,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                operation TEXT NOT NULL CHECK (operation IN ('create', 'update', 'delete')),
                base_version INTEGER,
                server_version INTEGER,
                payload_json TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'pendiente'
                    CHECK (estado IN ('pendiente', 'sincronizado', 'conflicto', 'rechazado')),
                mensaje TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                procesado_en TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS sync_conflicts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sync_operation_id INTEGER,
                institucion_id INTEGER,
                entity_type TEXT NOT NULL,
                entity_id TEXT,
                local_payload_json TEXT NOT NULL,
                server_payload_json TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'abierto'
                    CHECK (estado IN ('abierto', 'resuelto_local', 'resuelto_servidor', 'fusionado')),
                resolucion_motivo TEXT,
                resuelto_por INTEGER,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                resuelto_en TEXT,
                FOREIGN KEY (sync_operation_id) REFERENCES sync_operations(id) ON DELETE RESTRICT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (resuelto_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        # ============================================================
        # COMUNICADOS Y NOTIFICACIONES DE PLATAFORMA (SUPERADMIN)
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS platform_announcements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                mensaje TEXT NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'comunicado_plataforma'
                    CHECK (tipo IN (
                        'comunicado_plataforma',
                        'aviso_oficial_referencia',
                        'actualizacion',
                        'alerta_sistema'
                    )),
                prioridad TEXT NOT NULL DEFAULT 'normal'
                    CHECK (prioridad IN ('normal', 'importante', 'urgente')),
                audiencia TEXT NOT NULL DEFAULT 'todos'
                    CHECK (audiencia IN ('todos', 'administradores', 'docentes')),
                fuente_oficial TEXT,
                enlace_referencia TEXT,
                estado TEXT NOT NULL DEFAULT 'publicado'
                    CHECK (estado IN ('publicado', 'archivado')),
                publicado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                archivado_en TEXT,
                FOREIGN KEY (publicado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS platform_announcement_reads (
                announcement_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                leido_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (announcement_id, user_id),
                FOREIGN KEY (announcement_id) REFERENCES platform_announcements(id) ON DELETE RESTRICT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, descripcion)
            VALUES ('2.1.0', 'Comunicados y notificaciones de plataforma con control de lectura y fuente oficial verificable.')
        """)

        # ============================================================
        # MIGRACIÓN v2.2.0 (ADITIVA): GOBIERNO INSTITUCIONAL, CARGOS,
        # ROLES FUNCIONALES, PERMISOS ATÓMICOS, ALCANCES, DELEGACIONES,
        # SOPORTE EXCEPCIONAL, CONSEJOS Y AUDITORÍA INSTITUCIONAL
        # (Propuesta de arquitectura configurable; no obliga cargos legales)
        # ============================================================

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS permissions (
                code TEXT PRIMARY KEY,
                modulo TEXT NOT NULL,
                descripcion TEXT NOT NULL
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS roles (
                code TEXT PRIMARY KEY,
                nombre TEXT NOT NULL,
                descripcion TEXT NOT NULL,
                es_referencia_arquitectura INTEGER NOT NULL DEFAULT 1
                    CHECK (es_referencia_arquitectura IN (0, 1))
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS role_permissions (
                role_code TEXT NOT NULL,
                permission_code TEXT NOT NULL,
                PRIMARY KEY (role_code, permission_code),
                FOREIGN KEY (role_code) REFERENCES roles(code) ON DELETE CASCADE,
                FOREIGN KEY (permission_code) REFERENCES permissions(code) ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                codigo TEXT NOT NULL,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                tipo TEXT NOT NULL DEFAULT 'interno_configurado'
                    CHECK (tipo IN ('referencia', 'interno_configurado')),
                es_oficial INTEGER NOT NULL DEFAULT 0
                    CHECK (es_oficial IN (0, 1)),
                default_role_code TEXT,
                activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (institucion_id, codigo),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (default_role_code) REFERENCES roles(code) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_role_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                membership_id INTEGER NOT NULL,
                institucion_id INTEGER NOT NULL,
                position_id INTEGER,
                role_code TEXT NOT NULL,
                referencia_nombramiento TEXT,
                autoridad_aprobadora TEXT,
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT,
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'suspendido', 'vencido', 'revocado')),
                motivo_cambio TEXT,
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                CHECK (fecha_fin IS NULL OR fecha_fin >= fecha_inicio),
                FOREIGN KEY (membership_id, institucion_id)
                    REFERENCES institution_members(id, institucion_id) ON DELETE RESTRICT,
                FOREIGN KEY (position_id) REFERENCES institution_positions(id) ON DELETE RESTRICT,
                FOREIGN KEY (role_code) REFERENCES roles(code) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_role_assignments_member
            ON institution_role_assignments(membership_id, institucion_id, estado)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS user_permission_scopes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                role_code TEXT,
                scope_tipo TEXT NOT NULL
                    CHECK (scope_tipo IN ('institucion', 'nivel', 'grupo', 'area', 'periodo', 'estudiante')),
                scope_id TEXT NOT NULL,
                observaciones TEXT,
                activo INTEGER NOT NULL DEFAULT 1 CHECK (activo IN (0, 1)),
                creado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (role_code) REFERENCES roles(code) ON DELETE RESTRICT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_user_permission_scopes_lookup
            ON user_permission_scopes(institucion_id, user_id, scope_tipo, activo)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_delegations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                delegante_user_id INTEGER NOT NULL,
                receptor_user_id INTEGER NOT NULL,
                permission_code TEXT NOT NULL,
                alcance_tipo TEXT NOT NULL DEFAULT 'institucion'
                    CHECK (alcance_tipo IN ('institucion', 'nivel', 'grupo', 'area', 'periodo', 'estudiante')),
                alcance_id TEXT,
                motivo TEXT NOT NULL,
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'revocado', 'vencido')),
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revocado_en TEXT,
                CHECK (delegante_user_id != receptor_user_id),
                CHECK (fecha_fin >= fecha_inicio),
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (delegante_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (receptor_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (permission_code) REFERENCES permissions(code) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS support_access_grants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                operator_user_id INTEGER NOT NULL,
                autorizado_por_institucion INTEGER,
                ticket_ref TEXT NOT NULL,
                alcance TEXT NOT NULL,
                motivo TEXT NOT NULL,
                expira_en TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'revocado', 'expirado')),
                resultado_soporte TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revocado_en TEXT,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (operator_user_id) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (autorizado_por_institucion) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS council_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                tipo_consejo TEXT NOT NULL
                    CHECK (tipo_consejo IN ('consejo_educativo', 'consejo_estudiantil', 'otro')),
                tipo_registro TEXT NOT NULL
                    CHECK (tipo_registro IN ('convocatoria', 'acta', 'acuerdo', 'seguimiento')),
                titulo TEXT NOT NULL,
                contenido TEXT NOT NULL,
                fecha_registro TEXT NOT NULL,
                registrado_por INTEGER NOT NULL,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (registrado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS institution_audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                institucion_id INTEGER NOT NULL,
                actor_user_id INTEGER,
                modulo TEXT NOT NULL,
                accion TEXT NOT NULL,
                entidad TEXT NOT NULL,
                entidad_id TEXT,
                alcance TEXT,
                motivo TEXT,
                detalle_json TEXT,
                resultado TEXT NOT NULL DEFAULT 'ok',
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (institucion_id) REFERENCES instituciones(id) ON DELETE RESTRICT,
                FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_inst_audit_update
            BEFORE UPDATE ON institution_audit_events
            BEGIN
                SELECT RAISE(ABORT, 'El historial de auditoría institucional es inmutable.');
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_inst_audit_delete
            BEFORE DELETE ON institution_audit_events
            BEGIN
                SELECT RAISE(ABORT, 'El historial de auditoría institucional es inmutable.');
            END
        """)

        from rbac import sembrar_catalogo_rbac
        sembrar_catalogo_rbac(conexion)

        conexion.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, descripcion)
            VALUES ('2.2.0', 'Gobierno institucional configurable: cargos, roles funcionales, permisos atómicos, alcances, delegaciones, soporte temporal, consejos y auditoría institucional inmutable.')
        """)

        conexion.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, descripcion)
            VALUES ('2.0.0', 'Módulos v1 completos: auditoría, estudiantes, grupos, 3 momentos, evaluación 4 niveles, boletines, docs operativos y sync offline.')
        """)

        # ============================================================
        # v2.3.0: Sesiones Bearer nativas (APK), enlaces oficiales
        #         (MPPE, MPPPST, UNEM, UPEL) y Centro de Recursos
        # ============================================================
        conexion.execute("""
            CREATE TABLE IF NOT EXISTS api_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                origen TEXT NOT NULL DEFAULT 'app',
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                expira_en TEXT NOT NULL,
                revocado_en TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_api_sessions_hash
            ON api_sessions(token_hash, revocado_en)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS official_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                organismo TEXT NOT NULL
                    CHECK (organismo IN ('MPPE', 'ZONA_CDCE', 'MPPPST', 'UNEM', 'UPEL', 'GACETA_LEGAL', 'OTRO')),
                url TEXT NOT NULL UNIQUE,
                descripcion TEXT,
                fecha_verificacion TEXT,
                orden INTEGER NOT NULL DEFAULT 50,
                estado TEXT NOT NULL DEFAULT 'activo'
                    CHECK (estado IN ('activo', 'archivado')),
                creado_por INTEGER,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                FOREIGN KEY (creado_por) REFERENCES users(id) ON DELETE SET NULL
            )
        """)

        enlaces_base = [
            ("MPPE — Portal oficial", "MPPE", "https://www.mppe.gob.ve", "Comunicados, lineamientos y noticias del Ministerio del Poder Popular para la Educación.", "2026-12-29", 10),
            ("MPPE — Autogestión RRHH Docente", "MPPE", "https://autogestion.mppe.gob.ve", "Portal oficial de autogestión para docentes y personal administrativo.", "2026-12-29", 15),
            ("IPASME — Previsión y Asistencia Social", "MPPE", "http://ipasme.gob.ve", "Servicios de salud, afiliación, trámites y créditos del personal educativo afiliado.", "2026-12-30", 18),
            ("MPPPST — Ministerio del Trabajo", "MPPPST", "https://www.mpppst.gob.ve", "Información oficial en materia laboral y del proceso social del trabajo.", "2026-12-29", 20),
            ("Gobernación del Estado Bolivariano de Miranda", "OTRO", "http://www.miranda.gob.ve", "Portal oficial de la Gobernación de Miranda (gestión, comunicados y trámites para docentes estadales).", "2026-12-30", 24),
            ("Sistema Patria — Plataforma oficial", "OTRO", "https://www.patria.org.ve", "Acceso oficial al Sistema Patria (verificar siempre el dominio patria.org.ve).", "2026-12-30", 26),
            ("UNEM Samuel Robinson — Universidad del Magisterio", "UNEM", "https://unem.edu.ve", "Programas de formación (PNF/PNFA), gacetas y comunicados de la Universidad del Magisterio.", "2026-12-29", 30),
            ("UPEL — Universidad Pedagógica Experimental Libertador", "UPEL", "https://upel.edu.ve", "Pregrado, postgrado, noticias y campus de la UPEL para formación docente.", "2026-12-29", 35),
        ]
        for titulo, org, url, desc, fver, orden in enlaces_base:
            conexion.execute(
                """
                INSERT OR IGNORE INTO official_links (
                    titulo, organismo, url, descripcion, fecha_verificacion, orden, estado
                )
                VALUES (?, ?, ?, ?, ?, ?, 'activo')
                """,
                (titulo, org, url, desc, fver, orden),
            )

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS resource_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                descripcion TEXT,
                tipo_contenido TEXT NOT NULL
                    CHECK (tipo_contenido IN ('pdf_legal', 'software_apk_exe', 'sistemas_operativos', 'material_pedagogico', 'otros')),
                icono TEXT NOT NULL DEFAULT '📚',
                orden INTEGER NOT NULL DEFAULT 50,
                permite_subida_usuarios INTEGER NOT NULL DEFAULT 0 CHECK (permite_subida_usuarios IN (0, 1)),
                permite_ejecutables INTEGER NOT NULL DEFAULT 0 CHECK (permite_ejecutables IN (0, 1)),
                activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1))
            )
        """)

        categorias_base = [
            ("marco-legal", "Marco Legal y Normativa (PDF)", "Leyes, reglamentos y normativa aplicable al ámbito educativo venezolano (LOE, Reglamento, LOPA, Consejos Comunales, CRBV, LOPNNA y ordenanzas municipales).", "pdf_legal", "⚖️", 10, 1, 0),
            ("programas-instaladores", "Programas e Instaladores (APK / EXE)", "Espacio reservado para herramientas informáticas verificadas. Temporalmente cerrado a subida libre por seguridad.", "software_apk_exe", "📦", 20, 0, 0),
            ("sistemas-operativos", "Sistemas Operativos y Utilidades", "Espacio reservado para guías, enlaces oficiales e imágenes verificadas.", "sistemas_operativos", "💻", 30, 0, 0),
            ("material-pedagogico", "Material Pedagógico", "Guías, orientaciones y recursos compartidos con aprobación del superadministrador.", "material_pedagogico", "📘", 40, 1, 0),
            ("otros-recursos", "Otros Recursos", "Documentos complementarios y aportes de la comunidad educativa.", "otros", "🗂️", 50, 1, 0),
        ]
        for slug, nom, desc, tipo, icono, orden, perm_u, perm_e in categorias_base:
            conexion.execute(
                """
                INSERT OR IGNORE INTO resource_categories (
                    slug, nombre, descripcion, tipo_contenido, icono, orden,
                    permite_subida_usuarios, permite_ejecutables, activa
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (slug, nom, desc, tipo, icono, orden, perm_u, perm_e),
            )

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS resources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category_id INTEGER NOT NULL,
                subcategoria TEXT,
                titulo TEXT NOT NULL,
                descripcion TEXT,
                tipo_recurso TEXT NOT NULL
                    CHECK (tipo_recurso IN ('archivo_pdf', 'enlace_externo')),
                fuente_oficial TEXT,
                enlace_externo TEXT,
                storage_provider TEXT NOT NULL DEFAULT 'local'
                    CHECK (storage_provider IN ('local', 'supabase', 'cloudinary')),
                storage_key TEXT,
                nombre_archivo TEXT,
                tipo_mime TEXT,
                tamano_bytes INTEGER NOT NULL DEFAULT 0,
                sha256 TEXT,
                version_etiqueta TEXT,
                licencia TEXT,
                estado TEXT NOT NULL DEFAULT 'pendiente_revision'
                    CHECK (estado IN ('pendiente_revision', 'aprobado', 'rechazado', 'archivado')),
                motivo_revision TEXT,
                propuesto_por INTEGER NOT NULL,
                revisado_por INTEGER,
                revisado_en TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                actualizado_en TEXT,
                FOREIGN KEY (category_id) REFERENCES resource_categories(id) ON DELETE RESTRICT,
                FOREIGN KEY (propuesto_por) REFERENCES users(id) ON DELETE RESTRICT,
                FOREIGN KEY (revisado_por) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE INDEX IF NOT EXISTS idx_resources_cat_estado
            ON resources(category_id, estado)
        """)

        conexion.execute("""
            CREATE TABLE IF NOT EXISTS resource_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resource_id INTEGER NOT NULL,
                actor_user_id INTEGER,
                accion TEXT NOT NULL,
                detalle TEXT,
                creado_en TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (resource_id) REFERENCES resources(id) ON DELETE RESTRICT,
                FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE RESTRICT
            )
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_resource_events_update
            BEFORE UPDATE ON resource_events
            BEGIN
                SELECT RAISE(ABORT, 'La auditoría del Centro de Recursos es inmutable.');
            END
        """)

        conexion.execute("""
            CREATE TRIGGER IF NOT EXISTS proteger_resource_events_delete
            BEFORE DELETE ON resource_events
            BEGIN
                SELECT RAISE(ABORT, 'La auditoría del Centro de Recursos es inmutable.');
            END
        """)

        conexion.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, descripcion)
            VALUES ('2.3.0', 'Sesiones Bearer nativas para APK, directorio de enlaces oficiales (MPPE, MPPPST, UNEM, UPEL) y Centro de Recursos con flujo de aprobación.')
        """)

        # ============================================================
        # v2.4.0: Eliminación definitiva lógica en Centro de Recursos
        #         Profesor Gil Pereira + enlaces IPASME, Miranda y Patria
        # ============================================================
        cols_res = {fila["name"] for fila in conexion.execute("PRAGMA table_info(resources)")}
        if "eliminado_en" not in cols_res:
            conexion.execute("ALTER TABLE resources ADD COLUMN eliminado_en TEXT")

        conexion.execute(
            """
            UPDATE resource_categories
            SET descripcion = 'Leyes, reglamentos, resoluciones y normativa aplicable al ámbito educativo venezolano (LOE 2009, Reglamento, LOPA, Consejos Comunales, CRBV, LOPNNA, normativa municipal, Consejos Educativos y EIS).'
            WHERE slug = 'marco-legal'
            """
        )

        conexion.execute("""
            INSERT OR IGNORE INTO schema_migrations (version, descripcion)
            VALUES ('2.4.0', 'Centro de Recursos Profesor Gil Pereira: edición/archivado/recuperación/eliminación, fechas sin futuro, IPASME/Miranda/Patria y semilla Marco Legal.')
        """)

        conexion.commit()

    finally:
        conexion.close()
