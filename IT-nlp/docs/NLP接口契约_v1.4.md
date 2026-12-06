# NLP 服务接口契约（v1.4 · 修订版）

| 项目 | 内容 |
| --- | --- |
| 服务名称 | NLP Service · 描述文本意图与紧急度判定 |
| 所属系统 | IT 运维支持工单智能处理系统（能力服务层） |
| 版本 | v1.4（FAQ 收缩为兜底实现，接口字段与枚举未变） |
| 端口 | 8002 |
| 基础地址 | 本机 `http://127.0.0.1:8002`；容器内 `http://nlp-service:8002` |
| 字符集 | UTF-8 |
| 文档依据 | 《需求规格说明书 v0.3》P1-R03；《系统概要设计说明书》3.3 / 5.2 / 5.3 / 5.4；《人工智能综合项目实训指导书》6.3 / 6.4 / 6.5 |
| 参考实现 | 《CV 服务接口文档 v1.1.0》（响应结构、命名风格、健康检查语义与本契约保持一致） |
| 编写日期 | 2026-11-20 |
| 状态 | **冻结**：字段名与枚举不再变更；确需变更须在本文第 8 节登记 |

---

## 1 通用约定

### 1.1 传输与编码

- 除健康检查、元信息、指标三类查询接口使用 `GET` 外，其余接口均为 `POST`。
- 请求与响应体均为 `application/json; charset=utf-8`（**不是** `multipart/form-data`，与 CV 服务不同，见第 6 节）。
- 服务仅部署于内网，不对外暴露端口；不做令牌校验，鉴权由工单服务在应用层完成。
- 全部接口为读操作，天然幂等；`POST /api/nlp/feedback` 另按 `(ticket_id, text)` 去重。

### 1.2 请求追踪

调用方可通过请求头 `X-Request-Id` 传入追踪号；不传则服务端生成 `req-xxxxxxxx`。该值同时：

1. 回写响应头 `X-Request-Id`；
2. 写入响应体 `requestId`；
3. 写入服务端结构化日志，便于与工单服务日志按同一编号串联。

### 1.3 统一响应体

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
| code | int | 0 成功；非 0 为业务错误码，前端据此分支 |
| errCode | string | 语义标识，与 1.4 节错误码表一一对应 |
| message | string | 面向用户的说明，可直接提示 |
| data | object \| null | 业务数据；失败时为 null，**例外见 1.5 第 3 条** |
| requestId | string | 请求追踪号，与响应头 `X-Request-Id` 同值 |

字段顺序、层级与命名与工单服务、CV 服务完全一致，三端可用同一套错误处理逻辑。

### 1.4 错误码

| code | errCode | 触发条件 | 调用方动作 |
| --- | --- | --- | --- |
| 0 | SUCCESS | 成功 | 正常渲染 |
| 1001 | PARAM_INVALID | `text` 为空、去空白后少于 4 字、超过 50 字；`affectedScope` 不在枚举内；`corrected_urgency` 非法 | 在表单对应字段下提示具体原因 |
| 2001 | AI_UNAVAILABLE | 大模型不可用、超时、返回无法解析，且规则也无法给出结论 | 提示"智能判定暂不可用"，使用返回的兜底值继续建单 |
| 5001 | INTERNAL_ERROR | 未捕获异常 | 提示稍后重试，凭 `requestId` 查日志 |

**与 CV 的关键差异**：CV 服务声明"不产生 1001"，因为参数校验在工单服务完成；**NLP 服务必须产生 1001**，因为文本长度与内容合法性只有 NLP 侧能判定（指导书 6.5 第 6、7 条即考此项）。

### 1.5 超时、降级与兜底

1. **主链超时 3 秒**（概要设计 2.4 第 4 条）：工单服务调用 `/api/nlp/urgency` 时 3 秒未返回即走降级分支 D，**不重试**。本服务内部预算：规则判定 ≤ 100 ms，模型判定 ≤ 2000 ms，留 900 ms 余量。
2. **FAQ 独立超时 8—10 秒**：FAQ 属交互式问答，不在建单主链上，调用方须使用独立超时配置，不得复用主链的 3 秒。
3. **降级不返回 null**：`/api/nlp/urgency` 判定失败时，HTTP 仍为 200，`code=2001`，但 `data` **必须包含可用的兜底值**（`urgency=MEDIUM`、`source=FALLBACK`），使工单服务无需额外判空即可继续建单。
4. 服务自身不做长耗时操作；任何外部调用均设超时，不允许无限等待。

