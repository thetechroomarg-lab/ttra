# Pedidos fuera de zona: diseño

## Intención

Permitir que un cliente cargue un pedido aunque su domicilio esté fuera del
límite automático de entrega. En esos casos el pedido se guarda sin costo de
envío y queda identificado como pendiente de cotización manual.

## Objetivos

- Mantener el cálculo y validación automática para envíos gratis o con cargo.
- No bloquear pedidos cuya zona sea `consultar`.
- Informar al cliente que el pedido fue recibido y que el costo se coordinará
  aparte.
- Dejar una marca persistente para administración, sin modificar clientes ni
  pedidos existentes.

## No objetivos

- No calcular automáticamente un precio para Buenos Aires u otras zonas fuera
  del límite.
- No cambiar el pedido de Nicolás Morales.
- No alterar el flujo de clientes dentro de la zona automática.

## Decisión

El backend tratará `zona == "consultar"` como un pedido válido: usará
`envio_usd = 0`, agregará `envio_pendiente_cotizacion = true` al pedido y no
agregará una línea de envío al detalle. El frontend permitirá confirmar y
mostrará el aviso correspondiente. Se agrega la columna booleana con default
`false` en el esquema y en una migración nueva.

## Alternativas descartadas

- Permitirlo sin una marca persistente: es más pequeño, pero confunde envío
  gratis con envío aún no cotizado.
- Reutilizar `observaciones_cadete`: mezcla una nota operativa libre con un
  estado de negocio y puede sobrescribirse.

