# Pedidos Fuera de Zona Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Guardar pedidos fuera de la zona automática sin calcularles envío, marcándolos para cotización manual.

**Architecture:** El backend conserva `zona_envio.cotizar` como fuente del cálculo. Solo cambia la decisión del endpoint de pedidos para aceptar `consultar`, guardar `envio_pendiente_cotizacion` y no sumar una línea de envío; el frontend cambia el diálogo para permitir confirmar ese caso.

**Tech Stack:** FastAPI, Python, Supabase/Postgres, JavaScript vanilla, pytest.

**Spec:** `docs/superpowers/specs/2026-12-01-pedidos-fuera-zona-design.md`

## Global Constraints

- No modificar datos existentes ni el cliente/pedido de Nicolás Morales.
- Mantener intactos los cálculos automáticos de zonas gratis y con cargo.
- Todo cambio en `web/` se verifica con `.venv/bin/python -m pytest tests/ -q`.

## Review Focus

- Zona `consultar`: se guarda el pedido, costo cero y marca pendiente.
- Zona `con_cargo`: se sigue exigiendo confirmar el costo exacto.
- Zona `gratis`: no aparece una marca de cotización pendiente.
- Flujo frontend: confirmar no abre WhatsApp ni bloquea el pedido.
- Esquema nuevo: instalaciones existentes reciben el campo con default falso.

### Task 1: Backend y regresiones

**Files:**
- Modify: `tests/test_zona_envio.py`
- Modify: `web/app.py`
- Modify: `web/pedidos.py`

- [ ] Escribir pruebas para aceptar `RIO_CUARTO`, guardar `envio_usd = 0`, no agregar detalle de envío y marcar `envio_pendiente_cotizacion`; conservar pruebas de rechazo por costo incorrecto en zona con cargo.
- [ ] Ejecutar las pruebas nuevas y verificar que fallen por el rechazo actual.
- [ ] Implementar el estado en `guardar_pedido` y en el endpoint, pasando la marca también al actualizar pedidos pendientes.
- [ ] Ejecutar el archivo de pruebas y verificar que pase.

### Task 2: Frontend y esquema

**Files:**
- Modify: `web/static/landing.js`
- Modify: `supabase/schema.sql`
- Create: `supabase/migrations/20261201_pedidos_envio_pendiente.sql`
- Modify: `tests/test_zona_envio.py`

- [ ] Agregar prueba textual del diálogo y del payload de confirmación para zona a coordinar.
- [ ] Cambiar el diálogo para que `consultar` confirme el pedido y no abra WhatsApp automáticamente.
- [ ] Agregar la columna booleana y la migración idempotente.
- [ ] Ejecutar la suite completa y revisar el diff.

