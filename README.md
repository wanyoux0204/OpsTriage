# IT 运维支持工单智能处理系统

把"打电话、群里喊一声"的报修，改成"**一张故障截图 + 一段 50 字描述**"：系统自动识别故障类别、判定紧急度、分派到对应部门，处理过程全程留痕，最终由报修人评价归档。

---

## 一、项目概况

### 1. 为什么做这个

单位内部的 IT 报修长期靠口头转述，带来三个问题：

- **信息不完整**：报错弹窗、停止代码、断网提示在转述中丢失，受理人要反复追问
- **优先级不明**：多人同时报修时没有统一依据，无法决定先处理谁
- **过程不可追溯**：没有统一编号，处理过程与责任边界都没有记录

本系统用图像分类解决"故障是什么"，用文本分析解决"有多急"，用状态机解决"谁在什么时候做了什么"。

### 2. 系统组成

运行起来是三个服务，**日常只用一个入口**：双击项目根目录的 `启动.bat`，它负责检测环境并按 CV → NLP → 主服务的顺序全部拉起；三个服务也能各自单独启动，用于调试，见第二部分。主服务是唯一入口：

| 服务 | 端口 | 技术栈 | 职责 |
| --- | --- | --- | --- |
| 主服务 `IT-backend` | 8080 | Spring Boot 4 + MyBatis-Plus + MySQL 8 | 工单全流程、用户与权限、配置、日志、附件；前端页面也由它一起提供 |
| CV 识别服务 `IT-cv` | 8001 | FastAPI + ONNX Runtime（ResNet18） | 截图 → 8 个细标签之一 + 置信度 + Top-3 候选 |
| NLP 判定服务 `IT-nlp` | 8002 | FastAPI + 规则词表 + DeepSeek | 描述文本 → 紧急度（低/中/高）+ 意图 + 判定依据 |

主服务通过 `/api/cv/**`、`/api/nlp/**` 把请求原样转发给两个能力服务，所以浏览器只需要访问 8080 一个端口。

**两个能力服务都是可选的**：任意一个不可用，建单流程照常走完，只是对应环节标记为"降级"，由报修人手动选择类别、紧急度按中档兜底。一键启动会把三个都带上，不用自己判断该开哪个。

### 3. 一次报修怎么走

1. 报修人上传故障截图、填写不超过 50 字的描述
2. CV 服务给出类别与置信度；置信度低于 0.6 时提示"建议人工确认"，报修人可以改选
3. NLP 服务结合描述和受影响范围判定紧急度，据此生成 SLA 截止时间（高 60 分钟 / 中 4 小时 / 低 24 小时）
4. 按类别自动分派：设备类→桌面运维组、网络类→网络组、环境类→后勤支持、其他→值班网管队列；具体分给该部门当前在办工单最少的处理人，部门没人就进待受理池
5. 处理人受理 → 处理 → 提交结果（可附最多 3 张完工照片）→ 报修人评价；每一步都写入操作日志，在详情页汇总成流转时间线

### 4. 三类角色

| 角色 | 能做什么 |
| --- | --- |
| 报修人 REPORTER | 提交报修、查看本人工单、受理前撤销、完成后评价 |
| 处理人 HANDLER | 受理分派给本人或本组的工单、退回报修人（最多 2 次）、提交处理结果 |
| 管理员 ADMIN | 查看全部工单、改派、关闭工单、维护阈值与分派规则、查日志、管账号 |

### 5. 目录结构

