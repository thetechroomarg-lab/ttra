-- Avisos de empleo ("busco empleado") y vencimiento de publicaciones. Cada cliente
-- puede tener varios avisos activos; el contacto (whatsapp, email_contacto) solo
-- sale por el POST de contacto. `ocultada_por` dice quién lo sacó de la vista.
-- Solo aditiva e idempotente.
create table if not exists avisos_empleo (
  id uuid primary key,
  cliente_id uuid not null references clientes(id) on delete cascade,
  puesto text not null,
  empresa text not null,
  zona text not null,
  sueldo text not null,
  horario text not null,
  whatsapp text not null,
  email_contacto text not null,
  grupo text not null,
  rubro text,
  especialidad text,
  otros_texto text,
  estado text not null default 'publicada' check (estado in ('publicada', 'oculta')),
  ocultada_por text check (ocultada_por in ('usuario', 'admin', 'sistema')),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  vence_en timestamptz not null
);
create index if not exists avisos_empleo_estado_idx on avisos_empleo(estado, grupo);

create table if not exists avisos_reportes (
  id uuid primary key,
  aviso_id uuid not null references avisos_empleo(id) on delete cascade,
  motivo text not null,
  creado_en timestamptz not null default now(),
  resuelto_en timestamptz
);
create index if not exists avisos_reportes_idx on avisos_reportes(aviso_id, resuelto_en);

alter table avisos_empleo enable row level security;
alter table avisos_reportes enable row level security;
revoke all on avisos_empleo from anon, authenticated;
revoke all on avisos_reportes from anon, authenticated;

-- Vencimiento de las tarjetas de laburantes (60 días).
alter table laburantes add column if not exists vence_en timestamptz;
update laburantes set vence_en = now() + interval '60 days' where vence_en is null;
alter table laburantes alter column vence_en set not null;
alter table laburantes alter column vence_en set default now() + interval '60 days';
