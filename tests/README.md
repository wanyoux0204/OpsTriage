# 测试与自检

四层测试，按“改了什么就跑哪层”选，全部不需要 Docker。

| 层 | 命令 | 需要什么 | 覆盖内容 |
| --- | --- | --- | --- |
| 后端单测 | `cd IT-backend; .\mvnw.cmd -B test` | JDK 17，无需数据库 | 跨服务调用报文格式、Spring 上下文启动（无库时自动跳过） |
| 截图识别 | `cd IT-cv; .\.venv\Scripts\python.exe -m pytest tests` | CV 服务依赖与模型文件 | 预处理、ONNX 推理、低置信判定、异常输入 |
| 紧急度判定 | `cd IT-nlp; .\runtime\python.exe -m pytest tests` | NLP runtime | 规则内核、LLM 兜底、降级、七个接口 |
| 接口冒烟 | `py tests\smoke_api.py` | 三个服务已启动 | 登录、数据范围、列表/详情、配置、日志分页、越权拒绝 |
| 接口全链路 | `py tests\smoke_api.py --full` | 同上 | 上传→建单→幂等→受理→完工→评价，会在库里留一张“[自检]”单 |
| 清理自检单 | `py tests\smoke_api.py --cleanup` | 主服务、mysql 客户端 | 删掉描述以“[自检]”开头的工单及其日志/附件/评价 |

说明：

- `mvnw test` 里 `contextLoads` 用 `@EnabledIfEnvironmentVariable(named="IT_DB_TEST", matches="true")` 门控，没有数据库的机器上显示 `skipped` 是预期行为，不是失败。
- `IT-nlp` 的 pytest 必须带目录（`pytest tests`），直接 `pytest` 会把语料脚本一起收集，容易误报。
- 冒烟脚本默认只读，不会写库；`--full` 才会建单，且描述带 `[自检]` 前缀便于识别和清理。
- 附件越权用例要用“还没随建单绑定”的 fileId：fileId 一旦被建单消费，再按 fileId 访问会返回 `1002 附件不存在或已过期`，测不出 403。
- `mysql.exe` 不在 `D:\MysQL\bin` 时，先设 `$env:MYSQL_CLIENT = "…\mysql.exe"`，冒烟脚本的 `--cleanup` 会用到。

演示数据另有一套脚本：`scripts/seed_demo_data.py`，说明见根目录 README 的“演示数据”一节。
