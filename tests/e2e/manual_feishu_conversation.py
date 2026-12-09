#!/usr/bin/env python3
"""飞书会话端到端测试：指令受理、自动执行、结果/报告卡片回推、无令牌外泄。"""
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8787"
TOKEN = os.environ["REPRODUTY_ACCESS_TOKEN"]
CHAT = os.environ["REPRODUTY_TEST_CHAT_ID"]
SENDER = os.environ["REPRODUTY_TEST_SENDER_OPEN_ID"]


def call(method, path, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"X-ReproDuty-Token": TOKEN, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def messages():
    proc = subprocess.run(
        [
            "/usr/local/bin/lark-cli", "im", "+chat-messages-list",
            "--as", "bot", "--chat-id", CHAT, "--format", "json",
        ],
        capture_output=True, text=True, timeout=60,
    )
    return json.loads(proc.stdout)["data"]["messages"]


before = {m["message_id"] for m in messages()}
print("基线消息数:", len(before))


def send(text):
    mid = "om_test_%d" % int(time.time() * 1000)
    status, body = call(
        "POST",
        "/api/feishu/inbound",
        {"text": text, "chat_id": CHAT, "message_id": mid, "sender_open_id": SENDER},
    )
    print(f"发送 {text!r} -> HTTP {status} {body[:80]}")
    return status


for command in ("/help", "/status"):
    send(command)
    time.sleep(2)

send("/demo success")
time.sleep(14)
send("/report")
time.sleep(5)

new = [m for m in messages() if m["message_id"] not in before]
print("\n新增消息:", len(new))
token_hits = 0
for msg in reversed(new):
    content = msg["content"]
    token_hits += content.count("token=")
    title = re.search(r'<card title="([^"]*)"', content)
    subtitle = re.search(r'subtitle="([^"]*)"', content)
    name = title.group(1) if title else content.strip().splitlines()[0][:40]
    tail = f" / {subtitle.group(1)}" if subtitle else ""
    print(f"  {msg['create_time']}  {msg['msg_type']:11s}  {name}{tail}")

print("\n新消息中 'token=' 出现次数:", token_hits)
