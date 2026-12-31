/* ==========================================================================
   EvalúaCDR — Vistas modulares v1.0
   Fiel al diseño visual aprobado y 100% depurado de datos ajenos.
   Alcance estricto: Inicial, Primaria (A-E), Media General (1-20), Media Técnica (1-20 + rúbricas).
   ========================================================================== */

const MESES_ES = [
  "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
  "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
];

const DIAS_SEM = ["", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];

const NIVELES_V1 = ["Inicial", "Primaria", "Media General", "Media Técnica"];

function ecRenderAvisoSinInstitucion(cont) {
  cont.innerHTML = `
    <div class="module-panel">
      <h2>Selecciona o registra una institución</h2>
      <p style="color:var(--text-muted);">
        Para operar este módulo necesitas tener al menos una institución educativa vinculada y activa.
      </p>
      <button type="button" class="btn-primary" id="btn-ir-institucion">Ir a Mi institución →</button>
    </div>
  `;
  const btn = document.getElementById("btn-ir-institucion");
  if (btn) btn.addEventListener("click", () => ecNavegar("institucion"));
}

// ============================================================================
// 1. INICIO / DASHBOARD (fiel al modelo visual con datos reales)
// ============================================================================

async function ecRenderDashboard(cont) {
  const inst = ecInstitucionActiva();
  const nombre = (EC.user && EC.user.nombres) || "Docente";

  let kpis = { estudiantes_registrados: 0, docentes_activos: 0, grupos_cursos: 0, boletines_emitidos: 0 };
  let alertas = { disponibilidades_pendientes: 0, conflictos_sync: 0 };
  let actividades = [];
  let eventosCal = [];

  if (inst) {
    try {
      const [resumen, calRes] = await Promise.all([
        ecFetch(`/api/instituciones/${inst.id}/resumen`),
        ecFetch(`/api/instituciones/${inst.id}/calendario-eventos`),
      ]);
      kpis = resumen.kpis || kpis;
      alertas = resumen.alertas || alertas;
      actividades = resumen.actividad_reciente || [];
      eventosCal = calRes.eventos || [];
    } catch (e) {
      // Mantiene valores en cero si no hay red
    }
  }

  ecRefrescarNotificaciones(false);

  const rolTexto = inst ? (inst.rol_usuario === "administrador" ? "Administrador institucional" : "Docente") : "Usuario registrado";

  cont.innerHTML = `
    <div class="hero-banner">
      <div style="position:relative; z-index:1;">
        <h2>¡Bienvenido(a), ${ecEscape(nombre)}!</h2>
        <p>${inst ? `${ecEscape(inst.nombre)} · Construyendo una educación de calidad en Venezuela.` : "Registra o vincula tu institución para comenzar a gestionar tus procesos académicos."}</p>
      </div>
      <div class="hero-banner-meta">
        <strong>${ecEscape(rolTexto)}</strong><br>
        <span>${inst && inst.codigo ? `Código: ${ecEscape(inst.codigo)}` : "EvalúaCDR v1.0"}</span>
      </div>
    </div>

    <div class="kpi-grid">
      <button type="button" class="kpi-card kpi-blue" data-jump="estudiantes">
        <div class="kpi-icon">👥</div>
        <div>
          <div class="kpi-value">${kpis.estudiantes_registrados}</div>
          <div class="kpi-label">Estudiantes registrados</div>
        </div>
      </button>
      <button type="button" class="kpi-card kpi-green" data-jump="docentes">
        <div class="kpi-icon">👨‍🏫</div>
        <div>
          <div class="kpi-value">${kpis.docentes_activos}</div>
          <div class="kpi-label">Docentes activos</div>
        </div>
      </button>
      <button type="button" class="kpi-card kpi-purple" data-jump="evaluacion">
        <div class="kpi-icon">📚</div>
        <div>
          <div class="kpi-value">${kpis.grupos_cursos}</div>
          <div class="kpi-label">Grupos / Cursos</div>
        </div>
      </button>
      <button type="button" class="kpi-card kpi-orange" data-jump="boletines">
        <div class="kpi-icon">📋</div>
        <div>
          <div class="kpi-value">${kpis.boletines_emitidos}</div>
          <div class="kpi-label">Boletines emitidos</div>
        </div>
      </button>
    </div>

    <div class="dash-grid">
      <div class="card">
        <div class="card-head">
          <h3>Actividad reciente</h3>
          <button type="button" class="link-btn" data-jump="institucion">Ir a institución →</button>
        </div>
        ${
          actividades.length
            ? actividades.map((a) => `
                <div class="activity-item">
                  <div class="activity-dot">📌</div>
                  <div class="activity-text">
                    <strong>${ecEscape(a.accion.replace(/_/g, " "))}</strong>
                    <small>${ecEscape(a.modulo)} · ${ecEscape(a.actor)} · ${ecEscape(String(a.creado_en).slice(0, 16))}</small>
                  </div>
                </div>
              `).join("")
            : `<p style="color:var(--text-muted); font-size:0.88rem;">Todavía no hay registros de actividad en esta institución. Los cambios quedarán auditados aquí automáticamente.</p>`
        }
      </div>

      <div class="card">
        <div class="card-head">
          <h3>Calendario académico</h3>
          <button type="button" class="link-btn" data-jump="institucion">Ver eventos →</button>
        </div>
        <div id="dash-cal-widget"></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head">
        <h3>Modalidades académicas (alcance v1)</h3>
        <span class="pill pill-blue">Tres momentos pedagógicos configurables</span>
      </div>
      <div class="levels-grid">
        <div class="level-card" data-jump="evaluacion">
          <div class="level-badge lv-inicial">🌱</div>
          <div>
            <strong>Educación Inicial</strong>
            <small>Registro descriptivo (escala oficial pendiente)</small>
          </div>
        </div>
        <div class="level-card" data-jump="evaluacion">
          <div class="level-badge lv-primaria">📘</div>
          <div>
            <strong>Educación Primaria</strong>
            <small>Escala cualitativa A–E</small>
          </div>
        </div>
        <div class="level-card" data-jump="evaluacion">
          <div class="level-badge lv-mg">🎓</div>
          <div>
            <strong>Media General</strong>
            <small>Escala cuantitativa 1–20</small>
          </div>
        </div>
        <div class="level-card" data-jump="evaluacion">
          <div class="level-badge lv-mt">⚙️</div>
          <div>
            <strong>Media Técnica</strong>
            <small>1–20 + rúbricas y ponderaciones</small>
          </div>
        </div>
      </div>
    </div>
  `;

  cont.querySelectorAll("[data-jump]").forEach((el) => {
    el.addEventListener("click", () => ecNavegar(el.dataset.jump));
  });

  ecRenderCalendarioWidget(document.getElementById("dash-cal-widget"), eventosCal);
}

// Calendario calculado matemáticamente (corrige el error de fechas repetidas de la maqueta)
function ecRenderCalendarioWidget(target, eventos = []) {
  if (!target) return;
  const year = EC.calYear;
  const month = EC.calMonth;
  const first = new Date(year, month, 1);
  const diasMes = new Date(year, month + 1, 0).getDate();
  const offsetLunes = (first.getDay() + 6) % 7; // 0 = lunes, 6 = domingo
  const hoy = new Date();
  const prefijoMes = `${year}-${String(month + 1).padStart(2, "0")}`;

  const diasConEvento = new Set();
  eventos.forEach((ev) => {
    const ini = String(ev.fecha_inicio || "").slice(0, 10);
    const fin = String(ev.fecha_fin || ini).slice(0, 10);
    for (let d = 1; d <= diasMes; d++) {
      const f = `${prefijoMes}-${String(d).padStart(2, "0")}`;
      if (f >= ini && f <= fin) diasConEvento.add(d);
    }
  });

  let celdas = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"]
    .map((d) => `<div class="cal-dow">${d}</div>`)
    .join("");

  for (let i = 0; i < offsetLunes; i++) {
    celdas += `<div class="cal-day"></div>`;
  }
  for (let d = 1; d <= diasMes; d++) {
    const esHoy = d === hoy.getDate() && month === hoy.getMonth() && year === hoy.getFullYear();
    const tieneEv = diasConEvento.has(d);
    celdas += `<div class="cal-day ${esHoy ? "today" : ""} ${tieneEv ? "has-event" : ""}">${d}</div>`;
  }

  const evDelMes = eventos.filter((ev) => {
    const ini = String(ev.fecha_inicio || "").slice(0, 7);
    const fin = String(ev.fecha_fin || ev.fecha_inicio || "").slice(0, 7);
    return ini <= prefijoMes && prefijoMes <= fin;
  });

  target.innerHTML = `
    <div class="cal-controls">
      <button type="button" id="cal-prev" aria-label="Mes anterior">‹</button>
      <strong>${MESES_ES[month]} ${year}</strong>
      <button type="button" id="cal-next" aria-label="Mes siguiente">›</button>
    </div>
    <div class="cal-grid">${celdas}</div>
    <div style="margin-top:10px; font-size:0.78rem; color:var(--text-muted);">
      ${evDelMes.length
        ? evDelMes.slice(0, 3).map((e) => `• ${ecEscape(e.fecha_inicio)} — ${ecEscape(e.nombre)} (${ecEscape(e.origen_tipo)})`).join("<br>")
        : "Sin eventos registrados en este mes."}
    </div>
  `;

  target.querySelector("#cal-prev").addEventListener("click", () => {
    EC.calMonth -= 1;
    if (EC.calMonth < 0) { EC.calMonth = 11; EC.calYear -= 1; }
    ecRenderCalendarioWidget(target, eventos);
  });
  target.querySelector("#cal-next").addEventListener("click", () => {
    EC.calMonth += 1;
    if (EC.calMonth > 11) { EC.calMonth = 0; EC.calYear += 1; }
    ecRenderCalendarioWidget(target, eventos);
  });
}

// ============================================================================
// 2. EXTENSIONES DE MI INSTITUCIÓN (Miembros · Calendarios · Períodos · Eventos)
// ============================================================================

