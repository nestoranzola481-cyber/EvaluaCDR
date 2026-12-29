# Modelo de Gobierno, Roles, Permisos y Separación Normativa — EvalúaCDR

Fecha: 2026-12-29
Estado: Implementado como capa aditiva v2.2.0 (`backend/app/rbac.py`, `backend/app/modules/gobierno_institucional.py`, migración en `backend/app/db.py`).

> **Advertencia fundamental:** Este documento distingue explícitamente entre **(A) disposiciones normativas de referencia** (sujetas a verificación en Gaceta Oficial y vigencia actual) y **(B) propuestas de arquitectura de software de EvalúaCDR**. Ninguna decisión de diseño de software debe interpretarse como una obligación legal venezolana ni sustituye nombramientos oficiales.

## A. Referencias normativas (NO convertidas en obligaciones rígidas de software)
- **Constitución de la República Bolivariana de Venezuela (1999):** marco general sobre educación, privacidad, datos personales y protección integral de NNA.
- **Ley Orgánica de Educación (2009), G.O. N.º 5.929 Extraordinario (arts. 19, 20 y 21):** participación de la comunidad educativa (estudiantes, docentes, representantes, personal administrativo y obrero). La participación comunitaria **no** equivale a jerarquía administrativa.
- **Reglamento General de la LOE (arts. 68 y 69) y Reglamento del Ejercicio de la Profesión Docente (2000):** referencias históricas sobre dirección, subdirección y jerarquías de coordinación. Por ser normas anteriores a la LOE de 2009, su vigencia y aplicabilidad concreta deben verificarse antes de codificar cualquier obligación legal.
- **LOPNNA:** protección reforzada de niños, niñas y adolescentes (privacidad, interés superior y representación verificada).

## B. Propuestas de arquitectura de software implementadas (v2.2.0)
1. **Dos niveles de gobierno separados:**
   - **Gobierno de plataforma:** `superadmin` y `calendar_manager` (infraestructura, seguridad, respaldos, calendarios oficiales verificables y comunicados de plataforma). **No** sustituye decisiones académicas ni administrativas de los planteles.
   - **Gobierno institucional autónomo:** cada institución configura sus cargos, nombramientos, vigencias, delegaciones, alcances y auditoría local.
2. **Cinco conceptos separados (`cargo ≠ permiso`):**
   - `users` / `user_profiles` (persona y cuenta única global)
   - `institution_members` (membresía por institución; un mismo usuario puede ser `direccion` en A y `docente` en B)
   - `institution_positions` (cargos configurables: `referencia` vs `interno_configurado`, diferenciando `es_oficial`)
   - `roles` / `permissions` / `role_permissions` (plantillas funcionales reutilizables con separación registrar / revisar / aprobar / cerrar / rectificar)
   - `institution_role_assignments` + `user_permission_scopes` (nombramientos con `fecha_inicio`/`fecha_fin`, autoridad aprobadora y alcances por `institucion`, `nivel`, `grupo`, `area`, `periodo` o `estudiante`)
3. **Delegaciones limitadas y soporte técnico excepcional:**
   - `institution_delegations`: delegación temporal de un permiso atómico concreto (nunca transferencia total).
   - `support_access_grants`: acceso temporal de soporte autorizado por la autoridad institucional (`ticket_ref`, `alcance`, `motivo`, `expira_en`, revocable). No autoriza alterar notas ni autorías.
4. **Espacios de participación separados (`council_records`):**
   - Convocatorias, actas, acuerdos y seguimiento de Consejos Educativos y Estudiantiles. Pertenecer a un consejo **no** concede permisos administrativos ni de calificaciones.
5. **Auditoría institucional inmutable (`institution_audit_events`):**
   - Protegida por triggers `BEFORE UPDATE` y `BEFORE DELETE` en SQLite.
6. **Horarios entre instituciones sin revelar datos de terceros:**
   - Las asignaciones bloquean solapamientos entre escuelas (`409 Conflict`).
   - Las propuestas de disponibilidad ahora devuelven `advertencias_cruce` si coinciden con otra asignación activa del docente en otro plantel, sin exponer el nombre de la otra institución.

## C. Decisiones que permanecen pendientes de validación
- Verificación jurídica de vigencia exacta de los artículos reglamentarios citados.
- Definición definitiva por cada plantel piloto de los cargos a habilitar y la matriz de aprobación interna.
- Mecanismos formales de verificación de representantes y medidas judiciales o de protección.
- Definición de roles globales adicionales (si se habilitan) distintos de `superadmin` y `calendar_manager`.
