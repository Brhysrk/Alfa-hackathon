import pytest
from app.config import Settings

PASSWORD = "test-password-long"


@pytest.fixture
def settings(tmp_path):
    return Settings(f"sqlite:///{tmp_path}/test.db", "s" * 40, PASSWORD)
