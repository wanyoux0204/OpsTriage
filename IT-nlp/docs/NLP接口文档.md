# NLP 服务接口文档

| 项目 | 内容 |
| --- | --- |
| 服务名称 | NLP Service · 描述文本意图与紧急度判定 |
| 所属系统 | IT 运维支持工单智能处理系统 · 能力服务层 |
| 服务版本 | `engine_version=v1.0.0`，`rule_version=v1.0`，`keyword_version=v1.3` |
| 契约版本 | 《NLP 接口契约 v1.4》 |
| 端口 | 8002 |
| 本机地址 | `http://127.0.0.1:8002` |
| 容器内地址 | `http://nlp-service:8002` |
| 在线调试 | `http://127.0.0.1:8002/docs` |
| 编写日期 | 2026-11-24 |
| 编写人 | 周晨威 |

## 1 服务定位

NLP 服务只负责三件事：把报修描述判成意图、判成紧急度、给出可解释的判定依据。它不建单、不连数据库、不计算 SLA、不分派工单，也不直接对前端暴露。

调用关系固定为：

```text
前端 → Java 工单服务 → NLP 服务（8002）
```

前端不得直接调用 8002。工单服务负责鉴权、建单、落库与降级编排；NLP 服务只返回判定结果和依据。

七接口中，`POST /api/nlp/urgency` 是需求 P1-R03 的主接口；`/intent`、`/faq` 是指导书补充能力；`/feedback`、`/metrics` 是运行支撑；`/health`、`/meta` 供探针与联调使用。

## 2 通用约定

### 2.1 传输与编码

- 请求和响应均为 `application/json; charset=utf-8`，不是 `multipart/form-data`。
- 查询类用 `GET`，判定与写入类用 `POST`。
- 服务部署在内网，不做令牌校验；鉴权由工单服务在应用层完成，8002 不对外网开放。
- 调用方可传 `X-Request-Id` 请求头；不传时服务端生成 `req-xxxxxxxx`。该值会回写响应头，并写入响应体的 `requestId`。

### 2.2 统一响应体

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {},
  "requestId": "req-8c31a2f0"
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| code | int | 0 成功；非 0 为业务错误码 |
| errCode | string | 错误语义标识，与错误码表对应 |
| message | string | 可直接展示给用户的中文说明 |
| data | object \| null | 业务数据；判定失败降级时仍带兜底值 |
| requestId | string | 请求追踪号，与响应头同值 |

### 2.3 错误码

| code | errCode | 触发条件 | 调用方动作 |
| --- | --- | --- | --- |
| 0 | SUCCESS | 成功 | 正常使用 data |
| 1001 | PARAM_INVALID | 文本为空、去空白后少于 4 字、超过 50 字；`affectedScope` 非法；改判枚举非法；工单号为空 | 在表单字段下提示 message |
| 2001 | AI_UNAVAILABLE | 模型不可用、超时、返回无法解析且规则无法定档；健康检查中密钥缺失 | 使用 data 里的兜底档位继续建单，并标记降级 |
| 5001 | INTERNAL_ERROR | 未捕获异常 | 提示稍后重试，凭 requestId 查日志 |

参数错误使用 HTTP 200 + `code=1001`，调用方不要按 HTTP 状态码判断业务失败。

### 2.4 超时与降级

- 主链 `/api/nlp/urgency` 总预算 3 秒，调用方 3 秒未返回即走降级，不重试。
- 服务内部预算：规则 ≤ 100 ms，模型 ≤ 2000 ms，余量约 900 ms。
- 规则能定档时不调模型；只有规则落到 `R-DEFAULT` 才调模型。
- 模型失败、超时、非 JSON、枚举越界时，`source=FALLBACK`、`urgency=MEDIUM`，`code=2001`，但 `data` 仍完整可用。
- FAQ 是旁路能力，本期不调模型、不建知识库，见 4.5。

### 2.5 枚举

紧急度：

| 值 | 中文 | 含义 |
| --- | --- | --- |
| HIGH | 高 | 影响多人，或存在安全、业务中断风险 |
| MEDIUM | 中 | 影响单人，当天处理 |
| LOW | 低 | 可延后，咨询类 |

意图：

| 编码 | 中文 | 部门 |
| --- | --- | --- |
| I01 | 设备报修 | 桌面运维组 |
| I02 | 网络故障 | 网络组 |
| I03 | 环境与配套 | 后勤支持 |
| I04 | 咨询询问 | 客服 |
| I05 | 投诉建议 | 管理员 |
| UNKNOWN | 无法判断 | 转人工 |

