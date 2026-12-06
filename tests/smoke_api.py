# -*- coding: utf-8 -*-
"""接口冒烟测试：不需要浏览器，直接打主服务的 HTTP 接口。

默认跑只读巡检（登录、数据范围、列表/详情、配置、日志选项、越权拒绝），
不会往库里写任何数据，适合每次改完代码随手跑一遍。

加 --full 会额外走一遍完整业务链：上传截图 → 建单 → 同幂等键重投 →
处理人受理 → 上传完工照片 → 提交处理结果 → 报修人评价，并在库里留下一张
描述以“[自检]”开头的工单。跑完用 --cleanup 清掉这些自检工单。

用法（三个服务都在跑的时候）：
    py tests/smoke_api.py
    py tests/smoke_api.py --full
    py tests/smoke_api.py --cleanup

可选参数：
    --base http://127.0.0.1:8080   主服务地址
    --password 123456              演示账号口令
    --image <路径>                  --full 时用的截图，默认从数据集里找一张

依赖仅标准库；--cleanup 需要 mysql 客户端（默认 D:\\MysQL\\bin\\mysql.exe，
可用环境变量 MYSQL_CLIENT 覆盖），连接信息读 IT-backend/.env.local。
"""

import argparse
import json
import os
import random
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET = os.path.join(ROOT, "IT-cv", "dataset", "raw")
MYSQL = os.environ.get("MYSQL_CLIENT", r"D:\MysQL\bin\mysql.exe")

# 分派部门 -> 该部门处理人账号，--full 时用来自动选受理人
DEPT_ACCOUNT = {
    "网络组": "liwei",
    "桌面运维组": "wangqiang",
    "后勤支持": "zhaomin",
    "值班网管队列": "sunbo",
}

PASSED = []
FAILED = []


def check(name, ok, detail=""):
    if ok:
        PASSED.append(name)
        print(f"[PASS] {name} {detail}".rstrip())
    else:
        FAILED.append(name)
        print(f"[FAIL] {name} {detail}".rstrip())
    return ok