- **`启动.bat`** — 一键入口：检测环境、缺什么装什么、拉起三个服务
- **`停止.bat`** — 停掉 8001 / 8002 / 8080 三个服务进程
- **`scripts/`** — `start.ps1`（启动与自检）、`stop.ps1`（停止）、`seed_demo_data.py`（造演示工单）
- **`tests/`** — `smoke_api.py`（接口冒烟与全链路自检）、`README.md`（四层测试怎么跑）
- **`logs/`** — 三个服务的运行日志，运行时生成
- **`IT-backend/`** — 主服务，后端与内嵌前端
  - `src/main/java/com/itops/ticket/` — controller / service / mapper / entity
  - `frontend/` — Vue 3 源码，构建产物写入 `src/main/resources/static/`
  - `src/main/resources/static/` — 前端构建产物，随 jar 一起打包
  - `sql/it_ticket.sql` — 建库建表与初始数据
  - `uploads/` — 附件目录，运行后生成
  - `pom.xml` — 打包时自动执行前端构建
- **`IT-cv/`** — 截图识别服务
  - `app/` — 路由、预处理、模型加载、指标
  - `models/` — `screen_fault.onnx` 与模型元信息（模型体积较大，不随仓库分发，随本地交付包提供）
  - `dataset/` — 训练/验证图片与标注清单
  - `train.py` / `export_onnx.py` — 训练与导出脚本
  - `启动.bat` — 单独启动本服务（正常用根目录一键启动即可）
- **`IT-nlp/`** — 紧急度判定服务
  - `app/` — 七个接口、规则内核、Prompt、指标
  - `corpus/` — 语料与评测集
  - `runtime/` — 内置 Python，无需另装环境
  - `启动NLP服务.bat` — 单独启动本服务
- **`IT-web/`** — 前端迁移前的独立版本，旧备份，已在 `.gitignore` 里排除、不入库，本地确认不需要可直接删除
- **`README.md`** — 本文件，项目唯一的说明与使用文档

---

## 二、使用方法

### 1. 环境要求

| 依赖 | 版本 | 说明 |
| --- | --- | --- |
| JDK | 17 及以上 | 主服务运行 / 构建 |
| Node.js | ^20.19.0 或 >=22.12.0 | 构建主服务时需要（前端产物不随仓库分发，由打包过程生成）；只跑已打好的 jar 则不需要 |
| MySQL | 8.0 | 主服务数据库 |
| Python | 3.10 及以上 | CV 服务用，脚本按 3.12 建虚拟环境 |
| 浏览器 | Chrome / Edge 新版 | 系统界面 |

NLP 服务自带 `runtime/` 内置解释器，**不需要**另外装 Python 或 conda；NLP 免安装包与 CV 启动脚本都只支持 **Windows 64 位**。CV 也可以用 Docker 启动，见 6.3。

上表除 Node 外，其余在双击 `启动.bat` 时都会自动检测：缺 Python 会提示装，缺 CV 依赖会自动装，MySQL 没开会自动拉起。

### 2. 一键启动

双击项目根目录的 **`启动.bat`** 就行，它按顺序把该做的都做了：

1. 检测 Java（需 17 及以上）
2. 检测 MySQL：没运行就尝试拉起本机 MySQL 服务；需要管理员权限时会自己申请（UAC 只弹这会一次，MySQL 已在跑则完全不弹）
3. 检测数据库账号：**首次运行让你填一次 MySQL 账号密码**，存进 `IT-backend\.env.local`（已被 `.gitignore` 排除，不会入库）。随后检查 `it_ticket` 库是否**真的初始化好了**——库不存在、表不齐、或表在但一个账号都没有，都会自动导入 `IT-backend\sql\it_ticket.sql`；建表脚本是幂等的（`CREATE TABLE IF NOT EXISTS` + `INSERT IGNORE`），重复执行不会覆盖已有数据
4. 检测 CV 运行环境：直接试跑一次依赖导入，`.venv` 缺失或来自别的机器（`No Python at ...`）就删掉重建并装 `requirements.txt` 里的 9 个包，走清华镜像，约 1–3 分钟，装好之后不再重复
5. 检测 NLP 内置运行时（`IT-nlp\runtime\python.exe`，免安装）
6. 检测主服务 jar：没有就用 Maven 现场构建（找到 Node.js 时连前端一起构建，产物写进 `src\main\resources\static`；没有 Node.js 时必须已有构建好的 static，否则直接提示装 Node.js）
7. 依次启动 CV(8001) → NLP(8002) → 主服务(8080)，每一步都等健康检查通过才继续
8. 打开浏览器 **http://localhost:8080**

