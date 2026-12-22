# Sellos por monto comprado

## Intención
Un sello deja de ser "una compra" y pasa a valer US$500 comprados.

## Reglas
- Cada US$500 del total del pedido (`total_usd`) completa un sello. Se cuenta al primer envío del recibo.
- El monto se acumula exacto; el dibujo muestra tramos enteros de US$50 (10 porciones por sello), redondeando hacia abajo.
- 5 sellos siguen dando US$20. Con el premio pendiente la tarjeta queda llena y lo comprado se guarda para la siguiente.
- Los sellos ya juntados se mantienen.
- Mayoristas no participan. Cambiar de tipo de cliente reinicia todo, incluido el monto acumulado.

## Enfoques
- **Elegido:** conservar `sellos_fidelidad` y sumar `fidelidad_resto_usd` (lo acumulado fuera de los sellos enteros). No hace falta convertir datos.
- Descartado: una sola columna con el total en dólares. Obliga a convertir los sellos actuales.

## Cambios
1. `supabase/migrations` + `schema.sql`: columna `fidelidad_resto_usd numeric not null default 0`. **Correr antes de desplegar.**
2. `web/fidelidad.py`: acumulación por monto.
3. `web/app.py`, `web/cuentas.py`, `web/referidos.py`: pasar el monto, exponerlo y reiniciarlo.
4. Perfil (`perfil.js`, `perfil.css`) y mail del recibo (`recibos.py`, `web/mail_sellos/`): sello parcial.
