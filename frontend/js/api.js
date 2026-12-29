/* ==========================================================================
   EvalúaCDR — Cliente API centralizado, CSRF, estado global, modales y offline
   ========================================================================== */

window.EC = {
  user: null,
  csrfToken: "",
  institutions: [],
  activeInstId: null,
  activeNav: "inicio",
  calYear: new Date().getFullYear(),
  calMonth: new Date().getMonth(),
};

// Escape seguro contra XSS
function ecEscape(val) {
  return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[ch]);
}

// Notificación toast (nunca alert nativo)
function ecToast(mensaje, tipo = "info") {
  const cont = document.getElementById("toast-container");
  if (!cont) return;
  const el = document.createElement("div");
  el.className = `toast ${tipo}`;
  el.textContent = mensaje;
  cont.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

// Diálogo de confirmación accesible (reemplaza confirm nativo para APK/EXE)
function ecConfirm(titulo, mensaje, textoOk = "Confirmar") {
  return new Promise((resolve) => {
    const overlay = document.getElementById("ec-modal-overlay");
    const t = document.getElementById("ec-modal-title");
    const b = document.getElementById("ec-modal-body");
    const btnOk = document.getElementById("ec-modal-confirm");
    const btnCancel = document.getElementById("ec-modal-cancel");
    if (!overlay) {
      resolve(false);
      return;
    }
    t.textContent = titulo;
    b.textContent = mensaje;
    btnOk.textContent = textoOk;
    overlay.hidden = false;

    const limpiar = (resultado) => {
      overlay.hidden = true;
      btnOk.removeEventListener("click", onOk);
      btnCancel.removeEventListener("click", onCancel);
      resolve(resultado);
    };
    const onOk = () => limpiar(true);
    const onCancel = () => limpiar(false);
    btnOk.addEventListener("click", onOk);
    btnCancel.addEventListener("click", onCancel);
  });
}

// Wrapper fetch con CSRF automático y manejo limpio de errores
async function ecFetch(url, options = {}) {
  const opts = {
    credentials: "same-origin",
    ...options,
  };
  const headers = new Headers(opts.headers || {});
  const metodo = (opts.method || "GET").toUpperCase();
  if (EC.csrfToken && !["GET", "HEAD", "OPTIONS"].includes(metodo)) {
    headers.set("X-CSRF-Token", EC.csrfToken);
  }
  if (opts.body && !(opts.body instanceof FormData) && typeof opts.body === "object") {
    headers.set("Content-Type", "application/json");
    opts.body = JSON.stringify(opts.body);
  }
  opts.headers = headers;

  const res = await fetch(url, opts);
  const contentType = res.headers.get("Content-Type") || "";
  const data = contentType.includes("application/json") ? await res.json() : null;

  if (!res.ok) {
    const msg = (data && data.error) || `Error HTTP ${res.status}`;
    throw new Error(msg);
  }
  return data;
}

// Inicializar CSRF automático también para llamadas fetch heredadas en app.js
(function interceptarCsrfEnFetch() {
  const originalFetch = window.fetch.bind(window);
  window.fetch = function (input, init = {}) {
    const urlStr = typeof input === "string" ? input : input.url;
    const metodo = (init.method || "GET").toUpperCase();
    if (
      EC.csrfToken &&
      typeof urlStr === "string" &&
      urlStr.startsWith("/api/") &&
      !["GET", "HEAD", "OPTIONS"].includes(metodo)
    ) {
      const headers = new Headers(init.headers || {});
      if (!headers.has("X-CSRF-Token")) {
        headers.set("X-CSRF-Token", EC.csrfToken);
      }
      init = { ...init, headers, credentials: init.credentials || "same-origin" };
    }
    return originalFetch(input, init);
  };
})();

// Cargar instituciones del usuario activo y poblar selector del topbar
async function ecRecargarInstituciones() {
  try {
    const lista = await ecFetch("/api/instituciones");
    EC.institutions = Array.isArray(lista) ? lista : [];
    const sel = document.getElementById("active-institution-select");
    if (sel) {
      if (!EC.institutions.length) {
        sel.innerHTML = `<option value="">Sin institución</option>`;
        EC.activeInstId = null;
      } else {
        const previa = Number(localStorage.getItem("ec_active_inst") || 0);
        const valida = EC.institutions.find((i) => i.id === (EC.activeInstId || previa));
        EC.activeInstId = valida ? valida.id : EC.institutions[0].id;
        sel.innerHTML = EC.institutions
          .map(
            (i) =>
              `<option value="${i.id}" ${i.id === EC.activeInstId ? "selected" : ""}>${ecEscape(i.nombre)} (${ecEscape(i.rol_usuario)})</option>`
          )
          .join("");
      }
    }
  } catch (err) {
    EC.institutions = [];
  }
}

function ecInstitucionActiva() {
  return EC.institutions.find((i) => i.id === Number(EC.activeInstId)) || null;
}

function ecTieneRolPlataforma(rol) {
  const permisos = (EC.user && EC.user.permisos_plataforma) || [];
  return permisos.includes(rol) || permisos.includes("superadmin");
}

function ecInicialesUsuario(u) {
  const n = (u && u.nombres ? u.nombres[0] : "E") || "E";
  const a = (u && u.apellidos ? u.apellidos[0] : "C") || "C";
  return (n + a).toUpperCase();
}

function ecActualizarEstadoRed() {
  const dot = document.getElementById("net-dot");
  const lbl = document.getElementById("net-label");
  if (!dot || !lbl) return;
  if (navigator.onLine) {
    dot.classList.remove("offline");
    lbl.textContent = "En línea";
  } else {
    dot.classList.add("offline");
    lbl.textContent = "Modo local offline";
  }
}

window.addEventListener("online", ecActualizarEstadoRed);
window.addEventListener("offline", ecActualizarEstadoRed);

// Registro del Service Worker para operación offline-first
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
