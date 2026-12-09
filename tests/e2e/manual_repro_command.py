#!/usr/bin/env python3
"""用可访问的 gitee 仓库验证 /repro 全链路（克隆 → 执行 → 指标 → 报告）。"""
import json
import os
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8787"
TOKEN = os.environ["REPRODUTY_ACCESS_TOKEN"]
CHAT = os.environ["REPRODUTY_TEST_CHAT_ID"]
SENDER = os.environ["REPRODUTY_TEST_SENDER_OPEN_ID"]
CMD = (
    '/repro https://gitee.com/oschina/git-osc metrics=accuracy:0.95 '
    'cmd={python} -c "print(\'accuracy=0.95\')" timeout=180'
)


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"X-ReproDuty-Token": TOKEN, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


print("指令:", CMD)
status, body = call("POST", "/api/feishu/inbound", {
    "text": CMD, "chat_id": CHAT,
    "message_id": "om_gitee_%d" % int(time.time() * 1000),
    "sender_open_id": SENDER,
})
print("inbound ->", status, body[:120])

deadline = time.time() + 240
last = None
task_id = None
while time.time() < deadline:
    status, body = call("GET", "/api/tasks?limit=1")
    if status == 200 and body.strip().startswith("["):
        items = json.loads(body)
        if items:
            task_id = items[0]["id"]
            if items[0]["status"] != last:
                print("  %s %s %s" % (time.strftime("%H:%M:%S"), items[0]["status"], items[0]["title"]))
                last = items[0]["status"]
            if last in {"SUCCEEDED", "FAILED", "NEEDS_HUMAN", "CANCELLED"}:
                break
    time.sleep(3)

if task_id:
    status, body = call("GET", "/api/tasks/" + task_id)
    detail = json.loads(body)
    print("\n最终:", detail["status"], "|", detail.get("status_detail"))
    for run in detail.get("runs") or []:
        print("  exit=%s dur=%ss commit=%s" % (
            run.get("exit_code"), run.get("duration_seconds"), detail.get("commit_sha")))
        for metric in run.get("metrics") or []:
            print("  metric:", metric["name"], metric["observed_value"], "passed=", metric["passed"])
        diag = run.get("diagnosis") or {}
        print("  diagnosis:", diag.get("category"), "|", str(diag.get("summary"))[:120])
