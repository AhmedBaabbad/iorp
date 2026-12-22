"""The adapter named by IORP_AI_PROVIDER. AI-001 has only `fake`; a real adapter is a separate task after the data and
provider policy is approved (spec §10), and core/config.py refuses to start with another name until then."""
from app.ai.providers.base import ModelProvider
from app.ai.providers.fake import FakeProvider
from app.core.config import settings


def configured_provider() -> ModelProvider:
    if settings.ai_provider == "fake":
        return FakeProvider()
    raise RuntimeError(f"No AI adapter named {settings.ai_provider!r} exists")