### 1.6 健康检查语义

进程存活但依赖未就绪（如大模型密钥缺失）时，HTTP 返回 **200**，`data.status="down"`、`code=2001`，与 CV 服务一致。这样容器探针不会因依赖缺失而误判整个服务不可用，运维可按 `status` 区分"进程挂了"与"能力降级"。

---

## 2 枚举与字段口径

### 2.1 紧急度 `urgency`

| 英文常量（存储值） | 中文（展示值） | 含义 | 对应 SLA 初始值 |
| --- | --- | --- | --- |
| HIGH | 高 | 影响多人，或存在安全/业务中断风险 | 60 分钟 |
| MEDIUM | 中 | 影响单人，需当天处理 | 240 分钟 |
| LOW | 低 | 可延后处理，咨询类 | 1440 分钟 |

- 落库与接口传输一律使用英文常量（概要设计 4.1 第 1 条）。
- 中文值仅出现在 `urgency_zh` 字段，由服务端映射输出，调用方不需自行映射。
- SLA 分钟数由工单服务按 `sys_config` 计算，NLP 只给档位、不计算时间。

### 2.2 意图 `intent`

| 编码（存储值） | 中文（展示值） | 对应处理部门 |
| --- | --- | --- |
| I01 | 设备报修 | 桌面运维组 |
| I02 | 网络故障 | 网络组 |
| I03 | 环境与配套 | 后勤支持 |
| I04 | 咨询询问 | 客服 / FAQ |
| I05 | 投诉建议 | 管理员 |
| UNKNOWN | 无法判断 | 转人工 |

- **采用 I01—I05 编码而非英文单词**：5 类意图中的前三类与 CV 的 `category_major`（DEVICE / NETWORK / ENVIRONMENT）语义相近而取值不同，若也用英文单词，工单表里两个字段会出现同名列不同含义的混淆。编码可彻底隔离两套体系。
- `intent` 与 `category_major` 并行存在、互不覆盖：类别由 CV 判定并驱动分派，意图由 NLP 判定并用于展示与统计。
- 无法归入 5 类时返回 `UNKNOWN`，**不得硬猜**（指导书 6.5 第 8 条）。

**I03 口径说明（v1.1 修订）**：本系统只处理电脑、显示器、网络、打印机四类设备（需求规格 1.2），需求规格 3.3 列出的八个细标签里也没有“环境”一项。因此 I03 不承担空调、照明、门禁这类办公环境报修，只收**给设备供电、连线、放置**的配套问题：插座、插排、电源线、网线、延长线、工位、机柜、UPS。命名由“环境设施”改为“环境与配套”，**编码 I03 不变**，后端存储与解析不受影响。同理，I01—I03 的处理部门名按需求规格 3.4 对齐为桌面运维组、网络组、后勤支持。

### 2.3 影响范围 `affectedScope`

| 取值 | 含义 | 说明 |
| --- | --- | --- |
| SINGLE | 单人受影响 | 请求缺省值 |
| MULTI | 多人受影响（未到团体） | |
| TEAM | 团体 / 全组 | 判 HIGH 且**不可被否定词降档** |
| ALL | 整个部门 / 整栋楼 / 全员 | 同 TEAM，优先级最高 |
| UNKNOWN | 未知 | 请求未提供时的默认值，不参与修正 |

### 2.4 判定来源 `source`

| 取值 | 含义 | 调用方处理 |
| --- | --- | --- |
| RULE | 本地规则引擎判定 | 正常采信，`basis` 可解释 |
| MODEL | 规则无法判定，由大模型判定并通过校验 | 正常采信，`basis` 记录模型依据 |
| FALLBACK | 模型失败或结果非法，回落到默认档 | 可采信，但工单应标记降级（`nlp_result.degraded=1`） |

### 2.5 字段命名规则

- 全部使用 **snake_case**（`cost_ms`、`urgency_zh`、`rule_ids`），与 CV 的 `label_zh`、`category_major` 同一风格。
- 不使用驼峰，避免 Java 侧需两套 DTO。
- 时间字段如需输出，统一 ISO 8601 带偏移（`2026-11-20T10:05:00+08:00`）。

