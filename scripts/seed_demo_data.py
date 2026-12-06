# -*- coding: utf-8 -*-
"""生成演示工单数据。

用途：答辩/验收演示时，库里的工单往往只有几张“当天造”的测试单，
列表页空、状态单一、时间线没内容。这个脚本直接写库，造出一批
时间分布在过去两周、覆盖六种状态的真实感数据，并同步生成
操作日志、分派记录、处理记录、评价、CV 识别结果与附件图片，
保证详情页的时间线、附件、评价都能正常显示。

设计要点：
- 工单时间统一落在 2026-11-20 ~ 2026-12-05，不用“今天”，
  这样不会和系统按当天日期生成的工单号（ticket_seq）抢号；
- 每条工单的 status、handler、accept_time、finish_time 与
  operation_log 里的流转记录一一对应，页面时间线才对得上；
- 故障截图从 IT-cv/dataset/raw/<类别> 复制到 uploads，并把
  object_key 写进 ticket_attachment，详情页能直接出图；
- 脚本可重复执行：先按票号删掉自己造过的单及其级联数据，再重新插入。

运行方式（需先启动 MySQL 且库已初始化）：
    py scripts/seed_demo_data.py

依赖仅标准库；数据库连接信息从 IT-backend/.env.local 读取。
"""

import os
import random
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOADS = os.path.join(ROOT, "IT-backend", "uploads")
DATASET = os.path.join(ROOT, "IT-cv", "dataset", "raw")
MYSQL = os.environ.get("MYSQL_CLIENT", r"D:\MysQL\bin\mysql.exe")

# 细标签 -> (大类, 设备类型, 数据集图片目录)
LABEL = {
    "NETWORK": ("NETWORK", "网络设备", "NETWORK"),
    "PRINTER": ("DEVICE", "打印机", "PRINTER"),
    "SYSTEM_CRASH": ("DEVICE", "办公终端", "SYSTEM_CRASH"),
    "APP_ERROR": ("DEVICE", "办公终端", "APP_ERROR"),
    "DISK": ("DEVICE", "办公终端", "DISK"),
    "HARDWARE": ("DEVICE", "硬件设备", "HARDWARE"),
    "ACCOUNT": ("OTHER", "账号系统", "ACCOUNT"),
    "OTHER": ("OTHER", "其他设备", "OTHER"),
    "ENVIRONMENT": ("ENVIRONMENT", "环境设施", "OTHER"),
}
SLA_MIN = {"HIGH": 60, "MEDIUM": 240, "LOW": 1440}
HANDLER = {"NETWORK": "liwei", "DEVICE": "wangqiang", "ENVIRONMENT": "zhaomin", "OTHER": "sunbo"}
RULE = {"NETWORK": "R-NET-01", "DEVICE": "R-DEV-01", "ENVIRONMENT": "R-ENV-01", "OTHER": "R-OTH-01"}
DEPT = {"NETWORK": "网络组", "DEVICE": "桌面运维组", "ENVIRONMENT": "后勤支持", "OTHER": "值班网管队列"}

OPINION = {
    "PRINTER": "已清理卡纸并更换搓纸轮，连续打印 20 页正常",
    "NETWORK": "已更换跳线并重做水晶头，端口协商恢复正常",
    "APP_ERROR": "清理客户端缓存并重装补丁，ERP 可正常登录",
    "DISK": "清理临时文件并扩容 20G，空间已恢复到 35%",
    "SYSTEM_CRASH": "重建引导并修复系统文件，开机正常",
    "ENVIRONMENT": "已联系物业处理漏水，插座做了绝缘处理",
    "HARDWARE": "更换同型号显示器，花屏消失",
    "ACCOUNT": "重置账号并解除锁定，已通知本人修改初始密码",
    "OTHER": "已按申请配发并安装到位",
}
RATE_TEXT = {
    5: ["处理很快，问题已解决", "当天就处理完了，态度也好", "远程十分钟搞定，感谢"],
    4: ["问题解决了，就是等了一会儿", "处理结果满意，响应稍慢"],
    3: ["能用了，但来回折腾了两次"],
}