class Client:
    def __init__(self, base, password):
        self.base = base.rstrip("/")
        self.password = password

    def call(self, path, payload=None, token=None, method=None, raw=None, content_type=None):
        body = raw if raw is not None else (None if payload is None else json.dumps(payload).encode())
        request = urllib.request.Request(self.base + path, data=body,
                                         method=method or ("POST" if body else "GET"))
        request.add_header("Content-Type", content_type or "application/json")
        if token:
            request.add_header("Authorization", "Bearer " + token)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return self._parse(response.read()), response.status
        except urllib.error.HTTPError as error:
            return self._parse(error.read()), error.code

    @staticmethod
    def _parse(raw_bytes):
        """接口正常返回 JSON；附件下载返回二进制，这里统一成可判断的结构"""
        try:
            return json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"code": 0, "bytes": len(raw_bytes)}

    def login(self, username):
        body, _ = self.call("/api/auth/login", {"username": username, "password": self.password})
        data = body.get("data") or {}
        return data.get("token"), data

    def upload(self, token, image, attach_type="FAULT_SCREENSHOT"):
        boundary = "----itops" + uuid.uuid4().hex
        with open(image, "rb") as handle:
            content = handle.read()
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"attachType\"\r\n\r\n{attach_type}\r\n".encode(),
            (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
             f"filename=\"{os.path.basename(image)}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode(),
            content,
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        body, _ = self.call("/api/file/upload", raw=b"".join(parts), token=token,
                            content_type=f"multipart/form-data; boundary={boundary}")
        return body.get("data") or {}


def find_image():
    for base, _, files in os.walk(DATASET):
        for name in files:
            if name.lower().endswith((".jpg", ".jpeg", ".png")):
                return os.path.join(base, name)
    return None


def readonly_checks(client):
    tokens = {}
    for username, role in (("admin", "ADMIN"), ("liwei", "HANDLER"), ("liuyang", "REPORTER")):
        token, user = client.login(username)
        tokens[username] = token
        check(f"{username} 登录", bool(token) and user.get("role") == role, user.get("role", ""))

    body, status = client.call("/api/ticket/list?page=1&size=1", token="not-a-real-token")
    check("伪造令牌返回 401 且错误码 4003", status == 401 and body.get("code") == 4003,
          f"http={status} code={body.get('code')}")

    admin, reporter, handler = tokens["admin"], tokens["liuyang"], tokens["liwei"]

    listing, _ = client.call("/api/ticket/list?page=1&size=20", token=admin)
    records = (listing.get("data") or {}).get("records") or []
    check("管理员工单列表有数据", listing.get("code") == 0 and bool(records),
          f"total={(listing.get('data') or {}).get('total')}")

    if records:
        ticket_no = records[0]["ticketNo"]
        detail, _ = client.call(f"/api/ticket/{ticket_no}", token=admin)
        check("管理员工单详情可读", detail.get("code") == 0 and (detail.get("data") or {}).get("status"),
              ticket_no)

        others = [row for row in records if row.get("reporter") not in (None, "刘洋")]
        if others:
            foreign = others[0]["ticketNo"]
            body, status = client.call(f"/api/ticket/{foreign}", token=reporter)
            check("报修人看不到他人工单", status == 403 or body.get("code") in (4001, 4002),
                  f"http={status} code={body.get('code')}")

    mine, _ = client.call("/api/ticket/list?page=1&size=50", token=reporter)
    mine_records = (mine.get("data") or {}).get("records") or []
    check("报修人只看到本人工单", mine.get("code") == 0 and all(r.get("reporter") == "刘洋" for r in mine_records),
          f"{len(mine_records)} 条")

    assigned, _ = client.call("/api/ticket/list?page=1&size=50", token=handler)
    assigned_records = (assigned.get("data") or {}).get("records") or []
    scope_ok = all(
        row.get("handler") == "李伟" or (row.get("status") == "PENDING" and row.get("category") == "NETWORK")
        for row in assigned_records
    )
    check("处理人只看到本部门待受理与本人工单", assigned.get("code") == 0 and scope_ok, f"{len(assigned_records)} 条")

    configs, _ = client.call("/api/config", token=admin)
    check("后台配置 8 项可读", configs.get("code") == 0 and len(configs.get("data") or []) >= 8)

    options, _ = client.call("/api/log/options", token=admin)
    check("日志筛选项来自库", options.get("code") == 0 and bool((options.get("data") or {}).get("actions")))

    users, _ = client.call("/api/user?page=1&size=50", token=admin)
    check("用户列表至少 4 个内置账号", users.get("code") == 0 and (users.get("data") or {}).get("total", 0) >= 4,
          f"total={(users.get('data') or {}).get('total')}")

    logs, _ = client.call("/api/log?page=1&size=5", token=admin)
    check("操作日志分页可读", logs.get("code") == 0 and (logs.get("data") or {}).get("total", 0) > 0,
          f"total={(logs.get('data') or {}).get('total')}")


def full_flow(client, image):
    reporter_token, _ = client.login("liuyang")
    admin_token, _ = client.login("admin")

    if not check("准备截图", bool(image), image or "数据集里没找到图片，请用 --image 指定"):
        return

    uploaded = client.upload(reporter_token, image)
    file_id = uploaded.get("fileId")
    if not check("上传故障截图", bool(file_id), str(file_id)):
        return

    key = "smoke-" + uuid.uuid4().hex[:10]
    payload = {
        "idempotencyKey": key,
        "fileId": file_id,
        "description": f"[自检] 冒烟测试工单 {key[-4:]}，验证建单到评价闭环",
        "urgencyHint": "AUTO",
        "affectedScope": "SINGLE",
        "confirmDuplicate": True,
    }
    created, _ = client.call("/api/ticket/create", payload, token=reporter_token)
    data = created.get("data") or {}
    ticket_no = data.get("ticketNo")
    if not check("建单成功", created.get("code") == 0 and bool(ticket_no), str(ticket_no)):
        return
    print("     识别:", data.get("category"), "紧急度:", data.get("urgency"),
          "置信度:", (data.get("cv") or {}).get("confidence"), "分派:", data.get("dispatch"))

    again, _ = client.call("/api/ticket/create", payload, token=reporter_token)
    check("同幂等键不重复建单", (again.get("data") or {}).get("ticketNo") == ticket_no)

    status = (data.get("status") or "PENDING")
    dept = (data.get("dispatch") or {}).get("dept") or data.get("targetDept")
    if status == "PENDING":
        # 没自动分派出去，让管理员按部门指派一位处理人，再继续走链路
        users, _ = client.call("/api/user?page=1&size=50", token=admin_token)
        candidate = next((u for u in (users.get("data") or {}).get("records", [])
                          if u.get("role") == "HANDLER" and u.get("dept") == dept), None)
        if check("待受理池工单可由管理员派单", bool(candidate), str(dept)):
            dispatched, _ = client.call("/api/ticket/dispatch",
                                        {"ticketId": ticket_no, "handlerId": candidate["userId"],
                                         "reason": "冒烟测试指派"}, token=admin_token)
            check("管理员派单成功", dispatched.get("code") == 0, dispatched.get("message", ""))
            handler_account = candidate["account"]
            status = "ASSIGNED"
        else:
            return
    else:
        handler_account = DEPT_ACCOUNT.get(dept, "wangqiang")

    handler_token, handler_user = client.login(handler_account)
    if not check("处理人登录", bool(handler_token), handler_account):
        return

    moved, _ = client.call(f"/api/ticket/{ticket_no}/transition",
                           {"from": status, "to": "PROCESSING", "opinion": "冒烟测试受理"},
                           token=handler_token)
    check("处理人受理", moved.get("code") == 0, moved.get("message", ""))

    proof = client.upload(handler_token, image, "COMPLETION_PHOTO")
    if not check("上传完工照片", bool(proof.get("fileId"))):
        return

    result, _ = client.call(f"/api/ticket/{ticket_no}/result",
                            {"opinion": "冒烟测试：已按流程处理完毕", "photoIds": [proof["fileId"]]},
                            token=handler_token, method="PUT")
    check("提交处理结果", result.get("code") == 0, result.get("message", ""))

    detail, _ = client.call(f"/api/ticket/{ticket_no}", token=reporter_token)
    detail_data = detail.get("data") or {}
    check("状态变为 DONE", detail_data.get("status") == "DONE", detail_data.get("status", ""))
    check("附件含完工照片",
          any(a.get("attachType") == "COMPLETION_PHOTO" for a in detail_data.get("attachments") or []))

    rated, _ = client.call(f"/api/ticket/{ticket_no}/rate", {"score": 5, "content": "冒烟测试评价"},
                           token=reporter_token)
    check("报修人评价", rated.get("code") == 0, rated.get("message", ""))

    final, _ = client.call(f"/api/ticket/{ticket_no}", token=reporter_token)
    final_data = final.get("data") or {}
    check("状态变为 RATED", final_data.get("status") == "RATED", final_data.get("status", ""))
    check("时间线至少 5 条", len(final_data.get("timeline") or []) >= 5,
          f"{len(final_data.get('timeline') or [])} 条")

    # 附件越权必须用“还没被建单消费掉”的 fileId：fileId 一旦随建单绑定到工单，
    # 再按 fileId 访问会返回 1002“附件不存在或已过期”，测不出属主校验
    probe = client.upload(reporter_token, image)
    probe_id = probe.get("fileId")
    if check("准备越权测试附件", bool(probe_id), str(probe_id)):
        other_token, _ = client.login("wangqiang")
        body, status_code = client.call(f"/api/file/{probe_id}", token=other_token)
        check("他人附件被拒", status_code == 403 and body.get("code") == 4001,
              f"http={status_code} code={body.get('code')}")
        owner_status, _ = client.call(f"/api/file/{probe_id}", token=reporter_token)
        check("本人可取回附件", owner_status.get("code") == 0)

    print(f"\n本轮自检工单：{ticket_no}（描述以“[自检]”开头，跑 py tests/smoke_api.py --cleanup 可清理）")


def load_db_config():
    path = os.path.join(ROOT, "IT-backend", ".env.local")
    if not os.path.isfile(path):
        sys.exit(f"找不到 {path}，无法连接数据库清理自检工单")
    config = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.strip().split("=", 1)
                config[key.strip()] = value.strip()
    return config


def cleanup():
    config = load_db_config()
    sql = """
    USE it_ticket;
    DELETE r FROM ticket_rating r JOIN ticket t ON r.ticket_id=t.id WHERE t.description LIKE '[自检]%';
    DELETE h FROM handle_record h JOIN ticket t ON h.ticket_id=t.id WHERE t.description LIKE '[自检]%';
    DELETE d FROM dispatch_record d JOIN ticket t ON d.ticket_id=t.id WHERE t.description LIKE '[自检]%';
    DELETE c FROM cv_result c JOIN ticket t ON c.ticket_id=t.id WHERE t.description LIKE '[自检]%';
    DELETE a FROM ticket_attachment a JOIN ticket t ON a.ticket_id=t.id WHERE t.description LIKE '[自检]%';
    DELETE FROM operation_log WHERE object_type='TICKET' AND object_id IN
        (SELECT ticket_no FROM ticket WHERE description LIKE '[自检]%');
    DELETE FROM ticket WHERE description LIKE '[自检]%';
    """
    env = dict(os.environ, MYSQL_PWD=config["DB_PASSWORD"])
    result = subprocess.run(
        [MYSQL, "-h", config["DB_HOST"], "-P", config["DB_PORT"], "-u", config["DB_USER"],
         "--default-character-set=utf8mb4"],
        input=sql, capture_output=True, text=True, encoding="utf-8", env=env,
    )
    if result.returncode != 0:
        sys.exit("清理失败：" + (result.stderr or "").strip()[:400])
    print("已清理描述以“[自检]”开头的工单及其日志、附件、评价")


def main():
    parser = argparse.ArgumentParser(description="主服务接口冒烟测试")
    parser.add_argument("--base", default=os.environ.get("SMOKE_BASE", "http://127.0.0.1:8080"))
    parser.add_argument("--password", default=os.environ.get("SMOKE_PASSWORD", "123456"))
    parser.add_argument("--full", action="store_true", help="额外跑建单到评价的完整链路")
    parser.add_argument("--cleanup", action="store_true", help="清理 --full 留下的自检工单")
    parser.add_argument("--image", default=None, help="--full 使用的截图路径")
    args = parser.parse_args()

    if args.cleanup:
        cleanup()
        if not args.full:
            return

    random.seed()
    client = Client(args.base, args.password)

    health, status = client.call("/api/auth/login", {"username": "admin", "password": args.password})
    if not check("主服务可访问", status == 200 and health.get("code") == 0, args.base):
        print("\n服务没起来，先跑 启动.bat")
        sys.exit(1)

    print("\n--- 只读巡检 ---")
    readonly_checks(client)

    if args.full:
        print("\n--- 完整业务链路（会写数据）---")
        full_flow(client, args.image or find_image())

    print(f"\n通过 {len(PASSED)} 项，失败 {len(FAILED)} 项")
    if FAILED:
        print("失败项：" + "、".join(FAILED))
        sys.exit(1)


if __name__ == "__main__":
    main()
