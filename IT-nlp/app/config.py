import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """服务运行参数，全部来自环境变量；缺省值保证没有 .env 也能启动。"""

    engine_version: str = os.getenv("ENGINE_VERSION", "v1.0.0")
    rule_version: str = os.getenv("RULE_VERSION", "v1.0")
    keyword_version: str = os.getenv("KEYWORD_VERSION", "v1.3")
    port: int = int(os.getenv("NLP_PORT", "8002"))

    # 大模型配置。密钥为空时判定自动走纯规则加兜底，服务仍可启动，
    # 这与契约 1.6 的健康检查语义一致：能力降级不等于进程不可用
    deepseek_api_key: str = os.getenv("DEEPSEEK_API_KEY", "")
    deepseek_base_url: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/chat/completions")
    deepseek_model: str = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    llm_timeout_ms: int = int(os.getenv("LLM_TIMEOUT_MS", "2000"))


settings = Settings()
