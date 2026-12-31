
const modules = {
    institucion: {
        title: "Mi institución",
        message: "Registra y administra tus espacios institucionales."
    },
    docentes: {
        title: "Gestión docente",
        message: "Aquí desarrollaremos los perfiles, asignaciones y responsabilidades docentes."
    },
    estudiantes: {
        title: "Estudiantes",
        message: "Aquí construiremos los expedientes, matrículas, grupos y nóminas."
    },
    evaluacion: {
        title: "Evaluación",
        message: "Aquí desarrollaremos los criterios, actividades y registros de evaluación."
    },
    boletines: {
        title: "Boletines e informes",
        message: "Aquí construiremos los resultados académicos y los informes."
    },
    documentos: {
        title: "Documentación",
        message: "Aquí organizaremos documentos, recursos y plantillas."
    }
};

const notice = document.getElementById("module-notice");

let institucionEditandoId = null;

function mostrarMensaje(titulo, mensaje) {
    notice.innerHTML = `
        <strong>${titulo}</strong>
        <p>${mensaje}</p>
    `;
}


// Generador compartido de opciones de años
function llenarSelectorAnios(selector, desde, hasta, valor = "") {
    selector.innerHTML = '<option value="">Selecciona el año</option>';

    for (let anio = desde; anio >= hasta; anio--) {
        const opcion = document.createElement("option");
        opcion.value = anio;
        opcion.textContent = anio;
        selector.appendChild(opcion);
    }

    selector.value = valor ? String(valor) : "";
}


// Catálogo geográfico compartido de Venezuela
let catalogoVenezuelaPromise = null;

async function obtenerCatalogoVenezuela() {
    if (!catalogoVenezuelaPromise) {
        catalogoVenezuelaPromise = fetch(
            "/api/catalogos/venezuela"
        ).then(async respuesta => {
            if (!respuesta.ok) {
                throw new Error("No se pudo cargar el catálogo geográfico.");
            }
            return await respuesta.json();
        }).catch(error => {
            catalogoVenezuelaPromise = null;
            throw error;
        });
    }

    return catalogoVenezuelaPromise;
}

// Genera los tres campos reutilizables
function crearSelectorUbicacion(prefijo) {
    return `
        <div class="selector-ubicacion">
            <label for="${prefijo}-estado">Estado</label>
            <select id="${prefijo}-estado" name="estado">
                <option value="">Cargando estados...</option>
            </select>

            <label for="${prefijo}-municipio">Municipio</label>
            <select id="${prefijo}-municipio" name="municipio" disabled>
                <option value="">Primero selecciona un estado</option>
            </select>

            <label for="${prefijo}-parroquia">Parroquia</label>
            <select id="${prefijo}-parroquia" name="parroquia" disabled>
                <option value="">Primero selecciona un municipio</option>
            </select>
        </div>
    `;
}

// Llena un selector sin perder valores anteriores
function llenarSelectorGeografico(
    selector,
    elementos,
    textoInicial,
    valorSeleccionado = ""
) {
    selector.replaceChildren();

    const inicial = document.createElement("option");
    inicial.value = "";
    inicial.textContent = textoInicial;
    selector.appendChild(inicial);

    elementos.forEach(elemento => {
        const opcion = document.createElement("option");
        opcion.value = elemento.nombre;
        opcion.textContent = elemento.nombre;
        selector.appendChild(opcion);
    });

    if (
        valorSeleccionado &&
        !elementos.some(elemento => elemento.nombre === valorSeleccionado)
    ) {
        const anterior = document.createElement("option");
        anterior.value = valorSeleccionado;
        anterior.textContent = valorSeleccionado + " (registro existente)";
        selector.appendChild(anterior);
    }

    selector.value = valorSeleccionado;
}

// Conecta los selectores y sus dependencias
async function inicializarSelectorUbicacion(prefijo, valores = {}) {
    const estado = document.getElementById(prefijo + "-estado");
    const municipio = document.getElementById(prefijo + "-municipio");
    const parroquia = document.getElementById(prefijo + "-parroquia");

    if (!estado || !municipio || !parroquia) return;

    const controlador = new AbortController();
    const opcionesEvento = {
        signal: controlador.signal
    };

    [estado, municipio, parroquia].forEach(selector => {
        if (selector._controladorUbicacion) {
            selector._controladorUbicacion.abort();
        }

        selector._controladorUbicacion = controlador;
    });

    try {
        const catalogo = await obtenerCatalogoVenezuela();
        const estados = catalogo.estados || [];

        llenarSelectorGeografico(
            estado,
            estados,
            "Seleccionar estado",
            valores.estado || ""
        );

        const estadoActual = estados.find(
            elemento => elemento.nombre === estado.value
        );

        const municipios = estadoActual
            ? estadoActual.municipios
            : [];

        llenarSelectorGeografico(
            municipio,
            municipios,
            "Seleccionar municipio",
            valores.municipio || ""
        );

        const municipioActual = municipios.find(
            elemento => elemento.nombre === municipio.value
        );

        const parroquias = municipioActual
            ? municipioActual.parroquias
            : [];

        llenarSelectorGeografico(
            parroquia,
            parroquias,
            "Seleccionar parroquia",
            valores.parroquia || ""
        );

        estado.disabled = false;
        municipio.disabled = !estado.value;
        parroquia.disabled = !municipio.value;

estado.addEventListener("change", () => {
            const seleccionado = estados.find(
                elemento => elemento.nombre === estado.value
            );

            llenarSelectorGeografico(
                municipio,
                seleccionado ? seleccionado.municipios : [],
                "Seleccionar municipio"
            );

            llenarSelectorGeografico(
                parroquia,
                [],
                "Primero selecciona un municipio"
            );

            municipio.disabled = !estado.value;
            parroquia.disabled = true;
        }, opcionesEvento);

municipio.addEventListener("change", () => {
            const estadoSeleccionado = estados.find(
                elemento => elemento.nombre === estado.value
            );

            const municipioSeleccionado = estadoSeleccionado
                ? estadoSeleccionado.municipios.find(
                    elemento => elemento.nombre === municipio.value
                )
                : null;

            llenarSelectorGeografico(
                parroquia,
                municipioSeleccionado
                    ? municipioSeleccionado.parroquias
                    : [],
                "Seleccionar parroquia"
            );

            parroquia.disabled = !municipio.value;
        }, opcionesEvento);

    } catch (error) {
        console.error("Error en el selector geográfico:", error);

        [estado, municipio, parroquia].forEach(selector => {
            selector.disabled = true;
            selector.replaceChildren();

            const opcion = document.createElement("option");
            opcion.value = "";
            opcion.textContent = "No se pudo cargar el catálogo";
            selector.appendChild(opcion);
        });
    }
}


// Catálogo telefónico compartido de Venezuela
let catalogoTelefoniaPromise = null;

async function obtenerCatalogoTelefonia() {
    if (!catalogoTelefoniaPromise) {
        catalogoTelefoniaPromise = fetch(
            "/api/catalogos/telefonia"
        ).then(async respuesta => {
            if (!respuesta.ok) {
                throw new Error("No se pudo cargar el catálogo telefónico.");
            }
            return await respuesta.json();
        }).catch(error => {
            catalogoTelefoniaPromise = null;
            throw error;
        });
    }

    return catalogoTelefoniaPromise;
}

// Genera un selector telefónico reutilizable
function crearSelectorTelefono(prefijo, nombreCampo, valorInicial = "") {
    return `
        <div class="selector-telefono">
            <label for="${prefijo}-tipo">Tipo de línea</label>
            <select id="${prefijo}-tipo">
                <option value="">Seleccionar tipo</option>
                <option value="movil">Móvil</option>
                <option value="fijo">Fija</option>
            </select>

            <label for="${prefijo}-prefijo">Prefijo telefónico</label>
            <select id="${prefijo}-prefijo" disabled>
                <option value="">Selecciona el tipo de línea</option>
            </select>

            <label for="${prefijo}-local">Número local (7 dígitos)</label>
            <input
                type="tel"
                id="${prefijo}-local"
                inputmode="numeric"
                maxlength="7"
                placeholder="1234567"
                autocomplete="tel-national"
            >

            <input
                type="hidden"
                id="${prefijo}-valor"
                name="${nombreCampo}"
                value="${escapar(valorInicial || "")}"
            >

            <p id="${prefijo}-aviso" role="status"></p>
        </div>
    `;
}

// Inicializa el selector y conserva los números anteriores
async function inicializarSelectorTelefono(
    prefijo,
    valorInicial = ""
) {
    const tipo = document.getElementById(prefijo + "-tipo");
    const selectorPrefijo = document.getElementById(prefijo + "-prefijo");
    const local = document.getElementById(prefijo + "-local");
    const oculto = document.getElementById(prefijo + "-valor");
    const aviso = document.getElementById(prefijo + "-aviso");

    if (!tipo || !selectorPrefijo || !local || !oculto || !aviso) {
        return;
    }
const controlador = new AbortController();

const opcionesEvento = {
    signal: controlador.signal
};

[tipo, selectorPrefijo, local].forEach(selector => {
    if (selector._controladorTelefono) {
        selector._controladorTelefono.abort();
    }

    selector._controladorTelefono = controlador;
});
    try {
        const catalogo = await obtenerCatalogoTelefonia();

        function llenarPrefijos(tipoLinea, seleccionado = "") {
            const elementos = tipoLinea === "movil"
                ? catalogo.moviles
                : catalogo.fijos;

            selectorPrefijo.replaceChildren();

            const inicial = document.createElement("option");
            inicial.value = "";
            inicial.textContent = "Seleccionar prefijo";
            selectorPrefijo.appendChild(inicial);

            elementos.forEach(elemento => {
                const opcion = document.createElement("option");
                opcion.value = elemento.prefijo;

                const detalle = tipoLinea === "movil"
                    ? elemento.operadora_asignada
                    : elemento.cobertura;

                opcion.textContent = elemento.prefijo + " · " + detalle;
                selectorPrefijo.appendChild(opcion);
            });

            selectorPrefijo.value = seleccionado;
            selectorPrefijo.disabled = false;
        }

        function actualizarNumero() {
            const digitos = local.value.replace(/\D/g, "").slice(0, 7);
            local.value = digitos;

            const hayDatos = Boolean(tipo.value || selectorPrefijo.value || digitos);

            local.setCustomValidity(
                hayDatos && (
                    !tipo.value ||
                    !selectorPrefijo.value ||
                    digitos.length !== 7
                )
                    ? "Completa el tipo, el prefijo y los siete dígitos."
                    : ""
            );

            if (
                tipo.value &&
                selectorPrefijo.value &&
                digitos.length === 7
            ) {
                oculto.value = "+58" +
                    selectorPrefijo.value.slice(1) +
                    digitos;

                aviso.textContent = "Formato guardado: " + oculto.value;
            } else {
                oculto.value = "";
                aviso.textContent = "";
            }
        }

        const original = String(valorInicial || "");
        let nacional = original.replace(/\D/g, "");

        if (nacional.startsWith("58") && nacional.length === 12) {
            nacional = "0" + nacional.slice(2);
        }

        if (nacional.length === 11 && nacional.startsWith("0")) {
            const prefijoGuardado = nacional.slice(0, 4);
            const movil = catalogo.moviles.some(
                elemento => elemento.prefijo === prefijoGuardado
            );
            const fijo = catalogo.fijos.some(
                elemento => elemento.prefijo === prefijoGuardado
            );

            if ((movil || fijo) && /^\d{7}$/.test(nacional.slice(4))) {
                tipo.value = movil ? "movil" : "fijo";
                llenarPrefijos(tipo.value, prefijoGuardado);
                local.value = nacional.slice(4);
                actualizarNumero();
            } else if (original) {
                aviso.textContent =
                    "Número anterior conservado. Selecciona un formato nuevo para reemplazarlo.";
            }
        } else if (original) {
            aviso.textContent =
                "Número anterior conservado. Selecciona un formato nuevo para reemplazarlo.";
        }

        tipo.addEventListener("change", () => {
            llenarPrefijos(tipo.value);
            local.value = "";
            actualizarNumero();
        }, opcionesEvento);

        selectorPrefijo.addEventListener(
            "change",
            actualizarNumero,
            opcionesEvento
        );

        local.addEventListener(
            "input",
            actualizarNumero,
            opcionesEvento
        );

    } catch (error) {
        console.error("Error en el selector telefónico:", error);
        selectorPrefijo.disabled = true;
        aviso.textContent = "No se pudo cargar el catálogo telefónico.";
    }
}

