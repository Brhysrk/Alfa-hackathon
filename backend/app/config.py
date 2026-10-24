from dataclasses import dataclass
from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    demo_password: str
    ml_scoring_dir: str = str(ROOT / "ml/scoring")
    data_dir: str = str(ROOT / "ml/data/synthetic")
    cors_origin: str = "http://localhost:5173"
    demo_date: str = "2026-10-19"
    policy_path: str = str(Path(__file__).parent / "policies/demo.json")
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: float = 60.0
    llm_reasoning_effort: str = "none"
    # Конвейер: sync выполняет все этапы внутри запроса (тесты), background отвечает сразу и считает в фоне.
    pipeline_mode: str = "sync"
    pipeline_attempts: int = 2
    pipeline_backoff_ms: int = 0
    pipeline_lease_seconds: int = 120
    pipeline_stage_timeout: float = 30.0
    mock_latency_ms: int = 0
    mock_scenarios_path: str = ""

    @classmethod
    def from_env(cls):
        secret = os.environ.get("SECRET_KEY", "")
        password = os.environ.get("DEMO_PASSWORD", "")
        if len(secret) < 32 or len(password) < 12:
            raise RuntimeError("Set SECRET_KEY (32+ characters) and DEMO_PASSWORD (12+ characters)")
        mode = os.environ.get("PIPELINE_MODE", cls.pipeline_mode)
        if mode not in ("sync", "background"):
            raise RuntimeError("PIPELINE_MODE must be sync or background")
        return cls(database_url=os.environ.get("DATABASE_URL", "sqlite:///./alfa.db"),
                   secret_key=secret, demo_password=password,
                   ml_scoring_dir=os.environ.get("ML_SCORING_DIR", cls.ml_scoring_dir),
                   data_dir=os.environ.get("DATA_DIR", cls.data_dir),
                   cors_origin=os.environ.get("CORS_ORIGIN", cls.cors_origin),
                   demo_date=os.environ.get("DEMO_DATE", cls.demo_date),
                   policy_path=os.environ.get("POLICY_PATH", cls.policy_path),
                   llm_base_url=os.environ.get("LLM_BASE_URL", ""),
                   llm_api_key=os.environ.get("LLM_API_KEY", ""),
                   llm_model=os.environ.get("LLM_MODEL", ""),
                   llm_timeout=float(os.environ.get("LLM_TIMEOUT") or cls.llm_timeout),
                   llm_reasoning_effort=os.environ.get("LLM_REASONING_EFFORT", cls.llm_reasoning_effort),
                   pipeline_mode=mode,
                   pipeline_attempts=int(os.environ.get("PIPELINE_ATTEMPTS") or cls.pipeline_attempts),
                   pipeline_backoff_ms=int(os.environ.get("PIPELINE_BACKOFF_MS") or cls.pipeline_backoff_ms),
                   pipeline_lease_seconds=int(os.environ.get("PIPELINE_LEASE_SECONDS") or cls.pipeline_lease_seconds),
                   pipeline_stage_timeout=float(os.environ.get("PIPELINE_STAGE_TIMEOUT") or cls.pipeline_stage_timeout),
                   mock_latency_ms=int(os.environ.get("MOCK_LATENCY_MS") or cls.mock_latency_ms),
                   mock_scenarios_path=os.environ.get("MOCK_SCENARIOS_PATH", cls.mock_scenarios_path))
