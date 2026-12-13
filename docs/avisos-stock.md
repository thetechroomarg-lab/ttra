# Avisos únicos de stock

La home Classic ofrece un único botón «¿No encontrás lo que buscás? / Avisame cuando ingrese» después de las categorías, sin formulario embebido. Abre `/avisos-stock`, página pública. Con sesión activa, el formulario oculta el email y el servidor toma el de la cuenta (ignora cualquier email del payload). Como invitado, pide email sin exigir registro. Un error al consultar la cuenta no degrada silenciosamente a invitado; una sesión vencida pide completar el email conservando la búsqueda. Si una coincidencia ya está disponible, devuelve el enlace al catálogo sin suscribir.

## Activación al desplegar

1. Publicar la rama de la feature en el entorno elegido (no activar con datos reales en una preview).
2. `PRODUCTOS_PATH` debe apuntar al catálogo publicado en un volumen persistente. Por defecto, los avisos viven en `.security/avisos-stock.sqlite3` junto a ese catálogo. Opcional: `AVISOS_STOCK_PATH=/volumen/.security/avisos-stock.sqlite3`.
3. Configurar `RESEND_API_KEY` y `AVISOS_STOCK_EMAIL_ENABLED=1`, reiniciar el servicio. Por defecto los envíos están desactivados para no mandar correos desde staging/local. La API permite guardar búsquedas para probar con base aislada.
4. Usar una base diferente por entorno. Respaldar el archivo SQLite con la API backup de SQLite, no copiarlo durante una escritura. Este diseño requiere una instancia/volumen compartido; no usar réplicas con bases independientes.

El worker arranca con FastAPI, observa el catálogo cada segundo y se despierta al terminar `POST /admin/productos`. También detecta reemplazos directos del archivo y novedades durante un reinicio. La fila publicada con precio USD positivo se considera disponible, salvo marca explícita de falta de stock. La frecuencia limita el envío a aproximadamente un correo por segundo por worker, sujeto a la respuesta del proveedor. No depende de visitas a la web.

## Un único correo

- Registro deduplicado por email normalizado + búsqueda normalizada + color.
- Transacción SQLite reserva el aviso antes de contactar Resend.
- La primera coincidencia congela el contenido del email. Todos los reintentos usan el mismo contenido y `Idempotency-Key: aviso-stock/<id>`.
- Si Resend devuelve un ID, pasa a `enviado` y queda excluido de todas las próximas búsquedas. Significa **aceptado por el proveedor**, no entrega confirmada.
- Un timeout, corte o respuesta sin ID se reintenta después de 120 segundos. Un reinicio respeta esa reserva.
- Después de 23 horas desde el primer intento pasa a `revision`; nunca se reenvía automáticamente fuera de la ventana. Resend conserva claves 24h: https://resend.com/docs/dashboard/emails/idempotency-keys.
- No borrar ni reiniciar filas enviadas, ni restaurar copias antiguas sobre la base activa: se perdería la protección permanente contra reenvíos.

Un aviso en `revision` requiere contrastar el ID del aviso y la clave idempotente con el panel de Resend antes de intervenir. No volverlo a `pendiente` ni cambiar su ID para «probar de nuevo»: podría duplicar un correo aceptado. La base conserva el estado para auditoría; «borrar de la lógica» significa retirarlo de la cola activa, no destruir la evidencia antiduplicado.

## Matching y límites

Coincidencia determinista, sin IA: interpreta frases habituales de solicitud, extrae el color escrito y compara requisitos explícitos. Mayúsculas/acentos indiferentes; `128 GB` y `128 gigas` equivalen a `128GB`. Si no indica generación (ej. «iPhone de 256GB»), admite generaciones/variantes que cumplan lo solicitado. Si indica «iPhone 15», la generación y variante son obligatorias. Una capacidad escrita debe coincidir; no se intercambia Pro/Max/Plus/Ultra/Mini/Lite/FE/Air ni se ofrece un usado para una búsqueda de nuevo. Los accesorios no sustituyen al producto buscado. No interpreta especificaciones vagas («barato», «buena cámara») ni corrige modelos mal escritos.

Colores generales aceptan equivalentes explícitos español/inglés y nombres que contienen el color (ej. azul → Forest Blue). Mapeo comercial verificado por modelo en `_ACABADOS`: iPhone 17 Sage/Salvia/Verde salvia → verde; Mist Blue/Azul neblina → azul; Lavender/Lavanda → violeta. Fuentes: https://www.apple.com/iphone-17/specs/ y https://www.apple.com/es/iphone-17/. La coincidencia de un acabado específico no se amplía a cualquier tonalidad de su familia. No se infieren acabados ambiguos como Midnight o Starlight para otras familias sin verificarlos. «Otro color o acabado» acepta esas equivalencias y nombres exactos normalizados del catálogo/fabricante. El correo muestra el color comercial real que cumplió los requisitos. Si texto y selector contradicen colores, o hay negaciones/alternativas, se pide reformular antes de guardar. Entre candidatos válidos se prioriza el de menos variantes/términos no pedidos, con desempate estable por nombre; jamás se relaja capacidad, generación o color para elegir uno parecido. «Sin preferencia» admite productos sin color informado. Se conservan imágenes existentes.

Límites: seis solicitudes por sesión/cuenta cada diez minutos, seis por email por hora y cinco avisos activos por email. La sesión es firmada; el presupuesto por email persiste aunque se reinicie la sesión. No se usa la IP del proxy compartido de Railway como límite global de clientes. No hay newsletter ni alta de cliente asociada.

## Verificación local (sin correos reales)

```sh
.venv/bin/python -m pytest tests/test_avisos_stock.py tests/test_avisos_stock_routes.py tests/test_email_util.py tests/test_app_catalogo.py -q
AVISOS_STOCK_EMAIL_ENABLED=0 .venv/bin/python -m uvicorn web.app:app --host 127.0.0.1 --port 8042
.venv/bin/python tests/browser/avisos_stock.py
```

Playwright bloquea service workers e intercepta las solicitudes del formulario. Capturas: `outputs/avisos-stock/`. No se debe activar el worker en pruebas contra el catálogo/base de producción.
