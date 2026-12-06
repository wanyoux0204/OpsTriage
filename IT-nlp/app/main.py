import json
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.feedback import STORE as FEEDBACK_STORE
from app.intent import classify as classify_intent
from app.llm import judge_urgency
from app.metrics import METRICS
from app.schemas import FaqIn, FeedbackIn, IntentIn, UrgencyIn
from app.urgency import URGENCY_ZH, decide

app = FastAPI(
    title="NLP Service",
    version=settings.engine_version,
    # 默认 /docs 与 /redoc 的界面脚本走 jsdelivr CDN，内网/无外网机器上会白屏，
    # 这里关掉内置页面，改用 app/static/swagger 下的本地静态资源
    docs_url=None,
    redoc_url=None,
)

# 接口文档前端资源（swagger-ui-dist）随包分发，离线可用
STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

EVAL_PATH = Path(__file__).resolve().parent / "eval.json"


def eval_fields():
    """读 scripts/eval.py 产出的评测结果，供 meta 接口展示。

    文件缺失或写坏了都返回 None，meta 接口不得因此报错，
    这是契约 4.2 的要求（未完成评测时 eval 返回 null）。
    """
    try:
        data = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {key: data[key] for key in ("set_size", "intent_accuracy", "urgency_accuracy") if key in data}


def intent_fields(text: str) -> tuple:
    """取意图编码与中文名，供两个接口共用。

    分类逻辑全在 app/intent.py，这里只做字段拆解，
    免得同一段文本在两个路由里判出两个不一样的结果。
    """
    result = classify_intent(text)
    return result["intent"], result["intent_zh"]


def _assemble(judged: dict, intent_code: str, intent_zh: str) -> dict:
    """把内核结果拼成响应 data，两个接口共用一个形状，避免字段各拼一遍。"""
    return {
        "urgency": judged["urgency"],
        "urgency_zh": judged["urgency_zh"],
        "intent": intent_code,
        "intent_zh": intent_zh,
        "keywords": judged["keywords"],
        "source": judged["source"],
        "basis": judged["basis"],
        "cost_ms": judged["cost_ms"],
    }


async def assess(text: str, scope: str = "UNKNOWN") -> tuple:
    """两段式判定：规则能定档就直接返回，只命中默认档才调模型。

    返回响应 data 与降级标记。降级标记为 True 时，路由按契约返回 code=2001，
    但 data 仍是可用的 MEDIUM 兜底值，工单服务不需要判空。
    """
    judged = decide(text, scope)
    intent_code, intent_zh = intent_fields(text)

    # 规则命中任意一档、已恢复、可等待或范围词，都算规则有结论，不再花模型的钱
    if judged["basis"]["rule_ids"] != ["R-DEFAULT"]:
        return _assemble(judged, intent_code, intent_zh), False

    reply = await judge_urgency(text, scope)
    if reply["ok"]:
        basis = {
            "rule_ids": ["R-LLM"],
            "hit_words": [],
            "scope": judged["basis"]["scope"],
            "keyword_version": settings.keyword_version,
            "reason": reply["reason"],
        }
        data = {
            "urgency": reply["urgency"],
            "urgency_zh": URGENCY_ZH[reply["urgency"]],
            "intent": intent_code,
            "intent_zh": intent_zh,
            "keywords": [],
            "source": "MODEL",
            "basis": basis,
            "cost_ms": judged["cost_ms"] + reply["latency_ms"],
        }
        return data, False

    # 模型不可用、超时、回复不是 JSON 或枚举越界，统一回落到默认档，
    # 原因写进 basis.reason，详情页能看出这一单是降级判的
    basis = dict(judged["basis"])
    basis["reason"] = basis["reason"] + "；模型不可用，按默认档兜底"
    fallback = _assemble(
        {**judged, "source": "FALLBACK", "basis": basis},
        intent_code,
        intent_zh,
    )
    fallback["cost_ms"] = judged["cost_ms"] + reply.get("latency_ms", 0)
    return fallback, True


