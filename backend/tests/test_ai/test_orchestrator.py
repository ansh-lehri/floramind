"""Tests for AI orchestrator (current architecture)."""

from unittest.mock import AsyncMock

import pytest

from app.ai.orchestrator import AIOrchestrator
from app.ai.state import SessionContext, SupervisorState, TurnSignals, WorldModel


@pytest.fixture
def orchestrator(db_session, mock_redis):
    return AIOrchestrator(db=db_session, redis=mock_redis)


@pytest.fixture
def callback(mock_redis):
    cb = AsyncMock()
    cb.emit_complete = AsyncMock(return_value=None)
    return cb


@pytest.mark.asyncio
async def test_mock_mode_uses_dummy_pipeline(monkeypatch, orchestrator, callback):
    from app.config import settings

    monkeypatch.setattr(settings, "AI_MOCK_MODE", True)

    async def dummy(state, callback):
        return {"content": "ok", "intent": "recommend", "recommendations": []}

    monkeypatch.setattr("app.ai.mock_responses.run_dummy_pipeline", dummy)
    monkeypatch.setattr(orchestrator, "_persist_result", AsyncMock(return_value=None))

    state = SupervisorState(
        messages=[],
        session=SessionContext(user_id="u1", tier="free", preferences={}),
        world_model=WorldModel(),
        turn_signals=TurnSignals(turn_count=1),
        current_message="hi",
        current_attachments=[],
        raw_world_model_json={},
    )

    await orchestrator.process(
        state=state,
        callback=callback,
        conversation_id="conv1",
        assistant_message_id="msg1",
    )


@pytest.mark.asyncio
async def test_non_mock_mode_calls_translator_and_supervisor(monkeypatch, orchestrator, callback):
    from app.config import settings

    monkeypatch.setattr(settings, "AI_MOCK_MODE", False)

    translate_mock = AsyncMock(return_value={"messages": [], "session": {}, "interaction": {}, "turn_extraction": None, "world_model": {}, "metadata": {}, "last_tool_agent_error": None})
    monkeypatch.setattr("app.ai.state_translator.BackendToIntelligenceTranslator.translate", translate_mock)

    async def supervisor_stub(state, session_id):
        return {"content": "ok", "intent": "recommend", "recommendations": []}

    monkeypatch.setattr("app.ai.langgraph_supervisor.run_langgraph_supervisor", supervisor_stub)
    class _NoopBridge:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("app.services.agent_event_bridge.AgentEventBridge", lambda **kwargs: _NoopBridge())
    monkeypatch.setattr(orchestrator, "_persist_result", AsyncMock(return_value=None))

    state = SupervisorState(
        messages=[],
        session=SessionContext(user_id="u1", tier="free", preferences={}),
        world_model=WorldModel(),
        turn_signals=TurnSignals(turn_count=1),
        current_message="hi",
        current_attachments=[],
        raw_world_model_json={},
    )

    await orchestrator.process(
        state=state,
        callback=callback,
        conversation_id="conv1",
        assistant_message_id="msg1",
    )
    assert translate_mock.await_count == 1