function mostrarInstitucion(contenedor = notice) {
    contenedor.innerHTML = `
        <div class="institution-module">
            <h2 style="margin-top:0;">Ficha institucional</h2>
            <p>Registra y actualiza tu espacio institucional en EvalúaCDR.</p>

            <form id="institution-form">

                <label for="nombre">Nombre oficial *</label>
                <input
                    type="text"
                    id="nombre"
                    name="nombre"
                    placeholder="Nombre de la institución"
                    required
                >

                <label for="codigo">Código institucional</label>
                <input
                    type="text"
                    id="codigo"
                    name="codigo"
                    placeholder="Código, si dispone de uno"
                >

                <label for="tipo_gestion">Tipo de gestión *</label>
                <select id="tipo_gestion" name="tipo_gestion" required>
                    <option value="">Seleccionar</option>
                    <option value="Pública">Pública</option>
                    <option value="Privada">Privada</option>
                    <option value="Subvencionada">Subvencionada</option>
                    <option value="Otra">Otra</option>
                </select>

                <label for="pais">País</label>
                <input
                    type="text"
                    id="pais"
                    name="pais"
                    value="Venezuela"
                >

                <h4>Ubicación</h4>

                ${crearSelectorUbicacion("institucion")}

                <label>Teléfono de contacto</label>
                ${crearSelectorTelefono("institucion-telefono", "telefono")}

                <label for="correo">Correo electrónico</label>
                <input
                    type="email"
                    id="correo"
                    name="correo"
                    placeholder="Correo institucional"
                >

                <fieldset>
                    <legend>Niveles educativos que ofrece *</legend>

                    <label>
                        <input type="checkbox" name="niveles" value="Inicial">
                        Educación Inicial
                    </label>

                    <label>
                        <input type="checkbox" name="niveles" value="Primaria">
                        Educación Primaria
                    </label>

                    <label>
                        <input type="checkbox" name="niveles" value="Media General">
                        Media General
                    </label>

                    <label>
                        <input type="checkbox" name="niveles" value="Media Técnica">
                        Media Técnica
                    </label>
                </fieldset>

                <button type="submit" id="save-institution">
                    Registrar institución
                </button>

                <p id="institution-feedback" role="status"></p>
            </form>

            <section class="institution-list">
                <h3>Instituciones registradas</h3>
                <div id="institution-results">
                    Cargando instituciones...
                </div>
            </section>
        </div>
    `;

    cargarInstituciones();

    inicializarSelectorUbicacion("institucion");
    inicializarSelectorTelefono("institucion-telefono");

    const form = document.getElementById("institution-form");

    form.addEventListener("submit", guardarInstitucion);
}
window.ecRenderFichaInstitucion = mostrarInstitucion;

async function cargarInstituciones() {
    const results = document.getElementById("institution-results");

    try {
        const respuesta = await fetch("/api/instituciones");

        if (!respuesta.ok) {
            throw new Error("No se pudieron consultar los registros.");
        }

        const instituciones = await respuesta.json();

        if (instituciones.length === 0) {
            results.textContent = "Todavía no hay instituciones registradas.";
            return;
        }

        results.innerHTML = instituciones.map((institucion) => `
            <article class="institution-item">
                <h4>${escapar(institucion.nombre)}</h4>

                <p>
                    Código:
                    ${escapar(institucion.codigo || "No indicado")}
                </p>

                <p>
                    Gestión:
                    ${escapar(institucion.tipo_gestion)}
                </p>

                <p>
                    País:
                    ${escapar(institucion.pais || "No indicado")}
                </p>

                <p>
                    Estado:
                    ${escapar(institucion.estado || "No indicado")}
                </p>

                <p>
                    Municipio:
                    ${escapar(institucion.municipio || "No indicado")}
                </p>

                <p>
                    Parroquia:
                    ${escapar(institucion.parroquia || "No indicada")}
                </p>

                <p>
                    Teléfono:
                    ${escapar(institucion.telefono || "No indicado")}
                </p>

                <p>
                    Correo:
                    ${escapar(institucion.correo || "No indicado")}
                </p>

                <p>
                    Niveles educativos:
                    ${(institucion.niveles || []).map(escapar).join(", ")}
                </p>

                ${
                    institucion.rol_usuario === "administrador"
                    ? `
                        <button
                            type="button"
                            class="edit-institution"
                            data-editar-institucion="${institucion.id}">
                            Editar institución
                        </button>
                    `
                    : ""
                }
            </article>
        `).join("");

        results.onclick = async (evento) => {
            const boton = evento.target.closest(
                "[data-editar-institucion]"
            );

            if (!boton) return;

            const institucionId = Number(
                boton.dataset.editarInstitucion
            );

            await editarInstitucion(institucionId);
        };

    } catch (error) {
        results.textContent = error.message;
    }
}

async function editarInstitucion(institucionId) {
    const feedback = document.getElementById("institution-feedback");

    try {
        feedback.textContent = "Cargando datos de la institución...";

        const respuesta = await fetch(
            `/api/instituciones/${institucionId}`
        );

        const institucion = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(
                institucion.error || "No se pudo recuperar la institución."
            );
        }

        // Recuperar datos generales
        document.getElementById("nombre").value =
            institucion.nombre || "";

        document.getElementById("codigo").value =
            institucion.codigo || "";

        document.getElementById("tipo_gestion").value =
            institucion.tipo_gestion || "";

        document.getElementById("pais").value =
            institucion.pais || "Venezuela";

        document.getElementById("correo").value =
            institucion.correo || "";

        // Recuperar niveles educativos
        const niveles = institucion.niveles || [];

        document.querySelectorAll(
            '#institution-form input[name="niveles"]'
        ).forEach(checkbox => {
            checkbox.checked = niveles.includes(checkbox.value);
        });

        // Recuperar ubicación geográfica
        await inicializarSelectorUbicacion("institucion", {
            estado: institucion.estado || "",
            municipio: institucion.municipio || "",
            parroquia: institucion.parroquia || ""
        });

        // Recuperar teléfono
        await inicializarSelectorTelefono(
            "institucion-telefono",
            institucion.telefono || ""
        );

        // Activar modo edición
        institucionEditandoId = institucionId;

        const boton = document.getElementById("save-institution");

        boton.textContent = "Guardar cambios";

        feedback.textContent =
            "Institución cargada. Puedes modificar sus datos.";

    } catch (error) {
        feedback.textContent = error.message;
    }
}


async function guardarInstitucion(evento) {
    evento.preventDefault();

    const form = evento.currentTarget;
    const boton = document.getElementById("save-institution");
    const feedback = document.getElementById("institution-feedback");

    const datos = new FormData(form);

    const institucion = {
        nombre: datos.get("nombre"),
        codigo: datos.get("codigo"),
        tipo_gestion: datos.get("tipo_gestion"),
        pais: datos.get("pais"),
        estado: datos.get("estado"),
        municipio: datos.get("municipio"),
        parroquia: datos.get("parroquia"),
        telefono: datos.get("telefono"),
        correo: datos.get("correo"),
        niveles: datos.getAll("niveles")
    };

    if (institucion.niveles.length === 0) {
        feedback.textContent = "Selecciona al menos un nivel educativo.";
        return;
    }

    const editando = institucionEditandoId !== null;

    const url = editando
        ? `/api/instituciones/${institucionEditandoId}`
        : "/api/instituciones";

    boton.disabled = true;
    boton.textContent = editando ? "Actualizando..." : "Guardando...";
    feedback.textContent = "";

    try {
        const respuesta = await fetch(url, {
            method: editando ? "PUT" : "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(institucion)
        });

        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(
                resultado.error || "No se pudo guardar la institución."
            );
        }

        // Volver al modo de registro, refrescar selector global y reconstruir la ficha
        institucionEditandoId = null;

        await ecRecargarInstituciones();

        const targetFicha = document.getElementById("inst-tab-body") || notice;
        mostrarInstitucion(targetFicha);

        const nuevoFeedback = document.getElementById(
            "institution-feedback"
        );

        if (nuevoFeedback) {
            nuevoFeedback.textContent = resultado.mensaje;
            nuevoFeedback.style.color = "green";
        }
        if (typeof ecToast === "function") ecToast(resultado.mensaje, "ok");

    } catch (error) {
        feedback.textContent = error.message;

    } finally {
        boton.disabled = false;
    }
}


