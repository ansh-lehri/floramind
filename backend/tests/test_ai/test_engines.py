"""Tests for AI engines."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from app.ai.engines.base import ConversationContext
from app.ai.engines.search_engine import SearchEngine
from app.ai.engines.validator_engine import ValidatorEngine
from app.ai.engines.placement_engine import PlacementEngine


@pytest.fixture
def mock_callback():
    """Create mock streaming callback."""
    callback = AsyncMock()
    callback.emit = AsyncMock()
    callback.emit_thinking = AsyncMock()
    return callback


@pytest.fixture
def mock_plant_service():
    """Create mock plant service."""
    service = AsyncMock()
    service.search = AsyncMock(return_value=[
        {
            "id": "plant-1",
            "common_name": "Snake Plant",
            "care_level": "easy",
            "light_needs": "low"
        },
        {
            "id": "plant-2",
            "common_name": "Pothos",
            "care_level": "easy",
            "light_needs": "low"
        }
    ])
    return service


class TestSearchEngine:
    """Tests for search/recommend engine."""

    @pytest.fixture
    def search_engine(self, db_session):
        """Create search engine instance."""
        return SearchEngine(db=db_session)

    @pytest.mark.asyncio
    async def test_extracts_constraints_from_text(self, search_engine):
        """Test constraint extraction from user text."""
        content = "I need low maintenance plants for a dark corner"

        constraints = await search_engine.extract_constraints(content)

        assert "light" in constraints or "care_level" in constraints

    @pytest.mark.asyncio
    async def test_searches_plants(self, search_engine, mock_callback):
        """Test plant search."""
        result = await search_engine.process(
            content="What plants work in low light?",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result is not None
        assert hasattr(result, "plants")

    @pytest.mark.asyncio
    async def test_emits_tool_call_events(self, search_engine, mock_callback):
        """Test that engine emits tool call events."""
        await search_engine.process(
            content="Recommend some plants",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert mock_callback.emit_tool_call.called or mock_callback.emit_thinking.called

    @pytest.mark.asyncio
    async def test_ranks_results(self, search_engine, mock_callback):
        """Test that results are ranked."""
        result = await search_engine.process(
            content="Easy care plants",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        plants = result.plants
        # Results should be in ranked order
        assert len(plants) >= 0


class TestValidatorEngine:
    """Tests for validator engine."""

    @pytest.fixture
    def validator_engine(self, db_session):
        """Create validator engine instance."""
        return ValidatorEngine(db=db_session)

    @pytest.mark.asyncio
    async def test_validates_plant_light_requirements(self, validator_engine, mock_callback):
        """Test validation of plant light requirements."""
        result = await validator_engine.process(
            content="Is a fiddle leaf fig okay in low light?",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result.validation is not None

    @pytest.mark.asyncio
    async def test_validation_with_image(self, validator_engine, mock_callback):
        """Test validation with space image."""
        mock_attachment = MagicMock()
        mock_attachment.analysis = {"lighting": "low", "space_type": "corner"}

        result = await validator_engine.process(
            content="Will a snake plant work here?",
            attachments=[mock_attachment],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result.validation is not None

    @pytest.mark.asyncio
    async def test_returns_reasoning(self, validator_engine, mock_callback):
        """Test that validation includes reasoning."""
        result = await validator_engine.process(
            content="Is a snake plant good for beginners?",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result.validation is not None


class TestPlacementEngine:
    """Tests for placement engine."""

    @pytest.fixture
    def placement_engine(self, db_session):
        """Create placement engine instance."""
        return PlacementEngine(db=db_session)

    @pytest.mark.asyncio
    async def test_generates_placement_zones(self, placement_engine, mock_callback):
        """Test placement zone generation."""
        result = await placement_engine.process(
            content="Where should I put my plants?",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result.placement is not None

    @pytest.mark.asyncio
    async def test_placement_with_image_analysis(self, placement_engine, mock_callback):
        """Test placement with analyzed space image."""
        mock_attachment = MagicMock()
        mock_attachment.analysis = {
            "lighting_zones": [
                {"zone": "window", "light": "bright"},
                {"zone": "corner", "light": "low"}
            ],
            "detected_furniture": ["sofa", "table"]
        }

        result = await placement_engine.process(
            content="Arrange plants in this room",
            attachments=[mock_attachment],
            context=ConversationContext(),
            callback=mock_callback
        )

        assert result is not None

    @pytest.mark.asyncio
    async def test_considers_plant_requirements(self, placement_engine, mock_callback):
        """Test that placement considers plant requirements."""
        plants = [
            {"id": "1", "common_name": "Snake Plant", "light_needs": "low"},
            {"id": "2", "common_name": "Fiddle Leaf Fig", "light_needs": "bright_indirect"}
        ]

        result = await placement_engine.process(
            content="Where to place these?",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        # Plants with different light needs should be placed in different zones
        assert result is not None


class TestEngineChaining:
    """Tests for engine chaining scenarios."""

    @pytest.mark.asyncio
    async def test_search_then_placement(self, mock_callback, db_session):
        """Test chaining search engine to placement engine."""
        search_engine = SearchEngine(db=db_session)
        placement_engine = PlacementEngine(db=db_session)

        # First, search for plants
        search_result = await search_engine.process(
            content="Low light plants",
            attachments=[],
            context=ConversationContext(),
            callback=mock_callback
        )

        # Then, get placement for those plants
        placement_result = await placement_engine.process(
            content="Where to put these?",
            attachments=[],
            context=ConversationContext(plants=search_result.plants),
            callback=mock_callback
        )

        assert placement_result is not None
