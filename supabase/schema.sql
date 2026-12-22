-- supabase/schema.sql
-- Correr esto una sola vez en el SQL Editor del proyecto de Supabase.

create extension if not exists pgcrypto;

create table if not exists clientes (
  id uuid primary key default gen_random_uuid(),
  auth_id uuid unique references auth.users(id) on delete set null,
  nombre text not null,
  apellido text not null,
  celular text not null unique,
  email text not null unique,
  provincia text,
  username text unique,
  tipo_cliente text not null default 'minorista',
  debe_cambiar_password boolean not null default false,
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now()
);

-- Los clientes existentes quedan sin provincia; las altas nuevas la
-- completan obligatoriamente desde la aplicación.
alter table clientes add column if not exists provincia text;

-- Contactos tipo "proveedor" (sin cuenta web, sin mail) pueden quedar
-- cargados solo con dirección, para autocompletar el botón "Vamos" del
-- panel de entregas sin tener que tipearla cada vez.
alter table clientes alter column email drop not null;
alter table clientes add column if not exists direccion text;

-- Fecha en que una cuenta mayorista aceptó las condiciones comerciales
-- para revendedores (popup obligatorio en la landing). Null = no aceptadas.
alter table clientes add column if not exists condiciones_mayorista_aceptadas_en timestamptz;
-- Listado WhatsApp: ganancia en USD elegida por franja de US$ 300 (ver migración 20261125).
alter table clientes add column if not exists listado_ganancias jsonb not null default '{}'::jsonb;
-- Programa de fidelización: un sello por cada US$500 comprados en entregas de
-- un pedido con cuenta. Llega a 5 y se congela ahí hasta que el cliente use el
-- código de fidelidad_ultimo_codigo; recién entonces vuelve a 0.
alter table clientes add column if not exists sellos_fidelidad integer not null default 0;
alter table clientes add column if not exists fidelidad_ultimo_codigo text;
-- Cada sello son US$500: acá queda lo comprado que todavía no completa uno
-- (ver migración 20261222).
alter table clientes add column if not exists fidelidad_resto_usd numeric not null default 0;
-- Programa de referidos: cada cliente tiene un código personal para compartir.
-- referido_por = quién lo invitó; referido_premiado_en = cuándo su primera
-- compra (recibo enviado) le acreditó US$5 al referente (una sola vez).
-- referidos_codigo_premio = cupón acumulado sin usar del referente.
-- referido_premio_codigo = cupón del referente donde se acreditaron los US$5
-- de este referido (para listar en el perfil qué amigos componen el descuento).
alter table clientes add column if not exists codigo_referido text unique;
alter table clientes add column if not exists referido_por uuid references clientes(id) on delete set null;
alter table clientes add column if not exists referido_premiado_en timestamptz;
alter table clientes add column if not exists referidos_codigo_premio text;
alter table clientes add column if not exists referido_premio_codigo text;
-- Saldos de referidos. Directos: US$5 por la primera compra de cada amigo
-- invitado, sin tope por compra. Red (multinivel decreciente y compras
-- repetidas): acumula sin límite, con fracciones de centavo exactas; en cada
-- compra se aplican como máximo US$15.
alter table clientes add column if not exists saldo_directos_usd numeric not null default 0;
alter table clientes add column if not exists red_saldo_usd numeric not null default 0;
-- Al pasar entre minorista y mayorista los beneficios arrancan de cero:
-- "Mi red" solo cuenta ganancias desde esta fecha.
alter table clientes add column if not exists beneficios_desde timestamptz;

-- Un cliente que se dio de baja del mailing de novedades (link en el
-- footer del mail) queda excluido de la audiencia de próximas campañas.
alter table clientes add column if not exists no_mailing boolean not null default false;

-- Estado de la campaña de mailing de novedades (snapshot del catálogo, nota
-- pendiente, borrador actual). Una sola fila por `clave` — no es historial,
-- es el "último valor conocido" de cada cosa, para que tanto un script local
-- como la rutina en la nube lean/escriban el mismo estado.
create table if not exists mailing_estado (
  clave text primary key,
  valor jsonb not null,
  actualizado_en timestamptz not null default now()
);

-- Un registro por campaña efectivamente enviada (no por borrador armado).
create table if not exists mailing_envios (
  id uuid primary key default gen_random_uuid(),
  productos int not null,
  ok int not null,
  fallidos int not null,
  enviado_en timestamptz not null default now()
);

-- Versiones inmutables de campañas visuales. Cada regeneración conserva la
-- anterior y crea una versión hija; el manifiesto contiene el HTML aprobado,
-- productos/precios congelados y el hash del arte persistente.
create table if not exists mailing_campanias (
  id uuid primary key default gen_random_uuid(),
  campaign_id uuid not null,
  parent_id uuid references mailing_campanias(id) on delete set null,
  version integer not null,
  estado text not null check (estado in ('previsualizado','aprobado','enviando','enviado','invalidado')),
  manifest jsonb not null,
  creado_en timestamptz not null default now(),
  aprobado_en timestamptz,
  enviado_en timestamptz,
  resultado jsonb,
  unique (campaign_id, version)
);
alter table mailing_campanias enable row level security;