`I03` 只收给设备供电、连线、放置的配套问题，例如插座、插排、电源线、网线、工位、机柜、UPS；空调、照明、门禁、食堂这类办公环境问题不属于本系统范围。

影响范围：`SINGLE / MULTI / TEAM / ALL / UNKNOWN`，请求缺省为 `UNKNOWN`。

判定来源：

| 值 | 含义 |
| --- | --- |
| RULE | 规则引擎命中，依据可解释 |
| MODEL | 规则无法定档，模型判定且通过校验 |
| FALLBACK | 模型失败或结果非法，回落默认档 |

## 3 接口清单

| 序号 | 接口 | 方法 | 路径 | 用途 |
| --- | --- | --- | --- | --- |
| 1 | 健康检查 | GET | `/api/nlp/health` | 探针、依赖状态 |
| 2 | 服务元信息 | GET | `/api/nlp/meta` | 枚举、版本、评测摘要 |
| 3 | 紧急度判定 | POST | `/api/nlp/urgency` | 主接口：文本 → 紧急度 + 依据 |
| 4 | 意图分类 | POST | `/api/nlp/intent` | 文本 → 意图 + 紧急度 |
| 5 | FAQ 问答 | POST | `/api/nlp/faq` | 本期仅转人工兜底 |
| 6 | 改判回流 | POST | `/api/nlp/feedback` | 人工改判样本落盘 |
| 7 | 运行指标 | GET | `/api/nlp/metrics` | P95、降级率、模型率、规则命中率 |
| — | Swagger | GET | `/docs` | 页面调试 |

## 4 接口明细

### 4.1 健康检查

`GET /api/nlp/health`

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "status": "up",
    "engine_version": "v1.0.0",
    "rule_version": "v1.0",
    "keyword_version": "v1.3",
    "llm_ready": true,
    "kb_source": "NONE",
    "kb_size": 0
  },
  "requestId": "req-1a2b3c4d"
}
```

| 字段 | 说明 |
| --- | --- |
| status | `up` / `down`。密钥缺失时进程仍存活，但返回 `down` 与 `code=2001` |
| llm_ready | 模型是否可用 |
| kb_source | 本期固定 `NONE`；知识库未建设 |
| kb_size | 本期固定 `0` |

密钥缺失时仍返回 HTTP 200，探针不会误判整台机器死掉；工单服务按 `status` 与 `llm_ready` 区分“进程挂了”和“模型降级”。

### 4.2 服务元信息

`GET /api/nlp/meta`

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "engine_version": "v1.0.0",
    "rule_version": "v1.0",
    "keyword_version": "v1.3",
    "model_version": "deepseek-chat",
    "intents": [
      {"code": "I01", "name_zh": "设备报修", "dept": "桌面运维组"},
      {"code": "I02", "name_zh": "网络故障", "dept": "网络组"},
      {"code": "I03", "name_zh": "环境与配套", "dept": "后勤支持"},
      {"code": "I04", "name_zh": "咨询询问", "dept": "客服"},
      {"code": "I05", "name_zh": "投诉建议", "dept": "管理员"}
    ],
    "urgency_levels": ["HIGH", "MEDIUM", "LOW"],
    "eval": {
      "set_size": 20,
      "intent_accuracy": 0.95,
      "urgency_accuracy": 0.75
    }
  },
  "requestId": "req-2b3c4d5e"
}
```

`eval` 读 `app/eval.json`，只暴露三个字段；评测文件缺失或损坏时返回 `null`，接口不报错。

### 4.3 紧急度判定（主接口）

`POST /api/nlp/urgency`

请求：

```json
{"text": "打印机卡纸了", "affectedScope": "UNKNOWN"}
```

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| text | string | 是 | 4—50 字，去首尾空白后计 |
| affectedScope | string | 否 | 缺省 `UNKNOWN`，可选 `SINGLE / MULTI / TEAM / ALL / UNKNOWN` |

