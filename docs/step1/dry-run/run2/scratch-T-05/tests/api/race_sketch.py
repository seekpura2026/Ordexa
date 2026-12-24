"""并发的写法草稿（B-067 B-068 B-069）。没有连过真库。"""
import threading
import time
import uuid
from contextlib import contextmanager

import psycopg
import pytest
from django.db import connection, connections

from tests import factory
from tests.api.test_submit import client_for, office, rows, submit  # noqa: F401  实际会挪进 conftest

pytestmark = pytest.mark.django_db(transaction=True)


@contextmanager
def held(sql, *params):
    """另开一条连接锁住一行，退出时放开。lock_timeout 是 5 秒，拿着不能超过它。"""
    p = connection.settings_dict
    with psycopg.connect(host=p["HOST"], port=p["PORT"], user=p["USER"],
                         password=p["PASSWORD"], dbname=p["NAME"]) as other:
        assert other.execute(sql, params).fetchone() is not None, "没锁到，这条测试就没有意义"
        yield
        other.rollback()


def wait_blocked(n, seconds=3):
    """等到 n 个连接真的卡在锁上。主线程是自动提交，每次看到的都是新的。"""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if rows("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                " AND wait_event_type = 'Lock'")[0][0] >= n:
            return True
        time.sleep(0.01)
    return False


class Together:
    def __init__(self, *calls):
        self.out = [None] * len(calls)
        self.gate = threading.Barrier(len(calls))
        self.threads = [threading.Thread(target=self._run, args=(i, c)) for i, c in enumerate(calls)]

    def _run(self, i, call):
        try:
            self.gate.wait(5)
            self.out[i] = call()
        except Exception as e:  # 留着，result() 里抛出，不吞
            self.out[i] = e
        finally:
            connections.close_all()

    def start(self):
        for t in self.threads:
            t.start()
        return self

    def result(self):
        for t in self.threads:
            t.join(15)
            assert not t.is_alive(), "卡死了"
        for r in self.out:
            if isinstance(r, Exception):
                raise r
        return self.out


HOLD_ME = "SELECT id FROM account WHERE id = %s FOR UPDATE"


def test_B_067_两个窗口一起提交_限额不被冲破(office):
    a, b = client_for(office["zhang"]), client_for(office["zhang"])
    with held(HOLD_ME, office["zhang"].id):
        both = Together(lambda: submit(a, [(office["paper"], 3)]),
                        lambda: submit(b, [(office["paper"], 3)])).start()
        assert wait_blocked(2)
    res = sorted(both.result(), key=lambda r: r.status_code)

    assert [r.status_code for r in res] == [200, 422]
    assert res[1].json()["details"]["errors"] == [
        {"code": "OVER_QUOTA", "message": "A4 纸 你本月还能领 2 包，这张申请要 3 包。"}]
    assert rows("SELECT count(*), sum(total_quantity) FROM request") == [(1, 3)]
    assert rows("SELECT last_no FROM request_counter") == [(1,)]


def test_B_068_同一次提交发两遍_只有一张(office):
    a, b, token = client_for(office["zhang"]), client_for(office["zhang"]), str(uuid.uuid4())
    with held(HOLD_ME, office["zhang"].id):
        both = Together(lambda: submit(a, [(office["paper"], 2)], token=token),
                        lambda: submit(b, [(office["paper"], 2)], token=token)).start()
        assert wait_blocked(2)
    res = both.result()

    assert [r.status_code for r in res] == [200, 200]
    assert res[0].json()["number"] == res[1].json()["number"]
    assert rows("SELECT count(*), sum(total_quantity) FROM request") == [(1, 2)]
    assert rows("SELECT count(*) FROM request_step") == [(1,)]


def test_B_069_提交已查过审批人时_去掉审批人要排队(office):
    """必现的一轮：让提交停在取单号那步，这时它已经查过审批人。"""
    wang, zhao, admin = factory.get("王敏"), factory.get("赵强"), factory.account("管理员", is_admin=True)
    submit(client_for(office["zhang"]), [(office["pen"], 1)])  # 先有当月那行单号，才锁得住
    rows_before = rows("SELECT count(*) FROM request")[0][0]

    with held("SELECT last_no FROM request_counter WHERE month = '2026-12-01' FOR UPDATE"):
        first = Together(lambda: submit(client_for(wang), [(office["pen"], 1)])).start()
        assert wait_blocked(1)
        second = Together(lambda: client_for(admin).delete(
            f"/api/departments/{office['dept'].id}/approvers/{zhao.id}")).start()  # 网址以 api.json 为准
        # 对的实现：去掉的人卡在人员锁上，这里等到 2。少了共享锁：它直接做完，等不到。
        # 不在这里断言，让下面“最后存的数”来判。
        wait_blocked(2, seconds=1)
    [submitted], [removed] = first.result(), second.result()

    assert (submitted.status_code, removed.status_code) == (200, 409)
    assert removed.json()["code"] == "NO_ONE_CAN_APPROVE"
    assert rows("SELECT count(*) FROM request")[0][0] == rows_before + 1
    assert orphans() == [(0,)]


def orphans():
    """model.md 规则 11：待批准、却没有在用的别人能批。"""
    return rows("""
        SELECT count(*) FROM request r WHERE r.status = 'pending' AND NOT EXISTS (
          SELECT 1 FROM department_approver d JOIN account a ON a.id = d.account_id
          WHERE d.department_id = r.department_id AND a.is_active AND a.id <> r.applicant_id)""")
