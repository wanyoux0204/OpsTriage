"""CV 服务入口：FastAPI 封装。

接口（对应概要设计 5.2 与实训指导书 5.6）：
- GET  /api/cv/health   健康检查，供工单服务与运维监控探测
- GET  /api/cv/model    模型元信息（类别、阈值、指标），供联调与答辩展示
- POST /api/cv/predict  上传一张 jpg/png，返回细标签、大类、置信度、Top-3、耗时
- GET  /api/cv/metrics  运行指标（P95、降级率、低置信占比、人工改选率）
- POST /api/cv/feedback 回传人工修正样本，进入样本池供按周再训练

统一响应：code / errCode / message / data / requestId（概要设计 5.3）。
文件类错误同时给出 HTTP 400 与业务码 1002，既满足“业务错误用响应体表达”，
也方便只用 curl 看状态码的验收场景。
"""

from __future__ import annotations

import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Tuple

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import feedback as fb_store
from app import model as cv_model
from app.config import settings
from app.labels import LABEL_TO_MAJOR, LABEL_ZH, LABELS
from app.metrics import MetricsCollector
from app.preprocess import decode_image, to_model_input
from app.schemas import ApiResponse, Candidate, ModelInfo, PredictData

# ---------------------------------------------------------------- 日志
LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format=LOG_FORMAT,
    stream=sys.stdout,
)
logger = logging.getLogger("cv_service")


def _new_request_id() -> str:
    return "req-" + uuid.uuid4().hex[:8]


def _fail(request_id: str, code: int, err_code: str, message: str, status: int = 200) -> JSONResponse:
    body = ApiResponse(code=code, errCode=err_code, message=message, data=None, requestId=request_id)
    return JSONResponse(status_code=status, content=body.model_dump())


# ---------------------------------------------------------------- 应用
@asynccontextmanager
async def lifespan(app: FastAPI):
    info = cv_model.runtime_info()
    logger.info("CV 服务启动：version=%s provider=%s ready=%s",
                info["model_version"], info["provider"], info["status"])
    if info["status"] != "up":
        logger.error("模型未加载，服务将以降级状态运行（predict 返回 2001）")
    yield
    logger.info("CV 服务停止")


app = FastAPI(
    title="CV Service · 屏幕故障图像分类",
    version=settings.model_version,
    description="IT 运维工单系统的能力服务之一：输入一张故障截图，输出细标签、大类、置信度与 Top-3。",
    lifespan=lifespan,
    # 默认 /docs 与 /redoc 的界面脚本走 jsdelivr CDN，内网/无外网机器上会白屏，
    # 这里关掉内置页面，改用 app/static/swagger 下的本地静态资源
    docs_url=None,
    redoc_url=None,
)

# 接口文档前端资源（swagger-ui-dist）随包分发，离线可用
STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 业务错误码（概要设计 5.4）
ERR_FILE_INVALID = (1002, "FILE_INVALID")
ERR_PARAM_INVALID = (1001, "PARAM_INVALID")
ERR_AI_UNAVAILABLE = (2001, "AI_UNAVAILABLE")
ERR_INTERNAL = (5001, "INTERNAL_ERROR")

MAX_BYTES = settings.max_upload_mb * 1024 * 1024

# 运行指标（概要设计 3.3 的四项指标），进程内滑动窗口
collector = MetricsCollector(window=settings.metrics_window)


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    """为每个请求生成追踪号，写入响应头与日志，便于与工单服务日志串联。"""
    request_id = request.headers.get("X-Request-Id") or _new_request_id()
    request.state.request_id = request_id
    start = time.perf_counter()
    response = await call_next(request)
    cost = int((time.perf_counter() - start) * 1000)
    response.headers["X-Request-Id"] = request_id
    logger.info(
        "%s %s -> %s %dms",
        request.method,
        request.url.path,
        response.status_code,
        cost,
    )
    return response


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", _new_request_id())
    logger.exception("未捕获异常 requestId=%s", request_id, exc_info=exc)
    return _fail(request_id, *ERR_INTERNAL, f"服务内部错误，请凭 requestId {request_id} 排查", status=500)


