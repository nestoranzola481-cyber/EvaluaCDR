/* Configuración de origen API para EvalúaCDR.
   - En Web y Windows (.exe): vacío ("") → usa rutas relativas del mismo origen.
   - En el APK nativo Capacitor (sin server.url): el workflow de compilación define
     window.EC_API_BASE_DEFAULT = "https://evaluacdr.rapperssocials.prod.page". */
window.EC_API_BASE_DEFAULT = window.EC_API_BASE_DEFAULT || "";
