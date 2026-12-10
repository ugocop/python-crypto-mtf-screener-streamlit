import pytest

from screener.config import load_config
from screener.data import load_snapshot


@pytest.fixture(scope="session")
def config():
    return load_config()


@pytest.fixture(scope="session")
def market(config):
    universe, klines = load_snapshot(config.snapshot_dir)
    return universe, klines
