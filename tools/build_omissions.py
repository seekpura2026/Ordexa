#!/usr/bin/env python3
"""Build and check the repo-root ``omissions.json``: the common-omission list of D-16 (PLAN v4.15 §8 P2a-2).

The list is data: 13 questions in three categories (action, data, page), each with the words that count as a
mention and the phrases that do not count (removed from the text before matching). Chinese words match as
substrings; ASCII words match case-insensitively with no ASCII letter, digit or underscore on either side.
``--check`` fails when omissions.json is stale or the list breaks a rule (unique IDs, known categories, words
present, no word in two items, no word containing another item's word).
"""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.1.0"
CATEGORIES = {"ACT": "action", "DATA": "data", "PAGE": "page"}
PAGE_WORDS = ["页面", "界面", "小程序", "屏幕", "前端", "网页", "app", "h5", "ui", "screen"]
# id: (question zh, question en, words, not counted)
ITEMS = {
    "OM-ACT-WHO": ("谁能做、谁不能做这些操作，被拒绝时怎样",
                   "who may and may not do each action, and what a refusal looks like",
                   ["只能", "仅限", "不允许", "禁止", "不能操作", "仅允许", "只允许", "只有管理员", "仅管理员", "管理员才能",
                    "只有本人", "本人才能", "只有创建者", "只有作者", "只有登录用户", "无权操作",
                    "can only", "may only", "only allowed", "not allowed", "not permitted", "restricted to",
                    "only admins", "only administrators", "only the owner", "only the author", "only the creator",
                    "only authorized", "only signed-in"],
                   []),
    "OM-ACT-FAIL": ("操作失败时怎样（报错、重试、回滚）", "what happens when an action fails (error, retry, rollback)",
                    ["失败", "报错", "出错", "错误", "异常", "重试", "回滚", "抛出", "超时",
                     "error", "errors", "fail", "fails", "failed", "failing", "failure", "failures", "exception",
                     "exceptions", "raise", "raises", "raised", "retry", "retries", "retried", "rollback",
                     "roll back", "rolled back", "timeout", "timeouts", "timed out"],
                    []),
    "OM-ACT-UNDO": ("能否撤销、取消、退款", "whether an action can be undone, cancelled or refunded",
                    ["取消", "撤销", "撤回", "退款", "回退",
                     "cancel", "cancels", "cancelled", "canceled", "cancelling", "canceling", "cancellation",
                     "undo", "undone", "refund", "refunds", "refunded", "revert", "reverts", "reverted"],
                    ["取消勾选", "取消选中", "取消选择"]),
    "OM-ACT-CONC": ("同时操作或重复提交时怎样", "what happens on simultaneous actions or a repeated submit",
                    ["并发", "同时提交", "同时操作", "同时修改", "同时编辑", "重复提交", "幂等", "加锁", "锁定",
                     "concurrent", "concurrently", "concurrency", "simultaneous", "simultaneously",
                     "at the same time", "race condition", "idempotent", "idempotency", "double submit",
                     "duplicate submission", "optimistic lock", "optimistic locking", "row lock"],
                    ["锁定账号", "账号锁定", "锁定账户", "账户锁定", "锁定屏幕", "屏幕锁定", "锁定帐号", "帐号锁定"]),
    "OM-ACT-LIMIT": ("数量或频率的上限", "limits on amounts or frequency",
                     ["上限", "下限", "最多", "至多", "最少", "至少", "不超过", "最长", "最短", "频率", "限流", "配额",
                      "at most", "up to", "no more than", "at least", "maximum", "minimum", "limit", "limits",
                      "limited", "limiting", "rate limit", "rate limited", "quota", "quotas"],
                     ["up to date", "up-to-date", "up to now"]),
    "OM-ACT-AUDIT": ("谁在何时做了什么，是否留记录", "who did what and when, and whether it is recorded",
                     ["审计", "操作日志", "操作记录", "日志", "留痕",
                      "audit", "audited", "auditing", "audit log", "audit trail", "log", "logs", "logged", "logging"],
                     ["文档变更记录", "修订记录", "log in", "log out", "log on", "logs in", "logs out", "logged in",
                      "logged out", "logging in", "logging out"]),
    "OM-ACT-NOTIFY": ("要不要通知谁，用什么渠道", "whom to notify, through which channel",
                      ["通知", "提醒", "邮件", "短信", "推送", "站内信",
                       "notify", "notifies", "notified", "notifying", "notification", "notifications", "email",
                       "emails", "emailed", "e-mail", "sms", "push notification", "alert", "alerts", "alerted",
                       "reminder", "reminders", "reminded"],
                      ["邮件地址", "邮箱地址", "短信验证码", "email address", "e-mail address", "email addresses",
                       "sign in with email", "sign up with email", "log in with email", "email and password",
                       "邮箱登录", "邮箱注册", "邮箱和密码"]),
    "OM-DATA-RETAIN": ("保留多久、是否归档", "how long data is kept, and whether it is archived",
                       ["保留期", "保留多久", "保存期限", "保存多久", "留存", "存档", "归档", "数据保留", "自动清理",
                        "过期清理", "retention", "retain", "retains", "retained", "kept for", "keep for",
                        "stored for", "archive", "archives", "archived", "archiving"],
                       ["留存率", "用户留存", "次日留存", "user retention", "customer retention", "retention rate"]),
    "OM-DATA-DELETE": ("数据怎么删除，用户注销后怎样",
                       "how data is deleted, and what happens when a user closes the account",
                       ["删除", "注销", "销户", "清除数据", "抹除",
                        "delete", "deletes", "deleted", "deleting", "deletion", "erase", "erased", "purge", "purged",
                        "close the account", "delete account"],
                       ["注销登录", "清除筛选", "清除缓存", "删除行", "删除一行", "删除该行", "删除这一行", "添加或删除",
                        "新增或删除", "增加或删除", "增删行", "delete row", "delete a row", "delete the row"]),
    "OM-DATA-PRIVACY": ("隐私和可见范围", "privacy and who can see what",
                        ["隐私", "敏感信息", "脱敏", "个人信息", "可见范围", "不显示他人", "仅本人可见",
                         "privacy", "private", "personal data", "pii", "gdpr", "sensitive data", "visible to"],
                        ["敏感词"]),
    "OM-PAGE-STATES": ("页面的各种状态（加载、空、出问题、部分数据、离线、提交中、成功）",
                       "page states (loading, empty, broken, partial data, offline, submitting, success)",
                       ["加载", "空状态", "无数据", "暂无", "为空时", "离线", "提交中", "骨架屏", "部分数据",
                        "loading", "empty state", "is empty", "are empty", "no data", "no results", "offline",
                        "spinner", "skeleton"],
                       ["加载更多", "load more"]),
    "OM-PAGE-WIDTH": ("手机、平板、桌面的屏宽", "phone, tablet and desktop widths",
                      ["手机端", "手机上", "手机浏览器", "手机屏幕", "手机版", "平板", "桌面", "移动端", "响应式", "屏宽",
                       "小屏", "mobile", "tablet", "desktop", "responsive", "breakpoint", "screen width"],
                      ["手机号", "手机验证码", "mobile number", "mobile phone number", "mobile phone numbers"]),
    "OM-PAGE-DENIED": ("没有权限时页面显示什么", "what a page shows without permission",
                       ["无权限", "没有权限", "无权访问", "权限不足", "拒绝访问", "未授权", "403",
                        "forbidden", "access denied", "permission denied", "unauthorized", "unauthorised"],
                       []),
}


