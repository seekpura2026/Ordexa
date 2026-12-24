-- 办公用品申领，PostgreSQL 18。能在空库里从头执行到尾。
-- 金额一律用“分”存成 bigint。时间一律 timestamptz，按月归类时换成 Asia/Shanghai。
-- Django 的 migration 要生成和这里一样的表；tests/api/test_schema.py 会比对。
SET client_encoding = 'UTF8';

CREATE FUNCTION bj_month(t timestamptz) RETURNS date LANGUAGE sql IMMUTABLE PARALLEL SAFE
  AS $$ SELECT date_trunc('month', t AT TIME ZONE 'Asia/Shanghai')::date $$;

CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql
  AS $$ BEGIN RAISE EXCEPTION '% 只能新增，不能修改或删除', TG_TABLE_NAME; END $$;

-- ---------- 人 ----------
CREATE TABLE department (
  id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name  text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 40)
);

CREATE TABLE account (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  employee_no    text NOT NULL UNIQUE CHECK (employee_no = btrim(employee_no) AND length(employee_no) BETWEEN 1 AND 20),
  name           text NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
  department_id  bigint NOT NULL REFERENCES department(id),
  password       text NOT NULL,                          -- Django 的密码哈希
  must_change    boolean NOT NULL DEFAULT true,          -- 待改密码
  is_active      boolean NOT NULL DEFAULT true,          -- false = 已停用
  is_warehouse   boolean NOT NULL DEFAULT false,
  is_finance     boolean NOT NULL DEFAULT false,
  is_admin       boolean NOT NULL DEFAULT false,
  last_login     timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX account_department ON account(department_id);

CREATE TABLE department_approver (
  department_id  bigint NOT NULL REFERENCES department(id),
  account_id     bigint NOT NULL REFERENCES account(id),
  PRIMARY KEY (department_id, account_id)
);
CREATE INDEX department_approver_account ON department_approver(account_id);

-- 工号不存在也记，登录页就不会透露哪个工号存在
CREATE TABLE login_attempt (
  employee_no   text PRIMARY KEY CHECK (length(employee_no) BETWEEN 1 AND 20),
  failed        smallint NOT NULL DEFAULT 0 CHECK (failed BETWEEN 0 AND 5),
  locked_until  timestamptz
);

CREATE TABLE import_preview (
  id          uuid PRIMARY KEY,
  created_by  bigint NOT NULL REFERENCES account(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  rows        jsonb NOT NULL,                            -- 解析好的行，不含密码
  confirmed_at timestamptz
);

-- ---------- 物品 ----------
CREATE TABLE item (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name           text NOT NULL CHECK (length(name) BETWEEN 1 AND 40),
  spec           text NOT NULL DEFAULT '' CHECK (length(spec) <= 40),
  unit           text NOT NULL CHECK (length(unit) BETWEEN 1 AND 4),
  monthly_quota  integer CHECK (monthly_quota BETWEEN 0 AND 999),        -- 空 = 不限
  safety_stock   integer NOT NULL DEFAULT 0 CHECK (safety_stock BETWEEN 0 AND 99999),
  is_active      boolean NOT NULL DEFAULT true,
  on_hand        integer NOT NULL DEFAULT 0 CHECK (on_hand >= 0),        -- 在库
  reserved       integer NOT NULL DEFAULT 0 CHECK (reserved >= 0),       -- 已占用
  stock_value    bigint  NOT NULL DEFAULT 0 CHECK (stock_value >= 0),    -- 库存总值，分
  UNIQUE (name, spec, unit),
  CHECK (reserved <= on_hand),
  CHECK (on_hand > 0 OR stock_value = 0)
);

-- ---------- 申请 ----------
CREATE TABLE request_counter (                           -- 单号的当月流水
  month    date PRIMARY KEY,
  last_no  integer NOT NULL CHECK (last_no BETWEEN 0 AND 99999)
);

CREATE TABLE request (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  number          text NOT NULL UNIQUE CHECK (number ~ '^SL-[0-9]{6}-[0-9]{4,5}$'),
  submit_token    uuid NOT NULL,
  applicant_id    bigint NOT NULL REFERENCES account(id),
  applicant_name  text NOT NULL,                         -- 提交时的姓名
  department_id   bigint NOT NULL REFERENCES department(id), -- 提交时的部门
  reason          text NOT NULL CHECK (length(btrim(reason)) BETWEEN 2 AND 200),
  total_quantity  smallint NOT NULL CHECK (total_quantity BETWEEN 1 AND 50),
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','shipped','rejected','withdrawn','cancelled')),
  submitted_at    timestamptz NOT NULL DEFAULT now(),
  decided_by      bigint REFERENCES account(id),         -- 批准或驳回的人
  approved_at     timestamptz,
  UNIQUE (applicant_id, submit_token),
  CHECK (decided_by IS DISTINCT FROM applicant_id),
  CHECK ((status IN ('approved','shipped','cancelled')) = (approved_at IS NOT NULL)),
  CHECK (status NOT IN ('approved','shipped','cancelled','rejected') OR decided_by IS NOT NULL)
);
CREATE INDEX request_pending ON request(department_id, submitted_at) WHERE status = 'pending';
CREATE INDEX request_to_ship ON request(approved_at) WHERE status = 'approved';
CREATE INDEX request_mine ON request(applicant_id, submitted_at DESC);
CREATE INDEX request_recent ON request(submitted_at DESC);

CREATE TABLE request_line (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id       bigint NOT NULL REFERENCES request(id),
  item_id          bigint NOT NULL REFERENCES item(id),
  item_name        text NOT NULL,                        -- 提交时的名称、规格、单位、限额
  item_spec        text NOT NULL,
  unit             text NOT NULL,
  quota            integer,
  quantity         smallint NOT NULL CHECK (quantity BETWEEN 1 AND 50),
  shipped_amount   bigint CHECK (shipped_amount >= 0),   -- 发货金额，分；没发货时空
  returned         smallint NOT NULL DEFAULT 0,
  returned_amount  bigint NOT NULL DEFAULT 0 CHECK (returned_amount >= 0),
  UNIQUE (request_id, item_id),
  CHECK (returned BETWEEN 0 AND quantity),
  CHECK (shipped_amount IS NOT NULL OR returned = 0),
  CHECK (returned_amount <= COALESCE(shipped_amount, 0))
);
CREATE INDEX request_line_item ON request_line(item_id);

CREATE TABLE request_step (                              -- 申请的经过
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id  bigint NOT NULL REFERENCES request(id),
  action      text NOT NULL CHECK (action IN ('submit','approve','reject','withdraw','ship','cancel','return','void_return')),
  actor_id    bigint REFERENCES account(id),             -- 空 = 系统（停用账号时自动撤回）
  actor_name  text NOT NULL,
  reason      text NOT NULL DEFAULT '' CHECK (length(reason) <= 200),
  item_name   text NOT NULL DEFAULT '',                  -- 退回时写哪种物品、几件
  quantity    smallint,
  at          timestamptz NOT NULL DEFAULT now(),
  CHECK (action NOT IN ('reject','cancel','return') OR length(btrim(reason)) >= 2)
);
CREATE INDEX request_step_request ON request_step(request_id, id);
CREATE TRIGGER request_step_fixed BEFORE UPDATE OR DELETE ON request_step FOR EACH ROW EXECUTE FUNCTION refuse_change();

-- ---------- 库存流水 ----------
CREATE TABLE stock_entry (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  item_id          bigint NOT NULL REFERENCES item(id),
  kind             text NOT NULL CHECK (kind IN ('receive','void_receive','ship','return','void_return','count')),
  change           integer NOT NULL,                     -- 在库的变化
  amount           bigint NOT NULL,                      -- 总值的变化，分；发货为负，退回为正
  balance          integer NOT NULL CHECK (balance >= 0),-- 变化后在库
  request_line_id  bigint REFERENCES request_line(id),
  voids_entry_id   bigint UNIQUE REFERENCES stock_entry(id), -- 作废的是哪一条；唯一 = 只能作废一次
  note             text NOT NULL DEFAULT '' CHECK (length(note) <= 200),
  action_token     uuid NOT NULL,
  actor_id         bigint NOT NULL REFERENCES account(id),
  actor_name       text NOT NULL,
  at               timestamptz NOT NULL DEFAULT now(),
  UNIQUE (action_token, item_id),
  CHECK ((kind IN ('ship','return','void_return')) = (request_line_id IS NOT NULL)),
  CHECK ((kind IN ('void_receive','void_return')) = (voids_entry_id IS NOT NULL)),
  CHECK (CASE kind WHEN 'receive' THEN change > 0 AND amount >= 0 WHEN 'return' THEN change > 0 AND amount >= 0
                   WHEN 'ship' THEN change < 0 AND amount <= 0 WHEN 'count' THEN true ELSE change < 0 AND amount <= 0 END),
  CHECK (kind NOT IN ('return','count') OR length(btrim(note)) >= 2)
);
CREATE INDEX stock_entry_item ON stock_entry(item_id, id DESC);
CREATE INDEX stock_entry_month ON stock_entry(bj_month(at), kind);
CREATE UNIQUE INDEX stock_entry_ship_once ON stock_entry(request_line_id) WHERE kind = 'ship';
CREATE TRIGGER stock_entry_fixed BEFORE UPDATE OR DELETE ON stock_entry FOR EACH ROW EXECUTE FUNCTION refuse_change();

-- ---------- 改动记录 ----------
CREATE TABLE change_log (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  area         text NOT NULL CHECK (area IN ('item','people')),
  target_name  text NOT NULL,                            -- 物品名，或人名、部门名
  field        text NOT NULL,                            -- 每月限额、安全库存、名称、规格、在用；身份、部门、审批人、在用、密码
  before       text NOT NULL DEFAULT '',
  after        text NOT NULL DEFAULT '',                 -- 密码只写“已重置”
  actor_id     bigint REFERENCES account(id),            -- 空 = 服务器命令
  actor_name   text NOT NULL,
  at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX change_log_area ON change_log(area, at DESC);
CREATE TRIGGER change_log_fixed BEFORE UPDATE OR DELETE ON change_log FOR EACH ROW EXECUTE FUNCTION refuse_change();

-- ---------- 运行 ----------
CREATE TABLE backup_run (                                -- backup 容器写，getNav 读
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  ok           boolean NOT NULL DEFAULT false,
  file_name    text NOT NULL DEFAULT '',
  error        text NOT NULL DEFAULT ''
);
CREATE INDEX backup_run_ok ON backup_run(finished_at DESC) WHERE ok;

-- 登录会话，Django 的 sessions 应用读写，表结构是它规定的
CREATE TABLE django_session (
  session_key   varchar(40) PRIMARY KEY,
  session_data  text NOT NULL,
  expire_date   timestamptz NOT NULL
);
CREATE INDEX django_session_expire ON django_session(expire_date);