响应：

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "urgency": "MEDIUM",
    "urgency_zh": "中",
    "intent": "I01",
    "intent_zh": "设备报修",
    "keywords": ["卡纸"],
    "source": "RULE",
    "basis": {
      "rule_ids": ["R-URG-MED"],
      "hit_words": ["卡纸"],
      "scope": "UNKNOWN",
      "keyword_version": "v1.3",
      "reason": "命中故障特征词“卡纸”，判定为中"
    },
    "cost_ms": 0
  },
  "requestId": "req-3f9a"
}
```

字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| urgency | string | `HIGH / MEDIUM / LOW` |
| urgency_zh | string | 中文展示值 |
| intent | string | `I01—I05 / UNKNOWN` |
| intent_zh | string | 意图中文名 |
| keywords | array | 实际命中的词，最多 5 个；未命中为空数组 |
| source | string | `RULE / MODEL / FALLBACK` |
| basis | object | 判定依据，扁平五键 |
| cost_ms | int | 判定耗时，规则路径常为 0 |

`basis` 五键：

| 字段 | 说明 |
| --- | --- |
| rule_ids | 命中的规则编号，按执行顺序 |
| hit_words | 命中的词 |
| scope | 参与修正的范围 |
| keyword_version | 词表版本，落库时保留，便于回溯 |
| reason | 一句话中文依据，可直接展示在详情页 |

规则先跑：强信号、中信号、低信号、否定、已恢复、可等待、范围修正、默认档。命中任一档或范围词时 `source=RULE`；只有落到 `R-DEFAULT` 才调模型。

调用方必须处理 `code=2001`：此时 HTTP 仍是 200，`data` 里仍有 `urgency=MEDIUM`、`source=FALLBACK`，可直接建单，但要把 `nlp_result.degraded` 置 1。

### 4.4 意图分类

`POST /api/nlp/intent`

请求：

```json
{"text": "报修后多久能来处理"}
```

响应：

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "intent": "I04",
    "intent_zh": "咨询询问",
    "urgency": "LOW",
    "urgency_zh": "低",
    "keywords": ["多久"],
    "reason": "命中低优先词“多久”，判定为低",
    "source": "RULE",
    "cost_ms": 0
  },
  "requestId": "req-4c5d"
}
```

与 `/urgency` 共用判定内核，但出参没有 `basis`，`reason` 直接平铺。意图判序固定：

1. 越界词命中 → `UNKNOWN`；
2. 投诉词命中 → `I05`；
3. 故障三类按命中词数量取最多，平手按网络 > 设备 > 配套；
4. 咨询词数量严格多于故障词 → `I04`；
5. 都不命中 → `UNKNOWN`。

越界词包括报销、发票、工资、请假、考勤、社保、体检、团建、停车、快递、机票、酒店、食堂、空调、照明、门禁、翻译、采购、买授权、游戏等。命中后即使句子里带“电脑”“打印机”，也不得硬接成 I01—I05。

### 4.5 FAQ 问答（本期仅兜底）

`POST /api/nlp/faq`

请求：

```json
{"question": "怎么查看工单进度"}
```

响应：

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "answer": "这个问题需要转人工确认",
    "hit": false,
    "kb_source": "NONE",
    "kb_id": null,
    "cost_ms": 0
  },
  "requestId": "req-5d6e"
}
```

本期明确不建设知识库、不接 FAQ Prompt、不调模型。路由保留只为契约完整，任何问题都返回 `hit=false`、`kb_source=NONE`、转人工话术，不返回假命中。后端不要把该接口当作可用问答能力接入；问答分流仍走人工。

`question` 约束 1—200 字；字段 `answer/hit/kb_source/kb_id/cost_ms` 与契约一致。未来若恢复知识库，`kb_source` 才会出现 `REMOTE / LOCAL / LLM`。

### 4.6 改判回流

`POST /api/nlp/feedback`

请求：

```json
{
  "ticket_id": "TK20261120-0001",
  "text": "打印机卡纸了",
  "original_urgency": "MEDIUM",
  "corrected_urgency": "HIGH",
  "operator_id": 7,
  "reason": "现场确认卡纸导致整组无法打印"
}
```

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| ticket_id | string | 是 | 工单号，不能为空 |
| text | string | 是 | 原描述，4—50 字 |
| original_urgency | string | 是 | 系统原判，`HIGH/MEDIUM/LOW` |
| corrected_urgency | string | 是 | 人工改判值，必须在枚举内 |
| operator_id | int | 是 | 操作人 ID |
| reason | string | 否 | 改判原因，≤100 字 |

响应：

```json
{"accepted": true, "sample_id": "S202611240001", "total": 1}
```

- 样本写入 `corpus/feedback.jsonl`，一行一条 JSON，不参与当前在线判定。
- 按 `(ticket_id, text)` 去重；重复提交返回 `accepted=false` 与原 `sample_id`，`total` 不增加。
- 当前实现的编号格式为 `S + YYYYMMDD + 4 位序号`，与契约示例的三位序号差一位；后端若要校验，按实际格式放宽。
- 不修改 `nlp_result`；改判留痕由工单服务的 `operation_log` 负责。

### 4.7 运行指标

`GET /api/nlp/metrics`

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "request_total": 3,
    "p95_ms": 951,
    "degrade_rate": 0.0,
    "llm_call_rate": 0.3333,
    "rule_hit_rate": 0.6667,
    "updated_at": "2026-11-24T11:28:23+08:00"
  },
  "requestId": "req-6e7f"
}
```

