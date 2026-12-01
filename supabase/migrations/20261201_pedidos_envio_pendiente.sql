-- Los pedidos fuera del límite automático se guardan para cotización manual.
alter table pedidos
  add column if not exists envio_pendiente_cotizacion boolean not null default false;
