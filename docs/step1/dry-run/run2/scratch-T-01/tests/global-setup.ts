import { execFileSync } from 'node:child_process';

const python = '.venv/bin/python';

// 用已经装好的 psycopg，不为建库再加一个 Node 依赖。
const SQL = `
import os, sys
from urllib.parse import urlsplit
import psycopg
from psycopg import sql
name = sql.Identifier(urlsplit(os.environ["DATABASE_URL"]).path.lstrip("/"))
with psycopg.connect(os.environ["ADMIN_DATABASE_URL"], autocommit=True, connect_timeout=5) as c:
    c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
    if sys.argv[1] == "create":
        c.execute(sql.SQL("CREATE DATABASE {}").format(name))
`;

const database = (action: 'create' | 'drop') =>
  execFileSync(python, ['-c', SQL, action], { stdio: 'inherit' });

export default function globalSetup() {
  database('create');
  try {
    execFileSync(python, ['manage.py', 'migrate', '--noinput'], { stdio: 'inherit' });
  } catch (error) {
    database('drop');
    throw error;
  }
  // 收尾时网站还没停，连接还在，所以删库要 FORCE。
  return () => database('drop');
}