### 2.6 文本约束

- `text`：去首尾空白后 **4—50 字**（按字符计，含标点）。少于 4 字返回 1001（指导书 6.5 第 6 条"坏了"即此场景）；超过 50 字返回 1001，**不截断**。
- 允许中英混排、emoji 与符号；纯符号无有效语义时按 `R-DEFAULT` 判 MEDIUM，**不报错**。
- `question`（FAQ）：1—200 字，空白返回 1001。

---

## 3 接口清单

| # | 接口 | 方法 | 路径 | 定位 | 调用方 |
| --- | --- | --- | --- | --- | --- |
| 1 | 健康检查 | GET | `/api/nlp/health` | 探针与运维监控 | 工单服务、Docker |
| 2 | 服务元信息 | GET | `/api/nlp/meta` | 意图表、词表版本、评测指标 | 联调、答辩展示 |
| 3 | 紧急度判定 | POST | `/api/nlp/urgency` | **主接口**：文本 → 紧急度 + 依据 | 工单服务（建单） |
| 4 | 意图分类 | POST | `/api/nlp/intent` | 附录接口：文本 → 意图 + 紧急度 | 工单服务（可选）、测试 |
| 5 | FAQ 问答 | POST | `/api/nlp/faq` | 旁路能力（**本期仅兜底**） | 统一返回 `hit=false`、`kb_source=NONE`、转人工 |
| 6 | 改判回流 | POST | `/api/nlp/feedback` | 人工改判样本入库 | 管理员端经工单服务调用 |
| 7 | 运行指标 | GET | `/api/nlp/metrics` | P95、降级率、模型调用率、规则命中率 | 运维、答辩展示 |
| — | 在线文档 | GET | `/docs` | Swagger UI，可直接页面调试 | 开发 |

接口 3 是本系统的契约主接口（概要设计 5.2）；接口 4、5 为指导书第 6 章的补充能力，**不替代**接口 3，三者共用同一判定内核。

---

## 4 接口明细

### 4.1 健康检查 `GET /api/nlp/health`

**响应（正常）**

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
  "data": {
    "status": "up",
    "engine_version": "v1.0.0",
    "rule_version": "v1.0",
    "keyword_version": "v1.3",
    "llm_ready": true,
    "kb_source": "LOCAL",
    "kb_size": 12
  },
  "requestId": "req-1a2b3c4d"
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| status | string | `up` / `down`；大模型未就绪时仍为 `up`，另由 `llm_ready=false` 表达 |
| engine_version | string | 服务版本 |
| rule_version | string | 规则版本，写入 `nlp_result.rule_version` |
| keyword_version | string | 词表版本，写入 `basis.keyword_version` |
| llm_ready | bool | 大模型是否可用（密钥、网络探测结果） |
| kb_source | string | FAQ 知识库当前来源：`REMOTE` / `LOCAL` |
| kb_size | int | 当前可用知识条目数 |

### 4.2 服务元信息 `GET /api/nlp/meta`