# ---------------------------------------------------------------- 工具
def _sniff_type(raw: bytes) -> Optional[str]:
    """按文件头判断真实类型，不信任前端声明的 Content-Type。"""
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def _validate(raw: bytes) -> Optional[Tuple[str, str]]:
    """返回 (错误说明, 错误码) 或 None。"""
    if not raw:
        return "文件为空，请重新选择", "empty"
    if len(raw) > MAX_BYTES:
        return f"文件超过 {settings.max_upload_mb}MB，请压缩后重试", "too_large"
    if _sniff_type(raw) is None:
        return "仅支持 jpg/png 格式", "bad_type"
    return None


# ---------------------------------------------------------------- 接口
@app.get("/api/cv/health", response_model=ApiResponse, summary="健康检查")
def health(request: Request):
    info = cv_model.runtime_info()
    request_id = getattr(request.state, "request_id", "")
    if info["status"] != "up":
        # 模型不可用也返回 HTTP 200，由 status 字段表达，避免探针误判整机宕机
        body = ApiResponse(
            code=ERR_AI_UNAVAILABLE[0], errCode=ERR_AI_UNAVAILABLE[1],
            message="模型未加载", data=info, requestId=request_id,
        )
        return body
    return ApiResponse(code=0, errCode="SUCCESS", message="ok", data=info, requestId=request_id)


@app.get("/api/cv/model", response_model=ApiResponse, summary="模型元信息")
def model_info(request: Request):
    request_id = getattr(request.state, "request_id", "")
    data = ModelInfo(
        model_version=cv_model.MODEL_VERSION,
        labels=LABELS,
        label_zh=LABEL_ZH,
        label_to_major=LABEL_TO_MAJOR,
        threshold=settings.confidence_threshold,
        metrics=cv_model.METRICS,
        trained_at=str(cv_model.META.get("trained_at", "")),
        provider=cv_model.provider_name(),
        input_shape=cv_model._input_shape,
    )
    return ApiResponse(code=0, errCode="SUCCESS", message="ok", data=data, requestId=request_id)


@app.post("/api/cv/predict", response_model=ApiResponse, summary="图像识别")
async def predict(request: Request, file: UploadFile = File(...)):
    request_id = getattr(request.state, "request_id", "")

    raw = await file.read()
    err = _validate(raw)
    if err is not None:
        message, kind = err
        # 格式/大小类错误既是传输层问题，也在响应体给出业务码
        logger.warning("文件校验失败 kind=%s name=%s", kind, file.filename)
        collector.record(ok=False, cost_ms=0)
        return _fail(request_id, *ERR_FILE_INVALID, message, status=400)

    try:
        rgb = decode_image(raw)
    except ValueError as exc:
        logger.warning("图片解码失败: %s", exc)
        collector.record(ok=False, cost_ms=0)
        return _fail(request_id, *ERR_FILE_INVALID, "图片已损坏或无法解码，请重新上传", status=400)

    if cv_model.is_ready() is False:
        collector.record(ok=False, cost_ms=0, degraded=True)
        return _fail(request_id, *ERR_AI_UNAVAILABLE, "识别服务暂时不可用，请手动选择类别")

    tensor = to_model_input(rgb)
    try:
        result = cv_model.predict(tensor)
    except Exception as exc:  # noqa: BLE001
        logger.exception("推理失败", exc_info=exc)
        collector.record(ok=False, cost_ms=0, degraded=True)
        return _fail(request_id, *ERR_AI_UNAVAILABLE, "识别服务暂时不可用，请手动选择类别")

    data = PredictData(
        **{k: v for k, v in result.items() if k != "top3"},
        top3=[Candidate(**c) for c in result["top3"]],
        image_width=int(rgb.shape[1]),
        image_height=int(rgb.shape[0]),
    )
    collector.record(
        ok=True,
        cost_ms=data.cost_ms,
        label=data.label,
        confidence=data.confidence,
        decision=data.decision,
        need_confirm=data.need_confirm,
        is_nonfault=data.is_nonfault,
    )
    return ApiResponse(code=0, errCode="SUCCESS", message="ok", data=data, requestId=request_id)