async function ecRenderInstitucionTabs(cont, tabInicial = "ficha") {
  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">🏫 Mi institución</h2>
      <div class="subtabs">
        <button type="button" class="subtab ${tabInicial === "ficha" ? "active" : ""}" data-it="ficha">Ficha y listado</button>
        <button type="button" class="subtab ${tabInicial === "miembros" ? "active" : ""}" data-it="miembros">Miembros y roles</button>
        <button type="button" class="subtab ${tabInicial === "gobierno" ? "active" : ""}" data-it="gobierno">Gobierno y cargos</button>
        <button type="button" class="subtab ${tabInicial === "periodos" ? "active" : ""}" data-it="periodos">Calendario y períodos</button>
        <button type="button" class="subtab ${tabInicial === "eventos" ? "active" : ""}" data-it="eventos">Eventos locales</button>
      </div>
      <div id="inst-tab-body"></div>
    </div>
  `;

  const body = document.getElementById("inst-tab-body");
  cont.querySelectorAll("[data-it]").forEach((btn) => {
    btn.addEventListener("click", () => {
      cont.querySelectorAll("[data-it]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const t = btn.dataset.it;
      if (t === "ficha") {
        window.ecRenderFichaInstitucion(body);
      } else if (t === "miembros") {
        ecRenderMiembrosInst(body);
      } else if (t === "gobierno") {
        ecRenderGobiernoInst(body);
      } else if (t === "periodos") {
        ecRenderPeriodosInst(body);
      } else if (t === "eventos") {
        ecRenderEventosInst(body);
      }
    });
  });

  if (tabInicial === "ficha") window.ecRenderFichaInstitucion(body);
  else if (tabInicial === "miembros") ecRenderMiembrosInst(body);
  else if (tabInicial === "gobierno") ecRenderGobiernoInst(body);
  else if (tabInicial === "periodos") ecRenderPeriodosInst(body);
  else ecRenderEventosInst(body);
}

async function ecRenderGobiernoInst(body) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(body);

  const [entData, catData, cargData, consData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/mi-entorno`),
    ecFetch("/api/gobierno/catalogo-roles"),
    ecFetch(`/api/instituciones/${inst.id}/cargos`),
    ecFetch(`/api/instituciones/${inst.id}/consejos`).catch(() => ({ registros: [] })),
  ]);
  const ent = entData.entorno || {};
  const perms = new Set(ent.permisos || []);
  const cargos = cargData.cargos || [];
  const roles = catData.roles || [];

  let nombsHtml = "";
  let audHtml = "";
  if (perms.has("miembros.ver") || perms.has("cargos.gestionar")) {
    const [memD, nombD] = await Promise.all([
      ecFetch(`/api/instituciones/${inst.id}/miembros`).catch(() => ({ miembros: [] })),
      ecFetch(`/api/instituciones/${inst.id}/nombramientos`).catch(() => ({ nombramientos: [] })),
    ]);
    const nombs = nombD.nombramientos || [];
    const miembros = memD.miembros || [];
    nombsHtml = `
      <div class="card" style="margin-bottom:14px;">
        <h4 style="margin-top:0;">Nombramientos y roles funcionales (cargo ≠ permiso)</h4>
        ${perms.has("cargos.gestionar") ? `
          <form id="form-nombramiento" class="form-grid" style="margin-bottom:12px;">
            <div>
              <label>Miembro *</label>
              <select name="membership_id" required>
                ${miembros.map((m) => `<option value="${m.membership_id}">${ecEscape(m.nombres)} ${ecEscape(m.apellidos)} (${ecEscape(m.cedula)})</option>`).join("")}
              </select>
            </div>
            <div>
              <label>Cargo (opcional)</label>
              <select name="position_id">
                <option value="">Solo rol funcional</option>
                ${cargos.map((c) => `<option value="${c.id}">${ecEscape(c.nombre)} (${ecEscape(c.tipo)})</option>`).join("")}
              </select>
            </div>
            <div>
              <label>Rol funcional *</label>
              <select name="role_code" required>
                ${roles.map((r) => `<option value="${ecEscape(r.code)}">${ecEscape(r.nombre)}</option>`).join("")}
              </select>
            </div>
            <div><label>Inicio vigencia *</label><input type="date" name="fecha_inicio" value="${new Date().toISOString().slice(0, 10)}" required></div>
            <div><label>Fin vigencia (opcional)</label><input type="date" name="fecha_fin"></div>
            <div><label>Autoridad aprobadora</label><input type="text" name="autoridad_aprobadora" placeholder="Ej.: Dirección del plantel"></div>
            <div style="display:flex; align-items:end;"><button type="submit">Asignar nombramiento</button></div>
          </form>
        ` : ""}
        <div class="table-wrap">
          <table class="ec-table">
            <thead><tr><th>Persona</th><th>Cargo</th><th>Rol funcional</th><th>Vigencia</th><th>Estado</th></tr></thead>
            <tbody>
              ${nombs.length ? nombs.map((n) => `
                <tr>
                  <td>${ecEscape(n.nombres)} ${ecEscape(n.apellidos)}</td>
                  <td>${ecEscape(n.cargo_nombre || "—")}</td>
                  <td><span class="pill pill-purple">${ecEscape(n.rol_nombre)}</span></td>
                  <td>${ecEscape(n.fecha_inicio)} → ${ecEscape(n.fecha_fin || "Indefinido")}</td>
                  <td><span class="pill ${n.estado === "activo" ? "pill-green" : "pill-red"}">${ecEscape(n.estado)}</span></td>
                </tr>
              `).join("") : `<tr><td colspan="5" style="color:var(--text-muted);">Sin nombramientos adicionales aún (operando con roles base).</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  if (perms.has("auditoria.ver_institucional")) {
    const audD = await ecFetch(`/api/instituciones/${inst.id}/auditoria?limite=20`).catch(() => ({ eventos: [] }));
    audHtml = `
      <div class="card" style="margin-top:14px;">
        <h4 style="margin-top:0;">Auditoría institucional inmutable</h4>
        ${(audD.eventos || []).map((a) => `<p style="font-size:0.82rem; margin:4px 0;">• [${ecEscape(String(a.creado_en).slice(0, 16))}] <strong>${ecEscape(a.modulo)}</strong> · ${ecEscape(a.accion)} (${ecEscape(a.nombres || "Sistema")})</p>`).join("") || `<p style="color:var(--text-muted); font-size:0.84rem;">Sin eventos registrados todavía.</p>`}
      </div>
    `;
  }

  body.innerHTML = `
    <div class="alert-info">
      <strong>Nota de alcance:</strong> ${ecEscape(catData.aviso || "")}
      Los permisos efectivos se verifican siempre en servidor por institución, rol funcional y alcance.
    </div>

    <div class="card" style="margin-bottom:14px;">
      <h4 style="margin-top:0;">Mi entorno efectivo en ${ecEscape(inst.nombre)}</h4>
      <p style="font-size:0.86rem; margin:4px 0;">
        Roles activos: ${(ent.roles || []).map((r) => `<span class="pill pill-blue">${ecEscape(r)}</span>`).join(" ") || "—"}
      </p>
      <p style="font-size:0.82rem; color:var(--text-muted); margin:4px 0;">
        Permisos efectivos: ${(ent.permisos || []).length} acción(es) autorizada(s).
      </p>
    </div>

    <div class="card" style="margin-bottom:14px;">
      <div class="card-head" style="flex-wrap:wrap;">
        <h4 style="margin:0;">Cargos configurables (${cargos.length})</h4>
        ${perms.has("cargos.gestionar") && cargos.length === 0 ? `<button type="button" class="btn-secondary btn-sm" id="btn-seed-cargos">Habilitar catálogo de referencia</button>` : ""}
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:6px; margin-top:8px;">
        ${cargos.length ? cargos.map((c) => `<span class="pill ${c.tipo === "referencia" ? "pill-blue" : "pill-orange"}">${ecEscape(c.nombre)}</span>`).join("") : `<small style="color:var(--text-muted);">Aún no se han habilitado cargos en esta institución.</small>`}
      </div>
    </div>

    ${nombsHtml}

    <div class="card">
      <h4 style="margin-top:0;">Espacio de participación (Consejos educativos / estudiantiles)</h4>
      <p style="font-size:0.82rem; color:var(--text-muted); margin-top:-4px;">Convocatorias, actas y acuerdos. Pertenecer a un consejo no otorga permisos de administración ni de notas.</p>
      <form id="form-consejo" class="form-grid" style="margin-bottom:10px;">
        <div><label>Consejo</label><select name="tipo_consejo"><option value="consejo_educativo">Consejo Educativo</option><option value="consejo_estudiantil">Consejo Estudiantil</option></select></div>
        <div><label>Tipo</label><select name="tipo_registro"><option value="acta">Acta</option><option value="convocatoria">Convocatoria</option><option value="acuerdo">Acuerdo</option><option value="seguimiento">Seguimiento</option></select></div>
        <div><label>Título *</label><input type="text" name="titulo" required></div>
        <div><label>Fecha *</label><input type="date" name="fecha_registro" value="${ecHoyVe()}" min="1900-01-01" max="${ecHoyVe()}" required></div>
        <div style="grid-column:1 / -1;"><label>Contenido *</label><textarea name="contenido" required></textarea></div>
        <div><button type="submit">Guardar registro</button></div>
      </form>
      ${(consData.registros || []).map((r) => `<p style="font-size:0.83rem; margin:6px 0;">• <span class="pill pill-blue">${ecEscape(r.tipo_registro)}</span> <strong>${ecEscape(r.titulo)}</strong> (${ecEscape(r.fecha_registro)}) — ${ecEscape(r.contenido.slice(0, 120))}</p>`).join("") || `<small style="color:var(--text-muted);">Sin actas o convocatorias registradas.</small>`}
    </div>

    ${audHtml}
  `;

  const btnSeed = body.querySelector("#btn-seed-cargos");
  if (btnSeed) {
    btnSeed.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/cargos`, { method: "POST", body: { cargar_referencia: true } });
        ecToast(r.mensaje, "ok");
        ecRenderGobiernoInst(body);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  const formNomb = body.querySelector("#form-nombramiento");
  if (formNomb) {
    formNomb.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/nombramientos`, {
          method: "POST",
          body: Object.fromEntries(new FormData(formNomb).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderGobiernoInst(body);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  const formCons = body.querySelector("#form-consejo");
  if (formCons) {
    formCons.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/consejos`, {
          method: "POST",
          body: Object.fromEntries(new FormData(formCons).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderGobiernoInst(body);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }
}

async function ecRenderMiembrosInst(body) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(body);
  if (inst.rol_usuario !== "administrador") {
    body.innerHTML = `<div class="alert-info">Solo el administrador institucional puede vincular o gestionar miembros y roles.</div>`;
    return;
  }

  const data = await ecFetch(`/api/instituciones/${inst.id}/miembros`);
  const miembros = data.miembros || [];

  body.innerHTML = `
    <form id="form-vincular-miembro" class="card" style="margin-bottom:16px;">
      <h3 style="margin-top:0;">Vincular docente o administrador</h3>
      <div class="form-grid">
        <div>
          <label>Correo o cédula *</label>
          <input type="text" name="identificador" required placeholder="Ej.: V-12345678">
        </div>
        <div>
          <label>Rol institucional *</label>
          <select name="rol">
            <option value="docente">Docente</option>
            <option value="administrador">Administrador institucional</option>
          </select>
        </div>
        <div>
          <label>Estado inicial</label>
          <select name="estado">
            <option value="activo">Activo</option>
            <option value="pendiente">Pendiente</option>
          </select>
        </div>
      </div>
      <button type="submit">Vincular miembro</button>
    </form>

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Cédula</th><th>Nombre</th><th>Correo</th><th>Rol</th><th>Estado</th><th>Acción</th></tr></thead>
        <tbody>
          ${miembros.map((m) => `
            <tr>
              <td>${ecEscape(m.cedula)}</td>
              <td>${ecEscape(m.nombres)} ${ecEscape(m.apellidos)}</td>
              <td>${ecEscape(m.email)}</td>
              <td><span class="pill ${m.rol === "administrador" ? "pill-purple" : "pill-blue"}">${ecEscape(m.rol)}</span></td>
              <td><span class="pill ${m.estado === "activo" ? "pill-green" : "pill-orange"}">${ecEscape(m.estado)}</span></td>
              <td>
                <button type="button" class="btn-secondary btn-sm" data-toggle-mem="${m.membership_id}" data-rol="${ecEscape(m.rol)}" data-estado="${m.estado === "activo" ? "suspendido" : "activo"}">
                  ${m.estado === "activo" ? "Suspender" : "Activar"}
                </button>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
  `;

  body.querySelector("#form-vincular-miembro").addEventListener("submit", async (e) => {
    e.preventDefault();
    const datos = Object.fromEntries(new FormData(e.target).entries());
    try {
      const r = await ecFetch(`/api/instituciones/${inst.id}/miembros`, { method: "POST", body: datos });
      ecToast(r.mensaje, "ok");
      ecRenderMiembrosInst(body);
    } catch (err) {
      ecToast(err.message, "err");
    }
  });

  body.querySelectorAll("[data-toggle-mem]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/miembros/${btn.dataset.toggleMem}`, {
          method: "PUT",
          body: { rol: btn.dataset.rol, estado: btn.dataset.estado, motivo: "Cambio desde gestión de miembros." },
        });
        ecToast(r.mensaje, "ok");
        ecRenderMiembrosInst(body);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  });
}

async function ecRenderPeriodosInst(body) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(body);

  const [calData, perData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/calendarios-disponibles`),
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
  ]);
  const cals = calData.calendarios || [];
  const periodos = perData.periodos || [];

  body.innerHTML = `
    <div class="alert-info">
      El calendario escolar oficial lo determina la autoridad educativa competente (MPPE / órganos territoriales).
      La institución solo puede crear períodos dentro de una <strong>versión publicada y vigente</strong>.
    </div>

    ${inst.rol_usuario === "administrador" ? `
      <form id="form-crear-periodo" class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Nuevo período académico</h3>
        ${cals.length === 0 ? `<div class="alert-warn">Aún no hay versiones oficiales de calendario publicadas para el territorio de esta institución. Un gestor de calendario (<code>calendar_manager</code>) debe registrar y publicar una versión verificada desde Configuración.</div>` : ""}
        <div class="form-grid">
          <div>
            <label>Versión oficial del calendario *</label>
            <select name="calendar_version_id" required>
              <option value="">Seleccionar...</option>
              ${cals.map((c) => `<option value="${c.calendar_version_id}">${ecEscape(c.anio_escolar)} · ${ecEscape(c.nombre_version)} (${ecEscape(c.jurisdiccion)})</option>`).join("")}
            </select>
          </div>
          <div>
            <label>Nombre del período *</label>
            <input type="text" name="nombre" required placeholder="Ej.: Año Escolar 2026-2027">
          </div>
          <div>
            <label>Código interno</label>
            <input type="text" name="codigo" placeholder="Ej.: 2026-2027">
          </div>
          <div>
            <label>Tipo</label>
            <select name="tipo">
              <option value="anual">Anual</option>
              <option value="lapso">Lapso</option>
              <option value="trimestre">Trimestre</option>
              <option value="semestre">Semestre</option>
              <option value="otro">Otro</option>
            </select>
          </div>
          <div>
            <label>Fecha de inicio *</label>
            <input type="date" name="fecha_inicio" required>
          </div>
          <div>
            <label>Fecha de fin *</label>
            <input type="date" name="fecha_fin" required>
          </div>
        </div>
        <button type="submit" ${cals.length === 0 ? "disabled" : ""}>Crear período</button>
      </form>
    ` : ""}

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Nombre</th><th>Año escolar</th><th>Vigencia</th><th>Tipo</th><th>Estado</th><th>Acciones</th></tr></thead>
        <tbody>
          ${periodos.length ? periodos.map((p) => `
            <tr>
              <td><strong>${ecEscape(p.nombre)}</strong><br><small style="color:var(--text-muted);">${ecEscape(p.nombre_version || "")}</small></td>
              <td>${ecEscape(p.anio_escolar)}</td>
              <td>${ecEscape(p.fecha_inicio)} → ${ecEscape(p.fecha_fin)}</td>
              <td>${ecEscape(p.tipo)}</td>
              <td><span class="pill ${p.estado === "activo" ? "pill-green" : p.estado === "cerrado" ? "pill-red" : "pill-blue"}">${ecEscape(p.estado)}</span></td>
              <td>
                ${inst.rol_usuario === "administrador" && p.estado !== "cerrado" && p.estado !== "cancelado" ? `
                  ${p.estado === "planificado" ? `<button type="button" class="btn-success btn-sm" data-per-act="${p.id}" data-estado="activo">Activar</button>` : ""}
                  <button type="button" class="btn-danger btn-sm" data-per-act="${p.id}" data-estado="cerrado">Cerrar</button>
                ` : `<small style="color:var(--text-muted);">${ecEscape(p.estado)}</small>`}
              </td>
            </tr>
          `).join("") : `<tr><td colspan="6" style="color:var(--text-muted);">No hay períodos registrados todavía.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;

  const form = body.querySelector("#form-crear-periodo");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const raw = Object.fromEntries(new FormData(form).entries());
      raw.calendar_version_id = Number(raw.calendar_version_id);
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/periodos`, { method: "POST", body: raw });
        ecToast(r.mensaje, "ok");
        ecRenderPeriodosInst(body);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  }

  body.querySelectorAll("[data-per-act]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const nuevo = btn.dataset.estado;
      if (nuevo === "cerrado") {
        const ok = await ecConfirm("Cerrar período académico", "Un período cerrado no permitirá edición ordinaria. ¿Deseas continuar?");
        if (!ok) return;
      }
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/periodos/${btn.dataset.perAct}`, {
          method: "PUT",
          body: { estado: nuevo },
        });
        ecToast(r.mensaje, "ok");
        ecRenderPeriodosInst(body);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  });
}

async function ecRenderEventosInst(body) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(body);
  const [evData, perData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/eventos`),
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
  ]);
  const eventos = evData.eventos || [];
  const periodos = perData.periodos || [];

  body.innerHTML = `
    ${inst.rol_usuario === "administrador" ? `
      <form id="form-evento-inst" class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Registrar evento institucional</h3>
        <div class="form-grid">
          <div><label>Nombre *</label><input type="text" name="nombre" required></div>
          <div>
            <label>Categoría</label>
            <select name="categoria">
              <option value="actividad_academica">Actividad académica</option>
              <option value="actividad_administrativa">Actividad administrativa</option>
              <option value="conmemoracion">Conmemoración</option>
              <option value="receso">Receso</option>
              <option value="suspension">Suspensión</option>
              <option value="feriado_territorial">Feriado territorial</option>
              <option value="otro">Otro</option>
            </select>
          </div>
          <div>
            <label>Período</label>
            <select name="academic_period_id">
              <option value="">General</option>
              ${periodos.map((p) => `<option value="${p.id}">${ecEscape(p.nombre)}</option>`).join("")}
            </select>
          </div>
          <div><label>Fecha inicio *</label><input type="date" name="fecha_inicio" required></div>
          <div><label>Fecha fin *</label><input type="date" name="fecha_fin" required></div>
          <div>
            <label>Efecto lectivo</label>
            <select name="efecto_lectivo">
              <option value="informativo">Informativo</option>
              <option value="lectivo">Lectivo</option>
              <option value="no_lectivo">No lectivo</option>
              <option value="parcial">Parcial</option>
            </select>
          </div>
          <div>
            <label>Efecto laboral</label>
            <select name="efecto_laboral">
              <option value="informativo">Informativo</option>
              <option value="habil">Hábil</option>
              <option value="no_laborable">No laborable</option>
              <option value="parcial">Parcial</option>
            </select>
          </div>
        </div>
        <button type="submit">Registrar evento</button>
      </form>
    ` : ""}

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Evento</th><th>Fechas</th><th>Categoría</th><th>Efectos</th><th></th></tr></thead>
        <tbody>
          ${eventos.length ? eventos.map((e) => `
            <tr>
              <td><strong>${ecEscape(e.nombre)}</strong></td>
              <td>${ecEscape(e.fecha_inicio)} → ${ecEscape(e.fecha_fin)}</td>
              <td>${ecEscape(e.categoria)}</td>
              <td><span class="pill pill-blue">${ecEscape(e.efecto_lectivo)}</span> <span class="pill pill-orange">${ecEscape(e.efecto_laboral)}</span></td>
              <td>${inst.rol_usuario === "administrador" ? `<button type="button" class="btn-danger btn-sm" data-del-ev="${e.id}">Eliminar</button>` : ""}</td>
            </tr>
          `).join("") : `<tr><td colspan="5" style="color:var(--text-muted);">No hay eventos locales registrados.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;

  const form = body.querySelector("#form-evento-inst");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/eventos`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderEventosInst(body);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  }

  body.querySelectorAll("[data-del-ev]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!(await ecConfirm("Eliminar evento", "¿Seguro que deseas eliminar este evento local?"))) return;
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/eventos/${btn.dataset.delEv}`, { method: "DELETE" });
        ecToast(r.mensaje, "ok");
        ecRenderEventosInst(body);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  });
}

// ============================================================================
// 3. EXTENSIONES DE GESTIÓN DOCENTE (Disponibilidad · Asignaciones · Historial)
// ============================================================================

