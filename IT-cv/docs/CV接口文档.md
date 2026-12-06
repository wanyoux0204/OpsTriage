# CV 服务接口文档

| 项目 | 内容 |
| --- | --- |
| 服务名称 | CV Service · 屏幕故障图像分类 |
| 所属系统 | IT 运维支持工单智能处理系统（能力服务层） |
| 版本 | v1.1.0（新增指标与回流接口，模型仍为 v1.0.0） |
| 端口 | 8001 |
| 基础地址 | 本机 `http://127.0.0.1:8001`，容器内 `http://cv-service:8001` |
| 字符集 | UTF-8 |
| 文档依据 | 《系统概要设计说明书》5.2 / 5.3 / 5.4；《人工智能综合项目实训指导书》5.6 |

---

## 1. 通用约定

### 1.1 请求

- 除健康检查外，接口均为 `POST`，编码为 `multipart/form-data`。
- 单次只接收**一张**图片，字段名固定为 `file`（与 Java 后端 `MultipartFile img` 对应）。
- 格式仅 `image/jpeg`、`image/png`；大小 ≤ 5 MB；服务端按文件头判断真实类型，不信任前端声明的 Content-Type。
- 可通过请求头 `X-Request-Id` 传入追踪号；不传则服务端生成 `req-xxxxxxxx`。

### 1.2 响应

统一响应体（与工单服务保持同一结构）：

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
| errCode | string | 语义标识，与错误码表一一对应 |
| message | string | 面向用户的说明，可直接提示 |
| data | object \| null | 业务数据，失败时为 null |
| requestId | string | 请求追踪号，同时回写到响应头 `X-Request-Id` |

> 设计取舍：文件类错误同时返回 **HTTP 400** 与 **业务码 1002**。HTTP 状态码便于只 curl 看结果的验收场景，响应体内的 code/errCode 供前端统一处理，两者不冲突。

### 1.3 错误码

| code | errCode | 触发条件 | 前端/后端动作 |
| --- | --- | --- | --- |
| 0 | SUCCESS | 成功 | 正常渲染 |
| 1002 | FILE_INVALID | 非 jpg/png、空文件、超过 5MB、图片损坏无法解码 | 提示"仅支持 jpg/png，且不超过 5MB"，停在提交页 |
| 2001 | AI_UNAVAILABLE | 模型未加载、推理异常 | 提示"识别服务暂时不可用，请手动选择类别"，进入降级分支 D |
| 5001 | INTERNAL_ERROR | 未捕获异常 | 提示稍后重试，凭 requestId 查日志 |

> 1001 PARAM_INVALID 由调用方（工单服务）在参数校验阶段拦截，CV 服务只接收已通过校验的文件，因此本服务不产生 1001。

---

## 2. 接口清单

| 接口 | 方法 | 路径 | 用途 |
| --- | --- | --- | --- |
| 健康检查 | GET | `/api/cv/health` | 探针与运维监控，判断模型是否就绪 |
| 图像识别 | POST | `/api/cv/predict` | 上传截图，返回细标签、大类、置信度、Top-3 |
| 模型元信息 | GET | `/api/cv/model` | 返回类别表、阈值、验证集指标，供联调与答辩展示 |
| 运行指标 | GET | `/api/cv/metrics` | 概要设计 3.3 的四项指标：P95、降级率、低置信占比、改选率 |
| 样本回流 | POST | `/api/cv/feedback` | 回传人工修正样本，进入样本池供按周再训练 |
| 在线文档 | GET | `/docs` | Swagger UI，可直接页面上传测试 |

---

## 3. 健康检查 `GET /api/cv/health`

