"""Operational logging without profile data, credentials or provider exception text."""
from collections.abc import Mapping
import logging

RECOMMEND_STAGES = ('warmup', 'market', 'ranking', 'courses', 'save', 'total')

_logger = logging.getLogger('careerflow')
if _logger.level == logging.NOTSET:
    _logger.setLevel(logging.INFO)
if not _logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter('%(levelname)s:     %(message)s'))
    _logger.addHandler(_handler)


def log_failure(operation: str, error: Exception) -> None:
    _logger.warning('%s failed (%s)', operation, type(error).__name__)


def format_server_timing(timings_ms: Mapping[str, float]) -> str:
    return ', '.join(f'{stage};dur={timings_ms[stage]:.2f}' for stage in RECOMMEND_STAGES if stage in timings_ms)


def log_recommend_timing(timings_ms: Mapping[str, float], *, persistent: bool) -> None:
    stages = ' '.join(f'{stage}={timings_ms[stage]:.2f}ms' for stage in RECOMMEND_STAGES if stage in timings_ms)
    _logger.info('POST /recommend mode=%s %s', 'user' if persistent else 'guest', stages)
