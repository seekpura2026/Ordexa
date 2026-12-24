import os
from collections.abc import Iterator

import psycopg
import pytest
from django.db import connections
from psycopg import sql


@pytest.fixture
def empty_database(django_db_blocker) -> Iterator[None]:
    """把默认连接换到一个一张表也没有的库，用完换回来并删掉。"""
    connection = connections["default"]
    settings = connection.settings_dict
    before = settings["NAME"]
    name = f"app_{os.environ.get('ORDEXA_RUN', 'local')}_empty"
    admin = {"host": settings["HOST"], "port": settings["PORT"], "user": settings["USER"],
             "password": settings["PASSWORD"], "dbname": "postgres", "autocommit": True}
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    with psycopg.connect(**admin) as c:
        c.execute(drop)
        c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with django_db_blocker.unblock():
        connection.close()
        settings["NAME"] = name
        try:
            yield
        finally:
            connection.close()
            settings["NAME"] = before
            with psycopg.connect(**admin) as c:
                c.execute(drop)
