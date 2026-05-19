"""Initial schema

Revision ID: 0001
Revises:
Create Date: 2024-01-15 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Users table
    op.create_table(
        'users',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('auth_provider', sa.String(20), nullable=False, default='email'),
        sa.Column('oauth_id', sa.String(255), nullable=True),
        sa.Column('email', sa.String(255), unique=True, nullable=False),
        sa.Column('name', sa.String(100), nullable=True),
        sa.Column('avatar_url', sa.String(500), nullable=True),
        sa.Column('password_hash', sa.String(255), nullable=True),
        sa.Column('tier', sa.String(20), nullable=False, default='free'),
        sa.Column('preferences', mysql.JSON, nullable=True),
        sa.Column('is_active', sa.Boolean, default=True, nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
        sa.Column('last_login_at', sa.DateTime, nullable=True),
    )
    op.create_index('idx_users_email', 'users', ['email'])
    op.create_index('idx_users_oauth', 'users', ['auth_provider', 'oauth_id'])

    # Conversations table
    op.create_table(
        'conversations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(255), nullable=True),
        sa.Column('summary', sa.Text, nullable=True),
        sa.Column('thumbnail_url', sa.String(500), nullable=True),
        sa.Column('is_archived', sa.Boolean, default=False, nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
    )
    op.create_index('idx_conversations_user', 'conversations', ['user_id'])
    op.create_index('idx_conversations_updated', 'conversations', ['updated_at'])

    # Messages table
    op.create_table(
        'messages',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('conversation_id', sa.String(36), sa.ForeignKey('conversations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('parent_message_id', sa.String(36), sa.ForeignKey('messages.id', ondelete='SET NULL'), nullable=True),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('content', sa.Text, nullable=True),
        sa.Column('content_type', sa.String(20), default='text', nullable=False),
        sa.Column('intent', sa.String(20), nullable=True),
        sa.Column('intent_confidence', sa.Float, nullable=True),
        sa.Column('status', sa.String(20), default='completed', nullable=False),
        sa.Column('message_metadata', mysql.JSON, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index('idx_messages_conversation', 'messages', ['conversation_id'])
    op.create_index('idx_messages_status', 'messages', ['status'])

    # Attachments table
    op.create_table(
        'attachments',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('message_id', sa.String(36), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('file_type', sa.String(20), nullable=False),
        sa.Column('mime_type', sa.String(100), nullable=True),
        sa.Column('original_filename', sa.String(255), nullable=True),
        sa.Column('file_url', sa.String(500), nullable=False),
        sa.Column('thumbnail_url', sa.String(500), nullable=True),
        sa.Column('file_size', sa.Integer, nullable=True),
        sa.Column('dimensions', mysql.JSON, nullable=True),
        sa.Column('analysis', mysql.JSON, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index('idx_attachments_message', 'attachments', ['message_id'])

    # Message events table
    op.create_table(
        'message_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('message_id', sa.String(36), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event_type', sa.String(20), nullable=False),
        sa.Column('event_data', mysql.JSON, nullable=False),
        sa.Column('sequence', sa.Integer, nullable=False),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index('idx_message_events_seq', 'message_events', ['message_id', 'sequence'])

    # Plants table
    op.create_table(
        'plants',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('common_name', sa.String(100), nullable=False),
        sa.Column('scientific_name', sa.String(150), nullable=True),
        sa.Column('care_level', sa.String(20), nullable=False),
        sa.Column('light_needs', sa.String(20), nullable=False),
        sa.Column('water_needs', sa.String(20), nullable=False),
        sa.Column('humidity', sa.String(20), nullable=True),
        sa.Column('temp_range', mysql.JSON, nullable=True),
        sa.Column('toxicity', mysql.JSON, nullable=True),
        sa.Column('size_category', sa.String(20), nullable=True),
        sa.Column('growth_rate', sa.String(20), nullable=True),
        sa.Column('image_url', sa.String(500), nullable=True),
        sa.Column('description', sa.Text, nullable=True),
        sa.Column('care_instructions', sa.Text, nullable=True),
        sa.Column('metadata', mysql.JSON, nullable=True),
        sa.Column('embedding', sa.LargeBinary, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime, server_default=sa.func.now(), onupdate=sa.func.now()),
    )
    op.create_index('idx_plants_care', 'plants', ['care_level'])
    op.create_index('idx_plants_light', 'plants', ['light_needs'])

    # Recommendations table
    op.create_table(
        'recommendations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('message_id', sa.String(36), sa.ForeignKey('messages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('plant_id', sa.String(36), sa.ForeignKey('plants.id'), nullable=False),
        sa.Column('rank_position', sa.Integer, nullable=False),
        sa.Column('confidence', sa.Float, nullable=True),
        sa.Column('reasoning', sa.Text, nullable=True),
        sa.Column('placement_zone', sa.String(100), nullable=True),
        sa.Column('placement_details', mysql.JSON, nullable=True),
        sa.Column('created_at', sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index('idx_recommendations_message', 'recommendations', ['message_id'])
    op.create_unique_constraint('unique_msg_plant', 'recommendations', ['message_id', 'plant_id'])


def downgrade() -> None:
    op.drop_table('recommendations')
    op.drop_table('plants')
    op.drop_table('message_events')
    op.drop_table('attachments')
    op.drop_table('messages')
    op.drop_table('conversations')
    op.drop_table('users')