# (日期, 当天序号, 报修人, 细标签, 优先级, 描述, 状态, 是否带截图, 评分, 是否被退回, 关闭原因)
SCENARIOS = [
    ("2026-11-20", 1, "liuyang", "PRINTER", "MEDIUM", "三楼打印机连续卡纸，报销单打不出来", "RATED", True, 5, False, None),
    ("2026-11-20", 2, "zhouchenwei", "NETWORK", "HIGH", "财务部整层断网，无法登录网银", "RATED", True, 5, False, None),
    ("2026-11-21", 1, "chenjing", "APP_ERROR", "MEDIUM", "ERP 打开就弹“无法连接服务器”", "RATED", True, 4, False, None),
    ("2026-11-21", 2, "liuyang", "DISK", "LOW", "C 盘爆满，提示磁盘空间不足", "RATED", True, 4, False, None),
    ("2026-11-22", 1, "zhouchenwei", "SYSTEM_CRASH", "HIGH", "电脑开机蓝屏，代码 0x0000007B", "RATED", True, 5, False, None),
    ("2026-11-22", 2, "chenjing", "NETWORK", "MEDIUM", "会议室 Wi-Fi 连上但打不开网页", "RATED", True, 3, False, None),
    ("2026-11-23", 1, "liuyang", "ENVIRONMENT", "LOW", "四楼空调漏水，滴到工位插座旁", "RATED", True, 4, False, None),
    ("2026-11-23", 2, "zhouchenwei", "ACCOUNT", "MEDIUM", "报销系统账号被锁，提示密码错误过多", "RATED", True, 5, False, None),
    ("2026-11-24", 1, "chenjing", "PRINTER", "LOW", "打印机显示脱机，重启也没用", "DONE", True, None, False, None),
    ("2026-11-24", 2, "liuyang", "HARDWARE", "MEDIUM", "显示器右下角花屏，换线依旧", "DONE", True, None, False, None),
    ("2026-11-25", 1, "zhouchenwei", "NETWORK", "HIGH", "共享盘访问超时，财务结账受影响", "DONE", True, None, True, None),
    ("2026-11-25", 2, "chenjing", "APP_ERROR", "LOW", "OA 附件上传一直转圈，传不上去", "DONE", False, None, False, None),
    ("2026-11-26", 1, "liuyang", "SYSTEM_CRASH", "HIGH", "开机进系统就黑屏，安全模式也进不去", "PROCESSING", True, None, False, None),
    ("2026-11-26", 2, "zhouchenwei", "DISK", "MEDIUM", "D 盘只剩 200M，报表存不下", "PROCESSING", True, None, False, None),
    ("2026-11-27", 1, "chenjing", "NETWORK", "HIGH", "市场部网口松了，插上灯不亮", "PROCESSING", True, None, False, None),
    ("2026-11-27", 2, "liuyang", "PRINTER", "MEDIUM", "打印出来全是横向条纹，看不清字", "PROCESSING", True, None, True, None),
    ("2026-11-28", 1, "zhouchenwei", "SYSTEM_CRASH", "MEDIUM", "系统更新后一直转圈进不去桌面", "ASSIGNED", True, None, False, None),
    ("2026-11-28", 2, "chenjing", "NETWORK", "MEDIUM", "远程办公 VPN 拨号失败，错误 691", "ASSIGNED", False, None, False, None),
    ("2026-11-29", 1, "liuyang", "ENVIRONMENT", "LOW", "茶水间插座跳闸，咖啡机用不了", "ASSIGNED", False, None, False, None),
    ("2026-11-30", 1, "zhouchenwei", "NETWORK", "HIGH", "财务系统登录超时，整组都进不去", "PENDING", False, None, False, None),
    ("2026-11-30", 2, "chenjing", "OTHER", "LOW", "工位网线太短，需要一根 3 米的", "PENDING", False, None, False, None),
    ("2026-12-01", 1, "liuyang", "PRINTER", "MEDIUM", "复印机卡纸，纸盒抽不出来", "PENDING", False, None, False, None),
    ("2026-12-02", 1, "zhouchenwei", "ACCOUNT", "MEDIUM", "新同事入职，邮箱账号还没开通", "PENDING", False, None, False, None),
    ("2026-12-02", 2, "chenjing", "NETWORK", "LOW", "访客 Wi-Fi 密码过期，客户连不上", "CANCELLED", False, None, False, "报修人自行处理"),
    ("2026-12-03", 1, "liuyang", "DISK", "LOW", "笔记本提示磁盘即将损坏", "CANCELLED", False, None, False, "报修人自行处理"),
    ("2026-12-04", 1, "chenjing", "OTHER", "LOW", "申请加装一个显示器支架", "CANCELLED", False, None, False, "重复工单，已并入 TK20261202-0001"),
]