@app.get("/api/cv/metrics", response_model=ApiResponse, summary="运行指标")
def metrics(request: Request):
    """概要设计 3.3 的四项指标：P95 时延、降级率、低置信占比、人工改选率。

    返回的 targets 是设计值（P95 ≤800ms、降级率 <2%、低置信 <15%、改选率 <8%），
    前端或运维可以直接拿 observed 与 targets 对比，不需要额外算。
    """
    request_id = getattr(request.state, "request_id", "")
    snap = collector.snapshot()
    snap["model_version"] = cv_model.MODEL_VERSION
    snap["feedback_samples"] = fb_store.library_size()
    return ApiResponse(code=0, errCode="SUCCESS", message="ok", data=snap, requestId=request_id)


@app.post("/api/cv/feedback", response_model=ApiResponse, summary="回传人工修正样本")
async def feedback(
    request: Request,
    file: UploadFile = File(...),
    corrected_label: str = Form(..., description="人工确认后的细标签，8 个常量之一"),
    note: str = Form("", description="修正说明，≤200 字"),
    ticketNo: str = Form("", description="关联工单号，便于回溯"),
):
    """把"识别错/人工改选"的图片回流到样本池，供按周再训练（概要设计 3.3）。

    服务会先用当前模型跑一次，把原判定一起记进索引，便于统计改选率与混淆方向。
    落盘目录：dataset/feedback/<修正后类别>/，索引文件 dataset/feedback/feedback_index.csv。
    """
    request_id = getattr(request.state, "request_id", "")
    raw = await file.read()
    err = _validate(raw)
    if err is not None:
        message, kind = err
        logger.warning("反馈样本校验失败 kind=%s name=%s", kind, file.filename)
        return _fail(request_id, *ERR_FILE_INVALID, message, status=400)

    try:
        rgb = decode_image(raw)
    except ValueError:
        return _fail(request_id, *ERR_FILE_INVALID, "图片已损坏或无法解码", status=400)

    predicted = None
    if cv_model.is_ready():
        try:
            predicted = cv_model.predict(to_model_input(rgb))
        except Exception:  # noqa: BLE001 - 原判定失败不影响样本入库
            logger.warning("反馈样本的原判定失败，仅保存图片")

    try:
        info = fb_store.save_sample(
            raw, corrected_label, predicted=predicted, note=note, ticket_no=ticketNo
        )
    except ValueError as exc:
        return _fail(request_id, *ERR_PARAM_INVALID, str(exc))

    # 原判定缺失时按"修正"计，宁可高估改选率也不漏掉样本
    corrected = predicted is None or predicted.get("label") != info["correctedLabel"]
    collector.record_feedback(corrected=corrected, label=info["correctedLabel"])
    return ApiResponse(code=0, errCode="SUCCESS", message="ok", data=info, requestId=request_id)


@app.get("/docs", include_in_schema=False)
def docs_page():
    """接口文档页：使用本地 swagger-ui 资源，不依赖外网 CDN。"""
    return FileResponse(STATIC_DIR / "swagger" / "index.html")


@app.get("/docs/oauth2-redirect", include_in_schema=False)
def docs_oauth2_redirect():
    return FileResponse(STATIC_DIR / "swagger" / "oauth2-redirect.html")


@app.get("/", include_in_schema=False)
def index():
    return {
        "service": "CV Service · 屏幕故障图像分类",
        "docs": "/docs",
        "health": "/api/cv/health",
        "predict": "POST /api/cv/predict",
        "metrics": "/api/cv/metrics",
        "feedback": "POST /api/cv/feedback",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=False)
