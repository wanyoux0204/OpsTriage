# Apifox 接入说明（IT 运维工单智能处理系统）

后端地址：`http://localhost:8080`；测试账号口令统一 `123456`。

## 一、为什么其它接口都返回 4001

登录接口不校验令牌，所以它能成功；其余接口都要求 `Authorization: Bearer <token>`。
导入 OpenAPI 时只带进了 `bearerAuth` 这个声明，没有带具体值，实际发出去的是空的
`Bearer`，服务端查不到用户就返回 `4001 / 未登录或登录已过期`。

令牌保存在服务端内存里，**后端每重启一次，之前所有 token 立即失效**，必须重新登录。

## 二、三步配好（一次配置，长期可用）

1. **建环境变量**
   右上角环境选择 `本地` → 管理环境 → 新增变量 `token`，值留空（也可加 `baseUrl = http://localhost:8080`）。

2. **登录后自动写 token**
   打开「登录」接口 → `后置操作` → 添加「提取变量」：
   - 变量名：`token`
   - 来源：响应 JSON
   - 表达式：`$.data.token`

3. **给接口挂上令牌**
   在左侧目录 `IT 运维支持工单智能处理系统 API → 接口` 上右键 → 目录设置 → `Auth` →
   类型 `Bearer Token` → Token 填 `{{token}}`，并选择「应用到子级」。
   目录级设置会继承给下面所有接口，不用逐个改。

配好后固定顺序：**先跑「登录」，再跑其它接口**。

## 三、关掉碍眼的“校验响应”

打开项目 `设置 → 功能设置 → 响应校验设置`，把响应校验关掉。
那些“HTTP 状态码应当是 200”“该响应不应该有 Body”只是 Apifox 拿 OpenAPI 声明比对
出来的差异，不是接口失败。规范文件已经补上 200/401/403 三种响应，重新导入后也不会再报。

## 四、角色与接口对应

| 登录账号 | 角色 | 可用的写接口 |
|---|---|---|
| admin | ADMIN | 分派与改派、配置维护、操作日志、用户与权限；其余接口也可读 |
| liwei | HANDLER | 状态流转（受理/退回）、提交处理结果；只能看分派给自己的单 |
| zhouchenwei | REPORTER | 创建工单、上传附件、评价、撤销；只能看本人提交的单 |

测其它角色时，把「登录」请求体的 `username` 换成对应账号，重跑一次登录即可（token 会自动刷新）。

## 五、建议的跑通顺序

1. 登录（admin）→ 2. 工单列表 → 3. 工单详情（`TK20261120-0002`）→ 4. 上传附件 →
5. 创建工单 → 6. 配置维护 → 7. 操作日志 →
8. 登录（liwei）→ 9. 状态流转（from=ASSIGNED, to=PROCESSING）→ 10. 提交处理结果 →
11. 登录（zhouchenwei）→ 12. 评价。

注意：详情/流转/结果/评价里的 `{id}` 填工单号（如 `TK20261120-0002`），不是自增主键；
已被评价（RATED）的工单再流转会返回 `3001`，这是预期的。

## 六、CV 预测与 NLP 紧急度（Python 服务，独立端口）

这两个不属于 Java 工单服务，是概要设计 5.2 里列出的能力服务接口，Java 侧在建单时内部调用：

| 接口 | 地址 | 入参 | 返回 |
|---|---|---|---|
| CV 预测 | `POST http://localhost:8001/api/cv/predict` | `multipart: file`（jpg/png，≤5MB） | `label、label_zh、confidence、top3[]、model_version、cost_ms、is_nonfault` |
| NLP 紧急度 | `POST http://localhost:8002/api/nlp/urgency` | JSON：`text`、`affectedScope` | `urgency、keywords[]、basis` |

规范里给这两条写了 operation 级 `servers`（本机 8001/8002）。导入 Apifox 后如果它没按 operation 级地址走，
就把这两个接口的地址手动改成上面两个 Base URL；它们不需要 Bearer 令牌。

注意本地这两个服务没起时，创建工单会走降级：`cv.degraded=1`、`urgencyDetail.source=DEFAULT`，
这是设计里的 D 分支，不算接口故障。要真正跑通识别链路，先起 Python 服务，或让后端指向你们部署的地址
（`application.yaml` 的 `cv.base-url` / `nlp.base-url`）。

## 七、前端联调补充的三条只读接口

`it-ticket-openapi.json` 里已补上，均需 Bearer 令牌（仅管理员）：

| 接口 | 用途 | 关键返回 |
|---|---|---|
| `GET /api/config` | 后台配置页表格 | 数组：`key、value、effectiveScope、modifierId、updatedAt` |
| `GET /api/user?role=HANDLER&status=ACTIVE` | 用户管理页、详情页改派下拉 | `{records[], total}`，record 含 `userId、account、realName、employeeNo、dept、role、status` |
| `GET /api/file/raw?objectKey=` | 详情页附件预览（历史附件按 objectKey 取） | 二进制；浏览器图片控件带不了 Authorization 头时可加 `&token=<登录令牌>` |

改派下拉必须传数字 `handlerId`（即 `userId`），传姓名会返回 `1001`。

补充：`POST /api/user` 已补实现（仅管理员），入参 `account/realName/employeeNo/dept/role/status`，
`password` 不传默认 `123456`（BCrypt 入库）；账号重复返回 `1001 账号已存在`。

## 八、真实 CV / NLP 服务（替代本地模拟）

此前联调用的是 `mock_ai.py`：它不读图片，按 `mock_mode.txt` 固定返回 `PRINTER 0.95`，所以任何截图都显示“打印机故障”。现已切到桌面上的正式交付包：

| 服务 | 目录 | 启动方式 | 健康检查 |
|---|---|---|---|
| CV 识别（ONNX v1.0.0，8 类） | `C:\Users\27624\OneDrive\Desktop\CV服务_交付包_v1.1.0` | 双击 `启动.bat`，或 `.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001` | `GET http://127.0.0.1:8001/api/cv/health` |
| NLP 紧急度 | `C:\Users\27624\OneDrive\Desktop\NLP服务V1.0_免安装版` | 双击 `启动NLP服务.bat`（需先设 `PYTHONHOME=包\runtime`） | `GET http://127.0.0.1:8002/api/nlp/health` |

后端 `application.yaml` 默认 `AI_CV_URL=http://127.0.0.1:8001`、`AI_NLP_URL=http://127.0.0.1:8002`，不用改代码。
两服务没起时建单会降级（`cv.degraded=1`、`urgencyDetail.source=DEFAULT`），不会阻断提交。
