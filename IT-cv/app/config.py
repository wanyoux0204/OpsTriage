"""运行配置：全部可被环境变量 / .env 覆盖，代码里不写死地址与路径。

对应概要设计 2.4（2）“AI 服务地址写入配置并由环境变量覆盖”。
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录：无论从哪个工作目录启动都能定位到 models/ 与 .env
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 模型文件（ONNX）与元信息
    model_path: str = "models/screen_fault.onnx"
    model_meta_path: str = "models/model_meta.json"
    model_version: str = "v1.0.0"

    # 服务
    host: str = "0.0.0.0"
    port: int = 8001
    log_level: str = "INFO"

    # 上传约束：仅一张 jpg/png，≤5MB（P1-R01）
    max_upload_mb: int = 5

    # 采信阈值，初值 0.60（P1-R02，可在管理端配置，此处为服务默认值）
    confidence_threshold: float = 0.60

    # 联调环境放开跨域；生产环境改为具体来源（概要设计 2.4（1））
    cors_origins: str = "*"

    # ONNX Runtime 线程数：避免单机多实例时互相抢核
    intra_op_threads: int = 2
    # 是否尝试 CUDA。默认关闭：机房多为 CPU 环境，强行启用会因缺少 cuDNN 打印
    # 一屏 provider 加载失败日志，看起来像服务出错。GPU 机器置 USE_CUDA=1 即可。
    use_cuda: bool = False
    # 识别调用超时（毫秒），仅用于文档与调用方约定，服务内部不做截断
    request_timeout_ms: int = 3000

    # 指标滑动窗口长度（条），概要设计 3.3 的四项指标在这里聚合
    metrics_window: int = 1000

    # 人工修正样本的回流目录（相对项目根目录）
    feedback_dir: str = "dataset/feedback"

    @property
    def feedback_abs_dir(self) -> Path:
        p = Path(self.feedback_dir)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def model_abs_path(self) -> Path:
        p = Path(self.model_path)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def model_meta_abs_path(self) -> Path:
        p = Path(self.model_meta_path)
        return p if p.is_absolute() else BASE_DIR / p

    @property
    def cors_origin_list(self) -> list[str]:
        raw = (self.cors_origins or "*").strip()
        if raw == "*":
            return ["*"]
        return [x.strip() for x in raw.split(",") if x.strip()]


settings = Settings()
