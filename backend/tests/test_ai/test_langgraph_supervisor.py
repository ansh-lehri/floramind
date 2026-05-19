"""Tests for LangGraph supervisor adapter logic."""

from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from app.ai.langgraph_supervisor import adapt_supervisor_output


def test_adapt_supervisor_output_maps_content_intent_and_recommendations():
    zone_session = SimpleNamespace(
        current_recommendation={
            "plants": [
                {
                    "plant_id": "p1",
                    "common_name": "Snake Plant",
                    "confidence": 0.91,
                    "reasoning": "Low light tolerant",
                }
            ]
        }
    )
    world_model = SimpleNamespace(
        zone_sessions={"living_room_1": zone_session},
        current_recommendation=None,
    )
    interaction = SimpleNamespace(intent="recommend", active_zone_id="living_room_1")
    metadata = SimpleNamespace(tools_called=["supervisor_node", "full_recommendation_tool"])

    result = adapt_supervisor_output(
        {
            "messages": [
                HumanMessage(content="hello"),
                AIMessage(content="Here is a recommendation", tool_calls=[]),
            ],
            "interaction": interaction,
            "world_model": world_model,
            "metadata": metadata,
        }
    )

    assert result["content"] == "Here is a recommendation"
    assert result["intent"] == "recommend"
    assert result["engines_used"] == ["supervisor_node", "full_recommendation_tool"]
    assert len(result["recommendations"]) == 1
    assert result["recommendations"][0]["plant_id"] == "p1"
    assert result["recommendations"][0]["placement_zone"] == "living_room_1"

