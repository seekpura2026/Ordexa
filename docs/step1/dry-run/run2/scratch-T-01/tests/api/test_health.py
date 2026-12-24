import socket
import time

from django.db import connection
from django.test import Client


def test_B_001_健康检查能查到系统正常(empty_database, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "abc1234")
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")
        assert cursor.fetchone() == (0,)

    response = Client(raise_request_exception=False).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "version": "abc1234"}


def test_B_002_数据库连不上时健康检查说实话(empty_database):
    client = Client(raise_request_exception=False)
    good_port = connection.settings_dict["PORT"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        dead_port = s.getsockname()[1]  # 关掉后没人监听

    connection.close()
    connection.settings_dict["PORT"] = dead_port
    try:
        started = time.monotonic()
        response = client.get("/api/health")
        took = time.monotonic() - started
    finally:
        connection.close()
        connection.settings_dict["PORT"] = good_port

    assert response.status_code == 503
    assert response.json() == {"code": "DB_DOWN", "message": "数据库连不上"}
    assert took < 5
    assert client.get("/api/health").status_code == 200