function escapar(valor) {
    return String(valor ?? "").replace(/[&<>"']/g, (caracter) => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[caracter]);
}
const seccionesDocente = [
    {
        id: "personal",
        icono: "👤",
        nombre: "Datos personales",
        descripcion: "Identidad y datos de contacto del docente.",
        detalle: "Aquí estará el expediente de identidad personal, con los datos vinculados a la cuenta del docente."
    },
    {
        id: "formacion",
        icono: "🎓",
        nombre: "Formación académica",
        descripcion: "Estudios, títulos y grados académicos.",
        detalle: "Podrás registrar varios títulos, instituciones educativas, especialidades, años de obtención y documentos probatorios."
    },
    {
        id: "competencias",
        icono: "🏅",
        nombre: "Especialidades y competencias",
        descripcion: "Áreas de dominio, habilidades y certificaciones.",
        detalle: "Organizaremos las especialidades docentes, competencias pedagógicas, habilidades tecnológicas y cursos de actualización."
},
    {
        id: "experiencia",
        icono: "💼",
        nombre: "Experiencia profesional",
        descripcion: "Trayectoria laboral y responsabilidades anteriores.",
        detalle: "Podrás documentar instituciones, cargos, funciones, niveles educativos y períodos de experiencia."
    },
    {
        id: "documentos",
        icono: "📁",
        nombre: "Documentos",
        descripcion: "Identificaciones, títulos y soportes profesionales.",
        detalle: "Organiza tus documentos personales, consulta sus archivos y conserva sus versiones anteriores. Su estado será activo o archivado."
    },
    {
        id: "disponibilidad",
        icono: "🗓️",
        nombre: "Disponibilidad",
        descripcion: "Días, horarios y turnos disponibles.",
        detalle: "Aquí se organizarán los días y horarios disponibles del docente, considerando cada institución."
},
    {
        id: "asignaciones",
        icono: "📋",
        nombre: "Asignaciones",
        descripcion: "Instituciones, cargos, grupos y responsabilidades.",
        detalle: "Cada institución tendrá sus propias asignaciones, niveles, áreas, secciones, horas y funciones."
    },
    {
        id: "historial",
        icono: "🕘",
        nombre: "Historial profesional",
        descripcion: "Registro cronológico de la trayectoria docente.",
        detalle: "Conservaremos los cambios relevantes de instituciones, cargos, asignaciones y situación laboral."
}
];


async function mostrarFormacion(contenido) {
    contenido.innerHTML = `
        <div class="teacher-content-heading">
            <span class="teacher-content-icon">🎓</span>
            <div>
                <h3>Formación académica</h3>
                <p>Registra tus estudios, títulos y grados académicos.</p>
            </div>
        </div>

        <form id="formacion-form" class="institution-form">
            <h4>Datos de la formación</h4>

            <label for="formacion-nivel">Nivel académico *</label>
            <input id="formacion-nivel" name="nivel_academico"
                maxlength="60" required placeholder="Ej. Licenciatura, TSU">

            <label for="formacion-titulo">Título obtenido o por obtener *</label>
            <input id="formacion-titulo" name="titulo_obtenido"
                maxlength="150" required>

            <label for="formacion-institucion">Institución educativa *</label>
            <input id="formacion-institucion" name="institucion"
                maxlength="150" required>

            <label for="formacion-mencion">Mención o especialidad</label>
            <input id="formacion-mencion" name="mencion" maxlength="150">

            <label for="formacion-pais">País</label>
            <input id="formacion-pais" name="pais" maxlength="80"
                value="Venezuela">

            <h4>Período de estudios</h4>

           <label for="formacion-inicio">Año de inicio</label>
<select id="formacion-inicio" name="anio_inicio">
    <option value="">Selecciona el año</option>
</select>

<label for="formacion-culminacion">Año de culminación</label>
<select id="formacion-culminacion" name="anio_culminacion" disabled>
    <option value="">Primero selecciona el año de inicio</option>
</select>
            <label for="formacion-estado">Estado de los estudios *</label>
            <select id="formacion-estado" name="estado_estudio" required>
                <option value="culminado">Culminado</option>
                <option value="en_curso">En curso</option>
            </select>

            <div id="formacion-feedback" role="status"></div>

            <button type="submit" id="guardar-formacion">
                Registrar formación
            </button>
            <button type="button" id="cancelar-edicion-formacion" hidden>
                Cancelar edición
            </button>
        </form>

        <div class="teacher-section-heading">
            <h3>Mis formaciones registradas</h3>
            <p>Consulta y administra tus títulos académicos.</p>
        </div>

        <div id="lista-formaciones" aria-live="polite">
            Cargando formaciones...
        </div>
    `;

const formulario = document.getElementById("formacion-form");
const feedback = document.getElementById("formacion-feedback");
const lista = document.getElementById("lista-formaciones");
const boton = document.getElementById("guardar-formacion");
const cancelar = document.getElementById("cancelar-edicion-formacion");
const estado = document.getElementById("formacion-estado");
const inicio = document.getElementById("formacion-inicio");
const culminacion = document.getElementById("formacion-culminacion");

let formaciones = [];
let edicionId = null;

function llenarAniosInicio(valor = "") {
    const actual = new Date().getFullYear();
    llenarSelectorAnios(inicio, actual, 1900, valor);
}

function actualizarOpcionesCulminacion(valor = "") {
    const actual = new Date().getFullYear();
    const anioInicio = Number(inicio.value);

    culminacion.innerHTML = "";

    const primeraOpcion = document.createElement("option");
    primeraOpcion.value = "";
    primeraOpcion.textContent = inicio.value
        ? "Selecciona el año"
        : "Primero selecciona el año de inicio";

    culminacion.appendChild(primeraOpcion);

    if (!inicio.value) {
        culminacion.disabled = true;
        return;
    }

    llenarSelectorAnios(culminacion, actual, anioInicio);

    if (
        valor &&
        Number(valor) >= anioInicio &&
        Number(valor) <= actual
    ) {
        culminacion.value = String(valor);
    }

    culminacion.disabled = estado.value === "en_curso";

    if (estado.value === "en_curso") {
        culminacion.value = "";
    }
}

function actualizarEstado() {
    actualizarOpcionesCulminacion(culminacion.value);
}

function limpiarFormulario() {
    formulario.reset();
    formulario.elements.namedItem("pais").value = "Venezuela";
    llenarAniosInicio();
    actualizarEstado();
    edicionId = null;
    boton.textContent = "Registrar formación";
    cancelar.hidden = true;
}

    function mostrarLista() {
        if (!formaciones.length) {
            lista.innerHTML = `
                <div class="teacher-information">
                    <p>Aún no hay formaciones registradas.</p>
                    <span>Utiliza el formulario para agregar tu primera titulación.</span>
                </div>`;
            return;
        }

        lista.innerHTML = formaciones.map(item => `
            <article class="teacher-information">
                <h4>${escapar(item.titulo_obtenido)}</h4>
                <p><strong>Nivel:</strong> ${escapar(item.nivel_academico)}</p>
                <p><strong>Institución:</strong> ${escapar(item.institucion)}</p>
                ${item.mencion ? `<p><strong>Mención:</strong> ${escapar(item.mencion)}</p>` : ""}
                <p><strong>País:</strong> ${escapar(item.pais)}</p>
                <p><strong>Período:</strong>
                    ${item.anio_inicio || "No indicado"} –
                    ${item.anio_culminacion || (item.estado_estudio === "en_curso" ? "En curso" : "No indicado")}
                </p>
                <p><strong>Estado:</strong>
                    ${item.estado_estudio === "en_curso" ? "En curso" : "Culminado"}
                </p>
                <button type="button" data-editar="${Number(item.id)}">Editar</button>
                <button type="button" data-eliminar="${Number(item.id)}">Eliminar</button>
            </article>
        `).join("");
    }

    async function consultarFormaciones() {
        const respuesta = await fetch("/api/docente/formacion");
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error || "No fue posible consultar las formaciones.");
        }

        formaciones = resultado.formaciones || [];
        mostrarLista();
    }

    estado.addEventListener("change", actualizarEstado);
inicio.addEventListener("change", () => {
    actualizarOpcionesCulminacion();
});
    cancelar.addEventListener("click", () => {
        limpiarFormulario();
        feedback.textContent = "Edición cancelada.";
    });

    formulario.addEventListener("submit", async evento => {
        evento.preventDefault();

        const idEdicion = edicionId;
        boton.disabled = true;
        boton.textContent = "Guardando...";
        feedback.textContent = "";

        try {
            const datos = Object.fromEntries(new FormData(formulario).entries());

            datos.anio_inicio = datos.anio_inicio ? Number(datos.anio_inicio) : null;
            datos.anio_culminacion = datos.anio_culminacion
                ? Number(datos.anio_culminacion) : null;

            const respuesta = await fetch(
                idEdicion
                    ? `/api/docente/formacion/${idEdicion}`
                    : "/api/docente/formacion",
                {
                    method: idEdicion ? "PUT" : "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(datos)
                }
            );

            const resultado = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(resultado.error || "No fue posible guardar la formación.");
            }

            feedback.textContent = resultado.mensaje;
            limpiarFormulario();
            await consultarFormaciones();

        } catch (error) {
            feedback.textContent = error.message;
        } finally {
            boton.disabled = false;
            boton.textContent = edicionId ? "Guardar cambios" : "Registrar formación";
        }
    });

    lista.addEventListener("click", async evento => {
        const editar = evento.target.closest("[data-editar]");
        const eliminar = evento.target.closest("[data-eliminar]");

        if (editar) {
            const registro = formaciones.find(
                item => String(item.id) === editar.dataset.editar
            );
            if (!registro) return;

            formulario.elements.namedItem("nivel_academico").value = registro.nivel_academico || "";
            formulario.elements.namedItem("titulo_obtenido").value = registro.titulo_obtenido || "";
            formulario.elements.namedItem("institucion").value = registro.institucion || "";
            formulario.elements.namedItem("mencion").value = registro.mencion || "";
            formulario.elements.namedItem("pais").value = registro.pais || "Venezuela";
   estado.value = registro.estado_estudio || "culminado";

llenarAniosInicio(registro.anio_inicio || "");

actualizarOpcionesCulminacion(
    registro.anio_culminacion || ""
);
            edicionId = registro.id;
            boton.textContent = "Guardar cambios";
            cancelar.hidden = false;
            actualizarEstado();
            formulario.scrollIntoView({ behavior: "smooth", block: "start" });
            feedback.textContent = "Editando formación académica.";
            return;
        }

        if (eliminar) {
            const id = eliminar.dataset.eliminar;

            if (!(await ecConfirm("Eliminar formación académica", "¿Seguro que deseas eliminar esta formación académica?", "Eliminar"))) {
                return;
            }

            eliminar.disabled = true;

            try {
                const respuesta = await fetch(`/api/docente/formacion/${id}`, {
                    method: "DELETE"
                });
                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(resultado.error || "No fue posible eliminar la formación.");
                }

                if (String(edicionId) === String(id)) limpiarFormulario();

                feedback.textContent = resultado.mensaje;
                await consultarFormaciones();

            } catch (error) {
                feedback.textContent = error.message;
                eliminar.disabled = false;
            }
        }
    });

llenarAniosInicio();
actualizarEstado();

    try {
        await consultarFormaciones();
    } catch (error) {
        lista.textContent = error.message;
    }
}


