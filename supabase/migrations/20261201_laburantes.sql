-- Sección del laburante: bolsa de trabajo pública. Cada cliente con cuenta puede
-- publicar una sola tarjeta (cliente_id único). Los CV viven en el bucket privado
-- cvs-laburantes y se sirven con URL firmada. `perfil` guarda las respuestas de
-- la planilla; `ocultada_por` dice quién la sacó de la vista (usuario, admin o
-- sistema, cuando vence sin confirmar).
create table if not exists laburantes (
  id uuid primary key,
  cliente_id uuid not null unique references clientes(id) on delete cascade,
  nombre text not null,
  telefono text not null,
  zona text not null,
  descripcion text not null,
  grupo text not null,
  rubro text,
  especialidad text,
  otros_texto text,
  linkedin text,
  github text,
  cv_ruta text,
  perfil jsonb not null default '{}'::jsonb,
  estado text not null default 'publicada' check (estado in ('publicada', 'oculta')),
  ocultada_por text check (ocultada_por in ('usuario', 'admin', 'sistema')),
  creado_en timestamptz not null default now(),
  actualizado_en timestamptz not null default now(),
  confirmada_en timestamptz not null default now(),
  ultimo_recordatorio_en timestamptz,
  recordatorios_enviados integer not null default 0
);
create index if not exists laburantes_estado_idx on laburantes(estado, grupo);

create table if not exists laburantes_reportes (
  id uuid primary key,
  laburante_id uuid not null references laburantes(id) on delete cascade,
  motivo text not null,
  creado_en timestamptz not null default now(),
  resuelto_en timestamptz
);
create index if not exists laburantes_reportes_idx on laburantes_reportes(laburante_id, resuelto_en);

alter table laburantes enable row level security;
alter table laburantes_reportes enable row level security;
revoke all on laburantes from anon, authenticated;
revoke all on laburantes_reportes from anon, authenticated;

insert into storage.buckets (id, name, public)
values ('cvs-laburantes', 'cvs-laburantes', false)
on conflict (id) do nothing;
