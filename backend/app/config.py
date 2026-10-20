from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    demo_password: str
    feature_snapshots: str = ""
    ml_scoring_dir: str = "../ml/scoring"
    cors_origin: str = "http://localhost:5173"

    @classmethod
    def from_env(cls):
        secret = os.environ.get("SECRET_KEY", "")
        password = os.environ.get("DEMO_PASSWORD", "")
        if len(secret) < 32 or len(password) < 12:
            raise RuntimeError("Set SECRET_KEY (32+ characters) and DEMO_PASSWORD (12+ characters)")
        return cls(os.environ.get("DATABASE_URL", "sqlite:///./alfa.db"), secret, password,
                   os.environ.get("FEATURE_SNAPSHOTS", ""),
                   os.environ.get("ML_SCORING_DIR", "../ml/scoring"),
                   os.environ.get("CORS_ORIGIN", "http://localhost:5173"))
