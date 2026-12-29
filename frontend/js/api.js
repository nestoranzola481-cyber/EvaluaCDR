/* ==========================================================================
   EvalúaCDR — Cliente API centralizado, CSRF, Offline-First IndexedDB,
   Notificaciones de plataforma y modales accesibles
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

function ecEscape(val) {
  return String(val ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  })[ch]);
}

function ecToast(mensaje, tipo = "info") {
  const cont = document.getElementById("toast-container");
  if (!cont) return;
  const el = document.createElement("div");
  el.className = `toast ${tipo}`;
  el.textContent = mensaje;
  cont.appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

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

// Wrapper fetch con CSRF automático + caché IndexedDB (GET) + cola offline (POST/PUT/PATCH)
async function ecFetch(url, options = {}) {
  const opts = {
    credentials: "same-origin",
    ...options,
  };
  const headers = new Headers(opts.headers || {});
  const metodo = (opts.method || "GET").toUpperCase();
  const esFormData = opts.body instanceof FormData;
  const bodyObj = !esFormData && opts.body && typeof opts.body === "object" ? opts.body : undefined;
  const uid = EC.user ? EC.user.id : "anon";

  if (EC.csrfToken && !["GET", "HEAD", "OPTIONS"].includes(metodo)) {
    headers.set("X-CSRF-Token", EC.csrfToken);
  }
  if (bodyObj !== undefined) {
    headers.set("Content-Type", "application/json");
    opts.body = JSON.stringify(bodyObj);
  }
  opts.headers = headers;

  try {
    const res = await fetch(url, opts);
    const contentType = res.headers.get("Content-Type") || "";
    const data = contentType.includes("application/json") ? await res.json() : null;

    if (!res.ok) {
      const msg = (data && data.error) || `Error HTTP ${res.status}`;
      throw new Error(msg);
    }

    if (metodo === "GET" && data && window.ECOffline) {
      ECOffline.cachePut(uid, url, data);
    }
    return data;
  } catch (err) {
    const sinRed = !navigator.onLine || err instanceof TypeError;
    if (sinRed && window.ECOffline) {
      if (metodo === "GET") {
        const guardado = await ECOffline.cacheGet(uid, url);
        if (guardado !== null) {
          ecToast("Mostrando copia local guardada (sin conexión).", "warn");
          return guardado;
        }
      } else if (
        !esFormData &&
        ["POST", "PUT", "PATCH"].includes(metodo) &&
        !url.startsWith("/api/login") &&
        !url.startsWith("/api/registro") &&
        !url.startsWith("/api/logout")
      ) {
        await ECOffline.outboxAdd(uid, metodo, url, bodyObj);
        return {
          offline: true,
          mensaje: "Sin conexión: cambio guardado en cola local. Se sincronizará automáticamente al recuperar señal.",
        };
      }
    }
    throw err;
  }
}

// Interceptar CSRF en llamadas fetch heredadas dentro de app.js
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
  } catch (_) {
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

// Notificaciones del superadmin + badge de la campana
async function ecRefrescarNotificaciones(dispararNativa = false) {
  if (!EC.user) return;
  try {
    const data = await ecFetch("/api/notificaciones");
    const noLeidas = data.no_leidas || 0;
    const badge = document.getElementById("alerts-badge");
    if (badge) {
      badge.textContent = String(noLeidas);
      badge.hidden = noLeidas === 0;
    }

    if (dispararNativa && "Notification" in window && Notification.permission === "granted") {
      const vista = Number(localStorage.getItem("ec_last_notif_id") || 0);
      const nuevas = (data.notificaciones || []).filter((n) => !n.leida && n.id > vista);
      if (nuevas.length) {
        const top = nuevas[0];
        new Notification(`EvalúaCDR: ${top.titulo}`, {
          body: top.mensaje.slice(0, 140),
          icon: "/static/assets/icons/logo-evaluacdr.svg",
        });
        localStorage.setItem("ec_last_notif_id", String(Math.max(...nuevas.map((n) => n.id))));
      }
    }
  } catch (_) {}
}

async function ecSincronizarColaLocal() {
  if (!EC.user || !window.ECOffline) return;
  const res = await ECOffline.flushOutbox(EC.user.id, EC.csrfToken);
  if (res.enviados > 0) {
    ecToast(`Se sincronizaron ${res.enviados} cambio(s) guardado(s) sin conexión.`, "ok");
  }
  if (res.conflictos > 0) {
    ecToast(`Hay ${res.conflictos} conflicto(s) pendiente(s) de revisión manual en Notificaciones.`, "warn");
  }
}

function ecActualizarEstadoRed() {
  const dot = document.getElementById("net-dot");
  const lbl = document.getElementById("net-label");
  if (!dot || !lbl) return;
  if (navigator.onLine) {
    dot.classList.remove("offline");
    lbl.textContent = "En línea";
    ecSincronizarColaLocal();
  } else {
    dot.classList.add("offline");
    lbl.textContent = "Modo local offline";
  }
  if (EC.user && window.ECOffline) {
    ECOffline.actualizarBadgeSync(EC.user.id);
  }
}

window.addEventListener("online", ecActualizarEstadoRed);
window.addEventListener("offline", ecActualizarEstadoRed);

if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
