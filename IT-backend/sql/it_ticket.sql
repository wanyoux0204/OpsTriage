-- IT 运维支持工单智能处理系统 建表脚本
-- 依据《系统概要设计说明书》4.5 建表脚本，MySQL 8.0 / utf8mb4

CREATE DATABASE IF NOT EXISTS it_ticket DEFAULT CHARACTER SET utf8mb4;
USE it_ticket;

-- 用户与角色
CREATE TABLE IF NOT EXISTS sys_user (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  username    VARCHAR(50)  NOT NULL UNIQUE COMMENT '登录账号',
  password    VARCHAR(100) NOT NULL COMMENT 'BCrypt 加密后的密码',
  real_name   VARCHAR(50)  NOT NULL COMMENT '真实姓名',
  employee_no VARCHAR(30)  UNIQUE COMMENT '工号，可选；不填存 NULL',
  dept        VARCHAR(50)  COMMENT '所属部门',
  role        VARCHAR(20)  NOT NULL DEFAULT 'REPORTER' COMMENT 'REPORTER/HANDLER/ADMIN',
  status      VARCHAR(20)  NOT NULL DEFAULT 'ACTIVE' COMMENT 'ACTIVE/DISABLED',
  create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  KEY idx_role (role)
) COMMENT '用户与角色';

-- 工单
CREATE TABLE IF NOT EXISTS ticket (
  id             BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_no      VARCHAR(32) NOT NULL UNIQUE COMMENT '工单号 TK+日期+4位序号',
  reporter_id    BIGINT      NOT NULL COMMENT '报修人，引用 sys_user.id',
  device_type    VARCHAR(30) COMMENT '设备类型 PC/显示器/打印机/网络',
  label_sub      VARCHAR(30) COMMENT 'CV 细标签',
  category_major VARCHAR(20) COMMENT '大类 DEVICE/NETWORK/ENVIRONMENT/OTHER',
  urgency        VARCHAR(10) NOT NULL DEFAULT 'MEDIUM' COMMENT 'LOW/MEDIUM/HIGH',
  urgency_source VARCHAR(16) COMMENT '紧急度来源 NLP/MANUAL/DEFAULT',
  urgency_basis  VARCHAR(500) COMMENT '紧急度判定依据，NLP 返回 reason',
  urgency_keywords VARCHAR(200) COMMENT '紧急度命中关键词，顿号分隔',
  description    VARCHAR(50) NOT NULL COMMENT '故障描述 ≤50 字',
  status         VARCHAR(20) NOT NULL DEFAULT 'PENDING'
                 COMMENT 'PENDING/ASSIGNED/PROCESSING/DONE/RATED/CANCELLED',
  handler_id     BIGINT      COMMENT '当前处理人，引用 sys_user.id',
  accept_time    DATETIME    COMMENT '受理时间',
  finish_time    DATETIME    COMMENT '完成时间',
  sla_deadline   DATETIME    COMMENT 'SLA 截止时间',
  return_count   INT         NOT NULL DEFAULT 0 COMMENT '退回次数 0-2',
  is_overdue     TINYINT     NOT NULL DEFAULT 0 COMMENT '是否超时 1 是 0 否',
  is_deleted     TINYINT     NOT NULL DEFAULT 0 COMMENT '逻辑删除 1 是 0 否',
  create_time    DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  KEY idx_status (status),
  KEY idx_category (category_major),
  KEY idx_reporter (reporter_id),
  KEY idx_handler (handler_id),
  KEY idx_create (create_time),
  CONSTRAINT fk_ticket_reporter FOREIGN KEY (reporter_id) REFERENCES sys_user(id),
  CONSTRAINT ck_ticket_status CHECK (status IN ('PENDING','ASSIGNED','PROCESSING','DONE','RATED','CANCELLED')),
  CONSTRAINT ck_ticket_urgency CHECK (urgency IN ('LOW','MEDIUM','HIGH')),
  CONSTRAINT ck_ticket_category CHECK (category_major IN ('DEVICE','NETWORK','ENVIRONMENT','OTHER')),
  CONSTRAINT ck_ticket_return CHECK (return_count BETWEEN 0 AND 2)
) COMMENT '工单';

