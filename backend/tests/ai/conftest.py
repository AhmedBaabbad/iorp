import pytest

from app.core.config import settings


@pytest.fixture
def ai_on(monkeypatch):
    """IORP_AI_ENABLED=true for one test (it is false by default everywhere)."""
    monkeypatch.setattr(settings, "ai_enabled", True)
