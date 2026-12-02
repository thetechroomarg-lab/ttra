-- Avisos externos: ofertas publicadas en otros portales, con link al aviso original como contacto.
-- Solo aditiva e idempotente. En estos avisos empresa/sueldo/horario/whatsapp/email_contacto
-- se guardan como texto vacío (las columnas siguen siendo NOT NULL).
alter table avisos_empleo add column if not exists origen_url text;
alter table avisos_empleo add column if not exists origen_fuente text;
