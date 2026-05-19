import pytest

from app.ai.context_assembler import ContextAssembler
from app.models.message import Message


@pytest.mark.asyncio
async def test_context_assembler_sets_raw_world_model_json_and_filters_history(
    db_session, mock_redis, test_user, test_conversation
):
    # Persist a world model containing underscore-prefixed keys
    test_conversation.world_model = {
        "entities": {"Snake Plant": True},
        "_interaction_state": {"turn_count": 3},
    }
    await db_session.commit()

    # Create a completed message and a pending assistant message
    db_session.add_all(
        [
            Message(
                conversation_id=test_conversation.id,
                role="user",
                content="hello",
                status="completed",
            ),
            Message(
                conversation_id=test_conversation.id,
                role="assistant",
                content="",
                status="pending",
            ),
        ]
    )
    await db_session.commit()

    assembler = ContextAssembler(db=db_session, redis=mock_redis)
    state = await assembler.assemble(
        conversation_id=test_conversation.id,
        user_id=test_user.id,
        tier="free",
        content="new turn",
        attachment_upload_ids=[],
    )

    assert state.raw_world_model_json.get("_interaction_state") == {"turn_count": 3}
    # Only completed messages should be included.
    assert len(state.messages) == 1
    assert state.messages[0]["role"] == "user"
    assert state.messages[0]["content"] == "hello"

