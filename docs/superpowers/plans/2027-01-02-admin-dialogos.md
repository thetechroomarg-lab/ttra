# Refactorización estética de diálogos del admin

**Objetivo:** sustituir ventanas JavaScript del navegador y el control visible de archivo por la interfaz editorial oscura del panel, sin modificar ninguna funcionalidad.

**Arquitectura:** componente de presentación compartido en `web/static/admin-dialogos.js` y CSS en el tema operativo existente. Las plantillas conservan textos, botones, validaciones, payloads y endpoints; esperan las respuestas de los nuevos diálogos con `await`. El input de archivo original queda oculto y se activa con un botón propio en español; el selector real de archivos y los permisos del navegador se mantienen por necesidad del sistema.

- [x] Prueba RED: inventariar diálogos nativos, validar scripts renderizados y comprobar CTA propio para comprobante.
- [x] Componente: modal accesible con fondo blureado, aviso, confirmación y texto editable; cancelar devuelve `null`/`false`; preservar foco y selección del editor; sin HTML inyectado ni dependencias.
- [x] Sustituir llamadas activas y duplicados de plantillas operativas; conservar validación de monto y segunda confirmación antes del registro. No modificar lógica de negocio ni Python fuera del HTML/JS de presentación.
- [x] Validación visual desktop/mobile y regresión de pago con archivo sintético, cancelar, monto inválido, confirmar y errores; todas las peticiones de prueba simuladas, sin transacciones reales.
- [x] Ejecutar suite completa, verificar diff y preparar para integrar desde staging.
