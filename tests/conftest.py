import pytest

from stock_kit.engine import load_demo, run


@pytest.fixture(scope="session")
def demo():
    """The demo store, planned once for the whole test run (with the policy test)."""
    return run(load_demo())