**响应（模型就绪）**

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "status": "up",
    "model_version": "v1.0.0",
    "provider": "CPUExecutionProvider",
    "input_name": "input",
    "input_shape": ["batch", 3, 224, 224],
    "threshold": 0.6,
    "labels": ["SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER", "DISK", "ACCOUNT", "HARDWARE", "OTHER"]
  },
  "requestId": "req-1a2b3c4d"
}
```

**响应（模型未加载）**：HTTP 仍为 200，`code=2001`，`data.status="down"`。这样容器探针不会因为模型文件缺失而把整个服务判为不可用，运维可以按 `status` 精确区分"进程挂了"与"模型没加载"。

---

## 4. 图像识别 `POST /api/cv/predict`

### 4.1 请求参数

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| file | form-data | file | 是 | 单张 jpg/png，≤5MB。字段名必须是 `file` |
| X-Request-Id | header | string | 否 | 链路追踪号，缺省自动生成 |

### 4.2 响应字段

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| label | string | Top-1 细标签，8 个常量之一 |
| label_zh | string | 细标签中文名 |
| category_major | string | 大类：DEVICE / NETWORK / ENVIRONMENT / OTHER，用于分派 |
| category_major_zh | string | 大类中文名 |
| confidence | float | 置信度，取 Top-1 概率，保留 4 位 |
| threshold | float | 当前采信阈值，默认 0.60 |
| need_confirm | bool | 是否"建议人工确认"，等价于 `confidence < threshold` |
| review_status | string | NONE / LOW_CONFIDENCE，直接写入 `cv_result.review_status` |
| decision | string | AUTO_ACCEPT / WAIT_CONFIRM / NON_FAULT / DEGRADED，对应概要设计表 4 的 A/B/C/D 四个分支 |
| is_nonfault | bool | 是否无关或非故障截图，为 true 时不计入识别准确率 |
| suggest_dept | string | 建议分派部门（设备科/信息中心/后勤保障部/综合办公室），仅提示，最终由工单服务按规则落库 |
| top3 | array | Top-3 候选，每项含 `label`、`label_zh`、`category_major`、`prob`；三项概率之和约为 1 |
| model_version | string | 模型版本，写入 `cv_result.model_version` |
| cost_ms | int | 本次纯推理耗时（毫秒） |
| image_width / image_height | int | 原图像素尺寸，用于排查"为什么识别错" |

### 4.3 成功示例

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "label": "NETWORK",
    "label_zh": "网络故障",
    "category_major": "NETWORK",
    "category_major_zh": "网络故障",
    "confidence": 0.9875,
    "threshold": 0.6,
    "need_confirm": false,
    "review_status": "NONE",
    "decision": "AUTO_ACCEPT",
    "is_nonfault": false,
    "suggest_dept": "信息中心",
    "top3": [
      {"label": "NETWORK", "label_zh": "网络故障", "category_major": "NETWORK", "prob": 0.9875},
      {"label": "ACCOUNT", "label_zh": "账号异常", "category_major": "OTHER", "prob": 0.0096},
      {"label": "SYSTEM_CRASH", "label_zh": "系统崩溃", "category_major": "DEVICE", "prob": 0.0023}
    ],
    "model_version": "v1.0.0",
    "cost_ms": 78,
    "image_width": 1280,
    "image_height": 800
  },
  "requestId": "req-8c31a2f0"
}
```

### 4.4 失败示例

**非图片文件**

```json
{
  "code": 1002,
  "errCode": "FILE_INVALID",
  "message": "仅支持 jpg/png 格式",
  "data": null,
  "requestId": "req-77bd01aa"
}
```

**模型不可用（降级触发）**

```json
{
  "code": 2001,
  "errCode": "AI_UNAVAILABLE",
  "message": "识别服务暂时不可用，请手动选择类别",
  "data": null,
  "requestId": "req-5f10c9ee"
}
```

### 4.5 调用示例

**PowerShell（Windows，推荐）**：本机未安装 `curl.exe`，用 `Invoke-RestMethod`。

```powershell
$f = Get-Item "dataset\raw\NETWORK\network_0001.jpg"
Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/cv/predict" -Method Post -Form @{ file = $f } |
    ConvertTo-Json -Depth 6
```

**cmd / Git Bash（装了 curl 时）**

```bat
curl -X POST http://127.0.0.1:8001/api/cv/predict -F "file=@dataset\raw\NETWORK\network_0001.jpg"
```

**bash / macOS**

```bash
curl -X POST http://127.0.0.1:8001/api/cv/predict \
  -F "file=@dataset/raw/NETWORK/network_0001.jpg"
```

**Postman**：新建 POST 请求 → Body 选 form-data → key 填 `file`、类型选 File → 选择图片。

**Swagger**：浏览器打开 `http://127.0.0.1:8001/docs`，展开 `POST /api/cv/predict`，点 Try it out 上传。

**Python**

```python
import requests

with open("dataset/raw/NETWORK/network_0001.jpg", "rb") as f:
    r = requests.post("http://127.0.0.1:8001/api/cv/predict", files={"file": f}, timeout=10)
print(r.json()["data"]["label"], r.json()["data"]["confidence"])
```

---

## 5. 模型元信息 `GET /api/cv/model`