-- Resultado por destinatario para auditoría y para evitar reintentos ciegos
-- tras un fallo parcial del proveedor de correo.
create table if not exists mailing_envios_detalle (
  version_id uuid not null references mailing_campanias(id) on delete cascade,
  cliente_id uuid not null references clientes(id) on delete cascade,
  estado text not null check (estado in ('ok','fallido')),
  error text,
  enviado_en timestamptz not null default now(),
  primary key (version_id, cliente_id)
);
alter table mailing_envios_detalle enable row level security;

-- Compare-and-set del estado para que dos aprobaciones/envíos concurrentes
-- no puedan avanzar la misma versión desde el mismo estado.
create or replace function public.transicionar_mailing_campania(
  p_id uuid, p_desde text, p_hacia text, p_cambios jsonb default '{}'::jsonb
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare fila mailing_campanias;
begin
  if not (
    (p_desde = 'previsualizado' and p_hacia in ('aprobado', 'invalidado'))
    or (p_desde = 'aprobado' and p_hacia in ('enviando', 'invalidado'))
    or (p_desde = 'enviando' and p_hacia = 'enviado')
  ) then
    raise exception 'invalid_mailing_transition';
  end if;
  update mailing_campanias
     set estado = p_hacia,
         aprobado_en = case when p_hacia = 'aprobado' then now() else aprobado_en end,
         enviado_en = case when p_hacia = 'enviado' then now() else enviado_en end,
         resultado = coalesce(p_cambios->'resultado', resultado)
   where id = p_id and estado = p_desde
   returning * into fila;
  if fila.id is null then
    raise exception 'invalid_mailing_transition';
  end if;
  return to_jsonb(fila);
end;
$$;
revoke all on function public.transicionar_mailing_campania(uuid, text, text, jsonb) from public;
revoke all on function public.transicionar_mailing_campania(uuid, text, text, jsonb) from anon, authenticated;
grant execute on function public.transicionar_mailing_campania(uuid, text, text, jsonb) to service_role;

-- Domicilios guardados por cliente para el checkout (hasta 5, uno
-- predeterminado). La columna clientes.direccion se mantiene aparte: la
-- sigue usando el panel admin para el "Vamos" de contactos-proveedor.
create table if not exists domicilios_cliente (
  id uuid primary key default gen_random_uuid(),
  cliente_id uuid not null references clientes(id) on delete cascade,
  alias text not null,
  direccion text not null,
  predeterminado boolean not null default false,
  creado_en timestamptz not null default now()
);
create index if not exists domicilios_cliente_cliente_id_idx on domicilios_cliente (cliente_id);
alter table domicilios_cliente enable row level security;
-- Coordenadas exactas del domicilio (ver comentario análogo en pedidos).
alter table domicilios_cliente add column if not exists lat double precision;
alter table domicilios_cliente add column if not exists lng double precision;
-- Piso y departamento: opcionales y aparte de la calle, así el link a Maps
-- ("Vamos" en los paneles de admin/cadete) usa solo la dirección y el piso/depto
-- se muestra como aclaración.
alter table domicilios_cliente add column if not exists piso text;
alter table domicilios_cliente add column if not exists depto text;

-- Migra el domicilio único que ya tenían las cuentas de clientes reales
-- (columna clientes.direccion) como su primer domicilio guardado,
-- predeterminado. No toca a los contactos-proveedor (sin auth_id).
insert into domicilios_cliente (cliente_id, alias, direccion, predeterminado)
select id, 'Principal', direccion, true
from clientes
where auth_id is not null
  and direccion is not null and trim(direccion) <> ''
  and not exists (select 1 from domicilios_cliente d where d.cliente_id = clientes.id);

create table if not exists pedidos (
  id uuid primary key default gen_random_uuid(),
  cliente_id uuid not null references clientes(id) on delete cascade,
  productos jsonb not null,
  detalle jsonb,
  total_usd numeric,
  descuento_usd numeric,
  modo_precio text not null default 'minorista',
  descuento_mayorista_usd numeric not null default 0,
  recibo_id text,
  recibo_emitido_en timestamptz,
  recibo_enviado_en timestamptz,
  fecha_entrega date,
  origen text not null default 'whatsapp',
  fecha timestamptz not null default now()
);

alter table pedidos add column if not exists fecha_entrega date;
alter table pedidos add column if not exists detalle jsonb;
alter table pedidos add column if not exists total_usd numeric;
alter table pedidos add column if not exists descuento_usd numeric;
alter table pedidos add column if not exists modo_precio text not null default 'minorista';
alter table pedidos add column if not exists descuento_mayorista_usd numeric not null default 0;
alter table pedidos add column if not exists recibo_id text;
alter table pedidos add column if not exists recibo_emitido_en timestamptz;
alter table pedidos add column if not exists recibo_pago jsonb;
alter table pedidos add column if not exists recibo_enviado_en timestamptz;
alter table pedidos add column if not exists direccion_entrega text;
alter table pedidos add column if not exists piso_entrega text;
alter table pedidos add column if not exists depto_entrega text;
alter table pedidos add column if not exists orden_entrega integer;
alter table pedidos add column if not exists fotos_series jsonb not null default '[]'::jsonb;
-- Slug del cadete al que se derivó la entrega (ej. "alejo"), o null si la
-- maneja el admin. Ver panel restringido en /admin/cadete.
alter table pedidos add column if not exists asignado_a text;
alter table pedidos add column if not exists observaciones_cadete text;
-- Coordenadas exactas de la entrega (geolocalización del navegador o el
-- punto elegido en el autocomplete de Google Places), para que el link
-- "Vamos" del panel lleve a la casa puntual en barrios privados en vez de
-- solo buscar el texto de la dirección. Null si no se pudo capturar.
alter table pedidos add column if not exists lat double precision;
alter table pedidos add column if not exists lng double precision;
alter table pedidos add column if not exists envio_pendiente_cotizacion boolean not null default false;
-- Borrado temporal (papelera): una fila con borrado_en no nulo queda oculta
-- de todas las listas activas pero sigue existiendo 48hs por si hay que
-- restaurarla. Se purga (delete real) al superar ese plazo, de forma
-- perezosa, la próxima vez que alguien abre la papelera.
alter table pedidos add column if not exists borrado_en timestamptz;
alter table pedidos add column if not exists borrado_por text;
-- Marca cuándo se mandó el mail de seguimiento post-entrega (7 días después
-- de enviar el recibo). Null hasta que el envío tiene éxito.
alter table pedidos add column if not exists seguimiento_enviado_en timestamptz;
-- Marca cuándo se mandó el mail con 5 productos recomendados (30 días después
-- de enviar el recibo). Null hasta que se envía o se descarta (cliente sin mail
-- o dado de baja del mailing).
alter table pedidos add column if not exists recomendacion_enviado_en timestamptz;
create unique index if not exists pedidos_recibo_id_unico
  on pedidos (recibo_id) where recibo_id is not null;
create index if not exists pedidos_fecha_orden_entrega_idx
  on pedidos (fecha_entrega, orden_entrega);

-- Tareas operativas creadas desde el panel de entregas. No generan recibos
-- ni se muestran al cliente.
create table if not exists tareas_entrega (
  id uuid primary key default gen_random_uuid(),
  fecha_entrega date not null,
  titulo text not null,
  cliente_id uuid references clientes(id) on delete set null,
  nota text,
  direccion text,
  orden integer not null default 0,
  creada_en timestamptz not null default now()
);
create index if not exists tareas_entrega_fecha_orden_idx
  on tareas_entrega (fecha_entrega, orden);
alter table tareas_entrega add column if not exists completada_en timestamptz;
alter table tareas_entrega add column if not exists cliente_id uuid references clientes(id) on delete set null;
-- Nombre del cliente tal cual lo escribió el admin al crear la tarea: puede
-- coincidir con un cliente real (cliente_id) o ser un nombre libre sin
-- cuenta asociada — el campo "Cliente" del formulario ya no es opcional y
-- siempre se guarda, coincida o no con la base.
alter table tareas_entrega add column if not exists cliente_nombre text;
alter table tareas_entrega add column if not exists asignado_a text;
alter table tareas_entrega add column if not exists observaciones_cadete text;
alter table tareas_entrega add column if not exists borrado_en timestamptz;
alter table tareas_entrega add column if not exists borrado_por text;

-- Recibos generados a mano desde una nota del cadete, sin depender de que
-- exista un pedido en la base (ver panel "Recibo" en /admin/cadete). Los
-- items son una instantánea: nombre + precio USD tal cual los cargó el
-- cadete, no una referencia viva al catálogo.
create table if not exists recibos_manuales (
  id uuid primary key default gen_random_uuid(),
  tarea_id uuid references tareas_entrega(id) on delete set null,
  nombre_cliente text not null,
  email_cliente text not null,
  items jsonb not null,
  total_usd numeric not null,
  fotos_series jsonb not null default '[]'::jsonb,
  recibo_id text unique,
  creado_por text not null,
  creado_en timestamptz not null default now(),
  enviado_en timestamptz
);
create index if not exists recibos_manuales_tarea_idx on recibos_manuales (tarea_id);
alter table recibos_manuales enable row level security;

create sequence if not exists public.recibos_numero_seq start with 1993;
create or replace function public.siguiente_numero_recibo()
returns text language sql security definer set search_path = public as $$
  select '0001-' || nextval('public.recibos_numero_seq')::text;
$$;

create table if not exists interacciones_cliente (
  id uuid primary key default gen_random_uuid(),
  cliente_id uuid references clientes(id) on delete cascade,
  anon_id text,
  session_id text,
  tipo_evento text not null,
  producto_nombre text,
  categoria text,
  marca text,
  metadata jsonb not null default '{}'::jsonb,
  fecha timestamptz not null default now()
);

create table if not exists codigos_descuento (
  id uuid primary key default gen_random_uuid(),
  cliente_id uuid not null references clientes(id) on delete cascade,
  code text not null unique,
  productos jsonb not null default '[]'::jsonb,
  descuento_usd integer not null default 5,
  activo boolean not null default false,
  usado_en timestamptz,
  creado_en timestamptz not null default now()
);
-- Tope total del descuento (premio de fidelidad). Null = código de mailing de
-- siempre: descuento por unidad, solo sobre los productos de la lista.
alter table codigos_descuento add column if not exists tope_total_usd numeric;
-- Regla de oro: el descuento se le resta al cliente recién cuando se envía el
-- recibo. Al confirmar el pedido el código queda reservado para ese pedido
-- (no se puede usar en otro mientras el pedido siga en pie); el envío del
-- recibo lo marca usado_en. Si el pedido se borra, la reserva deja de valer.
alter table codigos_descuento add column if not exists reservado_pedido_id uuid references pedidos(id) on delete set null;
alter table codigos_descuento add column if not exists reservado_en timestamptz;
-- Cuánto se aplicó realmente en el pedido que reservó el cupón: al enviarse
-- el recibo se descuenta solo eso de los saldos y el resto queda guardado.
alter table codigos_descuento add column if not exists aplicado_usd numeric;
-- Código público (sin cliente): lo puede aplicar cualquier cliente y es de un
-- solo uso, porque el primer pedido que lo reserva lo deja tomado.
alter table codigos_descuento alter column cliente_id drop not null;
-- Vencimiento opcional (null = no vence): pasada esa hora el código ya no se
-- puede aplicar ni reservar. Lo usan los códigos de promo por mail.
alter table codigos_descuento add column if not exists vence_en timestamptz;

-- Cada ganancia que una compra le generó a alguien de la cadena de padrinos.
-- Alimenta el árbol "Mi red" del perfil y evita pagar dos veces un pedido.
create table if not exists referidos_ganancias (
  id uuid primary key default gen_random_uuid(),
  beneficiario_id uuid not null references clientes(id) on delete cascade,
  origen_cliente_id uuid references clientes(id) on delete set null,
  pedido_id uuid references pedidos(id) on delete set null,
  nivel integer not null,
  compra_numero integer not null,
  monto_usd numeric not null,
  acreditado_usd numeric not null,
  bolsa text not null,
  creado_en timestamptz not null default now(),
  unique (beneficiario_id, pedido_id)
);
alter table referidos_ganancias enable row level security;

-- Códigos promo genéricos (no atados a un cliente): al aplicarse suman un
-- producto de regalo a $0 al pedido, hasta agotar usos_maximos usos totales.
create table if not exists codigos_promo (
  id uuid primary key default gen_random_uuid(),
  code text not null unique,
  producto_regalo text not null,
  usos_maximos integer not null default 20,
  usos_actuales integer not null default 0,
  activo boolean not null default true,
  creado_en timestamptz not null default now()
);

-- Retira la firma anterior de forma idempotente antes de ampliar el RPC.
drop function if exists public.guardar_pedido_con_descuento_mailing(
  uuid, text, jsonb, jsonb, numeric, numeric, numeric, date, text, text, numeric, text
);

-- Mailing opcional, regalo opcional y pedido se bloquean y confirman en una
-- sola transacción. Solo service_role puede invocar este RPC.
create or replace function public.guardar_pedido_con_descuento_mailing(
  p_cliente_id uuid,
  p_codigo text,
  p_productos jsonb,
  p_detalle jsonb,
  p_total_usd numeric,
  p_descuento_usd numeric,
  p_descuento_mailing_usd numeric,
  p_fecha_entrega date,
  p_direccion_entrega text,
  p_modo_precio text,
  p_descuento_mayorista_usd numeric,
  p_origen text default 'whatsapp',
  p_codigo_promo text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_codigo codigos_descuento%rowtype;
  v_codigo_promo codigos_promo%rowtype;
  v_pedido pedidos%rowtype;
  v_item jsonb;
  v_cantidad_item integer;
  v_cantidad_total integer := 0;
  v_unitario numeric;
  v_subtotal numeric;
  v_total_bruto numeric := 0;
  v_descuento_cantidad numeric := 0;
  v_descuento_mailing numeric := 0;
  v_descuento_total numeric;
  v_detalle_nuevo jsonb;
  v_detalle_consolidado jsonb;
  v_productos_nuevos jsonb;
  v_productos_consolidados jsonb;
  v_consolidar boolean;
begin
  p_codigo := nullif(upper(trim(p_codigo)), '');
  p_codigo_promo := nullif(upper(trim(p_codigo_promo)), '');
  if p_modo_precio is null
     or p_modo_precio not in ('minorista', 'mayorista')
     or p_descuento_mayorista_usd is null
     or p_descuento_mayorista_usd < 0
     or (p_modo_precio = 'minorista' and p_descuento_mayorista_usd <> 0)
     or p_fecha_entrega is null
     or jsonb_typeof(p_productos) is distinct from 'array'
     or jsonb_typeof(p_detalle) is distinct from 'array'
     or jsonb_array_length(p_detalle) = 0 then
    return jsonb_build_object('ok', false, 'error', 'pedido_invalido');
  end if;

  if p_codigo is not null then
    select * into v_codigo
    from codigos_descuento
    where (cliente_id = p_cliente_id or cliente_id is null)
      and code = p_codigo
      and activo = true
      and usado_en is null
      and (vence_en is null or vence_en > now())
      and (
        reservado_pedido_id is null
        or not exists (
          select 1 from pedidos reservado
          where reservado.id = codigos_descuento.reservado_pedido_id
            and reservado.borrado_en is null
        )
      )
    for update;
    if not found then
      return jsonb_build_object('ok', false, 'error', 'codigo_no_disponible');
    end if;
  end if;

  if p_codigo_promo is not null then
    select * into v_codigo_promo
    from codigos_promo
    where code = p_codigo_promo
      and activo = true
      and usos_actuales < usos_maximos
    for update;
    if not found then
      return jsonb_build_object('ok', false, 'error', 'codigo_promo_no_disponible');
    end if;
  end if;

  for v_item in select value from jsonb_array_elements(p_detalle)
  loop
    begin
      v_cantidad_item := (v_item ->> 'cantidad')::integer;
      v_unitario := (v_item ->> 'usd_unitario')::numeric;
      v_subtotal := (v_item ->> 'usd_subtotal')::numeric;
    exception when others then
      return jsonb_build_object('ok', false, 'error', 'montos_invalidos');
    end;
    if v_cantidad_item <= 0 or v_unitario <= 0
       or v_subtotal is distinct from v_unitario * v_cantidad_item then
      return jsonb_build_object('ok', false, 'error', 'montos_invalidos');
    end if;
    v_cantidad_total := v_cantidad_total + v_cantidad_item;
    v_total_bruto := v_total_bruto + v_subtotal;
    if p_codigo is not null and (v_codigo.tope_total_usd is not null or exists (
      select 1
      from jsonb_array_elements_text(coalesce(v_codigo.productos, '[]'::jsonb)) elegible(nombre)
      where elegible.nombre = v_item ->> 'nombre'
    )) then
      v_descuento_mailing := v_descuento_mailing
        + least(coalesce(nullif(v_codigo.descuento_usd, 0), 5)::numeric, v_unitario)
          * v_cantidad_item;
    end if;
  end loop;
  -- Código con tope (premio de fidelidad): vale para cualquier producto y
  -- descuenta como máximo el tope en total, no por unidad.
  if p_codigo is not null and v_codigo.tope_total_usd is not null then
    v_descuento_mailing := least(v_descuento_mailing, v_codigo.tope_total_usd);
  end if;

  if p_modo_precio = 'minorista' then
    if v_cantidad_total >= 6 then
      v_descuento_cantidad := 7.5 * v_cantidad_total;
    elsif v_cantidad_total >= 2 then
      v_descuento_cantidad := 5 * v_cantidad_total;
    end if;
  end if;
  v_descuento_total := least(
    v_descuento_cantidad + v_descuento_mailing,
    v_total_bruto
  );
  if (p_codigo is not null and (p_modo_precio <> 'minorista' or v_descuento_mailing <= 0))
     or (p_codigo is null and p_descuento_mailing_usd is distinct from 0)
     or p_descuento_mailing_usd is distinct from v_descuento_mailing
     or p_descuento_usd is distinct from v_descuento_total
     or p_total_usd is distinct from v_total_bruto - v_descuento_total then
    return jsonb_build_object('ok', false, 'error', 'montos_invalidos');
  end if;

  v_productos_nuevos := p_productos;
  v_detalle_nuevo := p_detalle;
  if p_codigo_promo is not null then
    v_productos_nuevos := v_productos_nuevos || jsonb_build_array(
      format('%s (regalo código %s)', v_codigo_promo.producto_regalo, v_codigo_promo.code)
    );
    v_detalle_nuevo := v_detalle_nuevo || jsonb_build_array(jsonb_build_object(
      'nombre', v_codigo_promo.producto_regalo,
      'color', null,
      'cantidad', 1,
      'usd_unitario', 0,
      'usd_subtotal', 0,
      'tipo', 'regalo_promocional',
      'codigo_promo', v_codigo_promo.code
    ));
  end if;

  select * into v_pedido
  from pedidos
  where cliente_id = p_cliente_id
    and fecha_entrega = p_fecha_entrega
    and modo_precio = p_modo_precio
    and direccion_entrega is not distinct from p_direccion_entrega
    and recibo_enviado_en is null
    and detalle is not null
    and total_usd is not null
  order by fecha
  limit 1
  for update;
  v_consolidar := found;

  if v_consolidar then
    select coalesce(jsonb_agg(valor order by primera_pos), '[]'::jsonb)
    into v_productos_consolidados
    from (
      select valor, min(posicion) as primera_pos
      from jsonb_array_elements(
        coalesce(v_pedido.productos, '[]'::jsonb) || v_productos_nuevos
      ) with ordinality elemento(valor, posicion)
      group by valor
    ) unicos;

    select coalesce(jsonb_agg(item_final order by primera_pos), '[]'::jsonb)
    into v_detalle_consolidado
    from (
      select
        ((array_agg(item order by posicion))[1] - 'cantidad' - 'usd_subtotal')
          || jsonb_build_object(
            'cantidad', sum((item ->> 'cantidad')::integer),
            'usd_subtotal', sum((item ->> 'usd_subtotal')::numeric)
          ) as item_final,
        min(posicion) as primera_pos
      from (
        select item, posicion::bigint
        from jsonb_array_elements(coalesce(v_pedido.detalle, '[]'::jsonb))
          with ordinality existente(item, posicion)
        union all
        select item, 1000000 + posicion::bigint
        from jsonb_array_elements(v_detalle_nuevo)
          with ordinality nuevo(item, posicion)
      ) items
      group by item ->> 'nombre', item ->> 'color',
        (item ->> 'usd_unitario')::numeric, item ->> 'tipo', item ->> 'codigo_promo'
    ) agrupados;

    update pedidos
    set productos = v_productos_consolidados,
        detalle = v_detalle_consolidado,
        total_usd = v_pedido.total_usd + p_total_usd,
        descuento_usd = coalesce(v_pedido.descuento_usd, 0) + p_descuento_usd,
        descuento_mayorista_usd = coalesce(v_pedido.descuento_mayorista_usd, 0)
          + p_descuento_mayorista_usd,
        direccion_entrega = p_direccion_entrega
    where id = v_pedido.id
    returning * into v_pedido;
  else
    insert into pedidos (
      cliente_id, productos, detalle, total_usd, descuento_usd,
      modo_precio, descuento_mayorista_usd, fecha_entrega,
      direccion_entrega, origen
    ) values (
      p_cliente_id, v_productos_nuevos, v_detalle_nuevo, p_total_usd, p_descuento_usd,
      p_modo_precio, p_descuento_mayorista_usd, p_fecha_entrega,
      p_direccion_entrega, coalesce(p_origen, 'whatsapp')
    ) returning * into v_pedido;
  end if;

  if p_codigo is not null then
    -- Se reserva para este pedido; se consume al enviar el recibo.
    update codigos_descuento
    set reservado_pedido_id = v_pedido.id,
        reservado_en = now()
    where id = v_codigo.id and usado_en is null;
    if not found then
      raise exception 'El codigo fue consumido concurrentemente';
    end if;
  end if;

  if p_codigo_promo is not null then
    update codigos_promo
    set usos_actuales = usos_actuales + 1
    where id = v_codigo_promo.id
      and activo = true
      and usos_actuales < usos_maximos;
    if not found then
      raise exception 'El regalo fue consumido concurrentemente';
    end if;
  end if;

  return jsonb_build_object('ok', true, 'pedido', to_jsonb(v_pedido));
end;
$$;

revoke all on function public.guardar_pedido_con_descuento_mailing(
  uuid, text, jsonb, jsonb, numeric, numeric, numeric, date, text, text, numeric, text, text
) from public, anon, authenticated;
grant execute on function public.guardar_pedido_con_descuento_mailing(
  uuid, text, jsonb, jsonb, numeric, numeric, numeric, date, text, text, numeric, text, text
) to service_role;

alter table codigos_promo enable row level security;

insert into codigos_promo (code, producto_regalo, usos_maximos)
values ('QUIEROMISPLAY6', 'Auriculares Redmi 6 Play', 20)
on conflict (code) do nothing;

-- Al borrar auth.users se borra su perfil y, por las foreign keys en
-- cascada, pedidos, historial de vistas y códigos de descuento asociados.
create or replace function public.eliminar_cliente_al_borrar_auth()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  delete from public.clientes where auth_id = old.id;
  return old;
end;
$$;

drop trigger if exists borrar_cliente_al_borrar_auth on auth.users;
create trigger borrar_cliente_al_borrar_auth
before delete on auth.users
for each row execute function public.eliminar_cliente_al_borrar_auth();

-- El backend siempre accede con la service_role key (bypassa RLS). No hay
-- llamadas a Supabase desde el browser, así que dejamos RLS activado sin
-- policies: cualquier acceso con la clave anon/pública queda bloqueado.
alter table clientes enable row level security;
alter table pedidos enable row level security;
alter table tareas_entrega enable row level security;

-- Bucket privado: las fotos comprimidas de números de serie nunca se sirven
-- públicamente y Railway no guarda archivos.
insert into storage.buckets (id, name, public)
values ('recibos-series', 'recibos-series', false)
on conflict (id) do nothing;
alter table interacciones_cliente enable row level security;
alter table codigos_descuento enable row level security;

-- Suscripciones Web Push del panel del cadete (ver web/push_cadete.py):
-- puede haber más de una fila (celu nuevo, reinstaló la PWA, etc.), cada
-- una es un endpoint de navegador distinto. Sin cliente_id/auth_id porque
-- el login de cadete es una sola contraseña compartida, no cuentas
-- individuales (ver CADETE_PASSWORD en web/app.py).
create table if not exists cadete_push_suscripciones (
  id uuid primary key default gen_random_uuid(),
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  creada_en timestamptz not null default now()
);
alter table cadete_push_suscripciones enable row level security;

-- Suscripciones Web Push del panel de admin (Vladimir): avisan cuando entra
-- un pedido de la web (ver push_cadete.enviar_push_admin).
create table if not exists admin_push_suscripciones (
  id uuid primary key default gen_random_uuid(),
  endpoint text not null unique,
  p256dh text not null,
  auth text not null,
  creada_en timestamptz not null default now()
);
alter table admin_push_suscripciones enable row level security;

-- Saldo del cadete: cada entrega completada por Alejo suma un movimiento
-- ($ 6000 salvo que el pedido/tarea traiga monto_cadete). pagado_en queda
-- null hasta que el admin registra el pago.
create table if not exists movimientos_cadete (
  id text primary key,
  tipo text not null,
  referencia_id text not null,
  descripcion text,
  fecha_entrega date,
  monto_ars integer not null default 6000,
  creado_en timestamptz not null default now(),
  pagado_en timestamptz
);
create unique index if not exists movimientos_cadete_referencia_unica
  on movimientos_cadete (tipo, referencia_id);
alter table movimientos_cadete enable row level security;
alter table tareas_entrega add column if not exists monto_cadete integer;
alter table pedidos add column if not exists monto_cadete integer;

-- Alejo marca "Visto" en cada entrega/nota que le llega; Vlad ve la leyenda.
alter table pedidos add column if not exists visto_en timestamptz;
alter table tareas_entrega add column if not exists visto_en timestamptz;

-- Cada "Registrar pago" a Alejo deja un registro, con el comprobante de la
-- transferencia si Vlad lo sube (ruta en el bucket recibos-series).
create table if not exists pagos_cadete (
  id text primary key,
  monto_ars integer not null,
  movimientos integer not null default 0,
  comprobante text,
  creado_en timestamptz not null default now()
);
alter table pagos_cadete enable row level security;
alter table movimientos_cadete add column if not exists pago_id text;

-- Punto de encuentro del día entre Vlad y Alejo: lo carga cualquiera de los
-- dos y ambos lo ven con su botón Vamos.
create table if not exists punto_encuentro (
  fecha date primary key,
  direccion text,
  actualizado_por text,
  actualizado_en timestamptz not null default now()
);
alter table punto_encuentro enable row level security;

-- Ganancia privada en USD (2026-10-20)
-- Libro privado: nunca accesible desde anon/authenticated.
create table if not exists ganancia_movimientos (
 id uuid primary key default gen_random_uuid(),
 fuente_tipo text not null, fuente_id text not null,
 fecha_operacion date not null, tipo text not null check (tipo in ('venta','ingreso','gasto')),
 concepto text not null check (length(concepto) between 1 and 300),
 ingreso_usd numeric(20,2), costo_usd numeric(20,2), comision_usd numeric(20,2), gasto_usd numeric(20,2),
 estado_evidencia text not null check (estado_evidencia in ('confirmado','estimado','pendiente')),
 evidencia jsonb not null default '{}', version_calculo int not null default 1,
 version int not null default 1, anulado_en timestamptz, creado_en timestamptz not null default now(),
 unique(fuente_tipo,fuente_id)
);
create index if not exists ganancia_fecha_idx on ganancia_movimientos(fecha_operacion);
create table if not exists ganancia_costos (
 id uuid primary key, costos jsonb not null, conflictos jsonb not null default '{}',
 fuente text not null, creado_en timestamptz not null default now()
);
create table if not exists ganancia_revisiones (
 id uuid primary key default gen_random_uuid(), movimiento_id uuid not null references ganancia_movimientos(id),
 anterior jsonb not null, nuevo jsonb not null, creado_en timestamptz not null default now()
);
alter table ganancia_movimientos enable row level security;
alter table ganancia_costos enable row level security;
alter table ganancia_revisiones enable row level security;
revoke all on ganancia_movimientos,ganancia_costos,ganancia_revisiones from anon,authenticated;
grant all on ganancia_movimientos,ganancia_costos,ganancia_revisiones to service_role;
alter table pagos_cadete add column if not exists cotizacion_ars_usd numeric;
create or replace function editar_ganancia_manual(p_id uuid,p_version int,p_cambios jsonb)
returns setof ganancia_movimientos language plpgsql security invoker set search_path=public as $$
declare anterior ganancia_movimientos; nuevo ganancia_movimientos;
begin
 select * into anterior from ganancia_movimientos where id=p_id and fuente_tipo='manual' and version=p_version and anulado_en is null for update;
 if not found then return; end if;
 update ganancia_movimientos set
  concepto=coalesce(p_cambios->>'concepto',concepto),
  fecha_operacion=coalesce((p_cambios->>'fecha_operacion')::date,fecha_operacion),
  ingreso_usd=coalesce((p_cambios->>'ingreso_usd')::numeric,ingreso_usd),
  gasto_usd=coalesce((p_cambios->>'gasto_usd')::numeric,gasto_usd),
  anulado_en=case when p_cambios->>'anular'='true' then now() else null end,
  version=version+1 where id=p_id returning * into nuevo;
 insert into ganancia_revisiones(movimiento_id,anterior,nuevo) values(p_id,to_jsonb(anterior),to_jsonb(nuevo));
 return next nuevo;
end $$;
revoke all on function editar_ganancia_manual(uuid,int,jsonb) from public,anon,authenticated;
grant execute on function editar_ganancia_manual(uuid,int,jsonb) to service_role;

-- Los valores anteriores (incluidos costos ausentes) prevalecen al agregar productos.
create or replace function capturar_ganancia_costos(p_id uuid,p_costos jsonb,p_fuente text)
returns setof ganancia_costos language sql security invoker set search_path=public as $$
 insert into ganancia_costos(id,costos,fuente) values(p_id,p_costos,p_fuente)
 on conflict(id) do update set costos=excluded.costos || ganancia_costos.costos,
 conflictos=ganancia_costos.conflictos || coalesce((
 select jsonb_object_agg(n.key,jsonb_build_object('anterior',ganancia_costos.costos->n.key,'nuevo',n.value))
 from jsonb_each(excluded.costos) n where ganancia_costos.costos ? n.key
 and ganancia_costos.costos->n.key is distinct from n.value
 ),'{}'::jsonb)
 returning *;
$$;
revoke all on function capturar_ganancia_costos(uuid,jsonb,text) from public,anon,authenticated;
grant execute on function capturar_ganancia_costos(uuid,jsonb,text) to service_role;

create or replace function completar_ganancia(p_id uuid,p_version int,p_cambios jsonb)
returns setof ganancia_movimientos language plpgsql security invoker set search_path=public as $$
declare anterior ganancia_movimientos; nuevo ganancia_movimientos;
begin
 select * into anterior from ganancia_movimientos where id=p_id and fuente_tipo!='manual'
 and version=p_version and anulado_en is null for update;
 if not found then return; end if;
 update ganancia_movimientos set
 ingreso_usd=(p_cambios->>'ingreso_usd')::numeric, costo_usd=(p_cambios->>'costo_usd')::numeric,
 comision_usd=(p_cambios->>'comision_usd')::numeric, gasto_usd=(p_cambios->>'gasto_usd')::numeric,
 estado_evidencia=p_cambios->>'estado_evidencia',
 evidencia=evidencia || jsonb_build_object('faltantes','[]'::jsonb,'correccion_admin',p_cambios->>'motivo'),
 version=version+1 where id=p_id returning * into nuevo;
 insert into ganancia_revisiones(movimiento_id,anterior,nuevo) values(p_id,to_jsonb(anterior),to_jsonb(nuevo));
 return next nuevo;
end $$;
revoke all on function completar_ganancia(uuid,int,jsonb) from public,anon,authenticated;
grant execute on function completar_ganancia(uuid,int,jsonb) to service_role;
-- Plan Canje: solicitudes de clientes que quieren entregar un iPhone usado como
-- parte de pago. Las fotos viven en el bucket privado recibos-series, bajo
-- canjes/<id>/. Al aprobar se emite un código de descuento de una sola vez
-- (codigos_descuento) por el valor de la tabla; el código queda en `codigo`.
create table if not exists canjes (
  id uuid primary key,
  cliente_id uuid not null references clientes(id) on delete cascade,
  equipo_id text not null,
  modelo text not null,
  capacidad text not null,
  valor_usd integer not null,
  fotos jsonb not null default '[]'::jsonb,
  estado text not null default 'pendiente' check (estado in ('pendiente', 'aprobado', 'rechazado', 'cancelado')),
  codigo text,
  motivo_rechazo text,
  creado_en timestamptz not null default now(),
  resuelto_en timestamptz
);
create index if not exists canjes_estado_idx on canjes(estado, creado_en desc);
create index if not exists canjes_cliente_idx on canjes(cliente_id);
alter table canjes enable row level security;
revoke all on canjes from anon, authenticated;
-- Cuentas propias del cadete (email + contraseña con hash scrypt). Reemplazan,
-- de a poco, a la contraseña única CADETE_PASSWORD. Se crean con
-- scripts/crear_cadete.py; baja individual con activo = false.
create table if not exists cadetes (
  id uuid primary key default gen_random_uuid(),
  nombre text not null,
  email text not null unique,
  password_hash text not null,
  rol text not null default 'cadete' check (rol = 'cadete'),
  activo boolean not null default true,
  creado_en timestamptz not null default now()
);
alter table cadetes enable row level security;
-- Varios cadetes: cada cuenta tiene un slug (el valor que se guarda en
-- asignado_a), entra "pendiente" y Vlad la aprueba desde su panel. La cuenta
-- que ya existe (la de Alejo) queda aprobada con slug 'alejo'.
alter table cadetes add column if not exists slug text unique;
alter table cadetes add column if not exists aprobado boolean not null default false;
update cadetes set aprobado = true, slug = 'alejo' where slug is null;

-- Saldo, pagos y avisos push por cadete. Las filas viejas (cadete null) son de Alejo.
alter table movimientos_cadete add column if not exists cadete text;
alter table pagos_cadete add column if not exists cadete text;
alter table cadete_push_suscripciones add column if not exists cadete text;
