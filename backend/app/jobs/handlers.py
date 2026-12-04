"""Import every module that registers job handlers (via ``@handler``)."""

from app.ingestion import pipeline  # noqa: F401
from app.jobs import maintenance  # noqa: F401