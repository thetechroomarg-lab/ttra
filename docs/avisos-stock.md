# Avisos únicos de stock

La home Classic ofrece «¿No encontrás lo que buscás?» después de las categorías. No requiere cuenta. Guarda producto, color y email. Si una coincidencia ya está disponible, devuelve el enlace al catálogo sin suscribir.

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

Coincidencia determinista, sin IA: palabras completas, mayúsculas/acentos indiferentes, `128 GB` equivale a `128GB`. Una capacidad escrita debe coincidir; no se intercambia Pro/Max/Plus/Ultra/Mini/Lite/FE/Air ni se ofrece un usado para una búsqueda de nuevo. Los accesorios no sustituyen al producto buscado. No interpreta especificaciones vagas («barato», «buena cámara») ni corrige modelos mal escritos.

Colores generales aceptan equivalentes explícitos español/inglés y nombres que contienen el color (ej. azul → Forest Blue). «Otro color o acabado» exige nombre exacto normalizado del catálogo/fabricante. «Sin preferencia» admite productos sin color informado. Se conservan imágenes existentes.

Límites: seis solicitudes por IP cada diez minutos, seis por email por hora y cinco avisos activos por email. Se reutiliza la identidad de conexión del proyecto; tras un proxy compartido puede requerir un ajuste del límite por IP. No hay newsletter ni alta de cliente asociada.

## Verificación local (sin correos reales)

```sh
.venv/bin/python -m pytest tests/test_avisos_stock.py tests/test_avisos_stock_routes.py tests/test_email_util.py tests/test_app_catalogo.py -q
AVISOS_STOCK_EMAIL_ENABLED=0 .venv/bin/python -m uvicorn web.app:app --host 127.0.0.1 --port 8041
.venv/bin/python tests/browser/avisos_stock.py
```

Playwright bloquea service workers e intercepta las solicitudes del formulario. Capturas: `outputs/avisos-stock/`. No se debe activar el worker en pruebas contra el catálogo/base de producción.