成功的输出长这样：

```
==> 检测 Java 运行环境              [OK] Java 24
==> 检测 MySQL                     [OK] 3306 端口已监听
==> 检测数据库账号与 it_ticket 库    [OK] 数据库账号可用；it_ticket 库已存在
==> 检测 CV 服务运行环境            [OK] CV 依赖已就绪
==> 检测 NLP 服务运行环境           [OK] NLP 内置运行时可用
==> 启动 CV 识别服务（:8001）       [OK] 已就绪
==> 启动 NLP 判定服务（:8002）      [OK] 已就绪
==> 启动 主服务（:8080）            [OK] 已就绪
```

三个服务在后台运行，日志在 `logs\`（`cv.log` / `nlp.log` / `backend.log`），起不来会把日志尾部直接打在窗口里。关掉启动器窗口不影响服务；要停服务双击 **`停止.bat`**。

只想检查环境、不启动服务：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -CheckOnly
```

**数据库口令**：项目里写死的默认口令是 `password`。本机 MySQL 口令不一样也没关系，第一次运行按提示填一次即可，之后从 `.env.local` 读；要换账号，删掉 `IT-backend\.env.local` 再运行。

初始账号（建表脚本里的口令是占位值，主服务首次启动会统一初始化为 `123456`；若你已改过密码，以实际为准）：

| 账号 | 姓名 | 部门 | 角色 |
| --- | --- | --- | --- |
| zhouchenwei | 周晨威 | 财务部 | 报修人 |
| liwei | 李伟 | 网络组 | 处理人 |
| wangqiang | 王强 | 桌面运维组 | 处理人 |
| admin | 系统管理员 | IT 运维组 | 管理员 |

### 3. 手动启动（仅调试用）

日常不用看这一节，`启动.bat` 已经把下面三步做完了。只有在某个服务起不来、想单看它的报错时，才按 CV → NLP → 主服务的顺序分开起。

**① CV 识别服务（8001）**

```powershell
cd "D:\实训\IT保修工单系统\IT-cv"
.\启动.bat
```

首次运行会自动创建 `.venv` 并安装依赖；也可以手动启动：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8001
```

**② NLP 判定服务（8002）**

```powershell
cd "D:\实训\IT保修工单系统\IT-nlp"
.\启动NLP服务.bat
```

密钥配在 `.env`（`DEEPSEEK_API_KEY`）。**不配也能启动**：规则判不出的句子会按"中"兜底，只有极少数口语化描述会走不到模型。

**③ 主服务（8080）**

已经有打好的包，直接跑：

```powershell
cd "D:\实训\IT保修工单系统\IT-backend"
java -jar target\it-ticket-backend-0.0.1-SNAPSHOT.jar `
  "--spring.datasource.password=你的密码"
```

数据库地址、账号、口令都用 `--spring.datasource.xxx=...` 传最稳妥（口令为空时用环境变量 `DB_PASSWORD=""` 会被 PowerShell 直接删掉，Spring 会退回默认值 `password`）。改过代码要重新打包（`package` 会自动构建前端，机器上没 Node 时加 `-Dfrontend.skip=true` 只构建后端）：

```powershell
.\mvnw.cmd clean package -DskipTests
```

开发时想改前端即时生效，就前后端各起一个进程，浏览器访问 5173：

```powershell
# 窗口 1
.\mvnw.cmd spring-boot:run
# 窗口 2
cd frontend
npm install
npm run dev
```

### 4. 打开系统

浏览器访问 **http://localhost:8080**，用上表账号登录。页面右上角显示当前登录人与角色，切换账号前先点"退出"。

### 5. 日常操作

**报修人**