-- 工单附件
CREATE TABLE IF NOT EXISTS ticket_attachment (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_id   BIGINT      NOT NULL COMMENT '所属工单，引用 ticket.id',
  attach_type VARCHAR(20) NOT NULL COMMENT 'FAULT_SCREENSHOT/COMPLETION_PHOTO',
  bucket      VARCHAR(50) NOT NULL COMMENT 'MinIO 桶名',
  object_key  VARCHAR(255) NOT NULL COMMENT '对象键',
  uploader_id BIGINT      NOT NULL COMMENT '上传人',
  file_size   INT         NOT NULL COMMENT '字节数，截图 ≤5MB',
  checksum    CHAR(64)    COMMENT 'SHA-256 校验值',
  upload_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '上传时间',
  KEY idx_ticket_type (ticket_id, attach_type),
  CONSTRAINT fk_att_ticket FOREIGN KEY (ticket_id) REFERENCES ticket(id)
) COMMENT '工单附件';

-- 识别结果
CREATE TABLE IF NOT EXISTS cv_result (
  id                  BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_id           BIGINT NOT NULL COMMENT '所属工单，引用 ticket.id',
  top1_label          VARCHAR(30)  COMMENT '第一候选类别',
  top1_prob           DECIMAL(5,4) COMMENT '第一候选概率 0-1',
  top2_label          VARCHAR(30)  COMMENT '第二候选类别',
  top2_prob           DECIMAL(5,4) COMMENT '第二候选概率',
  top3_label          VARCHAR(30)  COMMENT '第三候选类别',
  top3_prob           DECIMAL(5,4) COMMENT '第三候选概率',
  confidence          DECIMAL(5,4) COMMENT '置信度，取 Top-1 概率 0-1',
  final_label         VARCHAR(30)  COMMENT '采信类别，人工修正后取用户值',
  is_manual_corrected TINYINT NOT NULL DEFAULT 0 COMMENT '是否人工修正 1 是 0 否',
  degraded            TINYINT NOT NULL DEFAULT 0 COMMENT '1=识别服务降级',
  review_status       VARCHAR(20) NOT NULL DEFAULT 'NONE'
                      COMMENT '识别复核 NONE/LOW_CONFIDENCE/CORRECTED',
  is_nonfault         TINYINT     NOT NULL DEFAULT 0 COMMENT '1=无关或非故障图片，不计入准确率',
  model_version       VARCHAR(30) COMMENT '模型版本',
  cost_ms             INT         COMMENT '推理耗时（毫秒）',
  create_time         DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '识别时间',
  KEY idx_ticket (ticket_id),
  KEY idx_review (review_status),
  CONSTRAINT fk_cv_ticket FOREIGN KEY (ticket_id) REFERENCES ticket(id),
  CONSTRAINT ck_cv_confidence CHECK (confidence BETWEEN 0 AND 1),
  CONSTRAINT ck_cv_review CHECK (review_status IN ('NONE','LOW_CONFIDENCE','CORRECTED'))
) COMMENT '识别结果';

-- 分派记录
CREATE TABLE IF NOT EXISTS dispatch_record (
  id              BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_id       BIGINT      NOT NULL COMMENT '所属工单，引用 ticket.id',
  hit_rule        VARCHAR(30) COMMENT '命中规则编号，如 R-NET-01',
  dispatch_type   VARCHAR(10) NOT NULL COMMENT 'AUTO/MANUAL',
  prev_handler_id BIGINT      COMMENT '原处理人',
  new_handler_id  BIGINT      NOT NULL COMMENT '新处理人',
  reason          VARCHAR(200) COMMENT '改派原因，MANUAL 必填',
  operator_id     BIGINT      COMMENT '操作人',
  create_time     DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '分派时间',
  KEY idx_ticket (ticket_id),
  CONSTRAINT fk_disp_ticket FOREIGN KEY (ticket_id) REFERENCES ticket(id),
  CONSTRAINT ck_dispatch_type CHECK (dispatch_type IN ('AUTO','MANUAL')),
  CONSTRAINT ck_dispatch_reason CHECK (dispatch_type <> 'MANUAL' OR reason IS NOT NULL)
) COMMENT '分派记录';

-- 处理记录
CREATE TABLE IF NOT EXISTS handle_record (
  id            BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_id     BIGINT       NOT NULL COMMENT '所属工单，引用 ticket.id',
  operator_id   BIGINT       NOT NULL COMMENT '处理人',
  opinion       VARCHAR(500) NOT NULL COMMENT '处理意见，≤500 字',
  return_reason VARCHAR(200) COMMENT '退回原因，退回时写入',
  start_time    DATETIME     COMMENT '处理开始时间',
  end_time      DATETIME     COMMENT '处理结束时间',
  create_time   DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '记录时间',
  KEY idx_ticket (ticket_id),
  CONSTRAINT fk_handle_ticket FOREIGN KEY (ticket_id) REFERENCES ticket(id)
) COMMENT '处理记录';

