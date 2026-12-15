from pathlib import Path

import pytest

from aegisops_mcp.core.config import McpSettings

FIXTURES = Path(__file__).parent / "fixtures"
SHOP = FIXTURES / "shop"
STOREFRONT = FIXTURES / "storefront"


@pytest.fixture
def settings() -> McpSettings:
    return McpSettings(roots=[FIXTURES], _env_file=None)  # type: ignore[call-arg]
