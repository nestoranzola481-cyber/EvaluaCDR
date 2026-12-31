/* ==========================================================================
   EvalúaCDR — Cliente API centralizado, CSRF, Offline-First IndexedDB,
   Notificaciones de plataforma y modales accesibles
   ========================================================================== */

window.EC = {
  user: null,
  csrfToken: "",
  authToken: "",
  institutions: [],
  activeInstId: null,
  activeNav: "inicio",
  calYear: new Date().getFullYear(),
  calMonth: new Date().getMonth(),
};

function ecApiBase() {
  const custom = (localStorage.getItem("ec_api_base") || "").trim();
  const base = custom || window.EC_API_BASE_DEFAULT || "";
  return base.replace(/\/+$/, "");
}

function ecEsNativoCrossOrigin() {
  return Boolean(ecApiBase());
}

function ecApiUrl(url) {
  if (typeof url !== "string") return url;
  if (url.startsWith("/api/") && ecApiBase()) {
    return `${ecApiBase()}${url}`;
  }
  return url;
}

function ecGuardarAuthToken(token) {
  EC.authToken = token || "";
  try {
    if (EC.authToken) {
      localStorage.setItem("ec_auth_token", EC.authToken);
    } else {
      localStorage.removeItem("ec_auth_token");
    }
  } catch (_) {}
}

function ecLeerAuthToken() {
  if (EC.authToken) return EC.authToken;
  try {
    EC.authToken = localStorage.getItem("ec_auth_token") || "";
  } catch (_) {
    EC.authToken = "";
  }
  return EC.authToken;
}

function ecHoyVe() {
  // Fecha calendario actual en Venezuela (UTC-4), se actualiza dinámicamente cada día
  return new Date(Date.now() - 4 * 3600000).toISOString().slice(0, 10);
}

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
    credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin",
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
  const tok = ecLeerAuthToken();
  if (tok && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${tok}`);
  }
  if (bodyObj !== undefined) {
    headers.set("Content-Type", "application/json");
    opts.body = JSON.stringify(bodyObj);
  }
  opts.headers = headers;

  const targetUrl = ecApiUrl(url);
  try {
    const res = await fetch(targetUrl, opts);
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

// Interceptar API base, CSRF y Bearer en llamadas fetch heredadas dentro de app.js
(function interceptarCsrfEnFetch() {
  const originalFetch = window.fetch.bind(window);
  window.fetch = function (input, init = {}) {
    let urlStr = typeof input === "string" ? input : input.url;
    const metodo = (init.method || "GET").toUpperCase();
    const esApiRel = typeof urlStr === "string" && urlStr.startsWith("/api/");
    const base = ecApiBase();
    const esApiAbs = Boolean(base && typeof urlStr === "string" && urlStr.startsWith(base + "/api/"));

    if (esApiRel || esApiAbs) {
      const target = esApiRel ? ecApiUrl(urlStr) : urlStr;
      const headers = new Headers(init.headers || {});
      if (EC.csrfToken && !["GET", "HEAD", "OPTIONS"].includes(metodo) && !headers.has("X-CSRF-Token")) {
        headers.set("X-CSRF-Token", EC.csrfToken);
      }
      const tok = ecLeerAuthToken();
      if (tok && !headers.has("Authorization")) {
        headers.set("Authorization", `Bearer ${tok}`);
      }
      init = { ...init, headers, credentials: init.credentials || (base ? "omit" : "same-origin") };
      return originalFetch(target, init);
    }
    return originalFetch(input, init);
  };
})();

function _ecNombreDesdeDisposition(headerVal, fallback) {
  if (!headerVal) return fallback;
  const utf = headerVal.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf && utf[1]) {
    try { return decodeURIComponent(utf[1].trim()); } catch (_) {}
  }
  const std = headerVal.match(/filename="?([^";]+)"?/i);
  if (std && std[1]) return std[1].trim();
  return fallback;
}

function _ecBlobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const dataUrl = String(reader.result || "");
      const idx = dataUrl.indexOf(",");
      resolve(idx >= 0 ? dataUrl.slice(idx + 1) : dataUrl);
    };
    reader.onerror = () => reject(reader.error || new Error("No se pudo leer el archivo."));
    reader.readAsDataURL(blob);
  });
}

async function ecDescargarArchivo(url, fallbackNombre = "archivo") {
  const headers = new Headers();
  const tok = ecLeerAuthToken();
  if (tok) headers.set("Authorization", `Bearer ${tok}`);

  try {
    const res = await fetch(ecApiUrl(url), {
      method: "GET",
      credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin",
      headers,
    });
    if (!res.ok) {
      let msg = `No se pudo descargar (HTTP ${res.status}).`;
      try {
        const err = await res.json();
        if (err && err.error) msg = err.error;
      } catch (_) {}
      throw new Error(msg);
    }

    const blob = await res.blob();
    const nombre = _ecNombreDesdeDisposition(res.headers.get("Content-Disposition"), fallbackNombre);
    const mime = res.headers.get("Content-Type") || blob.type || "application/octet-stream";

    // Puente nativo Android (guarda directo en Descargas/EvalúaCDR sin depender de WebView DownloadListener)
    if (window.EvaluaCDRNative && typeof window.EvaluaCDRNative.saveBase64File === "function") {
      const b64 = await _ecBlobToBase64(blob);
      const resultado = window.EvaluaCDRNative.saveBase64File(b64, nombre, mime.split(";")[0].trim());
      if (String(resultado || "").startsWith("ERROR:")) {
        throw new Error(String(resultado).slice(6));
      }
      ecToast(`Guardado en Descargas: ${nombre}`, "ok");
      return true;
    }

    // Web y Windows (.exe)
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = nombre;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      a.remove();
      URL.revokeObjectURL(objUrl);
    }, 1500);
    ecToast(`Descarga iniciada: ${nombre}`, "ok");
    return true;
  } catch (err) {
    ecToast(err.message || "Error al descargar archivo.", "err");
    return false;
  }
}

async function ecObtenerBlobUrlAutenticado(url) {
  const headers = new Headers();
  const tok = ecLeerAuthToken();
  if (tok) headers.set("Authorization", `Bearer ${tok}`);
  const res = await fetch(ecApiUrl(url), {
    method: "GET",
    credentials: ecEsNativoCrossOrigin() ? "omit" : "same-origin",
    headers,
  });
  if (!res.ok) {
    let msg = `Error HTTP ${res.status}`;
    try { const d = await res.json(); if (d.error) msg = d.error; } catch (_) {}
    throw new Error(msg);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

document.addEventListener("click", (e) => {
  const trigger = e.target.closest("[data-ec-download]");
  if (!trigger) return;
  e.preventDefault();
  const url = trigger.dataset.ecDownload;
  const nombre = trigger.dataset.ecFilename || "archivo";
  if (url) ecDescargarArchivo(url, nombre);
});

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

if ("serviceWorker" in navigator && !window.Capacitor) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}