**响应**

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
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
      "intent_accuracy": 0.85,
      "urgency_accuracy": 0.80
    }
  },
  "requestId": "req-2b3c4d5e"
}
```

- `eval` 为固定评测集（20 条，不参与任何调优）的实测结果，供答辩"数据与效果"环节直接展示。
- 未完成评测时 `eval` 返回 `null`，接口不得报错。

### 4.3 紧急度判定 `POST /api/nlp/urgency`（主接口）

**请求**

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| text | body | string | 是 | 故障描述，4—50 字 |
| affectedScope | body | string | 否 | `SINGLE / MULTI / TEAM / ALL / UNKNOWN`，缺省 `UNKNOWN` |
| X-Request-Id | header | string | 否 | 追踪号，缺省自动生成 |

```json
{"text": "整组电脑连不上共享盘，马上要开会用", "affectedScope": "TEAM"}
```

**响应**

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
  "data": {
    "urgency": "HIGH",
    "urgency_zh": "高",
    "intent": "I02",
    "intent_zh": "网络故障",
    "keywords": ["马上", "连不上"],
    "source": "RULE",
    "basis": {
      "rule_ids": ["R-URG-STRONG", "R-SCOPE-TEAM"],
      "hit_words": ["马上"],
      "scope": "TEAM",
      "keyword_version": "v1.3",
      "reason": "命中强信号词“马上”，且影响范围为团体，判定为高"
    },
    "cost_ms": 12
  },
  "requestId": "req-3f9a"
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| urgency | string | `HIGH / MEDIUM / LOW` |
| urgency_zh | string | 中文展示值，由服务端映射 |
| intent | string | `I01—I05 / UNKNOWN`；与 `category_major` 无关，不得互相覆盖 |
| intent_zh | string | 意图中文名 |
| keywords | array[string] | 实际命中的词，最多 5 个；未命中返回空数组 |
| source | string | `RULE / MODEL / FALLBACK` |
| basis | object | 判定依据，见下 |
| cost_ms | int | 本次判定耗时（毫秒） |

**`basis` 结构（保持扁平，避免 Java 侧解析嵌套）**

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| rule_ids | array[string] | 命中的规则编号，按执行顺序排列；模型判定时为空数组 |
| hit_words | array[string] | 命中的词 |
| scope | string | 参与修正的影响范围，未提供时为 `UNKNOWN` |
| keyword_version | string | 词表版本，便于回溯"这单按哪版词表判的" |
| reason | string | 一句话中文依据，可直接展示在详情页时间线 |

**判定执行顺序（规则编号即契约的一部分）**

| 顺序 | 规则编号 | 触发条件 | 动作 |
| --- | --- | --- | --- |
| ① | — | 归一化：全角转半角、去空白、繁转简 | — |
| ② | R-URG-STRONG | 命中强信号词表 | 基础档 = HIGH |
| ③ | R-URG-MED | 命中中信号词表 | 基础档 = MEDIUM |
| ④ | R-URG-LOW | 命中低信号词表 | 基础档 = LOW |
| ⑤ | R-NEG | 强信号词前 3 字内出现否定词（不急、不用急） | 降一档 |
| ⑥ | R-RESOLVED | 命中已恢复描述（已经好了、已恢复、重启就好了、修好了） | **直接置 LOW，并压过影响范围** |
| ⑦ | R-DEFER | 命中明确可等描述（暂时不影响、可稍后、先放着、偶尔） | 置 LOW；压不过强信号，也压不过影响范围 |
| ⑧ | R-SCOPE-MULTI / R-SCOPE-TEAM / R-SCOPE-ALL | `affectedScope ∈ {MULTI, TEAM, ALL}` | **强制升为 HIGH，且不被 ⑤ 降档** |
| ⑨ | R-DEFAULT | 无任何命中 | MEDIUM |
| ⑩ | — | 规则仍无法定档 | 调大模型，`source=MODEL`；失败则 `source=FALLBACK` 取 ⑨ 的值 |

三条优先级要点，写入算法说明并在评审中确认：

1. **影响范围是客观事实，优先于语气**。“我们全组都不急”仍判 HIGH。
2. **已恢复优先于影响范围**。“全组断网，重启后已经好了”判 LOW，当前状态比影响面更贴近事实。
3. **可等待压不过影响范围**。“全组打印机卡纸，暂时不影响使用”仍判 HIGH。


### 4.4 意图分类 `POST /api/nlp/intent`（附录接口）

**请求**：`{"text": "报修之后一般多久能来处理？"}`，参数约束同 4.3。

**响应**

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
  "data": {
    "intent": "I04",
    "intent_zh": "咨询询问",
    "urgency": "LOW",
    "urgency_zh": "低",
    "keywords": ["多久", "来处理"],
    "reason": "咨询流程时效，非故障",
    "source": "RULE",
    "cost_ms": 8
  },
  "requestId": "req-4c5d"
}
```

- 与 4.3 共用判定内核，仅出参裁剪。
- **意图判定顺序（v1.3 明确）**：越界词表命中 → `UNKNOWN`；其次命中投诉词 → `I05`；其余在故障三类里按命中词数量取最多，平手按网络 > 设备 > 环境；咨询词数量严格多于故障词时归 `I04`；都不命中 → `UNKNOWN`。
- **越界拦截 `R-OOS`**：报销、人事、行政、后勤、采购、订票这类非 IT 请求，即使句子里带“电脑”“打印机”也判 `UNKNOWN`，不得硬接成 `I01`。该规则编号仅用于依据与日志，`/api/nlp/intent` 的 `reason` 中不出现。
- 指导书 6.5 的 10 条用例以此接口验收；`reason` 对应其 Prompt 模板的 `reason` 字段（20 字以内）。