window.ecRenderDisponibilidadDocente = async function (contenido) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(contenido);

  const [perData, miData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
    ecFetch(`/api/instituciones/${inst.id}/mi-disponibilidad`),
  ]);
  const periodos = perData.periodos || [];
  const misProp = miData.propuestas || [];

  let revisionHtml = "";
  if (inst.rol_usuario === "administrador") {
    const revData = await ecFetch(`/api/instituciones/${inst.id}/disponibilidades`);
    const lista = revData.disponibilidades || [];
    revisionHtml = `
      <div class="card" style="margin-top:18px;">
        <h3 style="margin-top:0;">Revisión institucional de disponibilidades</h3>
        <div class="table-wrap">
          <table class="ec-table">
            <thead><tr><th>Docente</th><th>Período</th><th>Versión</th><th>Franjas</th><th>Estado</th><th>Decisión</th></tr></thead>
            <tbody>
              ${lista.length ? lista.map((d) => `
                <tr>
                  <td>${ecEscape(d.nombres)} ${ecEscape(d.apellidos)}<br><small>${ecEscape(d.cedula)}</small></td>
                  <td>${ecEscape(d.periodo_nombre)}</td>
                  <td>v${d.version_number}</td>
                  <td>${(d.franjas || []).map((s) => `${DIAS_SEM[s.dia_semana]} ${s.hora_inicio}-${s.hora_fin}`).join("<br>")}</td>
                  <td><span class="pill ${d.estado === "aprobada" ? "pill-green" : d.estado === "pendiente" ? "pill-orange" : "pill-red"}">${ecEscape(d.estado)}</span></td>
                  <td>
                    ${d.estado === "pendiente" ? `
                      <button type="button" class="btn-success btn-sm" data-rev-disp="${d.id}" data-dec="aprobada">Aprobar</button>
                      <button type="button" class="btn-secondary btn-sm" data-rev-disp="${d.id}" data-dec="solicitar_cambios">Cambios</button>
                      <button type="button" class="btn-danger btn-sm" data-rev-disp="${d.id}" data-dec="rechazada">Rechazar</button>
                    ` : "—"}
                  </td>
                </tr>
              `).join("") : `<tr><td colspan="6" style="color:var(--text-muted);">No hay propuestas para revisar.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  contenido.innerHTML = `
    <div class="teacher-content-heading">
      <span class="teacher-content-icon">🗓️</span>
      <div><h3>Disponibilidad docente</h3><p>El docente propone; la institución revisa y aprueba. Se conserva todo el historial.</p></div>
    </div>

    <form id="form-disponibilidad" class="card">
      <h4 style="margin-top:0;">Nueva propuesta de disponibilidad</h4>
      <div class="form-grid">
        <div>
          <label>Período académico *</label>
          <select name="academic_period_id" required>
            <option value="">Seleccionar...</option>
            ${periodos.filter((p) => p.estado !== "cerrado").map((p) => `<option value="${p.id}">${ecEscape(p.nombre)}</option>`).join("")}
          </select>
        </div>
        <div>
          <label>Día de la semana *</label>
          <select name="dia_semana">
            <option value="1">Lunes</option><option value="2">Martes</option><option value="3">Miércoles</option>
            <option value="4">Jueves</option><option value="5">Viernes</option><option value="6">Sábado</option>
          </select>
        </div>
        <div><label>Hora inicio *</label><input type="time" name="hora_inicio" value="07:00" required></div>
        <div><label>Hora fin *</label><input type="time" name="hora_fin" value="12:00" required></div>
        <div>
          <label>Actividad</label>
          <select name="tipo_actividad">
            <option value="docencia">Docencia</option>
            <option value="planificacion">Planificación</option>
            <option value="coordinacion">Coordinación</option>
            <option value="administrativa">Administrativa</option>
            <option value="cualquier_actividad">Cualquier actividad</option>
          </select>
        </div>
        <div>
          <label>Turno</label>
          <select name="turno">
            <option value="manana">Mañana</option><option value="tarde">Tarde</option>
            <option value="noche">Noche</option><option value="mixto">Mixto</option>
          </select>
        </div>
      </div>
      <label>Observaciones</label>
      <textarea name="observaciones_docente" placeholder="Notas opcionales para coordinación"></textarea>
      <button type="submit">Enviar propuesta a revisión</button>
    </form>

    <div class="card" style="margin-top:16px;">
      <h4 style="margin-top:0;">Mis propuestas e historial</h4>
      ${misProp.length ? misProp.map((p) => `
        <div class="education-item">
          <strong>${ecEscape(p.periodo_nombre)} · Versión #${p.version_number}</strong>
          <span class="pill ${p.estado === "aprobada" ? "pill-green" : p.estado === "pendiente" ? "pill-orange" : "pill-blue"}">${ecEscape(p.estado)}</span>
          <p style="margin:6px 0; font-size:0.86rem;">
            ${(p.franjas || []).map((f) => `${DIAS_SEM[f.dia_semana]} ${f.hora_inicio}-${f.hora_fin} (${f.tipo_actividad})`).join(" · ")}
          </p>
          ${p.estado === "pendiente" ? `<button type="button" class="btn-danger btn-sm" data-cancel-disp="${p.id}">Cancelar propuesta</button>` : ""}
        </div>
      `).join("") : `<p style="color:var(--text-muted);">Aún no has enviado propuestas en esta institución.</p>`}
    </div>
    ${revisionHtml}
  `;

  contenido.querySelector("#form-disponibilidad").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target).entries());
    try {
      const r = await ecFetch(`/api/instituciones/${inst.id}/mi-disponibilidad`, {
        method: "POST",
        body: {
          academic_period_id: Number(f.academic_period_id),
          observaciones_docente: f.observaciones_docente,
          franjas: [{
            dia_semana: Number(f.dia_semana),
            hora_inicio: f.hora_inicio,
            hora_fin: f.hora_fin,
            tipo_actividad: f.tipo_actividad,
            turno: f.turno,
          }],
        },
      });
      if (r.advertencias_cruce && r.advertencias_cruce.length) {
        ecToast(`${r.mensaje} Aviso: ${r.advertencias_cruce[0]}`, "warn");
      } else {
        ecToast(r.mensaje, "ok");
      }
      window.ecRenderDisponibilidadDocente(contenido);
    } catch (err) {
      ecToast(err.message, "err");
    }
  });

  contenido.querySelectorAll("[data-cancel-disp]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/mi-disponibilidad/${btn.dataset.cancelDisp}/cancelar`, { method: "POST" });
        ecToast(r.mensaje, "ok");
        window.ecRenderDisponibilidadDocente(contenido);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  contenido.querySelectorAll("[data-rev-disp]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/disponibilidades/${btn.dataset.revDisp}/revisar`, {
          method: "POST",
          body: { decision: btn.dataset.dec, observaciones: `Decisión: ${btn.dataset.dec}` },
        });
        ecToast(r.mensaje, "ok");
        window.ecRenderDisponibilidadDocente(contenido);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });
};

window.ecRenderAsignacionesDocente = async function (contenido) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(contenido);
  const [asigData, subData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/asignaciones`),
    ecFetch(`/api/instituciones/${inst.id}/sustituciones`),
  ]);
  const asigs = asigData.asignaciones || [];
  const subs = subData.sustituciones || [];

  let formAdmin = "";
  if (inst.rol_usuario === "administrador") {
    const [perD, grpD, areaD, memD] = await Promise.all([
      ecFetch(`/api/instituciones/${inst.id}/periodos`),
      ecFetch(`/api/instituciones/${inst.id}/grupos`),
      ecFetch(`/api/instituciones/${inst.id}/curriculo`),
      ecFetch(`/api/instituciones/${inst.id}/miembros`),
    ]);
    formAdmin = `
      <form id="form-asignacion" class="card" style="margin-bottom:16px;">
        <h4 style="margin-top:0;">Nueva asignación docente (con detección de solapamientos)</h4>
        <div class="form-grid">
          <div><label>Período *</label><select name="academic_period_id" required>${(perD.periodos || []).map((p) => `<option value="${p.id}">${ecEscape(p.nombre)}</option>`).join("")}</select></div>
          <div><label>Grupo *</label><select name="group_id" required>${(grpD.grupos || []).map((g) => `<option value="${g.id}">${ecEscape(g.nivel)} ${ecEscape(g.grado_anio)} ${ecEscape(g.seccion)}</option>`).join("")}</select></div>
          <div><label>Área / Asignatura *</label><select name="curriculum_area_id" required>${(areaD.areas || []).map((a) => `<option value="${a.id}">${ecEscape(a.nombre)} (${ecEscape(a.nivel)})</option>`).join("")}</select></div>
          <div><label>Docente *</label><select name="docente_user_id" required>${(memD.miembros || []).filter((m) => m.estado === "activo").map((m) => `<option value="${m.user_id}">${ecEscape(m.nombres)} ${ecEscape(m.apellidos)}</option>`).join("")}</select></div>
          <div><label>Día</label><select name="dia_semana"><option value="">Sin fijar</option><option value="1">Lunes</option><option value="2">Martes</option><option value="3">Miércoles</option><option value="4">Jueves</option><option value="5">Viernes</option></select></div>
          <div><label>Inicio</label><input type="time" name="hora_inicio"></div>
          <div><label>Fin</label><input type="time" name="hora_fin"></div>
          <div><label>Horas/semana</label><input type="number" step="0.5" min="0.5" name="horas_semanales"></div>
        </div>
        <button type="submit">Guardar asignación</button>
      </form>
    `;
  }

  contenido.innerHTML = `
    <div class="teacher-content-heading">
      <span class="teacher-content-icon">📋</span>
      <div><h3>Asignaciones y sustituciones</h3><p>Preserva la autoría histórica cuando un docente suplente continúa tareas pendientes.</p></div>
    </div>
    ${formAdmin}
    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Docente</th><th>Grupo</th><th>Área</th><th>Horario</th><th>Estado</th></tr></thead>
        <tbody>
          ${asigs.length ? asigs.map((a) => `
            <tr>
              <td>${ecEscape(a.docente_nombres)} ${ecEscape(a.docente_apellidos)}</td>
              <td>${ecEscape(a.nivel)} ${ecEscape(a.grado_anio)} ${ecEscape(a.seccion)}</td>
              <td>${ecEscape(a.area_nombre)}</td>
              <td>${a.dia_semana ? `${DIAS_SEM[a.dia_semana]} ${a.hora_inicio}-${a.hora_fin}` : "Flexible"}</td>
              <td><span class="pill ${a.estado === "activa" ? "pill-green" : "pill-orange"}">${ecEscape(a.estado)}</span></td>
            </tr>
          `).join("") : `<tr><td colspan="5" style="color:var(--text-muted);">No hay asignaciones registradas.</td></tr>`}
        </tbody>
      </table>
    </div>
    ${subs.length ? `<div class="card" style="margin-top:16px;"><h4 style="margin-top:0;">Sustituciones registradas</h4>${subs.map((s) => `<p style="font-size:0.86rem;">• ${ecEscape(s.area_nombre)} (${ecEscape(s.tipo)}): ${ecEscape(s.titular_nombres)} → ${ecEscape(s.suplente_nombres)} · Motivo: ${ecEscape(s.motivo)}</p>`).join("")}</div>` : ""}
  `;

  const form = contenido.querySelector("#form-asignacion");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/asignaciones`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        window.ecRenderAsignacionesDocente(contenido);
      } catch (err) {
        ecToast(err.message, "err");
      }
    });
  }
};

window.ecRenderHistorialDocente = async function (contenido) {
  const data = await ecFetch("/api/docente/historial");
  const eventos = data.historial || [];
  contenido.innerHTML = `
    <div class="teacher-content-heading">
      <span class="teacher-content-icon">🕘</span>
      <div><h3>Historial profesional</h3><p>Trayectoria cronológica unificada (formación, experiencia, asignaciones y sustituciones).</p></div>
    </div>
    ${eventos.length ? eventos.map((e) => `
      <div class="education-item">
        <span class="pill pill-blue">${ecEscape(e.tipo)}</span>
        <strong style="margin-left:8px;">${ecEscape(e.titulo)}</strong>
        <p style="margin:4px 0 0; font-size:0.86rem; color:var(--text-muted);">${ecEscape(e.detalle)} · ${ecEscape(String(e.fecha || "").slice(0, 10))}</p>
      </div>
    `).join("") : `<p style="color:var(--text-muted);">Aún no hay eventos en tu historial profesional.</p>`}
  `;
};

// ============================================================================
// 4. ESTUDIANTES (Identidad Cédula/C.E. + Historial · Grupos · Matrícula)
// ============================================================================

async function ecRenderEstudiantes(cont, filtroInicial = "") {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(cont);

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">👥 Estudiantes</h2>
      <p style="color:var(--text-muted); font-size:0.9rem; margin-top:-6px;">
        Identificación obligatoria por cédula (V/E) o Cédula Escolar (CE). El número de lista es operativo y no sustituye la identidad.
      </p>
      <div class="subtabs">
        <button type="button" class="subtab active" data-et="nomina">Nómina y matrícula</button>
        <button type="button" class="subtab" data-et="grupos">Grupos / Secciones (4 niveles)</button>
      </div>
      <div id="est-body"></div>
    </div>
  `;

  const body = document.getElementById("est-body");
  cont.querySelectorAll("[data-et]").forEach((btn) => {
    btn.addEventListener("click", () => {
      cont.querySelectorAll("[data-et]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (btn.dataset.et === "nomina") ecRenderNomina(body, inst, "");
      else ecRenderGrupos(body, inst);
    });
  });

  ecRenderNomina(body, inst, filtroInicial);
}

async function ecRenderGrupos(body, inst) {
  const [perData, grpData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
    ecFetch(`/api/instituciones/${inst.id}/grupos`),
  ]);
  const periodos = perData.periodos || [];
  const grupos = grpData.grupos || [];

  body.innerHTML = `
    ${inst.rol_usuario === "administrador" ? `
      <form id="form-grupo" class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Crear grupo / sección</h3>
        <div class="form-grid">
          <div>
            <label>Período académico *</label>
            <select name="academic_period_id" required>
              ${periodos.map((p) => `<option value="${p.id}">${ecEscape(p.nombre)}</option>`).join("")}
            </select>
          </div>
          <div>
            <label>Nivel / Modalidad permitida v1 *</label>
            <select name="nivel" required>
              ${NIVELES_V1.map((n) => `<option value="${n}">${n}</option>`).join("")}
            </select>
          </div>
          <div><label>Grado / Año / Sala *</label><input type="text" name="grado_anio" required placeholder="Ej.: 3° Año, 5° Grado"></div>
          <div><label>Sección *</label><input type="text" name="seccion" required placeholder="Ej.: A"></div>
          <div><label>Mención (solo Media Técnica)</label><input type="text" name="mencion" placeholder="Opcional"></div>
          <div>
            <label>Turno</label>
            <select name="turno"><option value="manana">Mañana</option><option value="tarde">Tarde</option><option value="noche">Noche</option><option value="mixto">Mixto</option></select>
          </div>
        </div>
        <button type="submit" ${periodos.length === 0 ? "disabled" : ""}>Crear grupo</button>
      </form>
    ` : ""}

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Nivel</th><th>Grado / Año</th><th>Sección</th><th>Período</th><th>Turno</th><th>Matrícula</th></tr></thead>
        <tbody>
          ${grupos.length ? grupos.map((g) => `
            <tr>
              <td><span class="pill pill-purple">${ecEscape(g.nivel)}</span></td>
              <td>${ecEscape(g.grado_anio)} ${g.mencion ? `<small>(${ecEscape(g.mencion)})</small>` : ""}</td>
              <td><strong>${ecEscape(g.seccion)}</strong></td>
              <td>${ecEscape(g.periodo_nombre)}</td>
              <td>${ecEscape(g.turno)}</td>
              <td>${g.total_estudiantes || 0}</td>
            </tr>
          `).join("") : `<tr><td colspan="6" style="color:var(--text-muted);">Aún no hay grupos creados.</td></tr>`}
        </tbody>
      </table>
    </div>
  `;

  const form = body.querySelector("#form-grupo");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/grupos`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderGrupos(body, inst);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }
}

