# Avisos de stock, una sola vez

Solicitud: una búsqueda escrita, color de preferencia y email; aviso único cuando una actualización del catálogo incorpora una coincidencia. Rama `codex/staging-avisos-stock`, sin publicar producción.

## Diseño
Extensión de la home Classic, modo Operate: bloque después de las categorías, tipografía/paleta existentes, formulario visible sin modal. Tres campos (producto, color, email), acción «Avisame cuando ingrese», confirmación accesible, errores recuperables. Si ya existe una coincidencia disponible, mostrar enlace directo sin crear aviso. No crea clientes ni suscripciones comerciales.

## Enfoques
Se elige procesamiento local persistente en el mismo volumen del catálogo (patrón SQLite ya existente), conectado a la publicación y a un observador del archivo. Evita depender del tráfico web o de una rutina externa manual. Una cola Supabase con worker separado agregaría migraciones y despliegue para este alcance.

## Contrato
- Tokens completos normalizados; respetar generación, Pro/Max/Plus y condición usada. Capacidades escritas son obligatorias. Sin IA ni equivalencias ambiguas.
- Color general equivale a su nombre español/inglés; acabados específicos pueden escribirse mediante opción «Otro color».
- Catálogo publicado es la fuente de disponibilidad; filas explícitamente sin stock o sin precio no disparan avisos.
- Reserva transaccional antes de enviar; payload congelado y clave idempotente en Resend. Reintentos acotados a 23 horas desde el primer intento; después, estado de revisión sin reenvío automático. Envío aceptado no significa entrega confirmada.
- Avisos aceptados fuera de la cola activa; conservar identificador y estado para evitar duplicados y auditar. Nunca reactivar por otra publicación.
- Almacenamiento fuera de static, límites de solicitudes y no registrar emails en logs.
- Envíos reales requieren AVISOS_STOCK_EMAIL_ENABLED=1; en staging/local desactivados por defecto. Worker solo activo con esta opción y clave Resend.
- Verificar pruebas de matching, concurrencia, reinicios, timeout, publicación y formulario móvil/escritorio. No enviar emails reales durante pruebas.


## Ajustes confirmados por el usuario
- Home: solamente un botón a `/avisos-stock`; formulario en página pública independiente.
- Cliente logueado: no mostrar email; enviar al de la cuenta resuelto en servidor. Invitado: email manual, sin alta obligatoria.
- Interpretar frases como «quiero un iPhone de 256 GB verde» y mapear nomenclaturas verificadas (iPhone 17 Sage ↔ verde salvia). Mostrar el color comercial real en el email. No consumir alertas por coincidencias que contradigan requisitos explícitos.