async function mostrarCompetencias(contenido) {
    const categorias = {
        especialidad: "Especialidades docentes",
        pedagogica: "Competencias pedagógicas",
        tecnologica: "Habilidades tecnológicas",
        actualizacion: "Cursos y actualización profesional"
    };

    const niveles = {
        basico: "Básico",
        intermedio: "Intermedio",
        avanzado: "Avanzado"
    };

    const actual = new Date().getFullYear();
    let edicionId = null;
    let registros = [];

    contenido.innerHTML = `
        <div class="institution-form">
            <h3>Especialidades y competencias</h3>

            <form id="competencias-form">
                <label for="competencia-categoria">Categoría</label>
                <select id="competencia-categoria" name="categoria" required>
                    <option value="especialidad">Especialidades docentes</option>
                    <option value="pedagogica">Competencias pedagógicas</option>
                    <option value="tecnologica">Habilidades tecnológicas</option>
                    <option value="actualizacion">Cursos y actualización profesional</option>
                </select>

                <label for="competencia-nombre">Nombre</label>
                <input id="competencia-nombre" name="nombre"
                    maxlength="150" required
                    placeholder="Nombre de la especialidad o competencia">

                <label for="competencia-descripcion">Descripción</label>
                <textarea id="competencia-descripcion"
                    name="descripcion" maxlength="500"
                    placeholder="Descripción opcional"></textarea>

                <label for="competencia-nivel">Nivel de dominio</label>
                <select id="competencia-nivel" name="nivel_dominio">
                    <option value="">No especificado</option>
                    <option value="basico">Básico</option>
                    <option value="intermedio">Intermedio</option>
                    <option value="avanzado">Avanzado</option>
                </select>

                <label for="competencia-entidad">Entidad emisora</label>
                <input id="competencia-entidad"
                    name="entidad_emisora" maxlength="150"
                    placeholder="Institución u organismo">

                <label for="competencia-anio">Año de obtención</label>
                <select id="competencia-anio" name="fecha_obtencion">
                    <option value="">Selecciona el año</option>
                </select>

                <p id="competencias-feedback" aria-live="polite"></p>

                <button type="submit" id="competencias-guardar">
                    Registrar competencia
                </button>

                <button type="button" id="competencias-cancelar"
                    hidden>
                    Cancelar edición
                </button>
            </form>
        </div>

        <div class="teacher-information">
            <h3>Mis especialidades y competencias registradas</h3>
            <div id="competencias-lista">Cargando registros...</div>
        </div>
    `;

    const formulario = contenido.querySelector("#competencias-form");
    const lista = contenido.querySelector("#competencias-lista");
    const feedback = contenido.querySelector("#competencias-feedback");
    const botonGuardar = contenido.querySelector("#competencias-guardar");
    const botonCancelar = contenido.querySelector("#competencias-cancelar");
    const anio = contenido.querySelector("#competencia-anio");

    llenarSelectorAnios(anio, actual, 1900);

    function limpiarFormulario() {
        formulario.reset();
        edicionId = null;
        llenarSelectorAnios(anio, actual, 1900);
        botonGuardar.textContent = "Registrar competencia";
        botonCancelar.hidden = true;
        feedback.textContent = "";
    }

    async function consultarCompetencias() {
        const respuesta = await fetch("/api/docente/competencias");
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error || "No fue posible consultar las competencias.");
        }

        registros = resultado.competencias || [];

        if (!registros.length) {
            lista.innerHTML = "<p>Aún no tienes competencias registradas.</p>";
            return;
        }

        lista.innerHTML = registros.map(registro => `
            <article class="teacher-information">
                <h4>${escapar(registro.nombre)}</h4>
                <p><strong>Categoría:</strong>
                    ${escapar(categorias[registro.categoria] || registro.categoria)}</p>
                ${registro.descripcion
                    ? `<p>${escapar(registro.descripcion)}</p>` : ""}
                ${registro.nivel_dominio
                    ? `<p><strong>Nivel:</strong> ${escapar(niveles[registro.nivel_dominio] || registro.nivel_dominio)}</p>` : ""}
                ${registro.entidad_emisora
                    ? `<p><strong>Entidad:</strong> ${escapar(registro.entidad_emisora)}</p>` : ""}
                ${registro.fecha_obtencion
                    ? `<p><strong>Año:</strong> ${escapar(registro.fecha_obtencion)}</p>` : ""}

                <button type="button" data-editar="${registro.id}">
                    Editar
                </button>
                <button type="button" data-eliminar="${registro.id}">
                    Eliminar
                </button>
            </article>
        `).join("");
    }

    formulario.addEventListener("submit", async evento => {
        evento.preventDefault();

        const datos = Object.fromEntries(
            new FormData(formulario).entries()
        );

        botonGuardar.disabled = true;

        try {
            const respuesta = await fetch(
                edicionId
                    ? `/api/docente/competencias/${edicionId}`
                    : "/api/docente/competencias",
                {
                    method: edicionId ? "PUT" : "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(datos)
                }
            );

            const resultado = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(resultado.error || "No fue posible guardar la competencia.");
            }

            feedback.textContent = resultado.mensaje;
            feedback.style.color = "green";

            limpiarFormulario();
            await consultarCompetencias();

        } catch (error) {
            feedback.textContent = error.message;
            feedback.style.color = "red";

        } finally {
            botonGuardar.disabled = false;
            botonGuardar.textContent = edicionId
                ? "Guardar cambios"
                : "Registrar competencia";
        }
    });

    botonCancelar.addEventListener("click", limpiarFormulario);

    lista.addEventListener("click", async evento => {
        const editar = evento.target.closest("[data-editar]");
        const eliminar = evento.target.closest("[data-eliminar]");

        if (editar) {
            const registro = registros.find(
                item => String(item.id) === editar.dataset.editar
            );

            if (!registro) return;

            edicionId = registro.id;
            formulario.elements.categoria.value = registro.categoria;
            formulario.elements.nombre.value = registro.nombre;
            formulario.elements.descripcion.value = registro.descripcion || "";
            formulario.elements.nivel_dominio.value = registro.nivel_dominio || "";
            formulario.elements.entidad_emisora.value = registro.entidad_emisora || "";

            llenarSelectorAnios(
                anio,
                actual,
                1900,
                registro.fecha_obtencion || ""
            );

            botonGuardar.textContent = "Guardar cambios";
            botonCancelar.hidden = false;
            feedback.textContent = "Editando competencia.";
            contenido.scrollIntoView({ behavior: "smooth", block: "start" });
            return;
        }

        if (eliminar) {
            const id = eliminar.dataset.eliminar;

            if (!(await ecConfirm("Eliminar competencia", "¿Deseas eliminar esta competencia?", "Eliminar"))) return;

            try {
                const respuesta = await fetch(
                    `/api/docente/competencias/${id}`,
                    { method: "DELETE" }
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(resultado.error || "No fue posible eliminar el registro.");
                }

                if (String(edicionId) === String(id)) {
                    limpiarFormulario();
                }

                feedback.textContent = resultado.mensaje;
                feedback.style.color = "green";
                await consultarCompetencias();

            } catch (error) {
                feedback.textContent = error.message;
                feedback.style.color = "red";
            }
        }
    });

    try {
        await consultarCompetencias();
    } catch (error) {
        lista.textContent = error.message;
    }
}