1. 进入"提交报修"，上传截图（jpg/png，≤5 MB，一次一张），填写描述（≤50 字）
2. 核对识别结果：类别不符可在"确认类别"下拉框改选；置信度低于阈值时页面会提示先确认
3. 点"提交报修"，弹窗显示工单号、状态和处理人
4. 在"工单列表"跟踪进度；处理完成可打 1–5 分评价；受理前可撤销

**处理人**

1. 列表里能看到"分派给本人的工单"和"本部门负责类别的待受理工单"
2. 待受理工单点"受理"即抢单成功（多人同时点只有一人成功，其他人会提示刷新）
3. 判断不属于本组职责，可"退回"并填写原因，退回最多 2 次，退回后回到共享池
4. 处理完提交处理结果，填写处理意见，可附最多 3 张完工照片

**管理员**

- 工单详情可改派处理人（改派后状态回到"已分派"，需被指派人重新受理）
- 待受理 / 已分派 / 处理中阶段可强制关闭，必须填写原因
- "后台配置"维护采信阈值、三档 SLA 时限、四大类的分派部门——**只对新工单生效**
- "操作日志"按操作人、对象类型、时间段查询；"用户与权限"管理账号与角色

### 6. 演示数据（可选）

刚初始化完的库里只有 1 张示例工单，列表页太空，讲不出状态流转。准备答辩或验收时跑一次：

```powershell
cd "D:\实训\IT保修工单系统"
py scripts\seed_demo_data.py
```

脚本做的事：

- 造 27 张工单，时间分布在 2026-11-20 ~ 2026-12-05，票号按当天日期顺排（`TK20261120-0001` 这种），不会和系统当天新建的单抢号
- 状态全覆盖：待受理 5、已分派 3、处理中 5、已完成 4、已评价 8、已撤销 3；类别覆盖设备 13、网络 8、其他 5、环境 2
- 配套数据同步写入：操作日志（提交 / 自动分派 / 受理 / 退回 / 完成 / 评价逐条对应）、分派记录、处理记录、评价（3~5 星）、CV 识别结果（含 1 张低置信度样例）、附件
- 附件图从 `IT-cv\dataset\raw\<类别>` 复制到 `IT-backend\uploads`，详情页能直接看到故障截图与完工照片（16 张现场图 + 12 张完成凭证）
- 其中 2 张工单带 1 次退回记录，6 种状态各有样本，16 张因超过 SLA 标为"已超时"，方便演示超时提醒
- 额外补 4 个演示账号（口令同为 `123456`）：`liuyang` 刘洋（行政部 / 报修人）、`chenjing` 陈静（市场部 / 报修人）、`zhaomin` 赵敏（后勤支持 / 处理人）、`sunbo` 孙博（值班网管队列 / 处理人），这样"环境""其他"两类也能走通自动分派

脚本可重复执行：每次先按票号删掉上次造的单及其日志、附件、评价，再重新插入，不会越跑越多。图片是复制进 `uploads` 的，重复执行会在该目录留下没被引用的旧文件，需要的话手动清理。

脚本只依赖 Python 标准库，数据库连接信息读 `IT-backend\.env.local`；`mysql.exe` 不在 `D:\MysQL\bin` 时用环境变量指定：

```powershell
$env:MYSQL_CLIENT = "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe"
py scripts\seed_demo_data.py
```

### 7. 验证与单独调试

**6.1 三个服务是否活着**

```powershell
curl.exe http://127.0.0.1:8001/api/cv/health
curl.exe http://127.0.0.1:8002/api/nlp/health
curl.exe http://127.0.0.1:8080/api/auth/login --json '{"username":"admin","password":"123456"}'
```

两个能力服务都带 Swagger 页面，可以直接上传图片、贴文本调试，不用经过主服务：`http://127.0.0.1:8001/docs`、`http://127.0.0.1:8002/docs`。

**6.2 单独调用 CV 识别**

浏览器打开 `http://127.0.0.1:8001/docs`，展开 `POST /api/cv/predict` → Try it out → 选一张 jpg/png（≤5 MB）→ Execute。或者命令行：

