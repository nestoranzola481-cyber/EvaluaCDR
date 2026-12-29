/* ==========================================================================
   EvalúaCDR — Almacén local IndexedDB (Offline-First real en Web y APK)
   - Separa caché y cola de salida por user_id (seguro en dispositivos compartidos).
   - No sobrescribe silenciosamente identidad ni calificaciones ("última escritura gana").
   ========================================================================== */

(function () {
  const DB_NAME = "evaluacdr_offline_v1";
  const DB_VERSION = 1;
  let dbPromise = null;

  function abrirDB() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      if (!("indexedDB" in window)) {
        reject(new Error("IndexedDB no disponible"));
        return;
      }
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        if (!db.objectStoreNames.contains("cache")) {
          db.createObjectStore("cache", { keyPath: "key" });
        }
        if (!db.objectStoreNames.contains("outbox")) {
          const store = db.createObjectStore("outbox", { keyPath: "client_op_id" });
          store.createIndex("by_user", "user_id", { unique: false });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbPromise;
  }

  function uuidLocal() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "op-" + Date.now() + "-" + Math.random().toString(16).slice(2, 10);
  }

  function getDeviceId() {
    let id = localStorage.getItem("ec_device_id");
    if (!id) {
      id = "dev-" + uuidLocal();
      localStorage.setItem("ec_device_id", id);
    }
    return id;
  }

  async function cachePut(userId, url, data) {
    try {
      const db = await abrirDB();
      const tx = db.transaction("cache", "readwrite");
      tx.objectStore("cache").put({
        key: `${userId || "anon"}::${url}`,
        user_id: userId || "anon",
        url,
        data,
        saved_at: new Date().toISOString(),
      });
    } catch (_) {}
  }

  async function cacheGet(userId, url) {
    try {
      const db = await abrirDB();
      return await new Promise((resolve) => {
        const tx = db.transaction("cache", "readonly");
        const req = tx.objectStore("cache").get(`${userId || "anon"}::${url}`);
        req.onsuccess = () => resolve(req.result ? req.result.data : null);
        req.onerror = () => resolve(null);
      });
    } catch (_) {
      return null;
    }
  }

  async function outboxAdd(userId, method, url, body) {
    const db = await abrirDB();
    const item = {
      client_op_id: uuidLocal(),
      device_id: getDeviceId(),
      user_id: userId || "anon",
      method,
      url,
      body,
      estado: "pendiente",
      created_at: new Date().toISOString(),
    };
    await new Promise((resolve, reject) => {
      const tx = db.transaction("outbox", "readwrite");
      const req = tx.objectStore("outbox").put(item);
      req.onsuccess = () => resolve();
      req.onerror = () => reject(req.error);
    });
    await actualizarBadgeSync(userId);
    return item;
  }

  async function outboxList(userId) {
    try {
      const db = await abrirDB();
      return await new Promise((resolve) => {
        const tx = db.transaction("outbox", "readonly");
        const idx = tx.objectStore("outbox").index("by_user");
        const req = idx.getAll(userId || "anon");
        req.onsuccess = () => resolve((req.result || []).sort((a, b) => a.created_at.localeCompare(b.created_at)));
        req.onerror = () => resolve([]);
      });
    } catch (_) {
      return [];
    }
  }

  async function outboxRemove(clientOpId) {
    try {
      const db = await abrirDB();
      await new Promise((resolve) => {
        const tx = db.transaction("outbox", "readwrite");
        const req = tx.objectStore("outbox").delete(clientOpId);
        req.onsuccess = () => resolve();
        req.onerror = () => resolve();
      });
    } catch (_) {}
  }

  async function outboxMarkConflict(item, motivo) {
    try {
      const db = await abrirDB();
      item.estado = "conflicto";
      item.motivo = motivo;
      const tx = db.transaction("outbox", "readwrite");
      tx.objectStore("outbox").put(item);
    } catch (_) {}
  }

  async function actualizarBadgeSync(userId) {
    const btn = document.getElementById("btn-sync-now");
    const cnt = document.getElementById("sync-pending-count");
    if (!btn || !cnt) return;
    const items = await outboxList(userId);
    const pendientes = items.filter((i) => i.estado === "pendiente").length;
    cnt.textContent = String(pendientes);
    btn.hidden = pendientes === 0;
  }

  async function flushOutbox(userId, csrfToken) {
    if (!navigator.onLine) return { enviados: 0, conflictos: 0 };
    const items = await outboxList(userId);
    let enviados = 0;
    let conflictos = 0;

    for (const item of items) {
      if (item.estado !== "pendiente") continue;
      try {
        const headers = { "Content-Type": "application/json", "X-Client-Op-Id": item.client_op_id };
        if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
        if (window.EC && window.EC.authToken) headers["Authorization"] = `Bearer ${window.EC.authToken}`;
        const urlDestino = typeof window.ecApiUrl === "function" ? window.ecApiUrl(item.url) : item.url;
        const res = await fetch(urlDestino, {
          method: item.method,
          credentials: typeof window.ecEsNativoCrossOrigin === "function" && window.ecEsNativoCrossOrigin() ? "omit" : "same-origin",
          headers,
          body: item.body !== undefined ? JSON.stringify(item.body) : undefined,
        });
        if (res.ok) {
          await outboxRemove(item.client_op_id);
          enviados += 1;
        } else if (res.status === 409 || res.status === 400) {
          const data = await res.json().catch(() => ({}));
          await outboxMarkConflict(item, data.error || `Conflicto HTTP ${res.status}`);
          conflictos += 1;
        }
      } catch (_) {
        break; // Aún sin conexión real
      }
    }
    await actualizarBadgeSync(userId);
    return { enviados, conflictos };
  }

  window.ECOffline = {
    cachePut,
    cacheGet,
    outboxAdd,
    outboxList,
    outboxRemove,
    actualizarBadgeSync,
    flushOutbox,
    getDeviceId,
  };
})();