async function mostrarExperiencia(contenido) {
    const actual = new Date().getFullYear();
    const meses = [
        "Enero", "Febrero", "Marzo", "Abril",
        "Mayo", "Junio", "Julio", "Agosto",
        "Septiembre", "Octubre", "Noviembre", "Diciembre"
    ];

    let edicionId = null;
    let registros = [];

    contenido.innerHTML = `
        <div class="institution-form">
            <h3>Experiencia profesional</h3>

            <form id="experiencia-form">
                <label for="experiencia-institucion">Institución</label>
                <input id="experiencia-institucion"
                    name="institucion" maxlength="150" required
                    placeholder="Nombre de la institución">

                <label for="experiencia-tipo">Tipo de institución</label>
                <select id="experiencia-tipo" name="tipo_institucion">
                    <option value="">No especificado</option>
                    <option value="publica">Pública</option>
                    <option value="privada">Privada</option>
                    <option value="otra">Otra</option>
                </select>

                <label for="experiencia-cargo">Cargo desempeñado</label>
                <input id="experiencia-cargo"
                    name="cargo" maxlength="150" required
                    placeholder="Ej. Docente de aula">

                <label for="experiencia-nivel">Nivel educativo</label>
                <input id="experiencia-nivel"
                    name="nivel_educativo" maxlength="100"
                    placeholder="Ej. Educación primaria">

                <label for="experiencia-area">Área o asignatura</label>
                <input id="experiencia-area"
                    name="area_asignatura" maxlength="150"
                    placeholder="Ej. Lenguaje y Comunicación">

                <h4>Período laboral</h4>

                <label>Fecha de ingreso</label>
                <div class="experience-date">
                    <select id="experiencia-ingreso-mes" required>
                        <option value="">Mes</option>
                    </select>
                    <select id="experiencia-ingreso-anio" required>
                        <option value="">Año</option>
                    </select>
                </div>

                <label>Fecha de culminación</label>
                <div class="experience-date">
                    <select id="experiencia-culminacion-mes">
                        <option value="">Mes</option>
                    </select>
                    <select id="experiencia-culminacion-anio">
                        <option value="">Año</option>
                    </select>
                </div>

                <label>
                    <input type="checkbox" name="actualmente_trabaja"
                        id="experiencia-actualmente">
                    Actualmente trabajo aquí
                </label>

                <label for="experiencia-funciones">Funciones y responsabilidades</label>
                <textarea id="experiencia-funciones"
                    name="funciones" maxlength="2000"
                    placeholder="Describe tus funciones y responsabilidades"></textarea>

                <p id="experiencia-feedback" aria-live="polite"></p>

                <button type="submit" id="experiencia-guardar">
                    Registrar experiencia
                </button>

                <button type="button" id="experiencia-cancelar" hidden>
                    Cancelar edición
                </button>
            </form>
        </div>

        <div class="teacher-information">
            <h3>Mi trayectoria profesional</h3>
            <div id="experiencia-lista">Cargando registros...</div>
        </div>
    `;

    const formulario = contenido.querySelector("#experiencia-form");
    const lista = contenido.querySelector("#experiencia-lista");
    const feedback = contenido.querySelector("#experiencia-feedback");
    const botonGuardar = contenido.querySelector("#experiencia-guardar");
    const botonCancelar = contenido.querySelector("#experiencia-cancelar");

    const ingresoMes = contenido.querySelector("#experiencia-ingreso-mes");
    const ingresoAnio = contenido.querySelector("#experiencia-ingreso-anio");
    const culminacionMes = contenido.querySelector("#experiencia-culminacion-mes");
    const culminacionAnio = contenido.querySelector("#experiencia-culminacion-anio");
    const actualmente = contenido.querySelector("#experiencia-actualmente");

    function llenarMeses(selector, valor = "") {
        selector.innerHTML = '<option value="">Selecciona el mes</option>';

        meses.forEach((nombre, indice) => {
            const opcion = document.createElement("option");
            opcion.value = String(indice + 1).padStart(2, "0");
            opcion.textContent = nombre;
            selector.appendChild(opcion);
        });

        selector.value = valor;
    }

    function actualizarCulminacion() {
        const deshabilitar = actualmente.checked;

        culminacionMes.disabled = deshabilitar;
        culminacionAnio.disabled = deshabilitar;

        if (deshabilitar) {
            culminacionMes.value = "";
            culminacionAnio.value = "";
        }
    }

    function obtenerFecha(mes, anio, obligatoria, etiqueta) {
        if (!mes.value && !anio.value) {
            if (obligatoria) {
                throw new Error(`Debes indicar el mes y año de ${etiqueta}.`);
            }
            return null;
        }

        if (!mes.value || !anio.value) {
            throw new Error(`Completa el mes y el año de ${etiqueta}.`);
        }

        return `${anio.value}-${mes.value}`;
    }

    function formatearFecha(fecha) {
        if (!fecha) return "";

        const partes = fecha.split("-");
        const numeroMes = Number(partes[1]);

        if (partes.length !== 2 || !numeroMes || numeroMes > 12) {
            return fecha;
        }

        return `${meses[numeroMes - 1]} de ${partes[0]}`;
    }

    function cargarFecha(fecha, mes, anio) {
        const partes = fecha ? fecha.split("-") : ["", ""];

        llenarMeses(mes, partes[1] || "");
        llenarSelectorAnios(anio, actual, 1900, partes[0] || "");
    }

    function limpiarFormulario() {
        formulario.reset();
        edicionId = null;

        cargarFecha("", ingresoMes, ingresoAnio);
        cargarFecha("", culminacionMes, culminacionAnio);

        actualizarCulminacion();

        botonGuardar.textContent = "Registrar experiencia";
        botonCancelar.hidden = true;
        feedback.textContent = "";
    }

    llenarMeses(ingresoMes);
    llenarMeses(culminacionMes);
    llenarSelectorAnios(ingresoAnio, actual, 1900);
    llenarSelectorAnios(culminacionAnio, actual, 1900);

    actualmente.addEventListener("change", actualizarCulminacion);

    async function consultarExperiencias() {
        const respuesta = await fetch("/api/docente/experiencia");
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error || "No fue posible consultar las experiencias.");
        }

        registros = resultado.experiencias || [];

        if (!registros.length) {
            lista.innerHTML = "<p>Aún no tienes experiencias profesionales registradas.</p>";
            return;
        }

        lista.innerHTML = registros.map(registro => {
            const trabaja = registro.actualmente_trabaja === true ||
                Number(registro.actualmente_trabaja) === 1;

            const tipo = {
                publica: "Pública",
                privada: "Privada",
                otra: "Otra"
            };

            return `
                <article class="teacher-information">
                    <h4>${escapar(registro.cargo)}</h4>

                    <p><strong>Institución:</strong>
                        ${escapar(registro.institucion)}</p>

                    ${registro.tipo_institucion
                        ? `<p><strong>Tipo:</strong>
                            ${escapar(tipo[registro.tipo_institucion] || registro.tipo_institucion)}</p>`
                        : ""}

                    <p><strong>Período:</strong>
                        ${escapar(formatearFecha(registro.fecha_ingreso))}
                        —
                        ${trabaja ? "Actualmente" : escapar(formatearFecha(registro.fecha_culminacion) || "Sin fecha de culminación")}
                    </p>

                    ${registro.nivel_educativo
                        ? `<p><strong>Nivel educativo:</strong> ${escapar(registro.nivel_educativo)}</p>`
                        : ""}

                    ${registro.area_asignatura
                        ? `<p><strong>Área o asignatura:</strong> ${escapar(registro.area_asignatura)}</p>`
                        : ""}

                    ${registro.funciones
                        ? `<p><strong>Funciones:</strong> ${escapar(registro.funciones)}</p>`
                        : ""}

                    <button type="button" data-editar="${registro.id}">
                        Editar
                    </button>

                    <button type="button" data-eliminar="${registro.id}">
                        Eliminar
                    </button>
                </article>
            `;
        }).join("");
    }

    formulario.addEventListener("submit", async evento => {
        evento.preventDefault();

        let fechaIngreso;
        let fechaCulminacion;

        try {
            fechaIngreso = obtenerFecha(
                ingresoMes, ingresoAnio, true, "ingreso"
            );

            fechaCulminacion = actualmente.checked
                ? null
                : obtenerFecha(
                    culminacionMes, culminacionAnio, false, "culminación"
                );

            if (fechaCulminacion && fechaCulminacion < fechaIngreso) {
                throw new Error("La fecha de culminación no puede ser anterior a la fecha de ingreso.");
            }

        } catch (error) {
            feedback.textContent = error.message;
            feedback.style.color = "red";
            return;
        }

        const datos = Object.fromEntries(
            new FormData(formulario).entries()
        );

        datos.fecha_ingreso = fechaIngreso;
        datos.fecha_culminacion = fechaCulminacion;
        datos.actualmente_trabaja = actualmente.checked;

        botonGuardar.disabled = true;

        try {
            const respuesta = await fetch(
                edicionId
                    ? `/api/docente/experiencia/${edicionId}`
                    : "/api/docente/experiencia",
                {
                    method: edicionId ? "PUT" : "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(datos)
                }
            );

            const resultado = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(resultado.error || "No fue posible guardar la experiencia.");
            }

            limpiarFormulario();
            feedback.textContent = resultado.mensaje;
            feedback.style.color = "green";

            await consultarExperiencias();

        } catch (error) {
            feedback.textContent = error.message;
            feedback.style.color = "red";

        } finally {
            botonGuardar.disabled = false;

            if (!edicionId) {
                botonGuardar.textContent = "Registrar experiencia";
            }
        }
    });

    botonCancelar.addEventListener("click", limpiarFormulario);

    lista.addEventListener("click", async evento => {
        const editar = evento.target.closest("[data-editar]");
        const eliminar = evento.target.closest("[data-eliminar]");

        if (editar) {
            const registro = registros.find(
                item => String(item.id) === editar.dataset.editar
            );

            if (!registro) return;

            edicionId = registro.id;

            formulario.elements.institucion.value = registro.institucion || "";
            formulario.elements.tipo_institucion.value = registro.tipo_institucion || "";
            formulario.elements.cargo.value = registro.cargo || "";
            formulario.elements.nivel_educativo.value = registro.nivel_educativo || "";
            formulario.elements.area_asignatura.value = registro.area_asignatura || "";
            formulario.elements.funciones.value = registro.funciones || "";

            cargarFecha(registro.fecha_ingreso, ingresoMes, ingresoAnio);
            cargarFecha(registro.fecha_culminacion, culminacionMes, culminacionAnio);

            actualmente.checked = registro.actualmente_trabaja === true ||
                Number(registro.actualmente_trabaja) === 1;

            actualizarCulminacion();

            botonGuardar.textContent = "Guardar cambios";
            botonCancelar.hidden = false;
            feedback.textContent = "Editando experiencia profesional.";

            contenido.scrollIntoView({
                behavior: "smooth",
                block: "start"
            });

            return;
        }

        if (eliminar) {
            const id = eliminar.dataset.eliminar;

            if (!(await ecConfirm("Eliminar experiencia", "¿Deseas eliminar esta experiencia profesional?", "Eliminar"))) return;

            try {
                const respuesta = await fetch(
                    `/api/docente/experiencia/${id}`,
                    { method: "DELETE" }
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(resultado.error || "No fue posible eliminar el registro.");
                }

                if (String(edicionId) === String(id)) {
                    limpiarFormulario();
                }

                feedback.textContent = resultado.mensaje;
                feedback.style.color = "green";

                await consultarExperiencias();

            } catch (error) {
                feedback.textContent = error.message;
                feedback.style.color = "red";
            }
        }
    });

    try {
        await consultarExperiencias();
    } catch (error) {
        lista.textContent = error.message;
    }
}


