create table item (
  id text primary key,
  name text not null,
  stock integer not null
);
create table request (
  id bigint generated always as identity primary key,
  item_id text not null references item (id),
  quantity integer not null,
  created_at timestamptz not null default now()
);
insert into item (id, name, stock) values ('pen', '签字笔', 5);