返回当前部署的模型口径，供前端联调时校验类别顺序、供答辩展示验证集指标。

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "model_version": "v1.0.0",
    "labels": ["SYSTEM_CRASH", "APP_ERROR", "NETWORK", "PRINTER", "DISK", "ACCOUNT", "HARDWARE", "OTHER"],
    "label_zh": {"SYSTEM_CRASH": "系统崩溃", "APP_ERROR": "应用报错", "NETWORK": "网络故障",
                 "PRINTER": "打印故障", "DISK": "磁盘故障", "ACCOUNT": "账号异常",
                 "HARDWARE": "硬件故障", "OTHER": "其他/非故障"},
    "label_to_major": {"SYSTEM_CRASH": "DEVICE", "APP_ERROR": "DEVICE", "NETWORK": "NETWORK",
                       "PRINTER": "DEVICE", "DISK": "DEVICE", "ACCOUNT": "OTHER",
                       "HARDWARE": "DEVICE", "OTHER": "OTHER"},
    "threshold": 0.6,
    "metrics": {"val_accuracy": 1.0, "p95_latency_ms": 7, "train_size": 576, "val_size": 144},
    "trained_at": "2026-11-19T11:55:45",
    "provider": "CPUExecutionProvider",
    "input_shape": ["batch", 3, 224, 224]
  },
  "requestId": "req-2c9d41b7"
}
```

> `metrics.val_accuracy` 是**合成演示数据集**上的验证集准确率，`p95_latency_ms` 是训练脚本内全核实测的纯推理耗时。服务端默认只给 2 个推理线程（`INTRA_OP_THREADS=2`），接口实测见第 8 节。上线前应按《数据说明》用真实截图重训，再刷新这两个数值。

---

## 6. 运行指标 `GET /api/cv/metrics`

概要设计 3.3 要求按日采集四项指标。本接口返回进程内最近 1000 次预测的聚合结果，
窗口长度可用 `METRICS_WINDOW` 调整；服务重启后清零，长期留存由调用方/监控采集。

**响应**

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "window_size": 1000,
    "requests": 50,
    "success": 50,
    "failed": 0,
    "success_rate": 1.0,
    "latency_ms": {"avg": 110.8, "p50": 108.0, "p95": 121.0, "max": 146.0},
    "degrade_rate": 0.0,
    "low_confidence_rate": 0.02,
    "nonfault_rate": 0.04,
    "avg_confidence": 0.93,
    "feedback_total": 6,
    "feedback_corrected": 2,
    "manual_correct_rate": 0.3333,
    "corrected_labels": {"PRINTER": 1, "DISK": 1},
    "by_label": {"NETWORK": 20, "PRINTER": 15, "OTHER": 15},
    "targets": {"p95_latency_ms": 800, "degrade_rate": 0.02,
                "low_confidence_rate": 0.15, "manual_correct_rate": 0.08}
  },
  "requestId": "req-4f2a91c0"
}
```

| 字段 | 口径 |
| --- | --- |
| latency_ms | **纯推理**耗时（不含网络与上传），avg/p50/p95/max |
| degrade_rate | 返回 2001 的请求占比，对应分支 D；文件不合法的 1002 不计入分子 |
| low_confidence_rate | 成功预测中 `need_confirm=true` 的占比，对应分支 B |
| manual_correct_rate | 反馈样本中用户改选类别的比例；未收到反馈时为 `null` |
| feedback_samples | 样本池磁盘上的图片总数，与窗口无关 |

`targets` 是设计验收线，可直接与实测值对比；任一指标连续两日越界即触发告警。

---

## 7. 样本回流 `POST /api/cv/feedback`

把"识别错、被人工改选"的图片回传，进入 `dataset/feedback/` 样本池。服务会先用当前
模型跑一次，把原判定一并写入索引，便于统计混淆方向与改选率（概要设计 3.3）。

### 7.1 请求参数

| 参数 | 位置 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- | --- |
| file | form-data | file | 是 | 单张 jpg/png，≤5MB |
| corrected_label | form-data | string | 是 | 人工确认后的细标签，8 个常量之一 |
| note | form-data | string | 否 | 修正说明，≤200 字 |
| ticketNo | form-data | string | 否 | 关联工单号，便于回溯 |

### 7.2 响应

```json
{
  "code": 0,
  "errCode": "SUCCESS",
  "message": "ok",
  "data": {
    "sampleId": "fb20261119153012a3f1",
    "correctedLabel": "PRINTER",
    "savedPath": "dataset/feedback/PRINTER/printer_fb20261119153012a3f1.jpg",
    "indexFile": "dataset/feedback/feedback_index.csv",
    "original": {"label": "DISK", "confidence": 0.712},
    "createTime": "2026-11-19T15:30:12"
  },
  "requestId": "req-b71c02de"
}
```