async function mostrarDocumentos(contenido) {
    const categorias = {
        academicos: "Documentos académicos",
        formacion: "Formación",
        experiencia: "Experiencia profesional",
        identificacion: "Identificación",
        laborales: "Documentos laborales",
        reconocimientos: "Reconocimientos",
        certificaciones: "Certificaciones",
        complementarios: "Complementarios"
    };

    const tiposCopia = {
        original: "Original",
        copia_simple: "Copia simple",
        legalizada: "Legalizada",
        apostillada: "Apostillada"
    };

    contenido.insertAdjacentHTML("beforeend", `
        <section class="teacher-information">
            <h3 id="documentos-titulo-formulario">Registrar documento</h3>

            <form id="formulario-documento" enctype="multipart/form-data">
                <label for="documento-categoria">Categoría</label>
                <select id="documento-categoria" name="categoria" required>
                    <option value="">Selecciona una categoría</option>
                    ${Object.entries(categorias).map(([valor, texto]) =>
                        `<option value="${valor}">${texto}</option>`
                    ).join("")}
                </select>

                <label for="documento-tipo">Tipo de documento</label>
                <input id="documento-tipo" name="tipo_documento"
                    maxlength="100" required>

                <label for="documento-nombre">Nombre del documento</label>
                <input id="documento-nombre" name="nombre_documento"
                    maxlength="200" required>

                <label for="documento-entidad">Entidad emisora</label>
                <input id="documento-entidad" name="entidad_emisora"
                    maxlength="200">

                <label for="documento-numero">Número de documento</label>
                <input id="documento-numero" name="numero_documento"
                    maxlength="100">

                <label for="documento-emision">Fecha de emisión</label>
                <input id="documento-emision" name="fecha_emision" type="date" min="1900-01-01" max="${ecHoyVe()}">

                <label for="documento-vencimiento">Fecha de vencimiento</label>
                <input id="documento-vencimiento" name="fecha_vencimiento" type="date">

                <label for="documento-copia">Tipo de copia</label>
                <select id="documento-copia" name="tipo_copia">
                    <option value="">No especificado</option>
                    ${Object.entries(tiposCopia).map(([valor, texto]) =>
                        `<option value="${valor}">${texto}</option>`
                    ).join("")}
                </select>

                <label for="documento-archivo">Archivo (PDF, JPG o PNG; máximo 10 MB)</label>
                <input id="documento-archivo" name="archivo"
                    type="file" accept=".pdf,.jpg,.jpeg,.png" required>

                <label for="documento-observaciones">Observaciones</label>
                <textarea id="documento-observaciones"
                    name="observaciones" maxlength="2000" rows="3"></textarea>

                <button type="submit" id="documento-guardar">
                    Registrar documento
                </button>
                <button type="button" id="documento-cancelar" hidden>
                    Cancelar edición
                </button>

                <p id="documento-feedback" role="status" aria-live="polite"></p>
            </form>
        </section>

        <section class="teacher-information">
            <h3>Mis documentos</h3>
            <p id="documentos-total">Consultando documentos...</p>
            <div id="lista-documentos"></div>
        </section>
    `);

    const formulario = contenido.querySelector("#formulario-documento");
    const lista = contenido.querySelector("#lista-documentos");
    const feedback = contenido.querySelector("#documento-feedback");
    const botonGuardar = contenido.querySelector("#documento-guardar");
    const botonCancelar = contenido.querySelector("#documento-cancelar");
    const tituloFormulario = contenido.querySelector("#documentos-titulo-formulario");
    const total = contenido.querySelector("#documentos-total");

    let registros = [];
    let edicionId = null;

    function informar(mensaje, error = false) {
        feedback.textContent = mensaje;
        feedback.style.color = error ? "red" : "green";
    }

    function limpiarFormulario() {
        formulario.reset();
        edicionId = null;
        formulario.elements.archivo.required = true;
        formulario.elements.archivo.disabled = false;
        botonGuardar.textContent = "Registrar documento";
        botonCancelar.hidden = true;
        tituloFormulario.textContent = "Registrar documento";
    }

    function formatearFecha(fecha) {
        if (!fecha) return "No especificada";
        const partes = fecha.split("-");
        if (partes.length !== 3) return fecha;
        return `${partes[2]}/${partes[1]}/${partes[0]}`;
    }

    function consultarVigencia(fecha) {
        if (!fecha) return "Sin fecha de vencimiento";

        const hoy = new Date();
        const hoyLocal = new Date(
            hoy.getFullYear(), hoy.getMonth(), hoy.getDate()
        );

        const partes = fecha.split("-").map(Number);
        const vencimiento = new Date(
            partes[0], partes[1] - 1, partes[2]
        );

        return vencimiento < hoyLocal ? "Vencido" : "Vigente";
    }

    async function consultarDocumentos() {
        const respuesta = await fetch("/api/docente/documentos");
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error || "No fue posible consultar los documentos.");
        }

        registros = resultado.documentos || [];
        total.textContent = `Documentos registrados: ${resultado.total ?? registros.length}`;

        if (!registros.length) {
            lista.innerHTML = "<p>Aún no tienes documentos registrados.</p>";
            return;
        }

        lista.innerHTML = registros.map(registro => `
            <article class="teacher-information">
                <h4>${escapar(registro.nombre_documento)}</h4>
                <p><strong>Categoría:</strong>
                    ${escapar(categorias[registro.categoria] || registro.categoria)}</p>
                <p><strong>Tipo:</strong> ${escapar(registro.tipo_documento)}</p>

                ${registro.entidad_emisora
                    ? `<p><strong>Entidad emisora:</strong> ${escapar(registro.entidad_emisora)}</p>`
                    : ""}

                ${registro.numero_documento
                    ? `<p><strong>Número:</strong> ${escapar(registro.numero_documento)}</p>`
                    : ""}

                <p><strong>Emisión:</strong>
                    ${escapar(formatearFecha(registro.fecha_emision))}</p>
                <p><strong>Vencimiento:</strong>
                    ${escapar(formatearFecha(registro.fecha_vencimiento))}</p>
                <p><strong>Vigencia:</strong>
                    ${escapar(consultarVigencia(registro.fecha_vencimiento))}</p>
                <p><strong>Estado:</strong>
                    ${registro.estado === "archivado" ? "Archivado" : "Activo"}</p>
                <p><strong>Archivo:</strong> ${escapar(registro.nombre_archivo)}</p>

                ${registro.tipo_copia
                    ? `<p><strong>Tipo de copia:</strong> ${escapar(tiposCopia[registro.tipo_copia] || registro.tipo_copia)}</p>`
                    : ""}

                ${registro.observaciones
                    ? `<p><strong>Observaciones:</strong> ${escapar(registro.observaciones)}</p>`
                    : ""}

                <button type="button"
                    data-documento-descargar="${registro.id}">
                    Descargar
                </button>

                <button type="button" data-documento-editar="${registro.id}">
                    Editar datos
                </button>

                <button type="button"
                    data-documento-estado="${registro.id}"
                    data-estado-nuevo="${registro.estado === "archivado" ? "activo" : "archivado"}">
                    ${registro.estado === "archivado" ? "Restaurar" : "Archivar"}
                </button>

                <button type="button"
                    data-documento-eliminar="${registro.id}">
                    Eliminar documento
                </button>

                <button type="button"
                    data-documento-historial="${registro.id}">
                    Ver historial de versiones
                </button>

                <div
                    data-documento-historial-contenido="${registro.id}"
                    hidden
                ></div>

                <details class="documento-sustitucion">
                    <summary>Sustituir archivo</summary>

                    <form data-documento-sustituir="${registro.id}">
                        <label>
                            Nuevo archivo (PDF, JPG o PNG)
                            <input
                                type="file"
                                name="archivo"
                                accept=".pdf,.jpg,.jpeg,.png"
                                required
                            >
                        </label>

                        <label>
                            Motivo de sustitución (opcional)
                            <textarea
                                name="motivo_sustitucion"
                                maxlength="500"
                                rows="3"
                                placeholder="Indica por qué se sustituye el archivo."
                            ></textarea>
                        </label>

                        <button type="submit">
                            Confirmar sustitución
                        </button>
                    </form>
                </details>
            </article>
        `).join("");
    }

    formulario.addEventListener("submit", async evento => {
        evento.preventDefault();

        const archivo = formulario.elements.archivo.files[0];

        if (!edicionId) {
            if (!archivo) {
                informar("Debes seleccionar un archivo.", true);
                return;
            }

            if (archivo.size <= 0 || archivo.size > 10 * 1024 * 1024) {
                informar("El archivo debe tener contenido y no superar 10 MB.", true);
                return;
            }

            const extension = archivo.name.split(".").pop().toLowerCase();

            if (!["pdf", "jpg", "jpeg", "png"].includes(extension)) {
                informar("El formato debe ser PDF, JPG o PNG.", true);
                return;
            }
        }

        const fechaEmision = formulario.elements.fecha_emision.value;
        const fechaVencimiento = formulario.elements.fecha_vencimiento.value;

        if (fechaEmision && fechaVencimiento &&
            fechaVencimiento < fechaEmision) {
            informar("La fecha de vencimiento no puede ser anterior a la emisión.", true);
            return;
        }

        botonGuardar.disabled = true;

        try {
            let respuesta;

            if (edicionId) {
                const datos = Object.fromEntries(
                    new FormData(formulario).entries()
                );

                delete datos.archivo;

                respuesta = await fetch(
                    `/api/docente/documentos/${edicionId}`,
                    {
                        method: "PUT",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify(datos)
                    }
                );
            } else {
                respuesta = await fetch("/api/docente/documentos", {
                    method: "POST",
                    body: new FormData(formulario)
                });
            }

            const resultado = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(resultado.error || "No fue posible guardar el documento.");
            }

            limpiarFormulario();
            informar(resultado.mensaje || "Documento guardado correctamente.");
            await consultarDocumentos();

        } catch (error) {
            informar(error.message, true);
        } finally {
            botonGuardar.disabled = false;
        }
    });

    botonCancelar.addEventListener("click", () => {
        limpiarFormulario();
        informar("Edición cancelada.");
    });

    lista.addEventListener("submit", async evento => {
        const formularioSustitucion = evento.target.closest(
            "form[data-documento-sustituir]"
        );

        if (!formularioSustitucion) return;

        evento.preventDefault();

        const documentoId = formularioSustitucion.dataset.documentoSustituir;
        const archivo = formularioSustitucion.elements.archivo.files[0];
        const boton = formularioSustitucion.querySelector(
            'button[type="submit"]'
        );

        if (!archivo) {
            informar("Debes seleccionar el nuevo archivo.", true);
            return;
        }

        if (archivo.size <= 0 || archivo.size > 10 * 1024 * 1024) {
            informar("El archivo debe tener contenido y no superar 10 MB.", true);
            return;
        }

        const extension = archivo.name.split(".").pop().toLowerCase();

        if (!["pdf", "jpg", "jpeg", "png"].includes(extension)) {
            informar("El formato debe ser PDF, JPG o PNG.", true);
            return;
        }

        boton.disabled = true;

        try {
            const respuesta = await fetch(
                `/api/docente/documentos/${documentoId}/sustituir`,
                {
                    method: "POST",
                    body: new FormData(formularioSustitucion)
                }
            );

            const resultado = await respuesta.json();

            if (!respuesta.ok) {
                throw new Error(
                    resultado.error || "No fue posible sustituir el documento."
                );
            }

            informar(
                resultado.mensaje || "Documento sustituido correctamente."
            );

            await consultarDocumentos();

        } catch (error) {
            informar(error.message, true);
            boton.disabled = false;
        }
    });

    lista.addEventListener("click", async evento => {
        const botonEstado = evento.target.closest(
            "[data-documento-estado]"
        );

        if (botonEstado) {
            const id = botonEstado.dataset.documentoEstado;
            const nuevoEstado = botonEstado.dataset.estadoNuevo;

            const accion = nuevoEstado === "archivado"
                ? "archivar"
                : "restaurar";

            if (!(await ecConfirm("Cambiar estado del documento", `¿Deseas ${accion} este documento?`, "Confirmar"))) {
                return;
            }

            botonEstado.disabled = true;

            try {
                const respuesta = await fetch(
                    `/api/docente/documentos/${id}/estado`,
                    {
                        method: "PATCH",
                        headers: {
                            "Content-Type": "application/json"
                        },
                        body: JSON.stringify({
                            estado: nuevoEstado
                        })
                    }
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(
                        resultado.error || "No fue posible cambiar el estado."
                    );
                }

                informar(
                    resultado.mensaje || "Estado actualizado correctamente."
                );

                await consultarDocumentos();

            } catch (error) {
                informar(error.message, true);
                botonEstado.disabled = false;
            }

            return;
        }

        const botonEliminar = evento.target.closest(
            "[data-documento-eliminar]"
        );

        if (botonEliminar) {
            const id = botonEliminar.dataset.documentoEliminar;

            const confirmar = await ecConfirm(
                "Eliminar documento",
                "¿Eliminar definitivamente este documento? También se eliminarán todas sus versiones históricas y sus archivos. Esta acción no se puede deshacer.",
                "Eliminar"
            );

            if (!confirmar) return;

            botonEliminar.disabled = true;

            try {
                const respuesta = await fetch(
                    `/api/docente/documentos/${id}`,
                    { method: "DELETE" }
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(
                        resultado.error || "No fue posible eliminar el documento."
                    );
                }

                informar(
                    resultado.mensaje || "Documento y versiones eliminados correctamente."
                );

                await consultarDocumentos();

            } catch (error) {
                informar(error.message, true);
                botonEliminar.disabled = false;
            }

            return;
        }

        const botonEliminarVersion = evento.target.closest(
            "[data-documento-version-eliminar]"
        );

        if (botonEliminarVersion) {
            const documentoId =
                botonEliminarVersion.dataset.documentoVersionEliminar;

            const versionId = botonEliminarVersion.dataset.versionId;

            const confirmar = await ecConfirm(
                "Eliminar versión histórica",
                "¿Eliminar definitivamente esta versión histórica? Las demás versiones y el documento vigente se conservarán. Esta acción no se puede deshacer.",
                "Eliminar"
            );

            if (!confirmar) return;

            botonEliminarVersion.disabled = true;

            try {
                const respuesta = await fetch(
                    `/api/docente/documentos/${documentoId}/versiones/${versionId}`,
                    { method: "DELETE" }
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(
                        resultado.error || "No fue posible eliminar esta versión."
                    );
                }

                const seccion = botonEliminarVersion.closest(
                    ".documento-version"
                );

                const contenedor = seccion?.parentElement;

                seccion?.remove();

                if (
                    contenedor &&
                    !contenedor.querySelector(".documento-version")
                ) {
                    contenedor.textContent =
                        "Este documento todavía no tiene versiones anteriores.";
                }

                informar(
                    resultado.mensaje || "Versión histórica eliminada correctamente."
                );

            } catch (error) {
                informar(error.message, true);
                botonEliminarVersion.disabled = false;
            }

            return;
        }

        const botonVersion = evento.target.closest(
            "[data-documento-version-descargar]"
        );

        if (botonVersion) {
            const documentoId = botonVersion.dataset.documentoVersionDescargar;
            const versionId = botonVersion.dataset.versionId;

            ecDescargarArchivo(
                `/api/docente/documentos/${documentoId}/versiones/${versionId}/descargar`,
                `documento_${documentoId}_v${versionId}`
            );

            return;
        }

        const botonHistorial = evento.target.closest(
            "[data-documento-historial]"
        );

        if (botonHistorial) {
            const documentoId = botonHistorial.dataset.documentoHistorial;
            const articulo = botonHistorial.closest("article");
            const contenedor = articulo?.querySelector(
                "[data-documento-historial-contenido]"
            );

            if (!contenedor) return;

            if (!contenedor.hidden) {
                contenedor.hidden = true;
                botonHistorial.textContent = "Ver historial de versiones";
                return;
            }

            contenedor.hidden = false;
            contenedor.textContent = "Consultando historial...";
            botonHistorial.disabled = true;

            try {
                const respuesta = await fetch(
                    `/api/docente/documentos/${documentoId}/versiones`
                );

                const resultado = await respuesta.json();

                if (!respuesta.ok) {
                    throw new Error(
                        resultado.error || "No fue posible consultar el historial."
                    );
                }

                const versiones = resultado.versiones || [];

                if (versiones.length === 0) {
                    contenedor.innerHTML =
                        "<p>Este documento todavía no tiene versiones anteriores.</p>";
                } else {
                    contenedor.innerHTML = versiones.map(version => `
                        <section class="documento-version">
                            <h4>Versión ${escapar(version.version_number)}</h4>

                            <p>
                                <strong>Documento:</strong>
                                ${escapar(version.nombre_documento || "No disponible")}
                            </p>

                            <p>
                                <strong>Archivo:</strong>
                                ${escapar(version.nombre_archivo || "No disponible")}
                            </p>

                            <p>
                                <strong>Fecha de sustitución:</strong>
                                ${escapar(version.reemplazado_en || "No disponible")}
                            </p>

                            <p>
                                <strong>Motivo:</strong>
                                ${escapar(version.motivo_sustitucion || "No indicado")}
                            </p>

                            <button
                                type="button"
                                data-documento-version-descargar="${documentoId}"
                                data-version-id="${escapar(version.id)}"
                            >
                                Descargar esta versión
                            </button>
                                <button
                                    type="button"
                                    data-documento-version-eliminar="${documentoId}"
                                    data-version-id="${escapar(version.id)}"
                                >
                                    Eliminar esta versión
                                </button>
                        </section>
                    `).join("");
                }

                botonHistorial.textContent = "Ocultar historial";

            } catch (error) {
                contenedor.textContent = error.message;
            } finally {
                botonHistorial.disabled = false;
            }

            return;
        }

        const botonDescargar = evento.target.closest(
            "[data-documento-descargar]"
        );

        if (botonDescargar) {
            const id = botonDescargar.dataset.documentoDescargar;

            ecDescargarArchivo(
                `/api/docente/documentos/${id}/descargar`,
                `documento_${id}`
            );

            return;
        }

        const boton = evento.target.closest("[data-documento-editar]");
        if (!boton) return;

        const registro = registros.find(
            item => String(item.id) === boton.dataset.documentoEditar
        );

        if (!registro) return;

        edicionId = registro.id;

        for (const campo of [
            "categoria",
            "tipo_documento",
            "nombre_documento",
            "entidad_emisora",
            "numero_documento",
            "fecha_emision",
            "fecha_vencimiento",
            "tipo_copia",
            "observaciones"
        ]) {
            formulario.elements[campo].value = registro[campo] || "";
        }

        formulario.elements.archivo.value = "";
        formulario.elements.archivo.required = false;
        formulario.elements.archivo.disabled = true;

        tituloFormulario.textContent = "Editar documento";
        botonGuardar.textContent = "Guardar cambios";
        botonCancelar.hidden = false;

        informar("Editando los datos. El archivo original se conserva.");

        formulario.scrollIntoView({
            behavior: "smooth",
            block: "start"
        });
    });

    try {
        await consultarDocumentos();
    } catch (error) {
        lista.textContent = error.message;
        total.textContent = "No fue posible cargar el listado.";
    }
}


