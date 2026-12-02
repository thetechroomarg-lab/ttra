# Bolsa de trabajo con tarjetero giratorio: diseño

Fecha: 2026-11-30. Estado: pendiente de aprobación.

## Intención

Vladimir quiere ayudar a sus clientes a conseguir trabajo. Es un servicio a la comunidad, sin fines de lucro. Una sección nueva del home donde cada cliente con cuenta publica una tarjeta (datos, profesión, CV) y cualquier visitante, tenga o no cuenta, puede buscar gente y contactarla directo.

La sección tiene que sentirse humana y distinta del resto del sitio, y funcionar perfecto en celular (el visitante típico llega desde WhatsApp o Instagram con el teléfono).

## Objetivos

- Cualquiera ve las tarjetas y el contacto sin crear cuenta.
- Para publicar hace falta cuenta de cliente (ya existe el alta).
- Búsqueda por texto y filtro por categorías en árbol, muy amplio.
- Una experiencia visual propia: tarjetero giratorio, tarjetas sobre fondo hueso.
- Contacto directo por WhatsApp (decisión propuesta, ver Constraints).

## No-objetivos

- Sin fotos. Se evaluó (costo bajo, moderación alta) y Vladimir lo descartó.
- Sin cobro, sin publicidad, sin avisos de empleadores ni postulaciones dentro del sitio.
- Sin mensajería interna: el contacto sale del sitio.

## Anti-objetivos (fracaso aunque "funcione")

- Que parezca una tienda más: debe verse humano y distinto.
- Que el CV de alguien quede expuesto sin que sepa que es público.
- Que rompa la identidad de marca: logo, gatos, etiqueta "Hola soy Vlad", voz en singular, y no mencionar proveedores. No se toca el modo Fallout.

## Decisiones tomadas por Vladimir

1. Contacto visible directo, sin intermediar.
2. Ver tarjetas: sin cuenta. Publicar: con cuenta.
3. Sin fotos. Se carga: datos, profesión, CV.
4. Categorías: árbol de hasta 3 niveles (grupo > rubro > especialidad), con "Otros" en cada nivel para cuando nada encaja.
5. Árbol fijo en un archivo (como `garantias.json`), con "Otros" que aprende (opción C): si alguien elige "Otros" escribe qué hace y eso se guarda; en el panel de admin Vladimir ve qué rubros faltan y los suma al archivo a mano.
6. Campo opcional de GitHub (repositorio) que solo aparece si el camino de categorías pasa por Tecnología y software.
7. Visual: tarjetero giratorio (opción C de las maquetas), tipo rolodex: tarjetas que cuelgan de una base, las de atrás asoman por arriba, la de adelante cae hacia el usuario. Se arrastra con el dedo, con inercia y rebote suave. Sin el fichero físico, sin sonido (solo una vibración muy corta en celulares que la soporten).

## Decisiones propuestas por Claude (a confirmar)

- **LinkedIn:** opcional para todos (decisión final de Vladimir, 01/12/2026; antes se había propuesto obligatorio salvo en oficios, hogar y gastronomía). Si lo completan, no hace falta escribir "https://": "www.linkedin.com/nombre" ya es válido y se guarda como "https://www.linkedin.com/nombre". Lo mismo para GitHub.
- **Moderación:** las tarjetas salen al instante. Cada una tiene un botón "reportar". Hay un panel en el admin para ocultar o borrar tarjetas y ver reportes. No hay revisión previa.
- **Contacto:** WhatsApp, porque es lo que ya usa el sitio. El teléfono sale del celular que ya está en la cuenta, pero se confirma en el formulario.
- **Categorías de primer nivel:** Oficios y construcción; Hogar y servicios; Gastronomía; Ventas y atención al cliente; Administración y contabilidad; Tecnología y software; Diseño y creatividad; Salud y bienestar; Educación; Logística y transporte; Marketing y comunicación; Otros. Rubros y especialidades los redacta el constructor, en español rioplatense.

## Decisiones de Claude tras la revisión (a confirmar)