失败：文件不合法返回 1002；`corrected_label` 不在 8 类内返回 1001，且不会写入任何文件。

### 7.3 落盘与再训练

```
dataset/feedback/
├── <修正后类别>/<类别小写>_fb_<sampleId>.jpg
└── feedback_index.csv     # sample_id,file,corrected_label,top1_label,confidence,note,ticket_no,create_time
```

按周执行回流（命令见 README）：`python tools/merge_feedback.py --dry-run` 预演 →
去掉 `--dry-run` 导入 → `prepare_images.py` → `split_dataset.py` → `build_label_index.py`
→ `train.py --epochs 10 --no-cache`。导入按 MD5 去重，重复样本不会重复训练。

---

## 8. 类别口径与分派映射

| 细标签 | 中文 | 大类 | 大类中文 | 分派部门 |
| --- | --- | --- | --- | --- |
| SYSTEM_CRASH | 系统崩溃 | DEVICE | 设备故障 | 设备科 |
| APP_ERROR | 应用报错 | DEVICE | 设备故障 | 设备科 |
| NETWORK | 网络故障 | NETWORK | 网络故障 | 信息中心 |
| PRINTER | 打印故障 | DEVICE | 设备故障 | 设备科 |
| DISK | 磁盘故障 | DEVICE | 设备故障 | 设备科 |
| ACCOUNT | 账号异常 | OTHER | 其他 | 综合办公室 |
| HARDWARE | 硬件故障 | DEVICE | 设备故障 | 设备科 |
| OTHER | 其他/非故障 | OTHER | 其他 | 综合办公室 |

说明：`ENVIRONMENT`（环境设施）无法从屏幕截图判别，模型不输出该大类，由报修人手选或描述补充；工单表 `category_major` 的取值域仍保留四类。

---

## 9. 调用时序与降级约定

```
前端上传截图
   → 工单服务 POST /api/cv/predict（超时 3s，不重试）
       ├─ 200 + code=0            → 按返回的 decision 呈现结果
       ├─ code=2001 / 超时 / 非 2xx → 分支 D：跳过识别，强制手选类别，写 operation_log
       └─ HTTP 400 + code=1002    → 停在提交页，提示格式或大小不合法
   → 报修人确认/改选类别
   → POST /api/ticket/create（只按已确认类别建单，不再二次判定）
```

- 服务端只负责"给出候选 + 置信度 + 判定出口"，**采信与否由报修人决定**（概要设计 1.3 第 2 条）。
- 熔断逻辑放在调用方（工单服务）的编排层：1 分钟内降级 10 次或占比 >50% 时进入 60 秒窗口，窗口内直接走分支 D。

---

## 10. 非功能指标

| 指标 | 设计值 | 实测结果 |
| --- | --- | --- |
| 单张推理耗时 | ≤ 800 ms（GPU） | 纯推理平均 **110.8 ms**（CPU、2 线程、本机实测） |
| 端到端耗时 | — | 平均 **163.3 ms**，P50 116.1 ms，P90 122.3 ms，P95 **148.5 ms**，最大 2426.5 ms（一次系统调度毛刺，其余均 ≤150ms） |
| 串行成功率 | 100% | 50/50 成功，错误率 0 |
| 单张上传大小 | ≤ 5 MB | 服务端校验，超限 1002 |
| 可用性 | 识别服务故障不影响报修入口 | 停服务后前端走分支 D |
| 追踪 | 每次请求有 requestId，日志可串联 | 响应头 `X-Request-Id` |

复现方式：启动服务后执行 `python tools/benchmark.py --n 50`，结果写入 `docs/benchmark_result.json`。并发能力（10 QPS 无错误）需 4 核 8 GB 环境配合 JMeter 压测，未在开发机验证，答辩时按"设计值"说明。

---

## 11. 变更记录

| 日期 | 版本 | 变更 |
| --- | --- | --- |
| 2026-11-19 | v1.0.0 | 由占位模型改造为 ResNet18 微调模型；补齐统一响应、大类映射、采信判定、健康检查与元信息接口 |
| 2026-11-19 | v1.1.0 | 新增 `GET /api/cv/metrics`（四项运行指标）与 `POST /api/cv/feedback`（人工修正样本回流）；接口文档同步更新非功能指标实测值 |