function mostrarDocentes() {
    notice.innerHTML = `
        <div class="teacher-module">
            <div class="teacher-heading">
                <div>
                    <span class="teacher-eyebrow">EXPEDIENTE PROFESIONAL</span>
                    <h2>Gestión docente</h2>
                    <p>Un expediente personal y profesional para acompañar toda tu trayectoria docente.</p>
                </div>
                <span class="teacher-avatar">👨‍🏫</span>
            </div>

<div class="teacher-profile-summary">
                <strong>Mi expediente docente</strong>
                <p>La información de tu cuenta se vinculará aquí.</p>
                <span class="teacher-status">Expediente en preparación</span>
            </div>

            <div class="teacher-section-heading">
                <h3>Secciones del expediente</h3>
                <p>Selecciona una sección para consultar y completar su información.</p>
            </div>

            <nav class="teacher-tabs" aria-label="Secciones del expediente docente">
                ${seccionesDocente.map(seccion => `
                    <button
                        type="button"
                        class="teacher-tab"
                        data-teacher-tab="${seccion.id}"
                        aria-pressed="false">
                        <span>${seccion.icono}</span>
                        ${seccion.nombre}
</button>
                `).join("")}
            </nav>

            <div class="teacher-content" id="teacher-content" aria-live="polite"></div>
        </div>
    `;

    const contenido = document.getElementById("teacher-content");
    const pestañas = notice.querySelectorAll(".teacher-tab");


async function abrirSeccion(id) {
    const seccion = seccionesDocente.find(item => item.id === id);

    if (!seccion) return;

    pestañas.forEach(pestana => {
        const activa = pestana.dataset.teacherTab === id;
        pestana.classList.toggle("active", activa);
        pestana.setAttribute("aria-pressed", String(activa));
    });

    contenido.innerHTML = `
        <div class="teacher-content-heading">
            <span class="teacher-content-icon">${seccion.icono}</span>
            <div>
                <h3>${seccion.nombre}</h3>
                <p>${seccion.descripcion}</p>
            </div>
        </div>
        <div class="teacher-information">
            <p>${seccion.detalle}</p>
            <span>Cargando información...</span>
        </div>
    `;

    if (id === "formacion") {
        await mostrarFormacion(contenido);
        return;
    }

    if (id === "competencias") {
        await mostrarCompetencias(contenido);
        return;
    }

    if (id === "experiencia") {
        await mostrarExperiencia(contenido);
        return;
    }

    if (id === "documentos") {
        await mostrarDocumentos(contenido);
        return;
    }

    if (id === "disponibilidad" && typeof window.ecRenderDisponibilidadDocente === "function") {
        await window.ecRenderDisponibilidadDocente(contenido);
        return;
    }

    if (id === "asignaciones" && typeof window.ecRenderAsignacionesDocente === "function") {
        await window.ecRenderAsignacionesDocente(contenido);
        return;
    }

    if (id === "historial" && typeof window.ecRenderHistorialDocente === "function") {
        await window.ecRenderHistorialDocente(contenido);
        return;
    }

    if (id !== "personal") {
        contenido.querySelector(".teacher-information span").textContent =
            "Esta sección está preparada para su desarrollo.";
        return;
    }

    try {
        const respuesta = await fetch("/api/docente/perfil");
        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            throw new Error(resultado.error || "No fue posible consultar el expediente.");
        }

        const perfil = resultado.perfil;

        contenido.innerHTML = `
            <div class="teacher-content-heading">
                <span class="teacher-content-icon">👤</span>
                <div>
                    <h3>Datos personales</h3>
                    <p>Información personal y de contacto del docente.</p>
                </div>
            </div>

            <form id="personal-form" class="institution-form">

                <h4>Identificación</h4>

                <label>Cédula de identidad</label>
                <input type="text"
                    value="${escapar(perfil.cedula)}"
                    readonly>

                <label>Correo electrónico</label>
                <input type="email"
                    value="${escapar(perfil.email)}"
                    readonly>

                <h4>Datos personales</h4>

                <label for="perfil-nombres">Nombres *</label>
                <input type="text" id="perfil-nombres"
                    name="nombres" maxlength="100" required
                    value="${escapar(perfil.nombres)}">

                <label for="perfil-apellidos">Apellidos *</label>
                <input type="text" id="perfil-apellidos"
                    name="apellidos" maxlength="100" required
                    value="${escapar(perfil.apellidos)}">

                <label for="perfil-fecha">Fecha de nacimiento</label>
                <input type="date" id="perfil-fecha"
                    name="fecha_nacimiento"
                    min="1900-01-01"
                    max="${ecHoyVe()}"
                    value="${escapar(perfil.fecha_nacimiento)}">

                <label for="perfil-nacionalidad">Nacionalidad</label>
                <input type="text" id="perfil-nacionalidad"
                    name="nacionalidad" maxlength="60"
                    value="${escapar(perfil.nacionalidad)}">

                <label for="perfil-sexo">Sexo</label>
                <input type="text" id="perfil-sexo"
                    name="sexo" maxlength="30"
                    value="${escapar(perfil.sexo)}">

                <h4>Contacto</h4>

                <label>Teléfono principal</label>
                ${crearSelectorTelefono(
                    "perfil-telefono",
                    "telefono_principal",
                    perfil.telefono_principal
                )}

                <label>Teléfono secundario</label>
                ${crearSelectorTelefono(
                    "perfil-telefono2",
                    "telefono_secundario",
                    perfil.telefono_secundario
                )}

                <label for="perfil-direccion">Dirección de habitación</label>
                <textarea id="perfil-direccion"
                    name="direccion" maxlength="250">${escapar(perfil.direccion)}</textarea>

                <h4>Ubicación</h4>

                ${crearSelectorUbicacion("perfil")}

                <div id="personal-feedback" role="status"></div>

                <button type="submit" id="guardar-personal">
                    Guardar datos personales
                </button>
            </form>
        `;

        await inicializarSelectorUbicacion("perfil", {
            estado: perfil.estado,
            municipio: perfil.municipio,
            parroquia: perfil.parroquia
        });

        await Promise.all([
            inicializarSelectorTelefono(
                "perfil-telefono",
                perfil.telefono_principal
            ),
            inicializarSelectorTelefono(
                "perfil-telefono2",
                perfil.telefono_secundario
            )
        ]);

        const formulario = document.getElementById("personal-form");
        const feedback = document.getElementById("personal-feedback");
        const boton = document.getElementById("guardar-personal");

        formulario.addEventListener("submit", async (evento) => {
            evento.preventDefault();

            boton.disabled = true;
            boton.textContent = "Guardando...";
            feedback.textContent = "";

            try {
                const datos = Object.fromEntries(
                    new FormData(formulario).entries()
                );

                const guardado = await fetch("/api/docente/perfil", {
                    method: "PUT",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(datos)
                });

                const resultadoGuardado = await guardado.json();

                if (!guardado.ok) {
                    throw new Error(
                        resultadoGuardado.error || "No fue posible guardar los datos."
                    );
                }

                feedback.textContent = resultadoGuardado.mensaje;
                feedback.style.color = "green";

            } catch (error) {
                feedback.textContent = error.message;
                feedback.style.color = "red";

            } finally {
                boton.disabled = false;
                boton.textContent = "Guardar datos personales";
            }
        });

    } catch (error) {
        contenido.innerHTML = `
            <div class="teacher-information">
                <p>${escapar(error.message)}</p>
                <span>No se pudo cargar el expediente personal.</span>
            </div>
        `;
    }
}


    pestañas.forEach(pestana => {
        pestana.addEventListener("click", () => {
            abrirSeccion(pestana.dataset.teacherTab);
        });
    });

    abrirSeccion("personal");
}
document.querySelectorAll(".module-card").forEach((card) => {
    card.addEventListener("click", () => {
        const modulo = modules[card.dataset.module];

        if (!modulo) return;

        if (card.dataset.module === "institucion") {
            mostrarInstitucion();
        } else if (card.dataset.module === "docentes") {
            mostrarDocentes();
        } else {
            mostrarMensaje(modulo.title, modulo.message);
        }

        notice.scrollIntoView({
            behavior: "smooth",
            block: "nearest"
        });
    });
});

// =====================================
// AUTENTICACIÓN Y CONTROL DE ACCESO
// =====================================

const panelAcceso = document.getElementById("auth-panel");
const panelPrincipal = document.getElementById("app-shell");
const formularioLogin = document.getElementById("login-form");
const feedbackLogin = document.getElementById("login-feedback");
const botonLogin = document.getElementById("login-button");

