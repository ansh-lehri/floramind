"""Intent classification for user messages."""

import re
from enum import Enum
from typing import Optional

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.config import settings


class Intent(str, Enum):
    """User intent types."""

    RECOMMEND = "recommend"
    RECOMMEND_PLACE = "recommend_place"
    VALIDATE = "validate"
    PLACEMENT = "placement"
    STYLING = "styling"
    QA = "qa"
    UNKNOWN = "unknown"


class ClassificationResult(BaseModel):
    """Result of intent classification."""

    intent: Intent
    confidence: float
    reasoning: Optional[str] = None


class IntentClassifier:
    """Classifies user messages into intents."""

    # Rule-based patterns for fast classification
    PATTERNS = {
        Intent.QA: [
            r"\bhow (do|can|to)\b",
            r"\bwhat is\b",
            r"\bwhat are\b",
            r"\btell me about\b",
            r"\bexplain\b",
            r"\bwhy\b",
            r"\bwhen\b",
            r"\bcare (for|instructions?)\b",
        ],
        Intent.VALIDATE: [
            r"\bis (this|it|that) (okay|ok|suitable|good|fine)\b",
            r"\bwill (this|it|that) (work|survive|thrive)\b",
            r"\bcan i (put|place|grow)\b",
            r"\bsuitable for\b",
            r"\bsafe for\b",
        ],
        Intent.PLACEMENT: [
            r"\bwhere (should|can|to) i (put|place|position)\b",
            r"\barrange (these|the|my)\b",
            r"\bbest (spot|place|location)\b",
            r"\blayout\b",
        ],
        Intent.STYLING: [
            r"\bmake it (look|aesthetic)\b",
            r"\bstyle\b",
            r"\bdesign\b",
            r"\bdecor(ate)?\b",
            r"\bbeautif(y|ul)\b",
            r"\baesthetic\b",
        ],
    }

    CLASSIFICATION_PROMPT = """Classify the user message into one of these intents:
- recommend: User wants plant suggestions based on their space/preferences
- recommend_place: User wants plant suggestions AND placement/arrangement help
- validate: User asks if a specific plant/setup is suitable
- placement: User has plants, wants arrangement/positioning help
- styling: User wants aesthetic/design advice
- qa: User has a knowledge question about plant care

User message: {content}
Has image: {has_image}

Respond with JSON only: {{"intent": "...", "confidence": 0.0-1.0, "reasoning": "..."}}"""

    def __init__(self):
        self.llm = None
        if settings.OPENAI_API_KEY:
            self.llm = ChatOpenAI(
                model=settings.LLM_MODEL,
                temperature=0,
                api_key=settings.OPENAI_API_KEY,
            )

    def classify_fast(self, content: str, has_image: bool = False) -> Optional[ClassificationResult]:
        """Fast rule-based classification."""
        content_lower = content.lower()

        # If has image and asks for recommendations, it's recommend_place
        if has_image:
            recommend_words = ["recommend", "suggest", "what plant", "which plant", "good for"]
            if any(word in content_lower for word in recommend_words):
                return ClassificationResult(
                    intent=Intent.RECOMMEND_PLACE,
                    confidence=0.85,
                    reasoning="Image with plant recommendation request",
                )

        # Check patterns
        for intent, patterns in self.PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, content_lower):
                    return ClassificationResult(
                        intent=intent,
                        confidence=0.8,
                        reasoning=f"Matched pattern: {pattern}",
                    )

        # Default to recommend for plant-related queries without image
        plant_words = ["plant", "plants", "flower", "green", "indoor", "houseplant"]
        if any(word in content_lower for word in plant_words):
            return ClassificationResult(
                intent=Intent.RECOMMEND,
                confidence=0.7,
                reasoning="Plant-related query without specific intent",
            )

        return None

    async def classify(self, content: str, has_image: bool = False) -> ClassificationResult:
        """Classify user intent using rules and LLM fallback."""
        # Try fast classification first
        fast_result = self.classify_fast(content, has_image)
        if fast_result and fast_result.confidence >= 0.8:
            return fast_result

        # Use LLM for uncertain cases
        if self.llm:
            try:
                prompt = self.CLASSIFICATION_PROMPT.format(
                    content=content,
                    has_image=has_image,
                )
                response = await self.llm.ainvoke(prompt)
                result = response.content

                # Parse JSON response
                import json
                data = json.loads(result)

                return ClassificationResult(
                    intent=Intent(data.get("intent", "unknown")),
                    confidence=float(data.get("confidence", 0.5)),
                    reasoning=data.get("reasoning"),
                )
            except Exception:
                pass

        # Return fast result or unknown
        if fast_result:
            return fast_result

        return ClassificationResult(
            intent=Intent.UNKNOWN,
            confidence=0.5,
            reasoning="Could not determine intent",
        )
