create table item (
  id text primary key,
  name text not null,
  stock integer not null check (stock >= 0)
);
create table request (
  id bigint generated always as identity primary key,
  item_id text not null references item (id),
  quantity integer not null,
  requester text,
  created_at timestamptz not null default now()
);
-- internal: scripts/migrate.mjs 记哪些改表文件执行过
create table schema_migrations (name text primary key, applied_at timestamptz not null default now());