function mostrarPanelPrincipal(usuario = null, csrfToken = null, authToken = null) {
    if (csrfToken) {
        EC.csrfToken = csrfToken;
    }
    if (authToken) {
        ecGuardarAuthToken(authToken);
    }
    panelAcceso.hidden = true;
    panelPrincipal.hidden = false;
    if (controlesSesion) controlesSesion.hidden = false;

    if (usuario) {
        EC.user = usuario;
        const nombreCompleto = `${usuario.nombres || ""} ${usuario.apellidos || ""}`.trim();
        if (nombreSesion) nombreSesion.textContent = nombreCompleto;
        const sbName = document.getElementById("sidebar-user-name");
        const sbRole = document.getElementById("sidebar-user-role");
        const sbAvatar = document.getElementById("sidebar-avatar");
        if (sbName) sbName.textContent = nombreCompleto || "Usuario";
        if (sbAvatar) sbAvatar.textContent = ecInicialesUsuario(usuario);
        if (sbRole) {
            const roles = usuario.roles_plataforma || [];
            sbRole.textContent = roles.length ? roles.join(" · ") : "Docente";
        }
    }

    ecActualizarEstadoRed();
    ecRecargarInstituciones().then(() => {
        ecNavegar("inicio");
        ecRefrescarNotificaciones(true);
    });
}

function mostrarPanelAcceso() {
    EC.user = null;
    EC.csrfToken = "";
    ecGuardarAuthToken("");
    panelPrincipal.hidden = true;
    panelAcceso.hidden = false;
    if (controlesSesion) controlesSesion.hidden = true;
    if (nombreSesion) nombreSesion.textContent = "";
    comprobarEstadoSetup();
}

async function comprobarEstadoSetup() {
    const cta = document.getElementById("setup-cta-box");
    try {
        const res = await fetch(ecApiUrl("/api/setup/estado"), {
            credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin"
        });
        if (!res.ok) return;
        const data = await res.json();
        const requerido = !!data.setup_requerido;
        if (cta) cta.hidden = !requerido;
        document.querySelectorAll(".setup-code-wrap").forEach((el) => {
            el.hidden = !data.requiere_codigo;
            const inp = el.querySelector("input");
            if (inp) inp.required = !!data.requiere_codigo;
        });
    } catch (_) {
        if (cta) cta.hidden = true;
    }
}

async function comprobarSesion() {
    try {
        const respuesta = await fetch(ecApiUrl("/api/sesion"), {
            method: "GET",
            credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin"
        });

        const resultado = await respuesta.json();

        if (respuesta.ok && resultado.autenticado) {
            mostrarPanelPrincipal(resultado.usuario, resultado.csrf_token);
        } else {
            mostrarPanelAcceso();
        }

    } catch (error) {
        mostrarPanelAcceso();
        feedbackLogin.textContent =
            "No se pudo comprobar la sesión. Verifica la conexión con el servidor.";
        feedbackLogin.style.color = "red";
    }
}

formularioLogin.addEventListener("submit", async (evento) => {
    evento.preventDefault();

    botonLogin.disabled = true;
    botonLogin.textContent = "Verificando...";
    feedbackLogin.textContent = "";

    try {
        const datos = {
            identificador: document.getElementById("login-identificador").value.trim(),
            password: document.getElementById("login-password").value,
            origen_cliente: ecEsNativoCrossOrigin() ? "apk_nativo" : "web"
        };

        const respuesta = await fetch(ecApiUrl("/api/login"), {
            method: "POST",
            credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(datos)
        });

        const resultado = await respuesta.json();

        if (!respuesta.ok) {
            if (resultado.code === "SETUP_REQUERIDO") {
                comprobarEstadoSetup();
                const cta = document.getElementById("setup-cta-box");
                if (cta) cta.hidden = false;
            }
            throw new Error(
                resultado.error || "No fue posible iniciar sesión."
            );
        }

        formularioLogin.reset();
        mostrarPanelPrincipal(resultado.usuario, resultado.csrf_token, resultado.auth_token);

    } catch (error) {
        feedbackLogin.textContent = error.message;
        feedbackLogin.style.color = "red";

    } finally {
        botonLogin.disabled = false;
        botonLogin.textContent = "Iniciar sesión →";
    }
});

// Alternar vistas Login / Registro / Recuperación / Configuración inicial fundador
const viewLogin = document.getElementById("view-login");
const viewRegister = document.getElementById("view-register");
const viewReset = document.getElementById("view-reset");
const viewSetup = document.getElementById("view-setup");

function mostrarVistaAuth(cual) {
    if (!viewLogin || !viewRegister || !viewReset) return;
    viewLogin.hidden = cual !== "login";
    viewRegister.hidden = cual !== "register";
    viewReset.hidden = cual !== "reset";
    if (viewSetup) viewSetup.hidden = cual !== "setup";
}

document.getElementById("btn-show-register")?.addEventListener("click", () => mostrarVistaAuth("register"));
document.getElementById("btn-show-reset")?.addEventListener("click", () => mostrarVistaAuth("reset"));
document.getElementById("btn-show-setup")?.addEventListener("click", () => mostrarVistaAuth("setup"));
document.getElementById("btn-back-login-1")?.addEventListener("click", () => mostrarVistaAuth("login"));
document.getElementById("btn-back-login-2")?.addEventListener("click", () => mostrarVistaAuth("login"));
document.getElementById("btn-back-login-3")?.addEventListener("click", () => mostrarVistaAuth("login"));

// Tabs dentro de Configuración inicial (activar cuenta pendiente vs crear desde cero)
const tabSetupAct = document.getElementById("tab-setup-activar");
const tabSetupCrear = document.getElementById("tab-setup-crear");
const formSetupAct = document.getElementById("setup-activar-form");
const formSetupCrear = document.getElementById("setup-crear-form");

function mostrarTabSetup(cual) {
    const activar = cual === "activar";
    if (tabSetupAct) tabSetupAct.classList.toggle("active", activar);
    if (tabSetupCrear) tabSetupCrear.classList.toggle("active", !activar);
    if (formSetupAct) formSetupAct.hidden = !activar;
    if (formSetupCrear) formSetupCrear.hidden = activar;
}
tabSetupAct?.addEventListener("click", () => mostrarTabSetup("activar"));
tabSetupCrear?.addEventListener("click", () => mostrarTabSetup("crear"));

async function enviarSetupPropietario(modo, form) {
    const fb = document.getElementById("setup-feedback");
    if (fb) fb.textContent = "";
    try {
        const datos = Object.fromEntries(new FormData(form).entries());
        datos.modo = modo;
        const res = await ecFetch("/api/setup/propietario", { method: "POST", body: datos });
        form.reset();
        mostrarVistaAuth("login");
        const cta = document.getElementById("setup-cta-box");
        if (cta) cta.hidden = true;
        mostrarPanelPrincipal(res.usuario, res.csrf_token, res.auth_token);
        ecToast(res.mensaje, "ok");
    } catch (err) {
        if (fb) {
            fb.textContent = err.message;
            fb.style.color = "red";
        }
    }
}

formSetupAct?.addEventListener("submit", (e) => {
    e.preventDefault();
    enviarSetupPropietario("activar_existente", e.target);
});
formSetupCrear?.addEventListener("submit", (e) => {
    e.preventDefault();
    enviarSetupPropietario("crear", e.target);
});

// Mostrar / ocultar contraseña en login, registro y configuración inicial
document.getElementById("toggle-login-pwd")?.addEventListener("click", (e) => {
    const inp = document.getElementById("login-password");
    if (!inp) return;
    const oculta = inp.type === "password";
    inp.type = oculta ? "text" : "password";
    e.currentTarget.textContent = oculta ? "Ocultar" : "Ver";
});

document.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-toggle-pwd]");
    if (!btn) return;
    const inp = document.getElementById(btn.dataset.togglePwd);
    if (!inp) return;
    const oculta = inp.type === "password";
    inp.type = oculta ? "text" : "password";
    btn.textContent = oculta ? "Ocultar" : "Ver";
});

// Formulario de registro docente
document.getElementById("register-form")?.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const fb = document.getElementById("register-feedback");
    fb.textContent = "";
    try {
        const datos = Object.fromEntries(new FormData(evento.target).entries());
        const res = await ecFetch("/api/registro", { method: "POST", body: datos });
        fb.textContent = res.mensaje;
        fb.style.color = "green";
        evento.target.reset();
    } catch (err) {
        fb.textContent = err.message;
        fb.style.color = "red";
    }
});

// Formulario de restablecimiento de contraseña con código temporal
document.getElementById("reset-form")?.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const fb = document.getElementById("reset-feedback");
    fb.textContent = "";
    try {
        const datos = Object.fromEntries(new FormData(evento.target).entries());
        const res = await ecFetch("/api/restablecer-clave", { method: "POST", body: datos });
        fb.textContent = res.mensaje;
        fb.style.color = "green";
        evento.target.reset();
    } catch (err) {
        fb.textContent = err.message;
        fb.style.color = "red";
    }
});

// Enlaces del sidebar y barra inferior móvil
document.querySelectorAll("[data-nav]").forEach((btn) => {
    btn.addEventListener("click", () => ecNavegar(btn.dataset.nav));
});

// Drawer móvil
const sidebarEl = document.getElementById("sidebar");
const backdropEl = document.getElementById("sidebar-backdrop");
document.getElementById("menu-toggle")?.addEventListener("click", () => {
    if (!sidebarEl || !backdropEl) return;
    sidebarEl.classList.toggle("open");
    backdropEl.hidden = !sidebarEl.classList.contains("open");
});
backdropEl?.addEventListener("click", () => {
    sidebarEl.classList.remove("open");
    backdropEl.hidden = true;
});

// Selector de institución activa en topbar
document.getElementById("active-institution-select")?.addEventListener("change", (e) => {
    const id = Number(e.target.value || 0) || null;
    EC.activeInstId = id;
    if (id) localStorage.setItem("ec_active_inst", String(id));
    ecNavegar(EC.activeNav || "inicio");
});

// Búsqueda global rápida de estudiantes
document.getElementById("global-search")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
        const q = e.currentTarget.value.trim();
        ecNavegar("estudiantes", q);
    }
});

// Campana de notificaciones y comunicados del superadministrador
document.getElementById("btn-alerts")?.addEventListener("click", () => {
    ecNavegar("notificaciones");
});

// Botón de sincronización manual cuando hay cola offline pendiente
document.getElementById("btn-sync-now")?.addEventListener("click", async () => {
    await ecSincronizarColaLocal();
    ecNavegar("notificaciones");
});

const controlesSesion = document.getElementById("session-controls");
const nombreSesion = document.getElementById("session-user");
const botonCerrarSesion = document.getElementById("logout-button");

botonCerrarSesion.addEventListener("click", async () => {
    botonCerrarSesion.disabled = true;

    try {
        const respuesta = await fetch(ecApiUrl("/api/logout"), {
            method: "POST",
            credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin"
        });

        if (!respuesta.ok) {
            throw new Error("No fue posible cerrar la sesión.");
        }

        mostrarPanelAcceso();
        mostrarVistaAuth("login");
        formularioLogin.reset();
        feedbackLogin.textContent = "Sesión cerrada correctamente.";
        feedbackLogin.style.color = "green";

    } catch (error) {
        ecToast(error.message, "err");

    } finally {
        botonCerrarSesion.disabled = false;
    }
});

comprobarSesion();