```powershell
cd "D:\实训\IT保修工单系统\IT-cv"
curl.exe -X POST "http://127.0.0.1:8001/api/cv/predict" -F "file=@dataset/raw/NETWORK/network_0001.jpg"
```

返回的 `data` 字段：

| 字段 | 含义 |
| --- | --- |
| `label` / `label_zh` | 细标签与中文名，如 `PRINTER` / 打印故障 |
| `category_major` | 四大类 DEVICE / NETWORK / OTHER |
| `confidence` | 置信度 0–1 |
| `decision` | `AUTO_ACCEPT` 可直接采信；`WAIT_CONFIRM` 需人工确认；`NON_FAULT` 非故障图 |
| `need_confirm` | 置信度低于阈值时为 true，页面应提示人工确认 |
| `top3` | 前三候选，供人工改选 |
| `cost_ms` | 本次推理耗时（毫秒） |

拿 `dataset/raw/NETWORK/network_0001.jpg` 自测，应返回 `NETWORK`、置信度约 0.8；传一个 pdf 或 txt 应返回 `code=1002`，提示格式不支持。

**6.3 用 Docker 启动 CV（不用装 Python）**

```powershell
cd "D:\实训\IT保修工单系统\IT-cv"
docker compose up -d --build
```

容器起来之后再双击根目录 `启动.bat`：它会发现 8001 已被占用且健康检查通过，直接跳过 CV，只起 NLP 和主服务。

完全离线的机器：在有 Docker 的机器上 `docker compose build` 后 `docker save -o cv-service.tar cv-service:latest`，拷过去 `docker load -i cv-service.tar`，再 `docker run -d -p 8001:8001 cv-service`。

**6.4 单独调用 NLP 判定**

```powershell
$body  = '{"text":"打印机卡纸了，急着打报销单","affectedScope":"SINGLE"}'
$bytes = [Text.Encoding]::UTF8.GetBytes($body)
Invoke-RestMethod "http://127.0.0.1:8002/api/nlp/urgency" -Method Post `
  -ContentType "application/json; charset=utf-8" -Body $bytes