### 4.5 FAQ 问答 `POST /api/nlp/faq`（旁路能力）

**本期实现范围**：本期不建设知识库、不接 FAQ Prompt、不调大模型。路由保留只为契约完整，任何问题统一返回 `hit=false`、`kb_source=NONE`、`answer="这个问题需要转人工确认"`，**不得返回假命中**。后端不应把该接口当作可用问答能力接入，问答分流仍走人工。以下知识库与模型路径为后续版本预留，本期不验收。

**请求**：`{"question": "怎么查看工单进度"}`

**响应（命中知识库）**

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
  "data": {
    "answer": "在“工单列表”页面点击对应工单，可查看流转时间线。",
    "hit": true,
    "kb_source": "LOCAL",
    "kb_id": 2,
    "cost_ms": 3
  },
  "requestId": "req-5d6e"
}
```

**响应（未命中，转大模型）**：`hit=false`、`kb_source="LLM"`。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| answer | string | 回答文本，≤80 字；**任何情况下不得为空** |
| hit | bool | 是否命中知识库（`kb_source` 为 `REMOTE`/`LOCAL` 时为 true） |
| kb_source | string | `REMOTE`（后端维护）/ `LOCAL`（内置）/ `LLM`（模型生成）/ `NONE`（转人工兜底） |
| kb_id | int \| null | 命中条目 ID，供工单服务回写 `faq.hits`；未命中为 null |
| cost_ms | int | 耗时 |

**约束**

1. **旁路定位**：不参与工单状态机、不写业务主表、不阻塞报修提交；后端未提供 FAQ 接口时，服务自动使用内置知识库，**不得报错、不得启动失败**。
2. **本地优先**：命中知识库直接回答，不调大模型（省 token、响应快）。
3. **不许编造**：未命中且模型不可用时返回 `kb_source="NONE"`、`answer="这个问题需要转人工确认"`，`code` 仍为 0。
4. **隐私拦截**：`question` 命中电话、工号、密码、身份证、住址等词表时，直接返回转人工话术，不进入模型；不得输出任何具体号码或个人信息（指导书 TC13）。

### 4.6 改判回流 `POST /api/nlp/feedback`

**请求**

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| ticket_id | string | 是 | 工单号，如 `TK20261120-0001` |
| text | string | 是 | 原描述，4—50 字 |
| original_urgency | string | 是 | 系统原判，`HIGH/MEDIUM/LOW` |
| corrected_urgency | string | 是 | 人工改判值，必须在枚举内 |
| operator_id | int | 是 | 操作人 ID |
| reason | string | 否 | 改判原因，≤100 字 |

**响应**：`{"accepted": true, "sample_id": "S20261120001", "total": 37}`

- 样本落盘至 `corpus/feedback.jsonl`，不参与当前在线判定。
- 按 `(ticket_id, text)` 去重，重复提交返回 `accepted=false` 与原 `sample_id`。
- 不修改 `nlp_result` 已有记录；改判留痕由工单服务写 `operation_log`（概要设计 8.4 节口径）。

### 4.7 运行指标 `GET /api/nlp/metrics`

```json
{
  "code": 0, "errCode": "SUCCESS", "message": "ok",
  "data": {
    "request_total": 128,
    "p95_ms": 46,
    "degrade_rate": 0.016,
    "llm_call_rate": 0.21,
    "rule_hit_rate": 0.79,
    "updated_at": "2026-11-20T10:05:00+08:00"
  },
  "requestId": "req-6e7f"
}
```

| 指标 | 口径 | 参考阈值 |
| --- | --- | --- |
| p95_ms | 近 1000 次判定耗时 P95 | ≤ 800 ms（含模型路径） |
| degrade_rate | `source=FALLBACK` 占比 | < 2% |
| llm_call_rate | `source=MODEL` 占比 | < 25% |
| rule_hit_rate | `source=RULE` 占比 | > 75% |

- 进程内统计，服务重启清零，不做持久化（与 CV 的 `metrics.py` 口径一致）。
- 阈值仅为建议值，试运行两周后按实测基线校准。

---

## 5 落库映射（`nlp_result`）

投标方（工单服务）按下表写入，NLP 服务不直连数据库（概要设计 2.1 单一写入口）。

| 表字段 | 来源 | 说明 |
| --- | --- | --- |
| ticket_id | 建单结果 | 关联工单 |
| intent | `data.intent` | I01—I05 / UNKNOWN |
| urgency | `data.urgency` | 最终采信值 |
| keywords | `data.keywords` | JSON 数组字符串 |
| basis | `data.basis` | JSON 字符串，保留规则与依据 |
| source | `data.source` | RULE / MODEL / FALLBACK |
| rule_version | `data.basis.keyword_version` 或 `/meta` | 判据版本 |
| cost_ms | `data.cost_ms` | 耗时 |
| degraded | `source=FALLBACK` 时为 1 | 降级标记 |
| create_time | 服务端时间 | 默认当前时间 |

---

## 6 与 CV 服务的差异（后端联调必读）

| 项 | CV 服务（8001） | NLP 服务（8002） |
| --- | --- | --- |
| 入参编码 | `multipart/form-data`，字段名 `file` | `application/json` |
| 参数校验 | 不做，文件合法性由自身判 1002 | **做**，文本长度与枚举非法返回 1001 |
| 主链超时 | 3 秒 | 3 秒（同一策略，均不重试） |
| FAQ 类接口 | 无 | 有，独立 8—10 秒超时 |
| 结果是否可兜底 | 无结果即降级，不返回类别 | **返回兜底档位**，`data` 不为 null |
| 主要字段 | `label` / `label_zh` / `category_major` / `confidence` | `urgency` / `urgency_zh` / `intent` / `source` |
| 健康检查 | `/api/cv/health` | `/api/nlp/health` |

---

## 7 联调自检清单

1. 响应体五个字段齐全，`requestId` 与响应头同值。
2. `text` 为 `""` 或 `"坏了"` 时返回 `code=1001`（指导书 6.5 第 6、7 条）。
3. `text="整栋楼都断网了"` 返回 `urgency=HIGH`（指导书 6.5 第 2 条）。
4. 断网或删除密钥后调用 4.3，HTTP 仍 200、`code=2001`、`data.urgency` 有值。
5. 停掉后端 FAQ 接口，服务仍能启动，`kb_source=LOCAL`、FAQ 仍可作答。
6. `/docs` 可打开，7 个接口均在列。

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8002/api/nlp/health
Invoke-RestMethod -Uri http://127.0.0.1:8002/api/nlp/urgency -Method Post `
  -ContentType 'application/json; charset=utf-8' `
  -Body '{"text":"整组电脑连不上共享盘，马上要开会用","affectedScope":"TEAM"}'
```