def match_tag():
    """``nfkc+boundary@1:<sha256[:12]>`` of the matching code in ordexa/omissions.py (between its markers), so a
    change to that code makes the list stale until it is built again (P2a-2b)."""
    text = (ROOT / "ordexa" / "omissions.py").read_text(encoding="utf-8")
    start, end = text.index("# --- matching code"), text.index("# --- end of the matching code ---")
    return "nfkc+boundary@1:" + hashlib.sha256(text[start:end].encode("utf-8")).hexdigest()[:12]


def build():
    """The omissions.json document; ``digest`` covers the items, the page words and the matching rules."""
    items = [{"id": ident, "category": CATEGORIES[ident.split("-")[1]], "question": {"zh": zh, "en": en},
              "words": words, "not_counted": nots} for ident, (zh, en, words, nots) in ITEMS.items()]
    body = {"schema": "ordexa/omissions@1", "version": VERSION, "match": match_tag(), "page_words": PAGE_WORDS,
            "items": items}
    text = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return dict(body, digest=hashlib.sha256(text.encode("utf-8")).hexdigest())


def problems(doc):
    """Rule violations of a list document."""
    found, owner = [], {}
    ids = [item["id"] for item in doc["items"]]
    found += ["duplicate ID " + i for i in sorted({i for i in ids if ids.count(i) > 1})]
    for item in doc["items"]:
        if item.get("category") not in CATEGORIES.values() or CATEGORIES.get(item["id"].split("-")[1]) != item[
                "category"]:
            found.append("{}: unknown category {}".format(item["id"], item.get("category")))
        if not item.get("words") or not all(isinstance(w, str) and w.strip() for w in item["words"]):
            found.append("{}: no mention words, or an empty one".format(item["id"]))
        for word in item.get("words", []):
            if word.lower() in owner and owner[word.lower()] != item["id"]:
                found.append("{!r} is in {} and {}".format(word, owner[word.lower()], item["id"]))
            owner[word.lower()] = item["id"]
    for word, ident in owner.items():
        found += ["{!r} ({}) contains {!r} ({})".format(word, ident, other, owner[other])
                  for other in owner if owner[other] != ident and other != word and other in word]
    return found


def main(argv):
    doc = build()
    bad = problems(doc)
    for line in bad:
        print("omissions: " + line)
    text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
    target = ROOT / "omissions.json"
    if "--check" in argv:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != text:
            print("omissions.json is stale: run python3 tools/build_omissions.py")
            return 1
        print("omissions.json is current" if not bad else "omissions.json breaks the list rules")
        return 1 if bad else 0
    if bad:
        return 1
    target.write_text(text, encoding="utf-8")
    print("wrote omissions.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