```

返回 `urgency`（低/中/高）、`source`（`RULE` 规则 / `MODEL` 大模型 / `FALLBACK` 兜底）、`basis.reason`（判定依据）和 `keywords`。中文在 Windows PowerShell 5.1 里可能显示乱码，用 PowerShell 7 或直接看 Swagger 页面。

端口被占用时可以换端口，不传则默认 8002：

```powershell
.\启动NLP服务.bat 8010
```

这种换端口的玩法只适用于手动启动：主服务要跟着改 `$env:AI_NLP_URL = "http://127.0.0.1:8010"` 再启动，CV 同理（`uvicorn app.main:app --port 8009` 后设 `AI_CV_URL`）。一键启动里的端口是固定的，要改就改 `scripts\start.ps1` 顶部的 `$CvPort` / `$NlpPort` / `$AppPort`。

### 8. 停止

双击 **`停止.bat`**，它会找出 8001 / 8002 / 8080 上的本项目进程并结束（只停 python / java，不碰别的程序）。MySQL 服务不会被关，需要的话在「服务」里手动停。

手动停也行：

```powershell
netstat -ano | findstr :8080
taskkill /PID <进程号> /F
```

### 9. 常见问题

| 现象 | 原因与处理 |
| --- | --- |
| 提交报修提示"识别服务暂时不可用" | 8001 没启动。可以手动选类别后继续提交，不影响建单 |
| 详情页紧急度显示"自动判定不可用" | 8002 没启动，或 `.env` 里没配 DeepSeek 密钥；工单按"中"档建单 |
| NLP 窗口点一下就卡住、请求不返回 | Windows 控制台的"快速编辑模式"挂起了进程，按 `Esc` 解除，或在标题栏右键→属性里关掉该选项 |
| 改了前端页面没变化 | 单端口模式读的是 jar 里的构建产物，要重新 `npm run build` 或重新 `mvn package`。服务端已禁用静态资源缓存（`cache-control: no-store`），重新打包后刷新即可；若仍显示旧页面，多半是浏览器还停在旧标签页，新开一个标签访问 |
| 启动报数据库连接失败 | 口令不对或库没建。删掉 `IT-backend\.env.local` 重新运行 `启动.bat`，按提示重填账号口令，脚本会自动建库建表 |
| 库已建好但登录提示"账号或密码错误" | 说明库里没有内置账号（多为上次导入中断）。重新双击 `启动.bat`，脚本会检测到"库存在但没有账号"并补导入初始数据 |
| 用旧版本建过库，启动后接口报 `Unknown column 'urgency_source'` | 老库缺后加的列。主服务启动时会自动 `ALTER TABLE` 补齐；若没补上，重跑一次 `启动.bat` 让建表脚本补数据，或手动执行 `IT-backend\sql\it_ticket.sql`（幂等，不会覆盖数据） |
| `启动.bat` 弹 UAC | MySQL 服务没在跑，启动它需要管理员权限；点了「是」就会继续。MySQL 已在跑时不会再弹 |
| 主服务 120 秒没起来 | `启动.bat` 会把 `logs\backend.log` 的末尾打在窗口里，按最后那段报错处理 |
| CV 双击后窗口闪退 | 机器没装 Python 3.10 以上，或安装时没勾 "Add Python to PATH"；一键启动脚本也会在这里报错 |
| CV 启动报 `No Python at '...'` | `.venv` 是从别的机器拷来的，里面记的基底 Python 不存在；一键启动会自己删掉重建，手动处理就是删 `.venv` 再双击 `IT-cv\启动.bat` |
| CV 健康检查返回 `status: down` | `models/screen_fault.onnx` 缺失或损坏，重新拷 `models/` 目录 |
| NLP 双击后窗口闪退 | 杀毒软件拦截了 `runtime\python.exe`，加白名单后重新解压整个包 |
| 8001 / 8002 端口被占用 | 换端口启动，并在主服务里设 `AI_CV_URL` / `AI_NLP_URL` 指向新端口 |
| 识别类别和实际不符 | 模型目前只在演示数据上训练，真实截图会有偏差；按页面提示人工确认类别后再提交，改选样本可通过 `/api/cv/feedback` 回流 |
| 附件在哪 | 默认存在 `IT-backend/uploads/`，可用 `UPLOAD_DIR` 改 |

### 10. 可选配置

| 配置 | 环境变量 | 默认值 |
| --- | --- | --- |
| 数据库地址 | `DB_URL` | `jdbc:mysql://localhost:3306/it_ticket?...` |
| 数据库账号 / 口令 | `DB_USER` / `DB_PASSWORD` | `root` / `password` |
| CV 服务地址 | `AI_CV_URL` | `http://127.0.0.1:8001` |
| NLP 服务地址 | `AI_NLP_URL` | `http://127.0.0.1:8002` |
| 附件目录 | `UPLOAD_DIR` | `./uploads` |

前端 `.env.development` / `.env.production` 里的 `VITE_USE_MOCK` 置为 `true` 时，页面走本地演示数据，不需要后端即可浏览界面。

### 11. 错误码对照表

所有接口都返回统一结构 `{ code, errCode, message, data, requestId }`，`code=0` 为成功。前端只认 `code`，HTTP 状态码只用来区分"会话问题"和"业务问题"：