# 额外账号：让 ENVIRONMENT / OTHER 两类也能真正走通自动分派
EXTRA_USERS = [
    ("liuyang", "刘洋", "E1002", "行政部", "REPORTER"),
    ("chenjing", "陈静", "E1003", "市场部", "REPORTER"),
    ("zhaomin", "赵敏", "E2003", "后勤支持", "HANDLER"),
    ("sunbo", "孙博", "E2004", "值班网管队列", "HANDLER"),
]


def load_db_config():
    path = os.path.join(ROOT, "IT-backend", ".env.local")
    if not os.path.isfile(path):
        sys.exit(f"找不到数据库配置：{path}，请先跑一次 启动.bat 或手动创建该文件")
    cfg = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.strip().split("=", 1)
                cfg[key.strip()] = value.strip()
    return cfg


def mysql_query(cfg, sql, database="it_ticket"):
    env = dict(os.environ, MYSQL_PWD=cfg["DB_PASSWORD"])
    result = subprocess.run(
        [MYSQL, "-h", cfg["DB_HOST"], "-P", cfg["DB_PORT"], "-u", cfg["DB_USER"],
         "--default-character-set=utf8mb4", "-N", "-B", database, "-e", sql],
        capture_output=True, text=True, encoding="utf-8", env=env,
    )
    if result.returncode != 0:
        sys.exit("查询数据库失败：" + (result.stderr or "").strip()[:400])
    return result.stdout.strip()


def mysql_script(cfg, statements):
    env = dict(os.environ, MYSQL_PWD=cfg["DB_PASSWORD"])
    result = subprocess.run(
        [MYSQL, "-h", cfg["DB_HOST"], "-P", cfg["DB_PORT"], "-u", cfg["DB_USER"],
         "--default-character-set=utf8mb4"],
        input="\n".join(statements), capture_output=True, text=True, encoding="utf-8", env=env,
    )
    if result.returncode != 0:
        sys.exit("写入演示数据失败：" + (result.stderr or "").strip()[:600])


def quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def pick_dataset_image(img_dir):
    """从数据集目录挑一张该类别的图，返回路径；目录缺失时返回 None"""
    directory = os.path.join(DATASET, img_dir)
    if not os.path.isdir(directory):
        return None
    files = sorted(f for f in os.listdir(directory) if f.lower().endswith((".jpg", ".png")))
    return os.path.join(directory, random.choice(files)) if files else None


def copy_attachment(source, attach_type, when):
    """把图片复制进 uploads，返回 object_key（形如 FAULT_SCREENSHOT/20261125/<hex>.jpg）"""
    key = f"{attach_type}/{when:%Y%m%d}/{uuid.uuid4().hex}.jpg"
    target = os.path.join(UPLOADS, key.replace("/", os.sep))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.copyfile(source, target)
    return key, os.path.getsize(target)