async function ecRenderNomina(body, inst, q) {
  const [grpData, estData] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/grupos`),
    ecFetch(`/api/instituciones/${inst.id}/estudiantes${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  ]);
  const grupos = grpData.grupos || [];
  const estudiantes = estData.estudiantes || [];

  body.innerHTML = `
    ${inst.rol_usuario === "administrador" ? `
      <form id="form-estudiante" class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Inscribir estudiante</h3>
        <div class="form-grid">
          <div>
            <label>Tipo de identificación *</label>
            <select name="tipo_identificacion">
              <option value="V">V — Cédula venezolana</option>
              <option value="E">E — Cédula extranjera</option>
              <option value="CE">CE — Cédula Escolar</option>
            </select>
          </div>
          <div><label>Número de identificación *</label><input type="text" name="numero_identificacion" required placeholder="Sin puntos"></div>
          <div><label>Nombres *</label><input type="text" name="nombres" required></div>
          <div><label>Apellidos *</label><input type="text" name="apellidos" required></div>
          <div><label>Fecha de nacimiento</label><input type="date" name="fecha_nacimiento" min="1900-01-01" max="${ecHoyVe()}"></div>
          <div>
            <label>Grupo / Sección *</label>
            <select name="group_id" required>
              <option value="">Seleccionar...</option>
              ${grupos.map((g) => `<option value="${g.id}">${ecEscape(g.nivel)} · ${ecEscape(g.grado_anio)} ${ecEscape(g.seccion)}</option>`).join("")}
            </select>
          </div>
          <div><label>N.º de lista (opcional)</label><input type="number" min="1" name="numero_lista"></div>
        </div>
        <button type="submit" ${grupos.length === 0 ? "disabled" : ""}>Registrar y matricular</button>
      </form>
    ` : ""}

    <div style="display:flex; gap:10px; margin-bottom:10px;">
      <input type="text" id="est-search" placeholder="Filtrar por cédula, C.E., nombre o apellido..." value="${ecEscape(q)}">
      <button type="button" class="btn-secondary" id="est-search-btn">Buscar</button>
    </div>

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>ID Vigente</th><th>Lista</th><th>Estudiante</th><th>Grupo</th><th>Estado</th><th>Acciones</th></tr></thead>
        <tbody>
          ${estudiantes.length ? estudiantes.map((s) => `
            <tr>
              <td><strong>${ecEscape(s.identificacion_vigente)}</strong></td>
              <td>${s.numero_lista || "—"}</td>
              <td>${ecEscape(s.apellidos)}, ${ecEscape(s.nombres)}</td>
              <td>${ecEscape(s.nivel)} ${ecEscape(s.grado_anio)} "${ecEscape(s.seccion)}"</td>
              <td><span class="pill ${s.estado_matricula === "activo" ? "pill-green" : "pill-orange"}">${ecEscape(s.estado_matricula)}</span></td>
              <td>
                ${inst.rol_usuario === "administrador" ? `
                  <button type="button" class="btn-secondary btn-sm" data-hist-est="${s.student_id}">Historial</button>
                ` : "—"}
              </td>
            </tr>
          `).join("") : `<tr><td colspan="6" style="color:var(--text-muted);">No se encontraron estudiantes inscritos.</td></tr>`}
        </tbody>
      </table>
    </div>
    <div id="est-detail"></div>
  `;

  body.querySelector("#est-search-btn").addEventListener("click", () => {
    ecRenderNomina(body, inst, body.querySelector("#est-search").value.trim());
  });

  const form = body.querySelector("#form-estudiante");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/estudiantes`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderNomina(body, inst, q);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  body.querySelectorAll("[data-hist-est]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const sid = btn.dataset.histEst;
      const h = await ecFetch(`/api/instituciones/${inst.id}/estudiantes/${sid}/historial`);
      const det = body.querySelector("#est-detail");
      det.innerHTML = `
        <div class="card" style="margin-top:16px;">
          <h4 style="margin-top:0;">Historial confidencial del estudiante #${sid}</h4>
          <p><strong>Identificaciones anteriores:</strong> ${(h.identificaciones_anteriores || []).length ? h.identificaciones_anteriores.map((i) => `${ecEscape(i.identificacion_anterior)} → ${ecEscape(i.identificacion_nueva)} (${ecEscape(i.motivo)})`).join(" | ") : "Ninguna."}</p>
          <p><strong>Movimientos:</strong> ${(h.movimientos || []).map((m) => `${ecEscape(m.fecha_movimiento)}: ${ecEscape(m.tipo_movimiento)}`).join(" | ") || "Sin movimientos."}</p>
          <form id="form-cambiar-id" style="margin-top:10px;">
            <div class="form-grid">
              <div><label>Nuevo tipo ID</label><select name="tipo_identificacion"><option value="V">V</option><option value="E">E</option><option value="CE">CE</option></select></div>
              <div><label>Nuevo número *</label><input type="text" name="numero_identificacion" required></div>
              <div><label>Motivo *</label><input type="text" name="motivo" required placeholder="Ej.: Cedulación de menor"></div>
            </div>
            <button type="submit">Actualizar identificación vigente</button>
          </form>
        </div>
      `;
      det.querySelector("#form-cambiar-id").addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const r = await ecFetch(`/api/instituciones/${inst.id}/estudiantes/${sid}/identificacion`, {
            method: "PUT",
            body: Object.fromEntries(new FormData(e.target).entries()),
          });
          ecToast(r.mensaje, "ok");
          ecRenderNomina(body, inst, q);
        } catch (err) { ecToast(err.message, "err"); }
      });
    });
  });
}

// ============================================================================
// 5. EVALUACIÓN (3 momentos configurables · Currículo · 4 escalas · Rectificaciones)
// ============================================================================

async function ecRenderEvaluacion(cont) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(cont);

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">📊 Evaluación</h2>
      <div class="alert-info">
        Reglas activas: <strong>Inicial</strong> (descriptiva; escala oficial pendiente de validación),
        <strong>Primaria</strong> (A–E), <strong>Media General</strong> (1–20),
        <strong>Media Técnica</strong> (1–20 + rúbricas y ponderaciones configurables).
        Tres momentos pedagógicos configurables.
      </div>
      <div class="subtabs">
        <button type="button" class="subtab active" data-ev="actividades">Actividades y resultados</button>
        <button type="button" class="subtab" data-ev="momentos">Tres momentos pedagógicos</button>
        <button type="button" class="subtab" data-ev="curriculo">Currículo y rúbricas</button>
      </div>
      <div id="ev-body"></div>
    </div>
  `;

  const body = document.getElementById("ev-body");
  cont.querySelectorAll("[data-ev]").forEach((btn) => {
    btn.addEventListener("click", () => {
      cont.querySelectorAll("[data-ev]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (btn.dataset.ev === "actividades") ecRenderActividadesEval(body, inst);
      else if (btn.dataset.ev === "momentos") ecRenderMomentosEval(body, inst);
      else ecRenderCurriculoEval(body, inst);
    });
  });

  ecRenderActividadesEval(body, inst);
}

async function ecRenderMomentosEval(body, inst) {
  const perData = await ecFetch(`/api/instituciones/${inst.id}/periodos`);
  const periodos = perData.periodos || [];
  if (!periodos.length) {
    body.innerHTML = `<div class="alert-warn">Primero crea un período académico en Mi institución.</div>`;
    return;
  }
  const perId = periodos[0].id;
  const mData = await ecFetch(`/api/instituciones/${inst.id}/periodos/${perId}/momentos`);
  const momentos = mData.momentos || [];
  const esAdmin = inst.rol_usuario === "administrador";

  body.innerHTML = `
    <p style="font-size:0.86rem; color:var(--text-muted);">${ecEscape(mData.nota_normativa || "")}</p>
    <div class="card" style="margin-bottom:14px;">
      <strong style="font-size:0.86rem; color:var(--navy-900);">Aplicar denominación rápida a los 3 espacios:</strong>
      <div style="display:flex; flex-wrap:wrap; gap:8px; margin-top:8px;">
        <button type="button" class="btn-secondary btn-sm" data-preset-m="momento">1.º / 2.º / 3.º Momento</button>
        <button type="button" class="btn-secondary btn-sm" data-preset-m="lapso">1.º / 2.º / 3.º Lapso</button>
        <button type="button" class="btn-secondary btn-sm" data-preset-m="periodo">1.º / 2.º / 3.º Período</button>
      </div>
    </div>
    ${momentos.map((m) => `
      <form class="card" style="margin-bottom:12px;" data-mom-id="${m.id}" data-mom-num="${m.numero_momento}">
        <div class="form-grid">
          <div><label>Espacio #${m.numero_momento} — Nombre editable</label><input type="text" name="nombre" value="${ecEscape(m.nombre)}" maxlength="80" required ${m.estado === "cerrado" && !esAdmin ? "disabled" : ""}></div>
          <div><label>Estado</label><select name="estado" ${!esAdmin ? "disabled" : ""}><option value="abierto" ${m.estado === "abierto" ? "selected" : ""}>Abierto</option><option value="cerrado" ${m.estado === "cerrado" ? "selected" : ""}>Cerrado</option></select></div>
          <div><label>Inicio</label><input type="date" name="fecha_inicio" value="${ecEscape(m.fecha_inicio || "")}" ${!esAdmin ? "disabled" : ""}></div>
          <div><label>Fin</label><input type="date" name="fecha_fin" value="${ecEscape(m.fecha_fin || "")}" ${!esAdmin ? "disabled" : ""}></div>
        </div>
        ${m.estado === "cerrado" && !esAdmin ? `<small style="color:var(--text-muted);">Este espacio está cerrado y no admite cambios docentes.</small>` : `<button type="submit">${esAdmin ? `Guardar espacio #${m.numero_momento}` : `Guardar nombre #${m.numero_momento}`}</button>`}
      </form>
    `).join("")}
  `;

  const plantillas = {
    momento: ["Primer Momento", "Segundo Momento", "Tercer Momento"],
    lapso: ["Primer Lapso", "Segundo Lapso", "Tercer Lapso"],
    periodo: ["Primer Período", "Segundo Período", "Tercer Período"],
  };

  body.querySelectorAll("[data-preset-m]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const etiquetas = plantillas[btn.dataset.presetM];
      if (!etiquetas) return;
      try {
        for (let i = 0; i < momentos.length; i++) {
          const m = momentos[i];
          if (m.estado === "cerrado" && !esAdmin) continue;
          const payload = { nombre: etiquetas[i] };
          if (esAdmin) {
            payload.estado = m.estado;
            payload.fecha_inicio = m.fecha_inicio || "";
            payload.fecha_fin = m.fecha_fin || "";
          }
          await ecFetch(`/api/instituciones/${inst.id}/momentos/${m.id}`, {
            method: "PUT",
            body: payload,
          });
        }
        ecToast(`Denominación actualizada a "${etiquetas[0].split(" ")[1]}s".`, "ok");
        ecRenderMomentosEval(body, inst);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  body.querySelectorAll("[data-mom-id]").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const raw = Object.fromEntries(new FormData(form).entries());
        const payload = esAdmin ? raw : { nombre: raw.nombre };
        const r = await ecFetch(`/api/instituciones/${inst.id}/momentos/${form.dataset.momId}`, {
          method: "PUT",
          body: payload,
        });
        ecToast(r.mensaje, "ok");
        ecRenderMomentosEval(body, inst);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });
}

async function ecRenderCurriculoEval(body, inst) {
  const [areaD, rubD] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/curriculo`),
    ecFetch(`/api/instituciones/${inst.id}/rubricas`),
  ]);
  const areas = areaD.areas || [];
  const rubs = rubD.rubricas || [];

  body.innerHTML = `
    <div class="dash-grid">
      <form id="form-area" class="card">
        <h4 style="margin-top:0;">Área curricular configurable</h4>
        <label>Nivel *</label>
        <select name="nivel">${NIVELES_V1.map((n) => `<option value="${n}">${n}</option>`).join("")}</select>
        <label>Nombre del área / asignatura *</label>
        <input type="text" name="nombre" required placeholder="Ej.: Matemática, Lengua, Taller Técnico">
        <label>Grado / Año</label>
        <input type="text" name="grado_anio" placeholder="Opcional">
        <label>Fuente / Referencia curricular</label>
        <input type="text" name="fuente_referencia" placeholder="Indique documento oficial">
        <button type="submit" ${inst.rol_usuario !== "administrador" ? "disabled" : ""}>Agregar área</button>
      </form>

      <form id="form-rubrica" class="card">
        <h4 style="margin-top:0;">Rúbrica técnica (Media Técnica)</h4>
        <label>Nombre de rúbrica *</label>
        <input type="text" name="nombre" required placeholder="Ej.: Práctica de laboratorio">
        <label>Criterio 1 *</label>
        <input type="text" name="criterio_1" required placeholder="Ej.: Precisión técnica">
        <label>Ponderación criterio 1 (%)</label>
        <input type="number" name="peso_1" min="0" max="100" step="1" placeholder="Sin % universal impuesto" required>
        <button type="submit">Guardar rúbrica</button>
      </form>
    </div>

    <div class="card" style="margin-top:16px;">
      <h4 style="margin-top:0;">Áreas registradas (${areas.length})</h4>
      ${areas.map((a) => `<span class="pill pill-blue" style="margin:3px;">${ecEscape(a.nivel)}: ${ecEscape(a.nombre)}</span>`).join("") || "<p style='color:var(--text-muted);'>Sin áreas registradas.</p>"}
      <h4 style="margin:14px 0 6px;">Rúbricas técnicas (${rubs.length})</h4>
      ${rubs.map((r) => `<p style="font-size:0.86rem;">• <strong>${ecEscape(r.nombre)}</strong>: ${(r.criterios || []).map((c) => `${ecEscape(c.criterio)} (${c.ponderacion}%)`).join(", ")}</p>`).join("") || "<p style='color:var(--text-muted);'>Sin rúbricas técnicas.</p>"}
    </div>
  `;

  body.querySelector("#form-area").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await ecFetch(`/api/instituciones/${inst.id}/curriculo`, {
        method: "POST",
        body: Object.fromEntries(new FormData(e.target).entries()),
      });
      ecToast(r.mensaje, "ok");
      ecRenderCurriculoEval(body, inst);
    } catch (err) { ecToast(err.message, "err"); }
  });

  body.querySelector("#form-rubrica").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.target).entries());
    try {
      const r = await ecFetch(`/api/instituciones/${inst.id}/rubricas`, {
        method: "POST",
        body: { nombre: f.nombre, criterios: [{ criterio: f.criterio_1, ponderacion: Number(f.peso_1), puntaje_maximo: 20 }] },
      });
      ecToast(r.advertencia || r.mensaje, r.advertencia ? "warn" : "ok");
      ecRenderCurriculoEval(body, inst);
    } catch (err) { ecToast(err.message, "err"); }
  });
}

async function ecRenderActividadesEval(body, inst) {
  const [grpD, areaD, perD, actD] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/grupos`),
    ecFetch(`/api/instituciones/${inst.id}/curriculo`),
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
    ecFetch(`/api/instituciones/${inst.id}/actividades`),
  ]);
  const grupos = grpD.grupos || [];
  const areas = areaD.areas || [];
  const periodos = perD.periodos || [];
  const acts = actD.actividades || [];
  let momentos = [];
  if (periodos.length) {
    const md = await ecFetch(`/api/instituciones/${inst.id}/periodos/${periodos[0].id}/momentos`);
    momentos = md.momentos || [];
  }

  body.innerHTML = `
    <form id="form-act" class="card" style="margin-bottom:16px;">
      <h4 style="margin-top:0;">Nueva actividad / situación de aprendizaje</h4>
      <div class="form-grid">
        <div><label>Grupo *</label><select name="group_id" required>${grupos.map((g) => `<option value="${g.id}">${ecEscape(g.nivel)} · ${ecEscape(g.grado_anio)} ${ecEscape(g.seccion)}</option>`).join("")}</select></div>
        <div><label>Área *</label><select name="curriculum_area_id" required>${areas.map((a) => `<option value="${a.id}">${ecEscape(a.nombre)} (${ecEscape(a.nivel)})</option>`).join("")}</select></div>
        <div><label>Momento pedagógico *</label><select name="moment_id" required>${momentos.map((m) => `<option value="${m.id}">${ecEscape(m.nombre)}</option>`).join("")}</select></div>
        <div><label>Título *</label><input type="text" name="titulo" required placeholder="Ej.: Taller práctico / Observación"></div>
        <div><label>Instrumento</label><input type="text" name="instrumento" value="registro_descriptivo"></div>
        <div><label>Fecha</label><input type="date" name="fecha_actividad"></div>
      </div>
      <button type="submit" ${!grupos.length || !areas.length || !momentos.length ? "disabled" : ""}>Crear actividad</button>
    </form>

    <div class="table-wrap">
      <table class="ec-table">
        <thead><tr><th>Actividad</th><th>Grupo</th><th>Momento</th><th>Escala</th><th>Acción</th></tr></thead>
        <tbody>
          ${acts.length ? acts.map((a) => `
            <tr>
              <td><strong>${ecEscape(a.titulo)}</strong><br><small>${ecEscape(a.area_nombre)}</small></td>
              <td>${ecEscape(a.nivel)} ${ecEscape(a.grado_anio)} ${ecEscape(a.seccion)}</td>
              <td>${ecEscape(a.momento_nombre)}</td>
              <td><span class="pill pill-purple">${ecEscape(a.escala_tipo)}</span></td>
              <td><button type="button" class="btn-primary btn-sm" data-open-act="${a.id}">Cargar resultados</button></td>
            </tr>
          `).join("") : `<tr><td colspan="5" style="color:var(--text-muted);">Sin actividades registradas.</td></tr>`}
        </tbody>
      </table>
    </div>
    <div id="eval-results-box"></div>
  `;

  body.querySelector("#form-act").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const r = await ecFetch(`/api/instituciones/${inst.id}/actividades`, {
        method: "POST",
        body: Object.fromEntries(new FormData(e.target).entries()),
      });
      ecToast(r.mensaje, "ok");
      ecRenderActividadesEval(body, inst);
    } catch (err) { ecToast(err.message, "err"); }
  });

  body.querySelectorAll("[data-open-act]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const actId = btn.dataset.openAct;
      const resData = await ecFetch(`/api/instituciones/${inst.id}/actividades/${actId}/resultados`);
      const act = resData.actividad;
      const filas = resData.resultados || [];
      const box = body.querySelector("#eval-results-box");

      box.innerHTML = `
        <form id="form-resultados" class="card" style="margin-top:16px;">
          <h4 style="margin-top:0;">Resultados: ${ecEscape(act.titulo)} (${ecEscape(act.nivel)})</h4>
          <div class="table-wrap">
            <table class="ec-table">
              <thead><tr><th>ID Vigente</th><th>Estudiante</th><th>Valor (${ecEscape(act.escala_tipo)})</th><th>Observación descriptiva</th></tr></thead>
              <tbody>
                ${filas.map((f) => `
                  <tr data-sid="${f.student_id}">
                    <td><strong>${ecEscape(f.identificacion_vigente)}</strong></td>
                    <td>${ecEscape(f.apellidos)}, ${ecEscape(f.nombres)}</td>
                    <td>
                      ${act.nivel === "Inicial"
                        ? `<small style="color:var(--text-muted);">Solo descriptiva</small>`
                        : act.nivel === "Primaria"
                          ? `<select class="inp-cual"><option value="">—</option>${["A", "B", "C", "D", "E"].map((l) => `<option value="${l}" ${f.valor_cualitativo === l ? "selected" : ""}>${l}</option>`).join("")}</select>`
                          : `<input type="number" class="inp-num" min="1" max="20" step="0.5" value="${f.valor_numerico ?? ""}">`
                      }
                    </td>
                    <td><input type="text" class="inp-obs" value="${ecEscape(f.observacion_descriptiva || "")}" placeholder="Evidencia / observación"></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
          <button type="submit">Guardar resultados</button>
        </form>
      `;

      box.querySelector("#form-resultados").addEventListener("submit", async (e) => {
        e.preventDefault();
        const resultados = Array.from(box.querySelectorAll("tr[data-sid]")).map((tr) => ({
          student_id: Number(tr.dataset.sid),
          valor_cualitativo: tr.querySelector(".inp-cual")?.value || null,
          valor_numerico: tr.querySelector(".inp-num")?.value ? Number(tr.querySelector(".inp-num").value) : null,
          observacion_descriptiva: tr.querySelector(".inp-obs")?.value || "",
        }));
        try {
          const r = await ecFetch(`/api/instituciones/${inst.id}/actividades/${actId}/resultados`, {
            method: "POST",
            body: { resultados },
          });
          ecToast(r.mensaje, "ok");
        } catch (err) { ecToast(err.message, "err"); }
      });
    });
  });
}

// ============================================================================
// 6. BOLETINES E INFORMES (3 momentos · Versionado · PDF local offline)
// ============================================================================

async function ecRenderBoletines(cont) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(cont);

  const [perD, grpD, estD, bolD] = await Promise.all([
    ecFetch(`/api/instituciones/${inst.id}/periodos`),
    ecFetch(`/api/instituciones/${inst.id}/grupos`),
    ecFetch(`/api/instituciones/${inst.id}/estudiantes`),
    ecFetch(`/api/instituciones/${inst.id}/boletines`),
  ]);

  const periodos = perD.periodos || [];
  const grupos = grpD.grupos || [];
  const estudiantes = estD.estudiantes || [];
  const boletines = bolD.boletines || [];

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">📋 Boletines e informes</h2>
      <div class="alert-info">
        Estructura de <strong>tres momentos pedagógicos configurables</strong>, con identificación vigente del estudiante,
        escala propia del nivel y generación de <strong>PDF 100% local sin conexión</strong>.
        Los formatos oficiales definitivos están sujetos a validación normativa MPPE.
      </div>

      ${inst.rol_usuario === "administrador" ? `
        <form id="form-emitir-boletin" class="card" style="margin-bottom:16px;">
          <h3 style="margin-top:0;">Emitir o rectificar boletín</h3>
          <div class="form-grid">
            <div><label>Estudiante *</label><select name="student_id" required>${estudiantes.map((s) => `<option value="${s.student_id}" data-grp="${s.group_id}" data-per="${s.academic_period_id}">${ecEscape(s.identificacion_vigente)} — ${ecEscape(s.apellidos)}, ${ecEscape(s.nombres)}</option>`).join("")}</select></div>
            <div><label>Grupo *</label><select name="group_id" required>${grupos.map((g) => `<option value="${g.id}">${ecEscape(g.nivel)} ${ecEscape(g.grado_anio)} ${ecEscape(g.seccion)}</option>`).join("")}</select></div>
            <div><label>Período *</label><select name="academic_period_id" required>${periodos.map((p) => `<option value="${p.id}">${ecEscape(p.nombre)}</option>`).join("")}</select></div>
            <div><label>Motivo (obligatorio si es rectificación)</label><input type="text" name="motivo_rectificacion" placeholder="Dejar vacío para v1"></div>
          </div>
          <button type="submit" ${!estudiantes.length ? "disabled" : ""}>Emitir boletín versionado</button>
        </form>
      ` : ""}

      <div class="table-wrap">
        <table class="ec-table">
          <thead><tr><th>ID Vigente</th><th>Estudiante</th><th>Nivel / Grupo</th><th>Versión</th><th>Estado</th><th>Acciones</th></tr></thead>
          <tbody>
            ${boletines.length ? boletines.map((b) => `
              <tr>
                <td><strong>${ecEscape(b.identificacion_vigente)}</strong></td>
                <td>${ecEscape(b.apellidos)}, ${ecEscape(b.nombres)}</td>
                <td>${ecEscape(b.nivel)} ${ecEscape(b.grado_anio)} ${ecEscape(b.seccion)}</td>
                <td>v${b.version_number}</td>
                <td><span class="pill ${b.estado === "rectificado" ? "pill-orange" : "pill-green"}">${ecEscape(b.estado)}</span></td>
                <td>
                  <button type="button" class="btn-secondary btn-sm" data-ver-bol="${b.id}">Vista previa</button>
                  <button type="button" class="btn-primary btn-sm" style="margin:0;" data-ec-download="/api/instituciones/${inst.id}/boletines/${b.id}/pdf" data-ec-filename="Boletin_${ecEscape(b.identificacion_vigente)}_v${b.version_number}.pdf">PDF local</button>
                </td>
              </tr>
            `).join("") : `<tr><td colspan="6" style="color:var(--text-muted);">No hay boletines emitidos aún.</td></tr>`}
          </tbody>
        </table>
      </div>
      <div id="bol-preview"></div>
    </div>
  `;

  const form = cont.querySelector("#form-emitir-boletin");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/instituciones/${inst.id}/boletines`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderBoletines(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  cont.querySelectorAll("[data-ver-bol]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const b = await ecFetch(`/api/instituciones/${inst.id}/boletines/${btn.dataset.verBol}`);
      const s = b.snapshot;
      const ms = s.momentos || [];
      cont.querySelector("#bol-preview").innerHTML = `
        <div class="boletin-preview">
          <div class="tricolor-bar"></div>
          <div class="boletin-header">
            <h3 style="margin:0;">${ecEscape(s.institucion.nombre)} — Boletín v${s.version_number}</h3>
            <small>${ecEscape(s.estudiante.nombre_completo)} · ID vigente: ${ecEscape(s.estudiante.identificacion_vigente)} · ${ecEscape(s.contexto.nivel)} ${ecEscape(s.contexto.grado_anio)} "${ecEscape(s.contexto.seccion)}"</small>
          </div>
          <div class="boletin-body">
            <table class="ec-table">
              <thead><tr><th>Área</th>${ms.map((m) => `<th>${ecEscape(m.nombre)}</th>`).join("")}<th>Resumen</th></tr></thead>
              <tbody>
                ${(s.areas || []).map((a) => `
                  <tr>
                    <td><strong>${ecEscape(a.area)}</strong></td>
                    ${ms.map((m) => {
                      const cell = (a.momentos || {})[String(m.numero)] || {};
                      return `<td>${ecEscape(cell.valor ?? cell.observacion ?? "—")}</td>`;
                    }).join("")}
                    <td><strong>${ecEscape(a.resumen ?? "—")}</strong></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
            <p style="font-size:0.76rem; color:var(--text-muted); margin-top:12px;">
              SHA-256: <code>${ecEscape(b.sha256.slice(0, 28))}…</code> · Modelo operativo interno; formato oficial sujeto a validación normativa MPPE.
            </p>
          </div>
        </div>
      `;
    });
  });
}

