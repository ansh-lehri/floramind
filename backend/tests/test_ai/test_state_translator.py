import sys
import types
from typing import Any, Optional

import pytest
from pydantic import BaseModel, Field

from app.ai.state import SessionContext, SupervisorState, TurnSignals, WorldModel
from app.ai.state_translator import BackendToIntelligenceTranslator


def _install_fake_recommender_modules() -> None:
    """
    Install a minimal fake `recommender.*` package into sys.modules so the
    translator can import intelligence-layer types without requiring the real
    package during unit tests.
    """
    recommender = types.ModuleType("recommender")
    agents = types.ModuleType("recommender.agents")
    supervisor = types.ModuleType("recommender.agents.supervisor")
    state_mod = types.ModuleType("recommender.agents.supervisor.state")
    graph_schema_mod = types.ModuleType("recommender.graph_schema")

    class PendingPushback(BaseModel):
        request_summary: str

    class ZoneSession(BaseModel):
        status: str = "unstarted"
        zone_request: Optional[dict] = None

    class SessionContextModel(BaseModel):
        user_id: str = ""
        tier: str = "anonymous"
        preferences: dict = Field(default_factory=dict)

    class InteractionState(BaseModel):
        active_zone_id: Optional[str] = None
        turn_count: int = 1
        clarification_needed: bool = False
        clarification_question: Optional[str] = None
        pending_pushback: Optional[PendingPushback] = None
        pending_zones: list[dict] = Field(default_factory=list)
        active_zone_ids: list[str] = Field(default_factory=list)
        current_zone: Optional[dict] = None
        intent: Optional[str] = None
        query_relation: Optional[str] = None

    class TurnExtraction(BaseModel):
        raw_result: Optional[dict] = None
        query_relation: str = "continuation"
        new_image_detected: bool = False
        active_zone_image_changed: Optional[bool] = None
        current_image_hash: Optional[str] = None
        switch_back_to_turn: Optional[int] = None
        target_zone_id: Optional[str] = None

    class ImageRecord(BaseModel):
        image_id: str
        image_path: str
        image_hash: Optional[str] = None
        image_analysed: bool = False

    class ImageSchema(BaseModel):
        original_image: ImageRecord
        depth_image: Optional[ImageRecord] = None
        mask_image: Optional[Any] = None
        compressed_image: Optional[Any] = None

    class WorldModelModel(BaseModel):
        current_extraction: Optional[dict] = None
        extraction_history: dict = Field(default_factory=dict)
        zone_image_hashes: dict = Field(default_factory=dict)
        images: Optional[dict] = None
        current_recommendation: Optional[dict] = None
        result_history: list = Field(default_factory=list)
        entities: dict = Field(default_factory=dict)
        constraints: dict = Field(default_factory=dict)
        zones_surface_objects_bbox: dict = Field(default_factory=dict)
        inpainted_images: Optional[dict] = None
        placement_slots: Optional[dict] = None
        zone_sessions: Optional[dict] = None
        plant_candidates: Optional[dict] = None
        plant_placement: Optional[dict] = None

    class ExecutionMetadata(BaseModel):
        tools_called: list[str] = Field(default_factory=list)

    # Attach symbols
    state_mod.ExecutionMetadata = ExecutionMetadata
    state_mod.InteractionState = InteractionState
    state_mod.PendingPushback = PendingPushback
    state_mod.SessionContext = SessionContextModel
    state_mod.TurnExtraction = TurnExtraction
    state_mod.WorldModel = WorldModelModel
    state_mod.ZoneSession = ZoneSession

    graph_schema_mod.ImageRecord = ImageRecord
    graph_schema_mod.ImageSchema = ImageSchema

    # Register module tree
    sys.modules["recommender"] = recommender
    sys.modules["recommender.agents"] = agents
    sys.modules["recommender.agents.supervisor"] = supervisor
    sys.modules["recommender.agents.supervisor.state"] = state_mod
    sys.modules["recommender.graph_schema"] = graph_schema_mod


@pytest.mark.asyncio
async def test_translate_returns_expected_top_level_keys(monkeypatch: pytest.MonkeyPatch):
    _install_fake_recommender_modules()

    translator = BackendToIntelligenceTranslator()

    async def fake_resolve(*_, **__):
        return "/tmp/image.jpg"

    monkeypatch.setattr(translator._image_resolver, "resolve", fake_resolve)

    backend_state = SupervisorState(
        messages=[
            {"role": "user", "content": "Hi", "created_at": None},
            {"role": "assistant", "content": "", "created_at": None},
            {"role": "assistant", "content": "Hello!", "created_at": None},
            {"role": "system", "content": "ignored", "created_at": None},
        ],
        session=SessionContext(user_id="u1", tier="free", preferences=None),  # preferences None
        world_model=WorldModel(),
        turn_signals=TurnSignals(has_new_image=False, turn_count=1),
        current_message="Hi",
        current_attachments=[],
        raw_world_model_json={},
    )

    il_state = await translator.translate(backend_state)

    assert set(il_state.keys()) == {
        "messages",
        "session",
        "interaction",
        "turn_extraction",
        "world_model",
        "metadata",
        "last_tool_agent_error",
    }

    # Ensure empty assistant message was skipped; system skipped.
    assert len(il_state["messages"]) == 2
    assert il_state["session"].preferences == {}


@pytest.mark.asyncio
async def test_build_turn_extraction_active_zone_image_changed(monkeypatch: pytest.MonkeyPatch):
    _install_fake_recommender_modules()
    from recommender.agents.supervisor.state import InteractionState, TurnExtraction

    translator = BackendToIntelligenceTranslator()

    backend_state = SupervisorState(
        messages=[],
        session=SessionContext(user_id="u1", tier="free", preferences={}),
        world_model=WorldModel(),
        turn_signals=TurnSignals(has_new_image=True, turn_count=2),
        current_message="msg",
        current_attachments=[
            {
                "upload_id": "up1",
                "mime_type": "image/png",
                "file_hash": "hash_new",
                "local_image_path": "/tmp/new.png",
            }
        ],
        raw_world_model_json={"_zone_image_hashes": {"zone1": "hash_old"}},
    )

    interaction = InteractionState(active_zone_id="zone1", turn_count=2)
    te = translator._build_turn_extraction(
        backend_state=backend_state,
        raw=backend_state.raw_world_model_json,
        interaction=interaction,
        TurnExtraction=TurnExtraction,
    )
    assert te.new_image_detected is True
    assert te.current_image_hash == "hash_new"
    assert te.active_zone_image_changed is True