def build(cfg):
    # 重复执行时先清掉上一次造的数据，避免票号冲突
    ticket_nos = [f"TK{day.replace('-', '')}-{seq:04d}" for day, seq, *_ in SCENARIOS] + ["TK20261205-0002"]
    nos = ",".join(quote(no) for no in ticket_nos)

    password_hash = mysql_query(cfg, "SELECT password FROM sys_user WHERE username='admin';")
    if not password_hash:
        sys.exit("库里的 sys_user 还是空的，请先跑一次 启动.bat 完成初始化")

    statements = [
        "SET NAMES utf8mb4;",
        "USE it_ticket;",
        # 级联清理自己造的工单（外键按表逐个删，避免依赖级联配置）
        f"DELETE r FROM ticket_rating r JOIN ticket t ON r.ticket_id=t.id WHERE t.ticket_no IN ({nos});",
        f"DELETE h FROM handle_record h JOIN ticket t ON h.ticket_id=t.id WHERE t.ticket_no IN ({nos});",
        f"DELETE d FROM dispatch_record d JOIN ticket t ON d.ticket_id=t.id WHERE t.ticket_no IN ({nos});",
        f"DELETE c FROM cv_result c JOIN ticket t ON c.ticket_id=t.id WHERE t.ticket_no IN ({nos});",
        f"DELETE a FROM ticket_attachment a JOIN ticket t ON a.ticket_id=t.id WHERE t.ticket_no IN ({nos});",
        f"DELETE FROM ticket WHERE ticket_no IN ({nos});",
        f"DELETE FROM operation_log WHERE object_type='TICKET' AND object_id IN ({nos});",
    ]

    for username, real_name, employee_no, dept, role in EXTRA_USERS:
        statements.append(
            "INSERT IGNORE INTO sys_user (username,password,real_name,employee_no,dept,role,status) VALUES "
            f"({quote(username)},{quote(password_hash)},{quote(real_name)},{quote(employee_no)},"
            f"{quote(dept)},{quote(role)},'ACTIVE');"
        )
    mysql_script(cfg, statements)

    user_ids = {}
    for line in mysql_query(cfg, "SELECT username,id FROM sys_user;").splitlines():
        username, user_id = line.split("\t")
        user_ids[username] = int(user_id)
    user_names = {}
    for line in mysql_query(cfg, "SELECT id,real_name FROM sys_user;").splitlines():
        user_id, real_name = line.split("\t")
        user_names[int(user_id)] = real_name

    now = datetime.now()
    statements = ["SET NAMES utf8mb4;", "USE it_ticket;"]
    created_tickets = []

    def add_log(when, operator_id, action, ticket_no, before, after):
        statements.append(
            "INSERT INTO operation_log (operator_id,action_type,object_type,object_id,before_value,"
            "after_value,ip,create_time) VALUES ("
            f"{operator_id if operator_id else 'NULL'},{quote(action)},'TICKET',{quote(ticket_no)},"
            f"{quote(before) if before else 'NULL'},{quote(after) if after else 'NULL'},"
            f"'10.20.30.{random.randint(11, 60)}','{when:%Y-%m-%d %H:%M:%S}');"
        )

    for day, seq, reporter, label, urgency, desc, status, with_image, score, returned, cancel_reason in SCENARIOS:
        category, device_type, img_dir = LABEL[label]
        ticket_no = f"TK{day.replace('-', '')}-{seq:04d}"
        created = datetime.strptime(day, "%Y-%m-%d").replace(
            hour=9 + (seq * 2 + len(desc) % 3) % 9, minute=random.randint(0, 55), second=random.randint(0, 59)
        )
        sla_deadline = created + timedelta(minutes=SLA_MIN[urgency])
        handler_id = user_ids.get(HANDLER.get(category)) if category in HANDLER else None
        reporter_id = user_ids[reporter]
        dispatched = created + timedelta(minutes=1)
        accepted = created + timedelta(minutes=random.randint(8, 40))
        finished = accepted + timedelta(minutes=random.randint(25, 150))
        rated = finished + timedelta(minutes=random.randint(5, 90))

        handler_column, accept_column, finish_column = "NULL", "NULL", "NULL"
        overdue = 0
        if status == "ASSIGNED":
            handler_column = str(handler_id)
            overdue = int(sla_deadline < now)
        elif status == "PROCESSING":
            handler_column = str(handler_id)
            accept_column = f"'{accepted:%Y-%m-%d %H:%M:%S}'"
            overdue = int(sla_deadline < now)
        elif status in ("DONE", "RATED"):
            handler_column = str(handler_id)
            accept_column = f"'{accepted:%Y-%m-%d %H:%M:%S}'"
            finish_column = f"'{finished:%Y-%m-%d %H:%M:%S}'"
            overdue = int(finished > sla_deadline)
        elif status == "PENDING":
            overdue = int(sla_deadline < now)

        # 建单时状态：只要进过派单流程就是 ASSIGNED，否则保持建单初始态
        initial_status = "ASSIGNED" if status in ("ASSIGNED", "PROCESSING", "DONE", "RATED") else status
        statements.append(
            "INSERT INTO ticket (ticket_no,reporter_id,device_type,label_sub,category_major,urgency,"
            "urgency_source,urgency_basis,urgency_keywords,description,status,handler_id,accept_time,"
            "finish_time,sla_deadline,return_count,is_overdue,is_deleted,create_time) VALUES ("
            f"{quote(ticket_no)},{reporter_id},{quote(device_type)},{quote(label)},{quote(category)},"
            f"{quote(urgency)},'NLP',{quote('演示数据：按描述关键词与影响范围判定')},{quote('')},"
            f"{quote(desc)},{quote(status)},{handler_column},{accept_column},{finish_column},"
            f"'{sla_deadline:%Y-%m-%d %H:%M:%S}',{1 if returned else 0},{overdue},0,"
            f"'{created:%Y-%m-%d %H:%M:%S}');"
        )

        add_log(created, reporter_id, "SUBMIT", ticket_no, None, initial_status)
        if status == "PENDING":
            add_log(dispatched, None, "AUTO_DISPATCH", ticket_no, None,
                    f"{DEPT[category]}暂无可用处理人，转入待受理池")
        elif status != "CANCELLED":
            add_log(dispatched, None, "AUTO_DISPATCH", ticket_no, None,
                    f"{DEPT[category]}/{user_names.get(handler_id, '')}")
        if status in ("PROCESSING", "DONE", "RATED"):
            add_log(accepted, handler_id, "TRANSITION", ticket_no, "ASSIGNED", "PROCESSING")
        if returned:
            add_log(accepted + timedelta(minutes=12), handler_id, "TRANSITION", ticket_no, "PROCESSING", "PENDING")
            if status in ("PROCESSING", "DONE", "RATED"):
                add_log(accepted + timedelta(minutes=16), handler_id, "TRANSITION", ticket_no, "PENDING", "PROCESSING")
        if status in ("DONE", "RATED"):
            add_log(finished, handler_id, "TRANSITION", ticket_no, "PROCESSING", "DONE")
        if status == "RATED":
            add_log(rated, reporter_id, "TRANSITION", ticket_no, "DONE", "RATED")
        if status == "CANCELLED":
            operator = reporter_id if cancel_reason and "报修人" in cancel_reason else user_ids["admin"]
            add_log(created + timedelta(minutes=25), operator, "TRANSITION", ticket_no, "PENDING", "CANCELLED")

        if status not in ("PENDING", "CANCELLED") and handler_id:
            statements.append(
                "INSERT INTO dispatch_record (ticket_id,hit_rule,dispatch_type,prev_handler_id,new_handler_id,"
                "reason,operator_id,create_time) SELECT id,"
                f"{quote(RULE[category])},'AUTO',NULL,{handler_id},NULL,NULL,'{dispatched:%Y-%m-%d %H:%M:%S}' "
                f"FROM ticket WHERE ticket_no={quote(ticket_no)};"
            )

        if status in ("DONE", "RATED"):
            return_reason = quote("退回原因：需补充现场照片") if returned else "NULL"
            statements.append(
                "INSERT INTO handle_record (ticket_id,operator_id,opinion,return_reason,start_time,end_time,"
                "create_time) SELECT id,"
                f"{handler_id},{quote(OPINION[label])},{return_reason},"
                f"'{accepted:%Y-%m-%d %H:%M:%S}','{finished:%Y-%m-%d %H:%M:%S}',"
                f"'{finished:%Y-%m-%d %H:%M:%S}' FROM ticket WHERE ticket_no={quote(ticket_no)};"
            )

        if status == "RATED" and score:
            statements.append(
                "INSERT INTO ticket_rating (ticket_id,score,content,is_auto,rating_time) SELECT id,"
                f"{score},{quote(random.choice(RATE_TEXT.get(score, ['已处理'])))},0,"
                f"'{rated:%Y-%m-%d %H:%M:%S}' FROM ticket WHERE ticket_no={quote(ticket_no)};"
            )

        if with_image:
            source = pick_dataset_image(img_dir)
            if source:
                key, size = copy_attachment(source, "FAULT_SCREENSHOT", created)
                statements.append(
                    "INSERT INTO ticket_attachment (ticket_id,attach_type,bucket,object_key,uploader_id,"
                    "file_size,checksum,upload_time) SELECT id,'FAULT_SCREENSHOT','local',"
                    f"{quote(key)},{reporter_id},{size},NULL,'{created:%Y-%m-%d %H:%M:%S}' "
                    f"FROM ticket WHERE ticket_no={quote(ticket_no)};"
                )
                # OTHER 类给一个低于阈值的置信度，用来演示“低置信转人工确认”
                confidence = round(random.uniform(0.41, 0.58), 4) if label == "OTHER" else round(random.uniform(0.62, 0.94), 4)
                second, third = random.sample([x for x in LABEL if x != label], 2)
                statements.append(
                    "INSERT INTO cv_result (ticket_id,top1_label,top1_prob,top2_label,top2_prob,top3_label,"
                    "top3_prob,confidence,final_label,is_manual_corrected,degraded,review_status,is_nonfault,"
                    "model_version,cost_ms,create_time) SELECT id,"
                    f"{quote(label)},{confidence},{quote(second)},{round(random.uniform(0.05, 0.2), 4)},"
                    f"{quote(third)},{round(random.uniform(0.02, 0.1), 4)},{confidence},{quote(label)},0,0,"
                    f"{quote('LOW_CONFIDENCE' if confidence < 0.6 else 'NONE')},0,'v1.0.0',{random.randint(12, 45)},"
                    f"'{created:%Y-%m-%d %H:%M:%S}' FROM ticket WHERE ticket_no={quote(ticket_no)};"
                )

        if status in ("DONE", "RATED"):
            source = pick_dataset_image(img_dir)
            if source:
                key, size = copy_attachment(source, "COMPLETION_PHOTO", finished)
                statements.append(
                    "INSERT INTO ticket_attachment (ticket_id,attach_type,bucket,object_key,uploader_id,"
                    "file_size,checksum,upload_time) SELECT id,'COMPLETION_PHOTO','local',"
                    f"{quote(key)},{handler_id},{size},NULL,'{finished:%Y-%m-%d %H:%M:%S}' "
                    f"FROM ticket WHERE ticket_no={quote(ticket_no)};"
                )

        created_tickets.append(ticket_no)

    # 一条“识别服务降级”的样例：没有截图、没有识别结果，直接进待受理池
    statements.append(
        "INSERT INTO ticket (ticket_no,reporter_id,device_type,label_sub,category_major,urgency,urgency_source,"
        "description,status,handler_id,sla_deadline,return_count,is_overdue,is_deleted,create_time) VALUES "
        f"('TK20261205-0002',{user_ids['liuyang']},'其他设备','OTHER','OTHER','MEDIUM','DEFAULT',"
        "'打印室门锁坏了进不去，取不了文件','PENDING',NULL,'2026-12-06 09:30:00',0,1,0,'2026-12-05 09:30:00');"
    )
    add_log(datetime(2026, 12, 5, 9, 30), user_ids["liuyang"], "SUBMIT", "TK20261205-0002", None, "PENDING")
    add_log(datetime(2026, 12, 5, 9, 31), None, "AUTO_DISPATCH", "TK20261205-0002", None,
            "值班网管队列暂无可用处理人，转入待受理池")
    created_tickets.append("TK20261205-0002")

    # 种子示例单补齐处理人与时间线，避免详情页停留在“处理中但没有流转记录”
    statements.append(
        "UPDATE ticket SET handler_id=(SELECT id FROM sys_user WHERE username='liwei'),"
        "accept_time='2026-11-18 15:10:00', create_time='2026-11-18 14:01:00',"
        "sla_deadline='2026-11-18 15:01:00', is_overdue=1 WHERE ticket_no='TK20261118-0001';"
    )
    seed_logs = [
        (datetime(2026, 11, 18, 14, 1), user_ids["zhouchenwei"], "SUBMIT", None, "ASSIGNED"),
        (datetime(2026, 11, 18, 14, 2), None, "AUTO_DISPATCH", None, "网络组/李伟"),
        (datetime(2026, 11, 18, 15, 10), user_ids["liwei"], "TRANSITION", "ASSIGNED", "PROCESSING"),
    ]
    for when, operator, action, before, after in seed_logs:
        statements.append(
            "INSERT INTO operation_log (operator_id,action_type,object_type,object_id,before_value,after_value,"
            f"ip,create_time) SELECT {operator if operator else 'NULL'},{quote(action)},'TICKET','TK20261118-0001',"
            f"{quote(before) if before else 'NULL'},{quote(after)},'10.20.30.21',"
            f"'{when:%Y-%m-%d %H:%M:%S}' WHERE NOT EXISTS (SELECT 1 FROM operation_log WHERE "
            f"object_id='TK20261118-0001' AND action_type={quote(action)});"
        )
    statements.append(
        "INSERT INTO dispatch_record (ticket_id,hit_rule,dispatch_type,prev_handler_id,new_handler_id,reason,"
        "operator_id,create_time) SELECT id,'R-NET-01','AUTO',NULL,"
        "(SELECT id FROM sys_user WHERE username='liwei'),NULL,NULL,'2026-11-18 14:02:00' "
        "FROM ticket WHERE ticket_no='TK20261118-0001' AND NOT EXISTS ("
        "SELECT 1 FROM dispatch_record d JOIN ticket t2 ON d.ticket_id=t2.id WHERE t2.ticket_no='TK20261118-0001');"
    )

    mysql_script(cfg, statements)
    return created_tickets


def main():
    random.seed(20261206)
    cfg = load_db_config()
    tickets = build(cfg)
    print(f"已写入演示工单 {len(tickets)} 张（含种子示例单的时间线补齐）")
    print(mysql_query(cfg, "SELECT status, COUNT(*) FROM ticket GROUP BY status ORDER BY status;"))
    print("工单总数：" + mysql_query(cfg, "SELECT COUNT(*) FROM ticket;"))


if __name__ == "__main__":
    main()