| 指标 | 口径 |
| --- | --- |
| request_total | `/urgency` 与 `/intent` 的判定次数；FAQ、feedback 不计入 |
| p95_ms | 最近 1000 次判定的 P95，样本不足按实际条数 |
| degrade_rate | `source=FALLBACK` 占比 |
| llm_call_rate | `source=MODEL` 占比 |
| rule_hit_rate | `source=RULE` 占比 |
| updated_at | 最近一次统计时间，ISO 8601 带偏移 |

进程内统计，服务重启清零，不做持久化。契约给了建议阈值（P95 ≤ 800ms、降级 <2%、模型率 <25%、规则命中率 >75%），但样本少时 P95 波动大，答辩时按实测说明，不要把阈值当成硬承诺。

## 5 工单服务接入要点

### 5.1 建单主链

```text
1. 前端提交截图与描述
2. 工单服务调用 CV 服务取类别
3. 工单服务调用 NLP /urgency 取紧急度与意图
4. 合并结果，写 ticket 与 nlp_result
5. 按紧急度与类别分派
```

NLP 不直连数据库。工单服务写入 `nlp_result` 时按下表映射：

| 表字段 | 来源 |
| --- | --- |
| intent | `data.intent` |
| urgency | `data.urgency` |
| keywords | `data.keywords` 的 JSON 字符串 |
| basis | `data.basis` 的 JSON 字符串 |
| source | `data.source` |
| rule_version | `data.basis.keyword_version` 或 `/meta` |
| cost_ms | `data.cost_ms` |
| degraded | `source=FALLBACK` 时为 1 |

### 5.2 降级处理

- `/urgency` 3 秒超时、连接失败、`code=2001`：使用返回的 `data.urgency` 继续建单；如果连 HTTP 都没返回，工单服务自行兜底为 `MEDIUM`，并记降级日志。
- 降级工单应在详情页标注“智能判定不可用”，不要让用户以为档位是人工确认过的。
- FAQ 本期不可用，前端不要展示“智能问答”入口。

### 5.3 范围参数

`affectedScope` 来自提交页时，工单服务应原样传入；提交页只有一张截图和 50 字描述时，传 `UNKNOWN`。服务自身会用“全组、整栋楼、好几个同事”等文本范围词兜底，但文本没写清楚时不要臆造 `TEAM` 或 `ALL`。

### 5.4 前端边界

前端只跟工单服务通信；不要配置 8002 地址，不要在前端保存模型密钥。所有错误提示使用统一响应体的 `message`。

## 6 调用示例

PowerShell 7 下可直接验证：

```powershell
$body = '{"text":"整栋楼都断网了"}'
$bytes = [Text.Encoding]::UTF8.GetBytes($body)
Invoke-RestMethod "http://127.0.0.1:8002/api/nlp/urgency" -Method Post `
  -ContentType "application/json; charset=utf-8" -Body $bytes |
  ConvertTo-Json -Depth 6
```

Windows PowerShell 5.1 如果出现中文乱码，是它把无 charset 的 JSON 按 Latin-1 解码，不是服务返回错。改用 `Invoke-WebRequest -UseBasicParsing` 后按 UTF-8 解原始字节，或直接用 Swagger 页面。

## 7 本期边界

- 只交付 NLP 服务，不包含 CV、Java 工单服务、前端页面与数据库。
- FAQ 知识库不交付，统一转人工。
- 容器化不是本次交付前提；本机按 Python 进程启动，容器内地址仅作为部署约定保留。
- 评测指标来自 20 条独立集，样本量小，不能等同于线上准确率。
