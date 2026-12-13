# Avisos de stock Implementation Plan

> Implementación inline con pruebas antes del código; autorización del usuario: reinstalar Impeccable y continuar en la rama.

**Goal:** Guardar búsquedas y enviar una sola notificación por coincidencia futura.
**Architecture:** FastAPI + SQLite persistente junto a PRODUCTOS_PATH; worker de archivo y cola con reserva transaccional; Resend idempotente; formulario vanilla.
**Tech Stack:** Python, SQLite, FastAPI, HTML/CSS/JS, pytest, Playwright.
**Spec:** docs/superpowers/specs/2026-12-11-avisos-stock-design.md

## Global Constraints
No modificar catálogo ni imágenes. No publicar ni enviar emails reales. Mantener cambios previos del usuario. Un correo por aviso.

## Review Focus
Modelo similar incorrecto, color ausente, llamadas concurrentes, respuesta de correo perdida, reinicio durante envío y datos de formulario inválidos.

## Tasks
- [x] Escribir y ver fallar tests de matching, almacenamiento, deduplicación, reserva y reintentos en tests/test_avisos_stock.py.
- [x] Implementar web/avisos_stock.py y soporte idempotente en web/email_util.py; verificar tests.
- [x] Implementar rutas y ciclo de vida en web/avisos_stock_routes.py, integrar publicación en web/app.py; probar con TestClient y base temporal.
- [x] Añadir bloque debajo de categorías en web/static/index.html y archivos avisos-stock.css/js. Probar estados, móvil, escritorio y tema claro.
- [x] Revisar cambios, ejecutar regresión relevante, documentar activación y límites, commit de archivos propios.

## Resultado

Impeccable reinstalada (4.13.8). Launcher sin motor disponible: instrucciones leídas directamente y vista validada con Playwright. Pruebas rojas y verdes de matching, cola, rutas y correo. Revisión independiente detectó Pro+ y Edge; corregidos con regresiones. Verificación visual móvil/escritorio, oscuro/claro, error/reintento/éxito y producto disponible. No se publicaron ramas ni se enviaron correos reales.


## Extensión solicitada: mapeo y página dedicada
- [x] Probar interpretación natural, capacidad, color comercial, contradicciones y ranking estable antes de implementarlos.
- [x] Mover formulario a página pública, dejar solo CTA en home y resolver email autenticado en servidor.
- [x] Probar invitado, sesión válida, email falsificado en payload y falla de cuenta.
- [x] Verificar capturas del acceso y formulario, flujos móvil/escritorio y revisión final.

Verificación ampliada: 108 pruebas aprobadas; ejemplo contrastado con el catálogo local: búsqueda natural iPhone/256GB/verde → iPhone 17 256GB, Sage. Las capturas incluyen el acceso de la home y los formularios de invitado/cuenta.
