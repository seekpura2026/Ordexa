"""T-05 第一组：B-062 B-060 B-061。
猜的名字：factory.*（T-01 到 T-04 的真实签名看不到）、clock.freeze 是上下文管理器、
测试编号写成 test_B_062_…（包里没写 Python 怎么放编号）。
"""
import uuid

import pytest
from django.db import connection
from django.test import Client

from supplies import clock
from tests import factory

pytestmark = pytest.mark.django_db
NOW = "2026-12-23T10:00:00+08:00"


@pytest.fixture(autouse=True)
def frozen():
    with clock.freeze(NOW):
        yield


@pytest.fixture
def office():
    dept = factory.department("行政部")
    zhang = factory.account("张三", department=dept)
    wang = factory.account("王敏", department=dept)
    zhao = factory.account("赵强", department=dept)
    factory.approver(dept, wang)
    factory.approver(dept, zhao)
    return {
        "dept": dept,
        "zhang": zhang,
        "paper": factory.item("A4 纸", unit="包", monthly_quota=5, on_hand=10),
        "pen": factory.item("签字笔", unit="支", monthly_quota=None, on_hand=100),
        "ink": factory.item("墨盒 HP-88A", unit="个", on_hand=1, is_active=False),
    }


def client_for(account=None):
    # 500 要变成断言失败，不要变成测试里的异常
    client = Client(raise_request_exception=False)
    if account is not None:
        client.force_login(account)
    return client


def submit(client, lines, reason="打印合同", token=None):
    return client.post(
        "/api/requests",
        data={
            "submitToken": token or str(uuid.uuid4()),
            "lines": [{"itemId": i.id, "quantity": q} for i, q in lines],
            "reason": reason,
        },
        content_type="application/json",
    )


def rows(sql, *params):
    with connection.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def saved():
    """提交会写的四张表，加上它不该碰的库存。"""
    return {
        "request": rows("SELECT count(*) FROM request"),
        "line": rows("SELECT count(*) FROM request_line"),
        "step": rows("SELECT count(*) FROM request_step"),
        "counter": rows("SELECT month, last_no FROM request_counter ORDER BY month"),
        "stock": rows("SELECT id, on_hand, reserved, stock_value FROM item ORDER BY id"),
    }


def items_by_name(client):
    res = client.get("/api/items")
    assert res.status_code == 200
    return {i["name"]: i for i in res.json()["items"]}


def test_B_062_提交申请_等人批(office):
    me = client_for(office["zhang"])

    before = items_by_name(me)
    assert "墨盒 HP-88A" not in before
    assert (before["A4 纸"]["available"], before["A4 纸"]["quotaLeft"]) == (10, 5)
    assert before["签字笔"]["quotaLeft"] is None

    res = submit(me, [(office["paper"], 2), (office["pen"], 3)])

    assert res.status_code == 200
    body = res.json()
    assert body["number"] == "SL-202612-0001"
    assert body["status"] == "pending"
    assert body["waitingFor"] == "王敏、赵强"

    after = items_by_name(me)
    assert (after["A4 纸"]["available"], after["A4 纸"]["quotaLeft"]) == (10, 3)

    assert rows(
        "SELECT number, status, applicant_id, department_id, reason, total_quantity,"
        " to_char(submitted_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD HH24:MI') FROM request"
    ) == [("SL-202612-0001", "pending", office["zhang"].id, office["dept"].id, "打印合同", 5, "2026-12-23 10:00")]
    assert rows("SELECT item_name, unit, quota, quantity FROM request_line ORDER BY item_name") == sorted(
        [("A4 纸", "包", 5, 2), ("签字笔", "支", None, 3)]
    )
    assert rows("SELECT action, actor_id FROM request_step") == [("submit", office["zhang"].id)]
    assert rows("SELECT sum(reserved) FROM item") == [(0,)]


def test_B_060_没登录的人调这张卡的接口_都被拒(office):
    factory.request(applicant=office["zhang"], lines=[(office["paper"], 1)], status="pending")
    before = saved()
    nobody = client_for()

    for res in (nobody.get("/api/items"), submit(nobody, [(office["pen"], 1)])):
        assert res.status_code == 401
        assert res.json()["code"] == "NOT_LOGGED_IN"
    assert saved() == before

    # 用有权限的人再查：1 包已用掉，还剩 4
    assert items_by_name(client_for(office["zhang"]))["A4 纸"]["quotaLeft"] == 4


def test_B_061_没改初始密码的人调这张卡的接口_都被拦下(office):
    newbie = factory.account("新人", department=office["dept"], password="Abc23456xy", must_change=True)
    client = client_for(newbie)
    before = saved()

    for res in (client.get("/api/items"), submit(client, [(office["pen"], 1)])):
        assert res.status_code == 403
        assert res.json()["code"] == "MUST_CHANGE_PASSWORD"
    assert saved() == before

    changed = client.post(
        "/api/password",
        data={"oldPassword": "Abc23456xy", "newPassword": "lantern-47-river"},
        content_type="application/json",
    )
    assert changed.status_code == 200

    assert client.get("/api/items").status_code == 200
    assert submit(client, [(office["pen"], 1)]).status_code == 200
    assert rows("SELECT count(*) FROM request WHERE applicant_id = %s", newbie.id) == [(1,)]