- **CV:** bucket privado en Supabase y enlaces firmados de vida corta (unos minutos), generados por el servidor cada vez que alguien toca "Ver CV". Los nombres de archivo no son adivinables. Ocultar o borrar la tarjeta borra también el archivo; borrar la cuenta borra tarjeta y CV (cascada con limpieza del Storage). Así "borrar" realmente borra.
- **Teléfono:** no viaja en la lista pública. Se pide al servidor al tocar el botón de WhatsApp, con límite de consultas por IP, para frenar el scraping en masa. Para el visitante se ve igual: toca y abre WhatsApp. La tarjeta guarda su propia copia del número, precargada desde la cuenta y editable, y se valida como celular argentino.
- **Reportes:** los puede hacer cualquiera, sin cuenta, con límite por IP. Un reporte nuevo manda un mail a Vladimir. No se oculta nada automáticamente (para que nadie pueda tirar abajo a otro con reportes falsos); Vladimir decide desde el panel.
- **Nombre en la tarjeta:** nombre y apellido de la cuenta, editable antes de publicar. Se muestra completo, porque es una bolsa de trabajo.
- **Zona:** campo corto obligatorio (barrio o ciudad), que se muestra y entra en la búsqueda de texto. No es un filtro aparte en esta versión.
- **Obligatorios:** categoría completa (en "Otros", el texto es obligatorio y se muestra como la especialidad), nombre, teléfono, zona, descripción, CV y consentimiento. Opcionales: LinkedIn (para todos) y GitHub (solo en Tecnología y software).
- **Búsqueda:** del lado del servidor (nombre, descripción, zona, categoría y texto de "Otros"), con páginas de 30 tarjetas. El tarjetero dibuja solo las tarjetas cercanas a la actual y pide la página siguiente al llegar al final.
- **Quién publica:** cualquier cliente con sesión iniciada, incluidas cuentas mayoristas. Sin requisito de pedido previo.
- **Ubicación en el sitio:** bloque nuevo después de "Categorías", con su propio JS y CSS que se cargan solo cuando la sección se acerca a la pantalla, sin tocar `landing.js`. Más una página `/trabajo` para compartir el enlace por WhatsApp o Instagram. Sin enlace por tarjeta individual en esta versión.

## Planilla de la tarjeta (pedido de Vladimir)

Para quien carga su tarjeta, la planilla es abarcativa y con preguntas precisas: disponibilidad, zona, movilidad, familia e hijos. Son respuestas de opción (se tocan, no se escriben) salvo donde se aclara. Todo se muestra en la tarjeta pública, salvo el teléfono.

- **Disponibilidad** (obligatorias): jornada (varias: tiempo completo, medio tiempo, por horas, fines de semana, changas o por trabajo), turnos (varias: mañana, tarde, noche, rotativos, cualquiera), cuándo puede empezar (ahora mismo, en 15 días, en un mes, a convenir), modalidad (presencial, remoto, híbrido, cualquiera).
- **Zona**: la zona de la planilla base (barrio o ciudad), más "¿te mudarías o trabajarías en otra ciudad?" (sí / no) y "¿hasta dónde podés viajar por trabajo?" (no, dentro de mi ciudad, dentro de la provincia, todo el país), opcionales.
- **Movilidad** (obligatoria): cómo se mueve (varias: auto propio, moto propia, bicicleta, transporte público, a pie); y, opcional, carnet de conducir ("No tengo", "B (auto)", "A (moto)", "Profesional").
- **Experiencia y estudios**: años de experiencia ("Sin experiencia", "Menos de 1 año", "1 a 3 años", "3 a 5 años", "Más de 5 años") y nivel de estudios (primario, secundario, terciario, universitario, oficio con curso o certificado), opcionales; idiomas en texto corto (≤ 80 caracteres), opcional. (Propuesta de Claude, para completar la planilla.)
- **Familia e hijos**, opcionales y marcadas como sensibles: "¿tenés hijos?" (sin hijos, 1, 2, 3 o más) y "¿algo de tu situación familiar que influya en tus horarios?" (texto, ≤ 120 caracteres). Decisión de Claude: solo se guardan y se muestran si la persona las completa, y el formulario avisa "se muestra en tu tarjeta". Lo que no completa no se guarda. Esto evita acumular datos personales que nadie va a ver y le da a cada persona el control de cuánto cuenta.
- **Buscar con estos datos:** además de rubro y texto, se puede filtrar por jornada, modalidad y "tiene movilidad propia".
- Fuente única: la lista de preguntas vive en un archivo del backend y el formulario del navegador se arma a partir de ella.

## Cuando alguien consigue trabajo (pedido de Vladimir)

Si la persona consiguió trabajo a través de la plataforma, se le pide que borre su publicación. Cómo (decisiones de Claude, a confirmar):

- Botón visible "¡Conseguí trabajo!" en su propia tarjeta. Lo toca, ve un mensaje de felicitación en la voz de Vlad, y se borran la tarjeta y el CV (mismo borrado real que "borrar").
- Un mail automático a las 4 semanas de publicada, y luego cada 4 semanas: "¿Seguís buscando?", con dos enlaces: "Sí, seguir publicada" y "Ya conseguí, borrar". Si no hay respuesta tras dos recordatorios, la tarjeta se oculta (no se borra) y se avisa por mail cómo reactivarla.
- Es un pedido y un recordatorio, no una obligación técnica: no se puede verificar quién consiguió trabajo por la plataforma.

