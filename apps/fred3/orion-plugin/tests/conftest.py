"""Shared fixtures. Tests need no hardware: built-in mock or a loopback fake server."""

from __future__ import annotations

import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from fake_twin_server import FakeTwinServer  # noqa: E402
from orion_bridge_fred3.handler import Fred3Handler  # noqa: E402


def wait_until(predicate, timeout=3.0, step=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(step)
    return bool(predicate())


HANDLER_SETTINGS = ("hidden_fields",)      # tcp_dev(...) keywords that go to the handler, not the server


def make_handler(**config):
    cfg = {"type": "fred3", "id": "fred3-test"}
    cfg.update(config)
    return Fred3Handler.from_device_config(cfg)


@pytest.fixture
def mock_dev():
    """A connected handler on the built-in mock; the toy plant runs 40x faster."""
    made = []

    def factory(**config):
        cfg = {"host": "mock", "mock_time_scale": 40.0}
        cfg.update(config)
        handler = make_handler(**cfg)
        made.append(handler)
        assert handler.connect() is True
        assert wait_until(lambda: handler._link.latest()[0] is not None)
        return handler

    yield factory
    for handler in made:
        handler.disconnect()


@pytest.fixture
def server():
    """Factory for fake twin servers; every one is stopped at teardown."""
    made = []

    def factory(**kwargs):
        srv = FakeTwinServer(**kwargs).start()
        made.append(srv)
        return srv

    yield factory
    for srv in made:
        srv.stop()


@pytest.fixture
def tcp_dev(server):
    """(handler, server) connected over real TCP to a fake twin server."""
    made = []

    def factory(**server_kwargs):
        handler_kwargs = {k: server_kwargs.pop(k) for k in list(server_kwargs) if k in HANDLER_SETTINGS}
        srv = server(**server_kwargs)
        handler = make_handler(host="127.0.0.1", port=srv.port, connect_timeout_s=2.0, **handler_kwargs)
        made.append(handler)
        assert handler.connect() is True
        assert wait_until(lambda: handler._link.latest()[0] is not None)
        return handler, srv

    yield factory
    for handler in made:
        handler.disconnect()