// ============================================================================
// 7. DOCUMENTACIÓN OPERATIVA v1 (Centro de Recursos pospuesto a Etapa 2)
// ============================================================================

async function ecRenderDocumentacion(cont) {
  const inst = ecInstitucionActiva();
  if (!inst) return ecRenderAvisoSinInstitucion(cont);
  const data = await ecFetch(`/api/instituciones/${inst.id}/documentacion`);
  const docs = data.documentos || [];

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">📁 Documentación operativa</h2>
      <div class="alert-info">
        Alcance v1: documentos institucionales, estudiantiles (acceso restringido) y plantillas internas.
        El Centro de Recursos / Biblioteca ampliada permanece pospuesto para una segunda etapa.
      </div>
      ${inst.rol_usuario === "administrador" ? `
        <form id="form-doc-op" class="card" style="margin-bottom:16px;">
          <h4 style="margin-top:0;">Subir documento (PDF/JPG/JPEG/PNG · máx. 10 MB)</h4>
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" required></div>
            <div><label>Alcance</label><select name="alcance"><option value="institucional">Institucional</option><option value="plantilla_interna">Plantilla interna</option><option value="estudiantil">Estudiantil (restringido)</option></select></div>
            <div><label>Categoría</label><input type="text" name="categoria" value="operativo"></div>
            <div><label>Archivo o foto de cámara *</label><input type="file" name="archivo" accept=".pdf,.jpg,.jpeg,.png,image/*" capture="environment" required></div>
          </div>
          <p style="font-size:0.78rem; color:var(--text-muted); margin:6px 0 0;">
            Al adjuntar imágenes desde la cámara, recuerda resguardar la privacidad e intimidad de niñas, niños y adolescentes (LOPNNA / acceso restringido).
          </p>
          <button type="submit">Almacenar documento</button>
        </form>
      ` : ""}
      <div class="table-wrap">
        <table class="ec-table">
          <thead><tr><th>Título</th><th>Alcance</th><th>Archivo</th><th>Tamaño</th><th>Descargar</th></tr></thead>
          <tbody>
            ${docs.length ? docs.map((d) => `
              <tr>
                <td><strong>${ecEscape(d.titulo)}</strong></td>
                <td><span class="pill pill-blue">${ecEscape(d.alcance)}</span></td>
                <td>${ecEscape(d.nombre_archivo)}</td>
                <td>${Math.round((d.tamano_bytes || 0) / 1024)} KB</td>
                <td><button type="button" class="btn-secondary btn-sm" data-ec-download="/api/instituciones/${inst.id}/documentacion/${d.id}/descargar" data-ec-filename="${ecEscape(d.nombre_archivo)}">Descargar</button></td>
              </tr>
            `).join("") : `<tr><td colspan="5" style="color:var(--text-muted);">No hay documentos operativos registrados.</td></tr>`}
          </tbody>
        </table>
      </div>
    </div>
  `;

  const form = cont.querySelector("#form-doc-op");
  if (form) {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(form);
        const r = await ecFetch(`/api/instituciones/${inst.id}/documentacion`, { method: "POST", body: fd });
        ecToast(r.mensaje, "ok");
        ecRenderDocumentacion(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }
}

// ============================================================================
// 8. MI PERFIL PROFESIONAL (limpio — sin seguidores, likes ni posts sociales)
// ============================================================================

async function ecRenderPerfilResumen(cont) {
  const u = EC.user || {};
  cont.innerHTML = `
    <div class="module-panel">
      <div style="display:flex; align-items:center; gap:18px; flex-wrap:wrap;">
        <div class="avatar-circle" style="width:72px; height:72px; font-size:1.6rem;">${ecEscape(ecInicialesUsuario(u))}</div>
        <div>
          <h2 style="margin:0; color:var(--navy-900);">${ecEscape(u.nombres)} ${ecEscape(u.apellidos)}</h2>
          <p style="margin:4px 0; color:var(--text-muted);">Cédula: <strong>${ecEscape(u.cedula)}</strong> · ${ecEscape(u.email)}</p>
          <span class="pill pill-green">Cuenta activa</span>
          ${(u.roles_plataforma || []).map((r) => `<span class="pill pill-purple" style="margin-left:4px;">${ecEscape(r)}</span>`).join("")}
        </div>
      </div>
      <div class="card" style="margin-top:18px;">
        <h3 style="margin-top:0;">Instituciones vinculadas</h3>
        ${EC.institutions.length
          ? EC.institutions.map((i) => `<p style="margin:6px 0;">• <strong>${ecEscape(i.nombre)}</strong> — ${ecEscape(i.rol_usuario)}</p>`).join("")
          : `<p style="color:var(--text-muted);">No estás vinculado a ninguna institución todavía.</p>`}
        <button type="button" class="btn-primary" id="btn-editar-expediente">Abrir mi expediente docente →</button>
      </div>
    </div>
  `;
  cont.querySelector("#btn-editar-expediente").addEventListener("click", () => ecNavegar("docentes"));
}

// ============================================================================
// 9. CONFIGURACIÓN / PLATAFORMA (Cuentas · Calendarios oficiales · Respaldos · Sync)
// ============================================================================

async function ecRenderPlataforma(cont) {
  const esSuper = ecTieneRolPlataforma("superadmin");
  const esCalMgr = ecTieneRolPlataforma("calendar_manager");

  const secciones = [];

  if (esSuper) {
    const [usrD, bkpD, audD, comD, persD] = await Promise.all([
      ecFetch("/api/plataforma/usuarios"),
      ecFetch("/api/plataforma/respaldos"),
      ecFetch("/api/plataforma/auditoria?limite=30"),
      ecFetch("/api/plataforma/comunicados"),
      ecFetch("/api/plataforma/persistencia"),
    ]);
    const bdPers = persD.base_datos || {};
    const arPers = persD.archivos || {};
    secciones.push(`
      <div class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">🗄️ Estado de persistencia en la nube</h3>
        <div class="${bdPers.disco_potencialmente_efimero && !bdPers.turso_configurado && !bdPers.postgres_url_configurada ? "alert-warn" : "alert-info"}" style="margin-bottom:10px;">
          ${ecEscape(bdPers.aviso || "")}
        </div>
        <div class="form-grid" style="font-size:0.84rem;">
          <div>
            <strong>Base de datos:</strong> ${ecEscape(bdPers.motor_activo)}<br>
            <span class="pill ${bdPers.turso_configurado ? "pill-green" : "pill-blue"}">Turso: ${bdPers.turso_configurado ? "env listo" : "no configurado"}</span>
            <span class="pill ${bdPers.postgres_url_configurada ? "pill-green" : "pill-blue"}">Supabase/PG: ${bdPers.postgres_url_configurada ? "env listo" : "no configurado"}</span>
          </div>
          <div>
            <strong>Archivos / PDFs:</strong> ${ecEscape(arPers.proveedor_activo)}<br>
            <span class="pill ${arPers.supabase_storage_listo ? "pill-green" : "pill-blue"}">Supabase Storage: ${arPers.supabase_storage_listo ? "listo" : "no configurado"}</span>
            <span class="pill ${arPers.cloudinary_listo ? "pill-green" : "pill-blue"}">Cloudinary: ${arPers.cloudinary_listo ? "listo" : "no configurado"}</span>
          </div>
        </div>
        <p style="font-size:0.78rem; color:var(--text-muted); margin:8px 0 0;">
          Variables seguras soportadas en el servidor: <code>STORAGE_BACKEND</code> (<code>local</code> | <code>supabase</code> | <code>cloudinary</code>), <code>SUPABASE_URL</code>, <code>SUPABASE_SERVICE_KEY</code>, <code>SUPABASE_BUCKET</code>, <code>CLOUDINARY_CLOUD_NAME</code>, <code>CLOUDINARY_API_KEY</code>, <code>CLOUDINARY_API_SECRET</code>, <code>TURSO_DATABASE_URL</code>, <code>TURSO_AUTH_TOKEN</code>.
        </p>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">📢 Publicar comunicado o aviso oficial (Notificaciones)</h3>
        <p style="font-size:0.84rem; color:var(--text-muted); margin-top:-4px;">
          Como superadministrador puedes enviar avisos a todos los usuarios. Si corresponde a una resolución del MPPE o del Estado, selecciona <strong>Aviso oficial de referencia</strong> e indica la fuente verificable.
        </p>
        <form id="form-publicar-comunicado">
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" maxlength="160" required placeholder="Ej.: Inicio de orientaciones del año escolar"></div>
            <div>
              <label>Tipo *</label>
              <select name="tipo">
                <option value="comunicado_plataforma">Comunicado de plataforma</option>
                <option value="aviso_oficial_referencia">Aviso oficial de referencia (requiere fuente)</option>
                <option value="actualizacion">Actualización de la app</option>
                <option value="alerta_sistema">Alerta del sistema</option>
              </select>
            </div>
            <div>
              <label>Prioridad</label>
              <select name="prioridad">
                <option value="normal">Normal</option>
                <option value="importante">Importante</option>
                <option value="urgente">Urgente</option>
              </select>
            </div>
            <div>
              <label>Audiencia</label>
              <select name="audiencia">
                <option value="todos">Todos los usuarios</option>
                <option value="docentes">Solo docentes</option>
                <option value="administradores">Solo administradores</option>
              </select>
            </div>
            <div><label>Fuente oficial (MPPE / Gaceta)</label><input type="text" name="fuente_oficial" placeholder="Obligatorio para avisos oficiales"></div>
            <div><label>Enlace de referencia (opcional)</label><input type="text" name="enlace_referencia" placeholder="https://..."></div>
          </div>
          <label>Mensaje *</label>
          <textarea name="mensaje" maxlength="4000" required placeholder="Redacta el aviso claro y respetuoso..."></textarea>
          <div style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn-secondary" id="btn-preview-com">Vista previa</button>
            <button type="submit">Publicar y notificar →</button>
          </div>
        </form>
        <div id="com-preview-box" style="margin-top:12px;"></div>
        <div style="margin-top:14px;">
          ${(comD.comunicados || []).map((c) => `
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:8px 0; border-bottom:1px solid #eef2f7; font-size:0.84rem; flex-wrap:wrap;">
              <div>
                <strong>${ecEscape(c.titulo)}</strong>
                <span class="pill ${c.estado === "publicado" ? "pill-green" : "pill-blue"}" style="margin-left:4px;">${ecEscape(c.estado)}</span>
                <span class="pill pill-purple" style="margin-left:4px;">${c.lecturas || 0} lecturas</span>
                <br><small style="color:var(--text-muted);">${ecEscape(c.tipo)} · ${ecEscape(c.audiencia)} · ${ecEscape(String(c.creado_en).slice(0, 16))}</small>
              </div>
              <div style="display:flex; gap:6px; flex-wrap:wrap;">
                <button type="button" class="btn-secondary btn-sm" data-ver-lecturas="${c.id}">Ver lecturas</button>
                ${c.estado === "publicado" ? `<button type="button" class="btn-secondary btn-sm" data-arch-com="${c.id}">Archivar</button>` : ""}
              </div>
            </div>
          `).join("") || `<p style="color:var(--text-muted); font-size:0.84rem;">No hay comunicados publicados todavía.</p>`}
        </div>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <div class="card-head" style="flex-wrap:wrap;">
          <h3 style="margin:0;">Gestión de cuentas de usuario</h3>
          ${usrD.pendientes ? `<span class="pill pill-orange">${usrD.pendientes} pendiente(s) por verificar</span>` : `<span class="pill pill-green">Sin pendientes</span>`}
        </div>
        <div class="table-wrap">
          <table class="ec-table">
            <thead><tr><th>ID</th><th>Cédula</th><th>Nombre</th><th>Correo</th><th>Estado</th><th>Acciones</th></tr></thead>
            <tbody>
              ${(usrD.usuarios || []).map((u) => `
                <tr>
                  <td>${u.id}</td>
                  <td>${ecEscape(u.cedula)}</td>
                  <td>${ecEscape(u.nombres)} ${ecEscape(u.apellidos)}</td>
                  <td>${ecEscape(u.email)}</td>
                  <td><span class="pill ${u.estado === "activo" ? "pill-green" : u.estado === "pendiente" ? "pill-orange" : "pill-red"}">${ecEscape(u.estado)}</span></td>
                  <td>
                    ${u.estado !== "activo" ? `<button type="button" class="btn-success btn-sm" data-usr-est="${u.id}" data-nuevo="activo">${u.estado === "pendiente" ? "Aprobar y activar" : "Reactivar"}</button>` : ""}
                    ${u.estado !== "suspendido" && (!EC.user || u.id !== EC.user.id) ? `<button type="button" class="btn-danger btn-sm" data-usr-est="${u.id}" data-nuevo="suspendido">Suspender</button>` : ""}
                    <button type="button" class="btn-secondary btn-sm" data-usr-rst="${u.id}">Código recuperación</button>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card" style="margin-bottom:16px;">
        <div class="card-head" style="flex-wrap:wrap;">
          <h3 style="margin:0;">Respaldos coherentes (SQLite + documentos + SHA-256)</h3>
          <button type="button" class="btn-primary btn-sm" id="btn-crear-respaldo" style="margin:0;">Crear respaldo ahora</button>
        </div>
        ${(bkpD.respaldos || []).map((b) => {
          const stem = String(b.archivo || "").replace(/\.zip$/i, "");
          return `
          <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; padding:8px 0; border-bottom:1px solid #eef2f7; font-size:0.84rem; flex-wrap:wrap;">
            <div>
              <strong>${ecEscape(b.archivo)}</strong> (${Math.round(b.tamano_bytes / 1024)} KB)
              ${b.sha256 ? `<br><small style="color:var(--text-muted); font-family:monospace;">SHA-256: ${ecEscape(String(b.sha256).slice(0, 20))}…</small>` : ""}
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              <button type="button" class="btn-primary btn-sm" style="margin:0;" data-ec-download="/api/plataforma/respaldos/${encodeURIComponent(b.archivo)}/descargar" data-ec-filename="${ecEscape(b.archivo)}">.ZIP completo</button>
              <button type="button" class="btn-secondary btn-sm" data-ec-download="/api/plataforma/respaldos/${encodeURIComponent(b.archivo)}/sqlite" data-ec-filename="${ecEscape(stem)}.db">.DB SQLite</button>
              <button type="button" class="btn-secondary btn-sm" data-ec-download="/api/plataforma/respaldos/${encodeURIComponent(b.archivo)}/sha256" data-ec-filename="${ecEscape(b.archivo)}.sha256">.SHA256</button>
            </div>
          </div>`;
        }).join("") || `<p style="color:var(--text-muted); font-size:0.86rem;">Sin respaldos generados desde la interfaz aún.</p>`}
      </div>

      <div class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Auditoría reciente (inmutable)</h3>
        ${(audD.auditoria || []).slice(0, 12).map((a) => `<p style="font-size:0.82rem; margin:4px 0;">• [${ecEscape(String(a.creado_en).slice(0, 16))}] <strong>${ecEscape(a.modulo)}</strong> · ${ecEscape(a.accion)} (${ecEscape(a.nombres || "Sistema")})</p>`).join("") || `<p style="color:var(--text-muted);">Sin registros.</p>`}
      </div>
    `);
  }

  if (esCalMgr) {
    const calD = await ecFetch("/api/calendarios");
    secciones.push(`
      <div class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Gestión técnica de calendarios oficiales</h3>
        <p style="font-size:0.84rem; color:var(--text-muted);">Registre únicamente resoluciones oficiales verificadas. No invente fechas ni feriados.</p>
        <form id="form-cal-oficial" class="form-grid" style="margin-bottom:12px;">
          <div><label>Año escolar *</label><input type="text" name="anio_escolar" required placeholder="2026-2027"></div>
          <div><label>Nombre *</label><input type="text" name="nombre" required placeholder="Calendario Escolar MPPE"></div>
          <div><label>Jurisdicción</label><select name="jurisdiccion"><option value="nacional">Nacional</option><option value="estadal">Estadal</option><option value="municipal">Municipal</option></select></div>
          <div style="display:flex; align-items:end;"><button type="submit">Registrar calendario</button></div>
        </form>
        ${(calD.calendarios || []).map((c) => `
          <div class="education-item">
            <strong>${ecEscape(c.anio_escolar)} · ${ecEscape(c.nombre)} (${ecEscape(c.jurisdiccion)})</strong>
            ${(c.versiones || []).map((v) => `
              <div style="margin-top:6px; font-size:0.84rem;">
                v${v.version_number} — ${ecEscape(v.nombre_version)} <span class="pill pill-blue">${ecEscape(v.estado)}</span>
                ${v.estado === "borrador" ? `<button type="button" class="btn-success btn-sm" data-pub-ver="${v.id}">Publicar</button>` : ""}
              </div>
            `).join("")}
            <form data-new-ver="${c.id}" class="form-grid" style="margin-top:10px;">
              <input type="text" name="nombre_version" placeholder="Nombre versión" required>
              <input type="text" name="organismo_emisor" placeholder="Organismo emisor oficial" required>
              <input type="text" name="fuente_oficial" placeholder="Gaceta / Resolución / URL" required>
              <input type="date" name="fecha_inicio_vigencia" required>
              <input type="date" name="fecha_fin_vigencia" required>
              <button type="submit" class="btn-sm">Añadir borrador</button>
            </form>
          </div>
        `).join("")}
      </div>
    `);
  }

  const syncEstado = await ecFetch("/api/sync/estado");
  const syncConf = await ecFetch("/api/sync/conflictos");

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">⚙️ Configuración y plataforma</h2>
      <div class="card" style="margin-bottom:16px;">
        <h3 style="margin-top:0;">Estado offline-first y sincronización</h3>
        <p style="font-size:0.88rem;">
          Modo: <strong>${ecEscape(syncEstado.modo)}</strong> ·
          Pendientes: <strong>${syncEstado.operaciones_pendientes}</strong> ·
          Conflictos abiertos: <strong>${syncEstado.conflictos_abiertos}</strong>
        </p>
        ${(syncConf.conflictos || []).length ? (syncConf.conflictos || []).map((c) => `
          <div class="alert-warn">
            Conflicto #${c.id} (${ecEscape(c.entity_type)}) — Estado: <strong>${ecEscape(c.estado)}</strong>
          </div>
        `).join("") : `<p style="color:var(--text-muted); font-size:0.84rem;">No hay conflictos de sincronización pendientes.</p>`}
      </div>
      ${secciones.join("") || `<div class="alert-info">Los paneles de administración global requieren rol <code>superadmin</code> o <code>calendar_manager</code>.</div>`}
    </div>
  `;

  const formCom = cont.querySelector("#form-publicar-comunicado");
  const btnPrevCom = cont.querySelector("#btn-preview-com");
  if (btnPrevCom && formCom) {
    btnPrevCom.addEventListener("click", () => {
      const d = Object.fromEntries(new FormData(formCom).entries());
      const box = cont.querySelector("#com-preview-box");
      if (!box) return;
      const color = d.prioridad === "urgente" ? "var(--red-600)" : d.prioridad === "importante" ? "var(--orange-500)" : "var(--blue-600)";
      box.innerHTML = `
        <div class="card" style="border-left:4px solid ${color}; background:#f8fafc;">
          <small style="color:var(--text-muted); font-weight:700;">VISTA PREVIA (Audiencia: ${ecEscape(d.audiencia || "todos")})</small>
          <div style="margin-top:4px;">
            <span class="pill ${d.tipo === "aviso_oficial_referencia" ? "pill-orange" : "pill-blue"}">${ecEscape((d.tipo || "").replace(/_/g, " "))}</span>
            <span class="pill pill-red" style="margin-left:4px;">Nueva</span>
          </div>
          <h4 style="margin:6px 0 4px; color:var(--navy-900);">${ecEscape(d.titulo || "(Sin título)")}</h4>
          <p style="margin:4px 0; white-space:pre-line; font-size:0.88rem;">${ecEscape(d.mensaje || "(Sin mensaje)")}</p>
          ${d.fuente_oficial ? `<p style="font-size:0.8rem; margin:6px 0 0;"><strong>Fuente oficial:</strong> ${ecEscape(d.fuente_oficial)}</p>` : ""}
        </div>`;
    });
  }
  if (formCom) {
    formCom.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch("/api/plataforma/comunicados", {
          method: "POST",
          body: Object.fromEntries(new FormData(formCom).entries()),
        });
        ecToast(r.mensaje, "ok");
        await ecRefrescarNotificaciones(true);
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  cont.querySelectorAll("[data-ver-lecturas]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const d = await ecFetch(`/api/plataforma/comunicados/${btn.dataset.verLecturas}/lecturas`);
        const filas = (d.lecturas || []).map((l) => `• ${l.nombres || ""} ${l.apellidos || ""} (${l.cedula || l.email}) — ${String(l.leido_en).slice(0, 16)}`).join("\n");
        await ecConfirm(
          `Lecturas: ${d.total_lecturas} / ${d.total_usuarios_activos} activos`,
          filas || "Aún ningún usuario ha marcado este comunicado como leído.",
          "Cerrar"
        );
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-arch-com]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/plataforma/comunicados/${btn.dataset.archCom}/archivar`, { method: "PUT" });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-usr-est]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/plataforma/usuarios/${btn.dataset.usrEst}/estado`, {
          method: "PUT",
          body: { estado: btn.dataset.nuevo, motivo: "Acción desde consola plataforma" },
        });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-usr-rst]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/plataforma/usuarios/${btn.dataset.usrRst}/token-recuperacion`, { method: "POST" });
        await ecConfirm("Código temporal generado", `Entrega este código de un solo uso al usuario: ${r.codigo_temporal} (expira: ${r.expira_en_utc} UTC)`, "Entendido");
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  const btnBkp = cont.querySelector("#btn-crear-respaldo");
  if (btnBkp) {
    btnBkp.addEventListener("click", async () => {
      try {
        const r = await ecFetch("/api/plataforma/respaldos/crear", { method: "POST" });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  const formCal = cont.querySelector("#form-cal-oficial");
  if (formCal) {
    formCal.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch("/api/calendarios", { method: "POST", body: Object.fromEntries(new FormData(formCal).entries()) });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  cont.querySelectorAll("[data-new-ver]").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch(`/api/calendarios/${form.dataset.newVer}/versiones`, {
          method: "POST",
          body: Object.fromEntries(new FormData(form).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-pub-ver]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/calendarios/versiones/${btn.dataset.pubVer}/estado`, {
          method: "PUT",
          body: { estado: "publicado", observaciones: "Publicación oficial verificada." },
        });
        ecToast(r.mensaje, "ok");
        ecRenderPlataforma(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });
}

// ============================================================================
// 9B. NOTIFICACIONES, COMUNICADOS Y COLA OFFLINE DEL DISPOSITIVO
// ============================================================================

async function ecRenderNotificaciones(cont) {
  const data = await ecFetch("/api/notificaciones");
  const lista = data.notificaciones || [];
  const outbox = window.ECOffline && EC.user ? await ECOffline.outboxList(EC.user.id) : [];
  const permEstado = "Notification" in window ? Notification.permission : "unsupported";

  cont.innerHTML = `
    <div class="module-panel">
      <div class="card-head" style="flex-wrap:wrap;">
        <h2 style="margin:0; color:var(--navy-900);">🔔 Notificaciones y comunicados</h2>
        ${permEstado === "default" ? `<button type="button" class="btn-primary btn-sm" id="btn-enable-notif" style="margin:0;">Activar avisos en este dispositivo</button>` : ""}
      </div>
      <p style="font-size:0.86rem; color:var(--text-muted); margin-top:4px;">
        Aquí llegan los comunicados publicados por el superadministrador y los avisos oficiales de referencia (con su fuente verificable).
      </p>

      ${permEstado === "granted" ? `<div class="alert-info">Las notificaciones de este dispositivo están activadas.</div>` : ""}

      <div style="margin-top:12px;">
        ${lista.length ? lista.map((n) => `
          <div class="card" style="margin-bottom:12px; border-left:4px solid ${n.prioridad === "urgente" ? "var(--red-600)" : n.prioridad === "importante" ? "var(--orange-500)" : "var(--blue-600)"}; opacity:${n.leida ? "0.82" : "1"};">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap;">
              <div>
                <span class="pill ${n.tipo === "aviso_oficial_referencia" ? "pill-orange" : "pill-blue"}">${ecEscape(n.tipo.replace(/_/g, " "))}</span>
                ${!n.leida ? `<span class="pill pill-red" style="margin-left:4px;">Nueva</span>` : ""}
                <h4 style="margin:6px 0 4px; color:var(--navy-900);">${ecEscape(n.titulo)}</h4>
              </div>
              <small style="color:var(--text-muted);">${ecEscape(String(n.creado_en).slice(0, 16))}</small>
            </div>
            <p style="margin:6px 0; white-space:pre-line; font-size:0.9rem;">${ecEscape(n.mensaje)}</p>
            ${n.fuente_oficial ? `<p style="font-size:0.8rem; color:var(--navy-900); margin:6px 0;"><strong>Fuente oficial:</strong> ${ecEscape(n.fuente_oficial)} ${n.enlace_referencia ? `· <a href="${ecEscape(n.enlace_referencia)}" target="_blank" rel="noopener">Ver fuente</a>` : ""}</p>` : ""}
            ${!n.leida ? `<button type="button" class="btn-secondary btn-sm" data-leer-notif="${n.id}">Marcar como leída</button>` : `<small style="color:var(--green-600); font-weight:700;">✓ Leída</small>`}
          </div>
        `).join("") : `<div class="card"><p style="color:var(--text-muted); margin:0;">No hay comunicados nuevos en este momento.</p></div>`}
      </div>

      ${outbox.length ? `
        <div class="card" style="margin-top:16px;">
          <div class="card-head">
            <h3>Cola local offline (${outbox.length})</h3>
            <button type="button" class="btn-primary btn-sm" id="btn-flush-outbox" style="margin:0;">Sincronizar ahora</button>
          </div>
          ${outbox.map((o) => `
            <p style="font-size:0.83rem; margin:6px 0;">
              <span class="pill ${o.estado === "conflicto" ? "pill-red" : "pill-orange"}">${ecEscape(o.estado)}</span>
              ${ecEscape(o.method)} ${ecEscape(o.url)}
              ${o.motivo ? `— <strong>${ecEscape(o.motivo)}</strong>` : ""}
            </p>
          `).join("")}
        </div>
      ` : ""}
    </div>
  `;

  const btnEnable = cont.querySelector("#btn-enable-notif");
  if (btnEnable) {
    btnEnable.addEventListener("click", async () => {
      if ("Notification" in window) {
        const res = await Notification.requestPermission();
        ecToast(res === "granted" ? "Notificaciones activadas en este dispositivo." : "Permiso de notificaciones no concedido.", res === "granted" ? "ok" : "warn");
        ecRenderNotificaciones(cont);
      }
    });
  }

  cont.querySelectorAll("[data-leer-notif]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await ecFetch(`/api/notificaciones/${btn.dataset.leerNotif}/leer`, { method: "POST" });
        await ecRefrescarNotificaciones(false);
        ecRenderNotificaciones(cont);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  const btnFlush = cont.querySelector("#btn-flush-outbox");
  if (btnFlush) {
    btnFlush.addEventListener("click", async () => {
      await ecSincronizarColaLocal();
      ecRenderNotificaciones(cont);
    });
  }
}

// ============================================================================
// 9C. CENTRO DE RECURSOS (BIBLIOTECA LEGAL PDF) Y ENLACES OFICIALES
// ============================================================================

async function ecAbrirVisorPdf(urlVer, urlDesc, titulo, nombreArchivo) {
  const overlay = document.getElementById("ec-pdf-overlay");
  const titleEl = document.getElementById("ec-pdf-title");
  const bodyEl = document.getElementById("ec-pdf-body");
  const btnDesc = document.getElementById("ec-pdf-download");
  const btnClose = document.getElementById("ec-pdf-close");
  if (!overlay || !bodyEl) {
    ecDescargarArchivo(urlDesc, nombreArchivo);
    return;
  }

  titleEl.textContent = titulo || nombreArchivo || "Visor PDF";
  bodyEl.innerHTML = `<p style="padding:16px; color:var(--text-muted);">Cargando documento PDF…</p>`;
  overlay.hidden = false;

  let blobUrl = null;
  const cerrar = () => {
    overlay.hidden = true;
    bodyEl.innerHTML = "";
    if (blobUrl) { URL.revokeObjectURL(blobUrl); blobUrl = null; }
    btnClose.removeEventListener("click", cerrar);
  };
  btnClose.addEventListener("click", cerrar);
  btnDesc.onclick = () => ecDescargarArchivo(urlDesc, nombreArchivo);

  try {
    blobUrl = await ecObtenerBlobUrlAutenticado(urlVer);
    bodyEl.innerHTML = `
      <object data="${blobUrl}" type="application/pdf" style="width:100%; height:62vh; border:0;">
        <div style="padding:18px; text-align:center;">
          <p style="margin:0 0 10px;">Tu dispositivo no muestra PDFs incrustados dentro de la vista.</p>
          <button type="button" class="btn-primary btn-sm" id="ec-pdf-fallback-dl">Descargar y abrir PDF</button>
        </div>
      </object>
    `;
    bodyEl.querySelector("#ec-pdf-fallback-dl")?.addEventListener("click", () => ecDescargarArchivo(urlDesc, nombreArchivo));
  } catch (err) {
    bodyEl.innerHTML = `<p style="padding:16px; color:var(--red-600);">${ecEscape(err.message)}</p>`;
  }
}

async function ecRenderRecursos(cont, subTab = "biblioteca", catSlug = "marco-legal") {
  const hoy = ecHoyVe();
  const [catD, linksD] = await Promise.all([
    ecFetch("/api/recursos/categorias"),
    ecFetch("/api/enlaces-oficiales"),
  ]);
  const categorias = catD.categorias || [];
  const subLegales = catD.subcategorias_legales || [];
  const esSuper = Boolean(catD.es_superadmin);
  const hoyServidor = catD.hoy_ve || linksD.hoy_ve || hoy;
  const pendientesTotal = categorias.reduce((acc, c) => acc + (c.total_pendientes || 0), 0);
  const archRecTotal = categorias.reduce((acc, c) => acc + (c.total_archivados || 0), 0);
  const archLinksTotal = linksD.total_archivados || 0;
  const archTotal = archRecTotal + archLinksTotal;
  const enlaces = linksD.enlaces || [];

  const tabActivo = (subTab === "revision" || subTab === "archivados") && !esSuper ? "biblioteca" : subTab;

  let bodyHtml = "";
  let recursosLista = [];
  let enlacesArch = [];
  let recursosArch = [];

  if (tabActivo === "enlaces") {
    bodyHtml = `
      <p style="font-size:0.86rem; color:var(--text-muted); margin-top:4px;">
        Accesos directos a portales oficiales del sector educativo, laboral y de protección social en Venezuela:
        <strong>MPPE</strong>, <strong>IPASME</strong>, <strong>MPPPST</strong>, <strong>Gobernación de Miranda</strong>, <strong>Sistema Patria</strong>, <strong>UNEM Samuel Robinson</strong>, <strong>UPEL</strong> y <strong>Zona / CDCE</strong>.
        Las fechas de verificación se limitan hasta hoy (<strong>${ecEscape(hoyServidor)}</strong>).
      </p>
      <div id="link-edit-slot"></div>
      <div style="display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:12px; margin-bottom:16px;">
        ${enlaces.map((l) => `
          <div class="card" style="display:flex; flex-direction:column; gap:6px;">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <span class="pill pill-blue">${ecEscape(l.organismo.replace(/_/g, " "))}</span>
              ${l.fecha_verificacion ? `<small style="color:var(--text-muted);">Verif.: ${ecEscape(l.fecha_verificacion)}</small>` : ""}
            </div>
            <h4 style="margin:2px 0; color:var(--navy-900);">${ecEscape(l.titulo)}</h4>
            <p style="font-size:0.82rem; color:var(--text-muted); margin:0; flex:1;">${ecEscape(l.descripcion || "")}</p>
            <div style="display:flex; gap:6px; align-items:center; margin-top:6px; flex-wrap:wrap;">
              <a class="btn-primary btn-sm" style="text-decoration:none; margin:0;" href="${ecEscape(l.url)}" target="_blank" rel="noopener noreferrer">Abrir portal →</a>
              ${esSuper ? `
                <button type="button" class="btn-secondary btn-sm" data-edit-link="${l.id}">Editar</button>
                <button type="button" class="btn-secondary btn-sm" data-arch-link="${l.id}">Archivar</button>
                <button type="button" class="btn-danger btn-sm" data-del-link="${l.id}">Eliminar</button>
              ` : ""}
            </div>
          </div>
        `).join("") || `<p style="color:var(--text-muted);">No hay enlaces registrados.</p>`}
      </div>
      ${esSuper ? `
        <form id="form-nuevo-enlace" class="card">
          <h4 style="margin-top:0;">Agregar enlace oficial (Superadmin)</h4>
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" required placeholder="Ej.: CDCE del Estado"></div>
            <div>
              <label>Organismo *</label>
              <select name="organismo">
                <option value="MPPE">MPPE / IPASME</option>
                <option value="ZONA_CDCE">Zona Educativa / CDCE</option>
                <option value="MPPPST">MPPPST (Trabajo)</option>
                <option value="UNEM">UNEM Samuel Robinson</option>
                <option value="UPEL">UPEL</option>
                <option value="GACETA_LEGAL">Gaceta / Marco Legal</option>
                <option value="OTRO">Otro (Gobernación / Patria / Etc.)</option>
              </select>
            </div>
            <div><label>URL oficial (https:// o http://) *</label><input type="url" name="url" required placeholder="https://..."></div>
            <div><label>Fecha de verificación (1900 a hoy)</label><input type="date" name="fecha_verificacion" value="${ecEscape(hoyServidor)}" min="1900-01-01" max="${ecEscape(hoyServidor)}"></div>
          </div>
          <label>Descripción</label>
          <input type="text" name="descripcion" placeholder="Qué comunicados o servicios ofrece este enlace">
          <button type="submit">Guardar enlace oficial</button>
        </form>
      ` : ""}
    `;
  } else if (tabActivo === "revision" && esSuper) {
    const revD = await ecFetch("/api/recursos?estado=pendiente_revision");
    recursosLista = revD.recursos || [];
    bodyHtml = `
      <p style="font-size:0.86rem; color:var(--text-muted);">Aportes propuestos por los usuarios esperando verificación antes de hacerse visibles para toda la comunidad.</p>
      <div id="rec-edit-slot"></div>
      ${recursosLista.map((r) => `
        <div class="card" style="margin-bottom:12px;">
          <div style="display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap;">
            <div>
              <span class="pill pill-orange">Pendiente</span>
              <span class="pill pill-blue">${ecEscape(r.categoria_nombre)}</span>
              ${r.subcategoria ? `<span class="pill pill-purple">${ecEscape(r.subcategoria)}</span>` : ""}
              <h4 style="margin:6px 0 2px; color:var(--navy-900);">${ecEscape(r.titulo)}</h4>
              <small style="color:var(--text-muted);">Propuesto por: ${ecEscape(r.autor_nombres || "")} ${ecEscape(r.autor_apellidos || "")} · Fuente: ${ecEscape(r.fuente_oficial || "No indicada")}</small>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:flex-start;">
              ${r.tipo_recurso === "archivo_pdf" ? `<button type="button" class="btn-secondary btn-sm" data-ver-rec="${r.id}">Ver PDF</button>` : `<a class="btn-secondary btn-sm" style="text-decoration:none;" href="${ecEscape(r.enlace_externo)}" target="_blank" rel="noopener">Abrir enlace</a>`}
              <button type="button" class="btn-secondary btn-sm" data-edit-rec="${r.id}">Editar</button>
              <button type="button" class="btn-success btn-sm" data-rev-rec="${r.id}" data-accion="aprobar">Aprobar</button>
              <button type="button" class="btn-danger btn-sm" data-rev-rec="${r.id}" data-accion="rechazar">Rechazar</button>
              <button type="button" class="btn-danger btn-sm" data-del-rec="${r.id}">Eliminar</button>
            </div>
          </div>
          ${r.sha256 ? `<small style="font-family:monospace; color:var(--text-muted);">SHA-256: ${ecEscape(r.sha256.slice(0, 24))}…</small>` : ""}
        </div>
      `).join("") || `<div class="card"><p style="color:var(--text-muted); margin:0;">No hay aportes pendientes de revisión.</p></div>`}
    `;
  } else if (tabActivo === "archivados" && esSuper) {
    const [archLinksD, archRecsD] = await Promise.all([
      ecFetch("/api/enlaces-oficiales?estado=archivado"),
      ecFetch("/api/recursos?estado=archivado"),
    ]);
    enlacesArch = archLinksD.enlaces || [];
    recursosArch = archRecsD.recursos || [];
    recursosLista = recursosArch;
    bodyHtml = `
      <p style="font-size:0.86rem; color:var(--text-muted);">Desde aquí puedes <strong>editar</strong>, <strong>recuperar</strong> o <strong>eliminar definitivamente</strong> enlaces oficiales y recursos archivados.</p>
      <div id="link-edit-slot"></div>
      <div id="rec-edit-slot"></div>

      <h3 style="color:var(--navy-900); margin:12px 0 8px;">🔗 Enlaces oficiales archivados (${enlacesArch.length})</h3>
      ${enlacesArch.map((l) => `
        <div class="card" style="margin-bottom:10px; display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
          <div>
            <span class="pill pill-orange">Archivado</span>
            <span class="pill pill-blue">${ecEscape(l.organismo.replace(/_/g, " "))}</span>
            <h4 style="margin:6px 0 2px; color:var(--navy-900);">${ecEscape(l.titulo)}</h4>
            <small style="color:var(--text-muted);">${ecEscape(l.url)} ${l.fecha_verificacion ? `· Verif.: ${ecEscape(l.fecha_verificacion)}` : ""}</small>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            <button type="button" class="btn-secondary btn-sm" data-edit-link="${l.id}">Editar</button>
            <button type="button" class="btn-success btn-sm" data-recup-link="${l.id}">Recuperar</button>
            <button type="button" class="btn-danger btn-sm" data-del-link="${l.id}">Eliminar</button>
          </div>
        </div>
      `).join("") || `<div class="card" style="margin-bottom:14px;"><p style="color:var(--text-muted); margin:0;">No hay enlaces oficiales archivados.</p></div>`}

      <h3 style="color:var(--navy-900); margin:18px 0 8px;">📄 Recursos y documentos archivados (${recursosArch.length})</h3>
      ${recursosArch.map((r) => `
        <div class="card" style="margin-bottom:10px; display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
          <div>
            <span class="pill pill-orange">Archivado</span>
            <span class="pill pill-blue">${ecEscape(r.categoria_nombre)}</span>
            ${r.subcategoria ? `<span class="pill pill-purple">${ecEscape(r.subcategoria)}</span>` : ""}
            <h4 style="margin:6px 0 2px; color:var(--navy-900);">${ecEscape(r.titulo)}</h4>
            <small style="color:var(--text-muted);">${ecEscape(r.fuente_oficial || "Sin fuente indicada")}</small>
          </div>
          <div style="display:flex; gap:6px; flex-wrap:wrap;">
            ${r.tipo_recurso === "archivo_pdf" ? `<button type="button" class="btn-secondary btn-sm" data-ver-rec="${r.id}">Ver PDF</button>` : `<a class="btn-secondary btn-sm" style="text-decoration:none;" href="${ecEscape(r.enlace_externo)}" target="_blank" rel="noopener">Abrir</a>`}
            <button type="button" class="btn-secondary btn-sm" data-edit-rec="${r.id}">Editar</button>
            <button type="button" class="btn-success btn-sm" data-rev-rec="${r.id}" data-accion="recuperar">Recuperar</button>
            <button type="button" class="btn-danger btn-sm" data-del-rec="${r.id}">Eliminar</button>
          </div>
        </div>
      `).join("") || `<div class="card"><p style="color:var(--text-muted); margin:0;">No hay recursos archivados.</p></div>`}
    `;
  } else {
    const recD = await ecFetch(`/api/recursos?categoria=${encodeURIComponent(catSlug)}&estado=aprobado`);
    recursosLista = recD.recursos || [];
    const catAct = categorias.find((c) => c.slug === catSlug) || categorias[0];
    const puedeSubir = catAct && (esSuper || catAct.permite_subida_usuarios);

    bodyHtml = `
      <div class="subtabs" style="margin-bottom:12px;">
        ${categorias.map((c) => `
          <button type="button" class="subtab ${c.slug === catSlug ? "active" : ""}" data-rec-cat="${ecEscape(c.slug)}">
            ${ecEscape(c.icono)} ${ecEscape(c.nombre)} (${c.total_aprobados || 0})
          </button>
        `).join("")}
      </div>

      ${catAct ? `<p style="font-size:0.84rem; color:var(--text-muted); margin:0 0 12px;">${ecEscape(catAct.descripcion || "")}</p>` : ""}

      ${catSlug === "marco-legal" ? `
        <div class="card" style="margin-bottom:14px; background:#f8fafc;">
          <strong style="font-size:0.84rem; color:var(--navy-900);">Documentos clave previstos en Marco Legal:</strong>
          <div style="display:flex; flex-wrap:wrap; gap:6px; margin-top:8px;">
            ${subLegales.map((s) => `<span class="pill pill-blue">${ecEscape(s)}</span>`).join("")}
          </div>
        </div>
      ` : ""}

      <div id="rec-edit-slot"></div>

      <div style="display:grid; gap:10px; margin-bottom:16px;">
        ${recursosLista.length ? recursosLista.map((r) => `
          <div class="card" style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
            <div>
              ${r.subcategoria ? `<span class="pill pill-purple">${ecEscape(r.subcategoria)}</span>` : ""}
              <span class="pill pill-green">${ecEscape(r.tipo_recurso === "archivo_pdf" ? "PDF" : "Enlace oficial")}</span>
              <h4 style="margin:6px 0 2px; color:var(--navy-900);">${ecEscape(r.titulo)}</h4>
              ${r.descripcion ? `<p style="font-size:0.82rem; color:var(--text-muted); margin:2px 0;">${ecEscape(r.descripcion)}</p>` : ""}
              <small style="color:var(--text-muted);">
                ${r.fuente_oficial ? `Fuente: ${ecEscape(r.fuente_oficial)} · ` : ""}
                ${r.tamano_bytes ? `${Math.round(r.tamano_bytes / 1024)} KB · ` : ""}
                ${r.sha256 ? `SHA-256: ${ecEscape(r.sha256.slice(0, 14))}…` : ""}
              </small>
            </div>
            <div style="display:flex; gap:6px; flex-wrap:wrap;">
              ${r.tipo_recurso === "archivo_pdf" ? `
                <button type="button" class="btn-secondary btn-sm" data-ver-rec="${r.id}">Leer PDF</button>
                <button type="button" class="btn-primary btn-sm" style="margin:0;" data-ec-download="/api/recursos/${r.id}/descargar" data-ec-filename="${ecEscape(r.nombre_archivo || "recurso.pdf")}">Descargar</button>
              ` : `
                <a class="btn-primary btn-sm" style="text-decoration:none; margin:0;" href="${ecEscape(r.enlace_externo)}" target="_blank" rel="noopener noreferrer">Abrir enlace →</a>
              `}
              ${esSuper ? `
                <button type="button" class="btn-secondary btn-sm" data-edit-rec="${r.id}">Editar</button>
                <button type="button" class="btn-secondary btn-sm" data-rev-rec="${r.id}" data-accion="archivar">Archivar</button>
                <button type="button" class="btn-danger btn-sm" data-del-rec="${r.id}">Eliminar</button>
              ` : ""}
            </div>
          </div>
        `).join("") : `<div class="card"><p style="color:var(--text-muted); margin:0;">Aún no hay recursos aprobados en esta categoría. ${catSlug === "programas-instaladores" || catSlug === "sistemas-operativos" ? "Espacio reservado para herramientas verificadas en una próxima etapa." : "Puedes aportar el primero usando el formulario de abajo."}</p></div>`}
      </div>

      ${puedeSubir ? `
        <form id="form-subir-recurso" class="card">
          <h4 style="margin-top:0;">${esSuper ? "Publicar recurso en esta categoría" : "Proponer aporte (requiere aprobación del superadmin)"}</h4>
          <input type="hidden" name="categoria_slug" value="${ecEscape(catSlug)}">
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" required placeholder="Ej.: Ley Orgánica de Educación (2009)"></div>
            <div>
              <label>Subcategoría</label>
              ${catSlug === "marco-legal"
                ? `<select name="subcategoria">${subLegales.map((s) => `<option value="${ecEscape(s)}">${ecEscape(s)}</option>`).join("")}</select>`
                : `<input type="text" name="subcategoria" placeholder="Opcional">`
              }
            </div>
            <div>
              <label>Formato *</label>
              <select name="tipo_recurso" id="rec-tipo-sel">
                <option value="archivo_pdf">Archivo PDF (máx. 20 MB)</option>
                <option value="enlace_externo">Enlace oficial externo (https://)</option>
              </select>
            </div>
            <div><label>Fuente oficial (Gaceta / Organismo)</label><input type="text" name="fuente_oficial" placeholder="Ej.: Gaceta Oficial N° ..."></div>
          </div>
          <div id="rec-pdf-wrap">
            <label>Archivo PDF *</label>
            <input type="file" name="archivo" accept=".pdf,application/pdf">
          </div>
          <div id="rec-link-wrap" hidden>
            <label>Enlace oficial (https://) *</label>
            <input type="url" name="enlace_externo" placeholder="https://...">
          </div>
          <label>Descripción breve</label>
          <textarea name="descripcion" placeholder="Resumen del contenido o alcance del documento"></textarea>
          ${esSuper ? `<label style="display:flex; align-items:center; gap:6px; font-weight:600;"><input type="checkbox" name="aprobar_ahora" value="1" checked style="width:auto;"> Publicar aprobado de inmediato</label>` : ""}
          <button type="submit">${esSuper ? "Subir recurso" : "Enviar para aprobación"}</button>
        </form>
      ` : `<div class="alert-info">Esta categoría está reservada actualmente al superadministrador por seguridad (no se permiten ejecutables sin revisión).</div>`}
    `;
  }

  cont.innerHTML = `
    <div class="module-panel">
      <h2 style="margin-top:0; color:var(--navy-900);">📚 Centro de Recursos Profesor Gil Pereira</h2>
      <p style="font-size:0.84rem; color:var(--text-muted); margin-top:-6px;">En memoria y gratitud a quien fuera en vida más que un mentor.</p>
      <div class="subtabs" style="margin-bottom:14px;">
        <button type="button" class="subtab ${tabActivo === "biblioteca" ? "active" : ""}" data-rec-tab="biblioteca">Biblioteca y Marco Legal</button>
        <button type="button" class="subtab ${tabActivo === "enlaces" ? "active" : ""}" data-rec-tab="enlaces">Enlaces Oficiales (${enlaces.length})</button>
        ${esSuper ? `<button type="button" class="subtab ${tabActivo === "revision" ? "active" : ""}" data-rec-tab="revision">Revisión de aportes (${pendientesTotal})</button>` : ""}
        ${esSuper ? `<button type="button" class="subtab ${tabActivo === "archivados" ? "active" : ""}" data-rec-tab="archivados">Archivados (${archTotal})</button>` : ""}
      </div>
      ${bodyHtml}
    </div>
  `;

  cont.querySelectorAll("[data-rec-tab]").forEach((btn) => {
    btn.addEventListener("click", () => ecRenderRecursos(cont, btn.dataset.recTab, catSlug));
  });
  cont.querySelectorAll("[data-rec-cat]").forEach((btn) => {
    btn.addEventListener("click", () => ecRenderRecursos(cont, "biblioteca", btn.dataset.recCat));
  });

  const tipoSel = cont.querySelector("#rec-tipo-sel");
  if (tipoSel) {
    tipoSel.addEventListener("change", () => {
      const esPdf = tipoSel.value === "archivo_pdf";
      cont.querySelector("#rec-pdf-wrap").hidden = !esPdf;
      cont.querySelector("#rec-link-wrap").hidden = esPdf;
    });
  }

  const formRec = cont.querySelector("#form-subir-recurso");
  if (formRec) {
    formRec.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(formRec);
        const r = await ecFetch("/api/recursos", { method: "POST", body: fd });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  cont.querySelectorAll("[data-ver-rec]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const rec = recursosLista.find((x) => String(x.id) === btn.dataset.verRec);
      if (!rec) return;
      ecAbrirVisorPdf(
        `/api/recursos/${rec.id}/ver`,
        `/api/recursos/${rec.id}/descargar`,
        rec.titulo,
        rec.nombre_archivo || "recurso.pdf"
      );
    });
  });

  cont.querySelectorAll("[data-rev-rec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const accion = btn.dataset.accion;
        const motivo = accion === "rechazar"
          ? "No cumple criterios de verificación o fuente oficial."
          : accion === "archivar"
            ? "Archivado por superadministrador."
            : accion === "recuperar"
              ? "Recuperado por superadministrador."
              : "Aprobado por superadministrador.";
        const r = await ecFetch(`/api/recursos/${btn.dataset.revRec}/revisar`, {
          method: "PUT",
          body: { accion, motivo },
        });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-del-rec]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ok = await ecConfirm(
        "Eliminar recurso definitivamente",
        "El recurso dejará de mostrarse en todas las vistas (incluyendo Archivados) y se borrará su archivo local si existe. El historial de auditoría se conserva.",
        "Eliminar definitivamente"
      );
      if (!ok) return;
      try {
        const r = await ecFetch(`/api/recursos/${btn.dataset.delRec}`, { method: "DELETE" });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-edit-rec]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const rec = recursosLista.find((x) => String(x.id) === btn.dataset.editRec);
      const slot = cont.querySelector("#rec-edit-slot");
      if (!rec || !slot) return;
      slot.innerHTML = `
        <form id="form-edit-recurso" class="card" style="margin-bottom:14px; border-left:4px solid var(--blue-600);">
          <h4 style="margin-top:0;">Editar recurso #${rec.id}</h4>
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" value="${ecEscape(rec.titulo)}" required></div>
            <div><label>Categoría</label><select name="categoria_slug">${categorias.map((c) => `<option value="${ecEscape(c.slug)}" ${c.slug === rec.categoria_slug ? "selected" : ""}>${ecEscape(c.nombre)}</option>`).join("")}</select></div>
            <div><label>Subcategoría</label><input type="text" name="subcategoria" value="${ecEscape(rec.subcategoria || "")}"></div>
            <div><label>Fuente oficial</label><input type="text" name="fuente_oficial" value="${ecEscape(rec.fuente_oficial || "")}"></div>
            ${rec.tipo_recurso === "enlace_externo" ? `<div><label>Enlace oficial *</label><input type="url" name="enlace_externo" value="${ecEscape(rec.enlace_externo || "")}" required></div>` : ""}
          </div>
          <label>Descripción</label>
          <textarea name="descripcion">${ecEscape(rec.descripcion || "")}</textarea>
          <div style="display:flex; gap:8px;">
            <button type="submit">Guardar cambios</button>
            <button type="button" class="btn-secondary" id="btn-cancel-edit-rec">Cancelar</button>
          </div>
        </form>
      `;
      slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
      slot.querySelector("#btn-cancel-edit-rec")?.addEventListener("click", () => { slot.innerHTML = ""; });
      slot.querySelector("#form-edit-recurso")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const r = await ecFetch(`/api/recursos/${rec.id}`, {
            method: "PUT",
            body: Object.fromEntries(new FormData(e.target).entries()),
          });
          ecToast(r.mensaje, "ok");
          ecRenderRecursos(cont, tabActivo, catSlug);
        } catch (err) { ecToast(err.message, "err"); }
      });
    });
  });

  const formLink = cont.querySelector("#form-nuevo-enlace");
  if (formLink) {
    formLink.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const r = await ecFetch("/api/plataforma/enlaces-oficiales", {
          method: "POST",
          body: Object.fromEntries(new FormData(formLink).entries()),
        });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, "enlaces", catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  }

  cont.querySelectorAll("[data-edit-link]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const todos = [...enlaces, ...enlacesArch];
      const l = todos.find((x) => String(x.id) === btn.dataset.editLink);
      const slot = cont.querySelector("#link-edit-slot");
      if (!l || !slot) return;
      slot.innerHTML = `
        <form id="form-edit-enlace" class="card" style="margin-bottom:14px; border-left:4px solid var(--blue-600);">
          <h4 style="margin-top:0;">Editar enlace oficial #${l.id}</h4>
          <div class="form-grid">
            <div><label>Título *</label><input type="text" name="titulo" value="${ecEscape(l.titulo)}" required></div>
            <div>
              <label>Organismo *</label>
              <select name="organismo">
                ${["MPPE", "ZONA_CDCE", "MPPPST", "UNEM", "UPEL", "GACETA_LEGAL", "OTRO"].map((org) => `<option value="${org}" ${org === l.organismo ? "selected" : ""}>${org.replace(/_/g, " ")}</option>`).join("")}
              </select>
            </div>
            <div><label>URL oficial *</label><input type="url" name="url" value="${ecEscape(l.url)}" required></div>
            <div><label>Fecha de verificación (1900 a hoy)</label><input type="date" name="fecha_verificacion" value="${ecEscape(l.fecha_verificacion || "")}" min="1900-01-01" max="${ecEscape(hoyServidor)}"></div>
          </div>
          <label>Descripción</label>
          <input type="text" name="descripcion" value="${ecEscape(l.descripcion || "")}">
          <div style="display:flex; gap:8px;">
            <button type="submit">Guardar cambios</button>
            <button type="button" class="btn-secondary" id="btn-cancel-edit-link">Cancelar</button>
          </div>
        </form>
      `;
      slot.scrollIntoView({ behavior: "smooth", block: "nearest" });
      slot.querySelector("#btn-cancel-edit-link")?.addEventListener("click", () => { slot.innerHTML = ""; });
      slot.querySelector("#form-edit-enlace")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const r = await ecFetch(`/api/plataforma/enlaces-oficiales/${l.id}`, {
            method: "PUT",
            body: Object.fromEntries(new FormData(e.target).entries()),
          });
          ecToast(r.mensaje, "ok");
          ecRenderRecursos(cont, tabActivo, catSlug);
        } catch (err) { ecToast(err.message, "err"); }
      });
    });
  });

  cont.querySelectorAll("[data-arch-link]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/plataforma/enlaces-oficiales/${btn.dataset.archLink}`, { method: "DELETE" });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-recup-link]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const r = await ecFetch(`/api/plataforma/enlaces-oficiales/${btn.dataset.recupLink}`, {
          method: "PUT",
          body: { estado: "activo" },
        });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });

  cont.querySelectorAll("[data-del-link]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ok = await ecConfirm(
        "Eliminar enlace definitivamente",
        "Se eliminará permanentemente de la base de datos y podrás volver a registrarlo desde cero si lo necesitas.",
        "Eliminar definitivamente"
      );
      if (!ok) return;
      try {
        const r = await ecFetch(`/api/plataforma/enlaces-oficiales/${btn.dataset.delLink}?permanente=1`, { method: "DELETE" });
        ecToast(r.mensaje, "ok");
        ecRenderRecursos(cont, tabActivo, catSlug);
      } catch (err) { ecToast(err.message, "err"); }
    });
  });
}

