#!/usr/bin/env python3
"""打印最近一条任务的证据与诊断，用于排查仓库任务失败原因。"""
import json
import os
import urllib.request

TOKEN = os.environ["REPRODUTY_ACCESS_TOKEN"]


def get(path):
    req = urllib.request.Request(
        "http://127.0.0.1:8787" + path, headers={"X-ReproDuty-Token": TOKEN}
    )
    return json.load(urllib.request.urlopen(req, timeout=30))


task = get("/api/tasks?limit=1")[0]
detail = get("/api/tasks/" + task["id"])
print("任务:", detail["id"], detail["status"], detail.get("status_detail"))
print("仓库:", detail.get("repo_url"), "| 命令:", detail.get("run_command"))
for run in detail.get("runs", []):
    print("run:", run["id"], "exit=", run.get("exit_code"), "dur=", run.get("duration_seconds"))
    for item in run.get("evidence", []):
        print("  [%s] %s" % (item["kind"], item["content"][:500].replace("\n", " | ")))
    print("  diagnosis:", json.dumps(run.get("diagnosis"), ensure_ascii=False)[:400])
