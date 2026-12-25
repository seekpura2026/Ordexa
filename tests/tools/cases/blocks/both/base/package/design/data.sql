create table staff (
  id bigint generated always as identity primary key,
  login text not null unique,
  name text not null,
  role text not null check (role in ('员工', '主管', '行政')),
  department text not null,
  session text unique
);
create table request (
  id bigint generated always as identity primary key,
  staff_id bigint not null references staff (id),
  item text not null,
  quantity integer not null check (quantity > 0),
  created_at timestamptz not null default now()
);
create index request_newest on request (created_at desc, id desc);
create table supplier (
  id bigint generated always as identity primary key,
  name text not null unique,
  phone text
);