// ============================================================================
// 10. ENRUTADOR PRINCIPAL DEL SHELL
// ============================================================================

async function ecNavegar(destino, extra = null) {
  EC.activeNav = destino;
  const cont = document.getElementById("module-notice");
  if (!cont) return;

  document.querySelectorAll("[data-nav]").forEach((el) => {
    el.classList.toggle("active", el.dataset.nav === destino);
  });

  // Cerrar sidebar en móvil tras navegar
  const sb = document.getElementById("sidebar");
  const bd = document.getElementById("sidebar-backdrop");
  if (sb && bd) {
    sb.classList.remove("open");
    bd.hidden = true;
  }

  try {
    if (destino === "inicio") await ecRenderDashboard(cont);
    else if (destino === "institucion") await ecRenderInstitucionTabs(cont, extra || "ficha");
    else if (destino === "docentes") window.mostrarDocentes();
    else if (destino === "estudiantes") await ecRenderEstudiantes(cont, extra || "");
    else if (destino === "evaluacion") await ecRenderEvaluacion(cont);
    else if (destino === "boletines") await ecRenderBoletines(cont);
    else if (destino === "documentos") await ecRenderDocumentacion(cont);
    else if (destino === "recursos") await ecRenderRecursos(cont, extra || "biblioteca");
    else if (destino === "perfil") await ecRenderPerfilResumen(cont);
    else if (destino === "notificaciones") await ecRenderNotificaciones(cont);
    else if (destino === "plataforma") await ecRenderPlataforma(cont);
  } catch (err) {
    cont.innerHTML = `<div class="module-panel"><div class="alert-warn">${ecEscape(err.message)}</div></div>`;
  }
}