| code | errCode | HTTP | 含义 | 典型触发 |
| --- | --- | --- | --- | --- |
| 0 | SUCCESS | 200 | 成功 | — |
| 1001 | PARAM_INVALID | 200 | 参数校验失败 | 描述超 50 字、缺少 fileId、并发唯一键冲突 |
| 1002 | FILE_INVALID | 200 | 文件类型/大小不合法，或附件不存在 | 传 pdf、超过 5MB、fileId 已被建单消费 |
| 1003 | DUPLICATE_TICKET | 200 | 疑似重复工单 | 描述与近期工单高度相似，需带 `confirmDuplicate: true` 重投 |
| 2001 | AI_UNAVAILABLE | 200 | 识别服务不可用 | 8001 没起，建单转人工选类别 |
| 2002 | LOW_CONFIDENCE | 200 | 置信度低于阈值 | 截图模糊，页面提示人工确认类别 |
| 3001 | STATE_TRANSITION_INVALID | 200 | 状态流转非法 | 已完成的单再点受理、跳过受理直接完成 |
| 3002 | RETURN_LIMIT_EXCEEDED | 200 | 退回次数已达上限 | 第 3 次退回（上限 2 次） |
| 4001 | FORBIDDEN | 403 | 无权限或越权访问 | 打开他人附件、非本组处理人操作工单 |
| 4002 | ACCOUNT_DISABLED | 200 | 账号已停用或已删除 | 被管理员停用的账号登录 |
| 4003 | UNAUTHORIZED | 401 | 未登录或会话过期 | 令牌失效，前端清会话并跳登录页 |
| 5001 | INTERNAL_ERROR | 200 | 未捕获异常 | 带 `requestId`，按日志定位 |

### 12. 测试与验收

**12.1 自动化测试**

| 层 | 命令 | 是否依赖数据库 |
| --- | --- | --- |
| 后端单测 | `cd IT-backend; .\mvnw.cmd -B test` | 否（`contextLoads` 无库时 skipped） |
| 截图识别 | `cd IT-cv; .\.venv\Scripts\python.exe -m pytest tests` | 否，需模型文件 |
| 紧急度判定 | `cd IT-nlp; .\runtime\python.exe -m pytest tests` | 否 |
| 接口冒烟（只读） | `py tests\smoke_api.py` | 需三个服务已启动 |
| 接口全链路 | `py tests\smoke_api.py --full` | 同上，会在库里留一张“[自检]”单 |
| 清理自检单 | `py tests\smoke_api.py --cleanup` | 需 mysql 客户端 |

基线：后端 3 项通过 + 1 项跳过；`IT-cv` 15 项通过；`IT-nlp` 60 项通过；接口冒烟只读 14 项、全链路 30 项。细节见 `tests/README.md`。

**12.2 功能验收清单**

| 验收点 | 操作路径 | 期望 |
| --- | --- | --- |
| 三角色隔离 | 分别登录报修人/处理人/管理员看工单列表 | 报修人只见本人、处理人见本组待受理+本人、管理员见全部 |
| 建单与识别 | 报修人上传截图、写描述提交 | 自动识别类别与优先级，生成工单号并自动分派 |
| 低置信转人工 | 上传模糊图或用 `OTHER` 类低置信样本 | 页面提示确认类别，确认后仍可建单 |
| 幂等 | 同一 `idempotencyKey` 重复提交 | 返回同一工单号，不重复建单 |
| 抢单唯一 | 两位处理人先后点受理 | 只有一人成功，另一人收到状态已变更提示 |
| 退回上限 | 同一单连续退回 3 次 | 第 3 次返回 3002，按钮置灰显示已达上限 |
| SLA 与超时 | 用演示数据里的超时单查看列表与详情 | 显示“已超时”，详情有 SLA 截止时间 |
| 评价闭环 | 报修人对已完成单打 1–5 分 | 状态转已评价，详情显示星级与评价内容 |
| 日志留痕 | 管理员看操作日志 | 提交/分派/受理/退回/完成/评价逐条可查，支持按人、类型、时间筛选与导出 |
| 配置生效 | 管理员改 SLA 阈值后新建一单 | 只对新工单生效，历史单不变 |
| 越权防护 | 处理人访问他人故障附件 | 返回 403 + 4001，本人与管理员正常取回 |
| 会话过期 | 令牌失效后访问后台页 | 提示登录已过期并跳转登录页，带 `redirect` 回原页 |

