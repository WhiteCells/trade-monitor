"""Trade platform: market data, analytics and read-only API."""

__version__ = "1.0.0"

from trade.infrastructure.config import AppConfig
from trade.infrastructure.okx_client import OkxApiError, OkxClient

__all__ = ["AppConfig", "OkxClient", "OkxApiError", "__version__"]
