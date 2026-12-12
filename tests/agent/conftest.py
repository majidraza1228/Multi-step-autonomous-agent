"""
Shared fixtures for TASK-005 agent tests.

Fixtures:
    async_client  — httpx.AsyncClient wrapping the FastAPI app under test
    fake_llm      — FakeLLM loaded from the retail fixture
    arize_sink    — MockArizeSink that captures emitted spans
    retail_fixture — parsed retail_task.json
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from tests.agent.fakes.fake_llm import FakeLLM
from tests.agent.fakes.mock_arize_sink import MockArizeSink

FIXTURE_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def retail_fixture() -> dict:
    return json.loads((FIXTURE_DIR / "retail_task.json").read_text())


@pytest.fixture()
def fake_llm(retail_fixture: dict) -> FakeLLM:
    return FakeLLM(scripted_steps=retail_fixture["scripted_steps"])


@pytest.fixture()
def arize_sink() -> MockArizeSink:
    return MockArizeSink()


@pytest_asyncio.fixture()
async def async_client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncClient, None]:
    """
    Build the FastAPI app and return an httpx AsyncClient.
    Sets dummy env vars so config.Settings does not fail on missing secrets.
    The app import is deferred here so collection does not fail before build_app exists.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ARIZE_API_KEY", "test-arize-key")
    monkeypatch.setenv("ARIZE_SPACE_ID", "test-space")
    monkeypatch.setenv("ENABLE_TEMPORAL", "false")
    monkeypatch.setenv("ARIZE_ENABLED", "false")

    # Import deferred so collection succeeds even when agent/ is a stub
    from agent.main import build_app  # noqa: PLC0415

    app = build_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