---

## 8 变更记录

| 版本 | 日期 | 变更内容 | 变更人 | 影响方 |
| --- | --- | --- | --- | --- |
| v1.0 | 2026-11-20 | 首版冻结：7 个接口、4 个错误码、5 组枚举、落库映射 | 周晨威 | 工单服务、前端、CV 组 |
| v1.1 | 2026-11-24 | 修订枚举口径：I03 由“环境设施”改为“环境与配套”，收窄为供电、线缆、工位、机柜、UPS；I01—I03 处理部门名按需求规格 3.4 对齐；字段名与编码未变 | 周晨威 | 工单服务、前端 |
| v1.2 | 2026-11-24 | 判定规则表补 `R-RESOLVED`（已恢复直接置低并压过范围）与 `R-DEFER`（明确可等置低但压不过强信号与范围）；范围升档补 `MULTI`，与需求 P1-R03“多人受影响即判高”对齐；示例中的词表版本改为 v1.2 | 周晨威 | 工单服务、前端 |
| v1.3 | 2026-11-24 | 词表升 v1.3：补安全类、积压类、可等待类同义词，共享盘与邮件类归 I02；新增意图侧越界词表与规则 `R-OOS`（命中直接 `UNKNOWN`），在 4.4 明确意图判定顺序；示例中的词表版本改为 v1.3 | 周晨威 | 工单服务、前端 |
| v1.4 | 2026-11-24 | FAQ 收缩为本期仅兜底：不建知识库、不调模型，统一返回 `hit=false`、`kb_source=NONE`、转人工；接口字段、路径与错误码未变 | 周晨威 | 工单服务、前端 |

变更规则：字段名与枚举变更须通知工单服务与前端并在本表登记；新增接口不受此限。
