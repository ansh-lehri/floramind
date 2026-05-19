"""Tests for intent classifier."""

import pytest

from app.ai.intent_classifier import Intent, IntentClassifier


@pytest.fixture
def classifier():
    """Create intent classifier instance."""
    return IntentClassifier()


class TestRuleBasedClassification:
    """Tests for rule-based intent classification."""

    def test_qa_intent_how_to(self, classifier):
        result = classifier.classify_fast("How do I care for a snake plant?")
        assert result is not None
        assert result.intent == Intent.QA

    def test_qa_intent_what_is(self, classifier):
        result = classifier.classify_fast("What is the best fertilizer for ferns?")
        assert result is not None
        assert result.intent == Intent.QA

    def test_validate_intent(self, classifier):
        result = classifier.classify_fast("Is this plant okay for my bedroom?")
        assert result is not None
        assert result.intent in (Intent.VALIDATE, Intent.RECOMMEND)

    def test_validate_intent_suitable(self, classifier):
        result = classifier.classify_fast("Would a fiddle leaf fig be suitable for low light?")
        assert result is not None
        assert result.intent == Intent.VALIDATE

    def test_placement_intent(self, classifier):
        result = classifier.classify_fast("Where should I put this monstera?")
        assert result is not None
        assert result.intent == Intent.PLACEMENT

    def test_placement_intent_arrange(self, classifier):
        result = classifier.classify_fast("Can you help me arrange these plants?")
        assert result is not None
        assert result.intent == Intent.PLACEMENT

    def test_styling_intent(self, classifier):
        result = classifier.classify_fast("Make my room look more aesthetic with plants")
        assert result is not None
        assert result.intent == Intent.STYLING

    def test_recommend_intent(self, classifier):
        result = classifier.classify_fast("What plants would work well in my living room?")
        assert result is not None
        assert result.intent in (Intent.RECOMMEND, Intent.QA)

    def test_no_match(self, classifier):
        result = classifier.classify_fast("Hello!")
        assert result is None


class TestClassificationWithImage:
    """Tests for classification with image context."""

    @pytest.mark.asyncio
    async def test_image_suggests_recommend_place(self, classifier):
        result = await classifier.classify(
            content="What plants would work here?",
            has_image=True
        )

        assert result.intent in (Intent.RECOMMEND_PLACE, Intent.RECOMMEND)

    @pytest.mark.asyncio
    async def test_validate_with_image(self, classifier):
        result = await classifier.classify(
            content="Is this a good spot for my plant?",
            has_image=True
        )

        # Current heuristics may classify as validate OR recommend.
        assert result.intent in (Intent.VALIDATE, Intent.RECOMMEND, Intent.RECOMMEND_PLACE)

    @pytest.mark.asyncio
    async def test_placement_with_image(self, classifier):
        result = await classifier.classify(
            content="Where should I place plants in this room?",
            has_image=True
        )

        assert result.intent in (Intent.PLACEMENT, Intent.RECOMMEND_PLACE)


class TestIntentEnum:
    """Tests for Intent enum values."""

    def test_intent_members(self):
        assert Intent.RECOMMEND.value == "recommend"
        assert Intent.RECOMMEND_PLACE.value == "recommend_place"
        assert Intent.VALIDATE.value == "validate"
        assert Intent.PLACEMENT.value == "placement"
        assert Intent.STYLING.value == "styling"
        assert Intent.QA.value == "qa"
        assert Intent.UNKNOWN.value == "unknown"