def request_id_of(request: Request) -> str:
    """取中间件写入的追踪号；极端情况下缺失就现生成，保证响应体永远有这个字段。"""
    return getattr(request.state, "request_id", None) or f"req-{uuid.uuid4().hex[:8]}"


def ok(request: Request, data=None) -> dict:
    """成功响应。五个字段与工单服务、CV 服务完全一致，三端共用一套解析逻辑。"""
    return {
        "code": 0,
        "errCode": "SUCCESS",
        "message": "ok",
        "data": data,
        "requestId": request_id_of(request),
    }


def fail(request: Request, code: int, err_code: str, message: str, data=None) -> dict:
    """失败响应。data 默认为 None；降级场景必须带兜底值，见契约的降级条款。"""
    return {
        "code": code,
        "errCode": err_code,
        "message": message,
        "data": data,
        "requestId": request_id_of(request),
    }


@app.middleware("http")
async def inject_request_id(request: Request, call_next):
    """优先沿用调用方传入的追踪号，没有就生成；响应头回写同一值，便于和工单服务日志对账。"""
    rid = request.headers.get("X-Request-Id") or f"req-{uuid.uuid4().hex[:8]}"
    request.state.request_id = rid
    response = await call_next(request)
    response.headers["X-Request-Id"] = rid
    return response


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    """把框架默认的 422 结构改写成业务错误码 1001，避免调用方面对两套错误格式。"""
    return JSONResponse(
        status_code=200,
        content=fail(request, 1001, "PARAM_INVALID", "参数校验失败，请检查文本长度与枚举取值"),
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    """兜底异常。返回 5001 并保留追踪号，线上定位问题就靠这个编号串日志。"""
    return JSONResponse(
        status_code=200,
        content=fail(request, 5001, "INTERNAL_ERROR", "服务内部错误，请稍后重试"),
    )


def check_text(text: str, request: Request, low: int = 4, high: int = 50):
    """按契约校验文本：以去掉首尾空白后的字符数计，失败时给出可直接展示的中文提示。"""
    cleaned = (text or "").strip()
    if not cleaned:
        return None, fail(request, 1001, "PARAM_INVALID", "内容不能为空")
    if len(cleaned) < low:
        return None, fail(request, 1001, "PARAM_INVALID", f"内容太短，请补充具体现象（不少于 {low} 字）")
    if len(cleaned) > high:
        return None, fail(request, 1001, "PARAM_INVALID", f"内容不能超过 {high} 字，当前 {len(cleaned)} 字")
    return cleaned, None


@app.get("/docs", include_in_schema=False)
def docs_page():
    """接口文档页：使用本地 swagger-ui 资源，不依赖外网 CDN。"""
    return FileResponse(STATIC_DIR / "swagger" / "index.html")


@app.get("/docs/oauth2-redirect", include_in_schema=False)
def docs_oauth2_redirect():
    return FileResponse(STATIC_DIR / "swagger" / "oauth2-redirect.html")


@app.get("/api/nlp/health")
def health(request: Request):
    """探针接口。依赖未就绪时仍返回 HTTP 200，靠 status 与 llm_ready 表达能力状态。

    契约 1.6：密钥缺失属于能力降级，进程本身仍是活的，
    因此这里返回 code=2001、status=down，而不是让容器探针把整个服务判死。
    """
    data = {
        "status": "up" if settings.deepseek_api_key else "down",
        "engine_version": settings.engine_version,
        "rule_version": settings.rule_version,
        "keyword_version": settings.keyword_version,
        "llm_ready": bool(settings.deepseek_api_key),
        "kb_source": "NONE",
        "kb_size": 0,
    }
    if not settings.deepseek_api_key:
        return fail(request, 2001, "AI_UNAVAILABLE", "大模型密钥未配置，判定能力降级", data)
    return ok(request, data)


@app.get("/api/nlp/meta")
def meta(request: Request):
    """元信息接口，供联调核对枚举、供答辩展示评测指标；指标未跑时返回 null。"""
    return ok(request, {
        "engine_version": settings.engine_version,
        "rule_version": settings.rule_version,
        "keyword_version": settings.keyword_version,
        "model_version": settings.deepseek_model,
        "intents": [
            {"code": "I01", "name_zh": "设备报修", "dept": "桌面运维组"},
            {"code": "I02", "name_zh": "网络故障", "dept": "网络组"},
            {"code": "I03", "name_zh": "环境与配套", "dept": "后勤支持"},
            {"code": "I04", "name_zh": "咨询询问", "dept": "客服"},
            {"code": "I05", "name_zh": "投诉建议", "dept": "管理员"},
        ],
        "urgency_levels": ["HIGH", "MEDIUM", "LOW"],
        "eval": eval_fields(),
    })


@app.post("/api/nlp/urgency")
async def urgency(body: UrgencyIn, request: Request):
    """主接口：描述文本 → 紧急度、依据与耗时。

    判定走两段式：规则先跑，规则判不出才调模型；
    模型失败按契约返回 2001，但 data 里仍带可用的兜底档位。
    """
    cleaned, error = check_text(body.text, request)
    if error:
        return error

    data, degraded = await assess(cleaned, body.affectedScope)
    METRICS.record(data["source"], data["cost_ms"])
    if degraded:
        return fail(request, 2001, "AI_UNAVAILABLE", "智能判定暂不可用，已按默认档兜底", data)
    return ok(request, data)


@app.post("/api/nlp/intent")
async def intent(body: IntentIn, request: Request):
    """附录接口，供指导书用例逐条验收。

    与主接口共用两段式判定，只裁掉 basis，保留 reason 供 Prompt 对照。
    """
    cleaned, error = check_text(body.text, request)
    if error:
        return error

    data, degraded = await assess(cleaned)
    METRICS.record(data["source"], data["cost_ms"])
    payload = {
        "intent": data["intent"],
        "intent_zh": data["intent_zh"],
        "urgency": data["urgency"],
        "urgency_zh": data["urgency_zh"],
        "keywords": data["keywords"],
        "reason": data["basis"]["reason"],
        "source": data["source"],
        "cost_ms": data["cost_ms"],
    }
    if degraded:
        return fail(request, 2001, "AI_UNAVAILABLE", "智能判定暂不可用，已按默认档兜底", payload)
    return ok(request, payload)


@app.post("/api/nlp/faq")
def faq(body: FaqIn, request: Request):
    """FAQ 旁路。本期不建设知识库，按契约 4.5 的兜底口径返回转人工。

    不返回假命中的固定答案：hit=false、kb_source=NONE，
    调用方据此把问题转人工，不会被“看起来答上了”误导。
    """
    cleaned, error = check_text(body.question, request, low=1, high=200)
    if error:
        return error
    return ok(request, {
        "answer": "这个问题需要转人工确认",
        "hit": False,
        "kb_source": "NONE",
        "kb_id": None,
        "cost_ms": 0,
    })


@app.post("/api/nlp/feedback")
def feedback(body: FeedbackIn, request: Request):
    """人工改判回流。样本落盘 corpus/feedback.jsonl，不参与当前在线判定。

    重复提交按 (ticket_id, text) 去重，返回首次生成的 sample_id，
    管理员反复点保存不会在样本里造出多条重复记录。
    """
    cleaned, error = check_text(body.text, request)
    if error:
        return error
    if not body.ticket_id.strip():
        return fail(request, 1001, "PARAM_INVALID", "工单号不能为空")

    accepted, sample_id, total = FEEDBACK_STORE.add({
        "ticket_id": body.ticket_id.strip(),
        "text": cleaned,
        "original_urgency": body.original_urgency,
        "corrected_urgency": body.corrected_urgency,
        "operator_id": body.operator_id,
        "reason": (body.reason or "").strip()[:100],
    })
    return ok(request, {
        "accepted": accepted,
        "sample_id": sample_id,
        "total": total,
    })


@app.get("/api/nlp/metrics")
def metrics(request: Request):
    """运行指标。进程内统计，重启清零；只统计两个判定路由，不含 FAQ 与 feedback。"""
    return ok(request, METRICS.snapshot())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=True)