-- 评价
CREATE TABLE IF NOT EXISTS ticket_rating (
  id          BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  ticket_id   BIGINT  NOT NULL UNIQUE COMMENT '所属工单，引用 ticket.id',
  score       TINYINT NOT NULL COMMENT '评分 1-5',
  content     VARCHAR(500) COMMENT '评价内容',
  is_auto     TINYINT NOT NULL DEFAULT 0 COMMENT '1=7 日未评价自动评价',
  rating_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '评价时间',
  CONSTRAINT fk_rate_ticket FOREIGN KEY (ticket_id) REFERENCES ticket(id),
  CONSTRAINT ck_rating_score CHECK (score BETWEEN 1 AND 5)
) COMMENT '评价';

-- 操作日志
CREATE TABLE IF NOT EXISTS operation_log (
  id           BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  operator_id  BIGINT      COMMENT '操作人，登录失败时可为空',
  action_type  VARCHAR(30) NOT NULL
               COMMENT 'LOGIN/SUBMIT/DISPATCH/REASSIGN/TRANSITION/CONFIG/EXPORT/USER_CHANGE/DELETE/CV_DEGRADED',
  object_type  VARCHAR(30) COMMENT 'TICKET/USER/CONFIG',
  object_id    VARCHAR(64) COMMENT '对象标识，工单为工单号',
  before_value VARCHAR(500) COMMENT '变更前值，状态流转时为原状态',
  after_value  VARCHAR(500) COMMENT '变更后值',
  ip           VARCHAR(45) COMMENT '来源 IP，兼容 IPv6',
  create_time  DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '记录时间',
  KEY idx_operator_time (operator_id, create_time),
  KEY idx_object (object_type, object_id)
) COMMENT '操作日志，只增不改不删';

-- 配置项
CREATE TABLE IF NOT EXISTS sys_config (
  id              BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
  config_key      VARCHAR(50)  NOT NULL UNIQUE
                  COMMENT '如 CV_CONFIDENCE_THRESHOLD / DISPATCH_RULE_NETWORK / SLA_HIGH_MINUTES',
  config_value    VARCHAR(200) NOT NULL COMMENT '配置值',
  effective_scope VARCHAR(50)  NOT NULL DEFAULT 'NEW_TICKET' COMMENT '仅对新工单生效',
  modifier_id     BIGINT       COMMENT '修改人',
  modify_time     DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '修改时间',
  KEY idx_key (config_key)
) COMMENT '配置项';

-- 最小测试数据（口令为占位散列值，主服务启动时会统一初始化为 123456）
-- 全部用 INSERT IGNORE：脚本可重复执行，已有数据不会被覆盖
INSERT IGNORE INTO sys_user (username, password, real_name, employee_no, dept, role) VALUES
('zhouchenwei', '$2a$10$PLACEHOLDER', '周晨威', 'E1001', '财务部', 'REPORTER'),
('liwei',       '$2a$10$PLACEHOLDER', '李伟',   'E2001', '网络组', 'HANDLER'),
('wangqiang',   '$2a$10$PLACEHOLDER', '王强',   'E2002', '桌面运维组', 'HANDLER'),
('admin',       '$2a$10$PLACEHOLDER', '系统管理员', 'E9001', 'IT 运维组', 'ADMIN');

INSERT IGNORE INTO sys_config (config_key, config_value) VALUES
('CV_CONFIDENCE_THRESHOLD', '0.6'),
('SLA_HIGH_MINUTES', '60'), ('SLA_MEDIUM_MINUTES', '240'), ('SLA_LOW_MINUTES', '1440'),
('DISPATCH_RULE_DEVICE', 'DESK_OPS'), ('DISPATCH_RULE_NETWORK', 'NET_OPS'),
('DISPATCH_RULE_ENVIRONMENT', 'LOGISTICS'), ('DISPATCH_RULE_OTHER', 'DUTY_QUEUE');

-- 示例工单：报修人 id 用子查询取，避免和已有用户主键冲突
INSERT IGNORE INTO ticket (ticket_no, reporter_id, device_type, label_sub, category_major,
  urgency, description, status, sla_deadline)
SELECT 'TK20261118-0001', id, 'PC', 'NETWORK', 'NETWORK', 'HIGH',
  '整组电脑无法访问共享盘，弹窗提示证书错误', 'PROCESSING', '2026-11-18 18:00:00'
FROM sys_user WHERE username = 'zhouchenwei' LIMIT 1;