## Animación de la frase del módulo

Cuando el módulo entra en pantalla, las dos mitades de la frase se encuentran: las palabras de la primera línea suben desde la izquierda y las de la segunda desde la derecha, una a una y con un leve desenfoque que se afina. Después un resaltado amarillo, como de marcador, barre "laburar," y "laburantes", las dos palabras que se buscan. Nada de subrayados: parecerían el corrector ortográfico marcando la palabra como un error. Al final aparecen los tres puntos de "..." uno por uno y quedan latiendo suave, como el indicador de "escribiendo" de WhatsApp. Las tarjetas de la pila flotan apenas, desfasadas. Con `prefers-reduced-motion` todo aparece quieto y completo. Referencia: `seccion-laburante-home.html` en `.superpowers/brainstorm/`.

## Constraints

- Backend FastAPI y front en JS/CSS vanilla en `web/static/`, sin build. Supabase para datos y Storage.
- El CV se sube a Supabase Storage (patrón ya usado en canjes y recibos: validación de tipo y tamaño en el servidor). Formato sugerido: PDF, tope ~5 MB. Como las tarjetas son públicas, el CV también: hay que avisarlo claramente al subir.
- Datos personales: el CV y el teléfono quedan públicos a propósito. El formulario debe decirlo y pedir un tilde de consentimiento. La persona puede ocultar o borrar su tarjeta en cualquier momento.
- Rutas nuevas van antes del `StaticFiles` mount en `app.py`. Fechas en UTC, se muestran en hora Argentina. Usar `_json_para_script()` para datos dentro de `<script>`. Si un módulo nuevo usa Supabase, resolver `get_client` vía `web.app` (los tests lo parchean).
- Tests: `.venv/bin/python -m pytest tests/ -q`; Supabase mockeado con `tests/fakes_supabase.py`.
- Mobile primero. Respetar `prefers-reduced-motion` (sin giro animado, lista simple). El tarjetero tiene que funcionar también con teclado y lector de pantalla: lista accesible como respaldo.
- Modo Classic oscuro es el único en uso. La sección es un bloque claro (fondo hueso) a propósito, para diferenciarse.

## Approaches considerados

Para el árbol de categorías:

- **A. Fijo en un archivo.** Lo más simple y testeable. No muestra qué le falta a la lista.
- **B. En base de datos con pantalla de admin para editarlo.** Flexible, pero hay que construir esa pantalla: bastante más trabajo.
- **C. Fijo en archivo, más "Otros" con texto libre que se guarda.** Casi el mismo costo que A y muestra qué rubros faltan. **Elegida.**

Para el visual se compararon corcho (notitas), clasificados de diario y tarjetas de presentación; ganó tarjetas, con el giro de rolodex.

## Experiencia, en resumen

- **Home:** un módulo llamado "Sección del laburante", de unos 205 px de alto (un poco más bajo que "Estrés?", que mide 240 px), con el título algo más abajo, con fondo hueso y una pila de tarjetas asomando. El texto del módulo es: "Gente que quiere laburar, gente que busca laburantes...". La frase tiene una animación de entrada (ver abajo). Sin etiquetas tipo "Nuevo" ni "Comunidad". Va entre "Estoy cerca" y "Estrés?". El botón "Entrar" lleva al lado una pala en lugar del círculo con flecha de los otros módulos; cada tanto hace un gesto corto de cavar. Al tocarlo abre la página `/trabajo`.
- **Dentro de `/trabajo`:** título, barra de búsqueda, camino de categorías con subcategorías, tarjetero giratorio y un botón "Publicar mi tarjeta" (lleva a crear cuenta o iniciar sesión).
- **Tarjeta:** rubro, nombre, descripción corta, botón de WhatsApp, enlace al CV, y LinkedIn y GitHub si los cargó.
- **Publicar:** formulario en pasos cortos: categoría (grupo, rubro, especialidad), datos y descripción, LinkedIn (y GitHub si aplica), CV, consentimiento.
- **Cuenta del cliente:** puede editar, ocultar o borrar su tarjeta.
- **Admin:** lista de tarjetas y reportes, ocultar o borrar, y lista de los "Otros" escritos.

## Para el constructor

- Redactar el árbol completo de categorías (el esquema y los 12 grupos están definidos arriba).
- Modelo de datos, endpoints, límites (tamaño del CV, largo de la descripción, tarjetas por persona: una sola por cuenta), validación del link de LinkedIn y GitHub.
- Detalles de animación (valores de física, cuántas tarjetas asoman), tomando como referencia la maqueta `tarjetero-giratorio-v2.html` en `.superpowers/brainstorm/`.
- Antiabuso básico: límite de reportes y de subidas por cuenta.
