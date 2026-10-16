"""Initial schema: every table in docs/DATA_MODEL.md v2 (27 tables).

Revision ID: 0001_initial
Revises:
Create Date: 2026-10-08

Generated from the SQLAlchemy models in app/db/models, then reviewed.
Extensions are created here but NOT dropped on downgrade (LangGraph's store also
uses pgvector). LangGraph's own tables live in the `langgraph` schema and are
created by LangGraph, not by this migration.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('users',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('email', postgresql.CITEXT(), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=True),
    sa.Column('google_sub', sa.Text(), nullable=True),
    sa.Column('full_name', sa.Text(), nullable=False),
    sa.Column('display_name', sa.Text(), nullable=False),
    sa.Column('handle', postgresql.CITEXT(), nullable=False),
    sa.Column('photo_url', sa.Text(), nullable=True),
    sa.Column('phone_e164', sa.Text(), nullable=True),
    sa.Column('timezone', sa.Text(), server_default=sa.text("'America/Chicago'"), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'active'"), nullable=False),
    sa.Column('failed_login_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("handle ~ '^[a-z0-9_]{3,30}$'", name=op.f('ck_users_handle_format')),
    sa.CheckConstraint("phone_e164 IS NULL OR phone_e164 ~ '^\\+[1-9][0-9]{6,14}$'", name=op.f('ck_users_phone_e164_format')),
    sa.CheckConstraint("status IN ('active', 'locked', 'deleted')", name=op.f('ck_users_status_valid')),
    sa.CheckConstraint('char_length(display_name) BETWEEN 1 AND 50', name=op.f('ck_users_display_name_length')),
    sa.CheckConstraint('char_length(full_name) BETWEEN 1 AND 100', name=op.f('ck_users_full_name_length')),
    sa.CheckConstraint('failed_login_count >= 0', name=op.f('ck_users_failed_login_count_nonnegative')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email')),
    sa.UniqueConstraint('google_sub', name=op.f('uq_users_google_sub')),
    sa.UniqueConstraint('handle', name=op.f('uq_users_handle'))
    )
    op.create_table('calendar_connections',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('provider', sa.Text(), server_default=sa.text("'google'"), nullable=False),
    sa.Column('account_email', sa.Text(), nullable=False),
    sa.Column('encrypted_refresh_token', sa.LargeBinary(), nullable=False),
    sa.Column('kms_key_version', sa.Text(), nullable=False),
    sa.Column('selected_calendar_ids', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{primary}'::text[]"), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'active'"), nullable=False),
    sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("provider IN ('google')", name=op.f('ck_calendar_connections_provider_valid')),
    sa.CheckConstraint("status IN ('active', 'expired', 'revoked')", name=op.f('ck_calendar_connections_status_valid')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_calendar_connections_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_calendar_connections'))
    )
    op.create_table('consents',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('version', sa.Text(), nullable=False),
    sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('terms', 'privacy', 'calendar', 'memory')", name=op.f('ck_consents_kind_valid')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_consents_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_consents'))
    )
    op.create_index(op.f('ix_consents_user_id'), 'consents', ['user_id'], unique=False)
    op.create_table('friends',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('friend_id', sa.UUID(), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("source IN ('contacts', 'handle')", name=op.f('ck_friends_source_valid')),
    sa.CheckConstraint('user_id <> friend_id', name=op.f('ck_friends_not_self')),
    sa.ForeignKeyConstraint(['friend_id'], ['users.id'], name=op.f('fk_friends_friend_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_friends_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'friend_id', name=op.f('pk_friends'))
    )
    op.create_index(op.f('ix_friends_friend_id'), 'friends', ['friend_id'], unique=False)
    op.create_table('groups',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'active'"), nullable=False),
    sa.Column('recurring', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('norms', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('last_meetup_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('active', 'archived')", name=op.f('ck_groups_status_valid')),
    sa.CheckConstraint('char_length(name) BETWEEN 1 AND 80', name=op.f('ck_groups_name_length')),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_groups_created_by_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_groups'))
    )
    op.create_table('password_reset_tokens',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_password_reset_tokens_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_password_reset_tokens')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_password_reset_tokens_token_hash'))
    )
    op.create_index(op.f('ix_password_reset_tokens_user_id'), 'password_reset_tokens', ['user_id'], unique=False)
    op.create_table('user_preferences',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('dietary', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('cuisines_like', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('cuisines_dislike', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('vibes', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('activity_interests', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('budget_tier', sa.SmallInteger(), nullable=True),
    sa.Column('home_address', sa.Text(), nullable=True),
    sa.Column('home_lat', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('home_lng', sa.Numeric(precision=9, scale=6), nullable=True),
    sa.Column('home_area', sa.Text(), nullable=True),
    sa.Column('home_city', sa.Text(), nullable=True),
    sa.Column('preferred_times', postgresql.ARRAY(sa.Text()), nullable=True),
    sa.Column('declined_fields', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('field_meta', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("dietary IS NULL OR dietary <@ ARRAY['vegetarian', 'vegan', 'gluten_free', 'halal', 'kosher', 'dairy_free', 'pescatarian']::text[]", name=op.f('ck_user_preferences_dietary_values_valid')),
    sa.CheckConstraint("preferred_times IS NULL OR preferred_times <@ ARRAY['weekday_morning', 'weekday_afternoon', 'weekday_evening', 'weekend_morning', 'weekend_afternoon', 'weekend_evening']::text[]", name=op.f('ck_user_preferences_preferred_times_values_valid')),
    sa.CheckConstraint('(home_lat IS NULL) = (home_lng IS NULL)', name=op.f('ck_user_preferences_home_coordinates_both_or_neither')),
    sa.CheckConstraint('budget_tier IS NULL OR budget_tier BETWEEN 1 AND 4', name=op.f('ck_user_preferences_budget_tier_range')),
    sa.CheckConstraint('cuisines_like IS NULL OR cuisines_dislike IS NULL OR NOT (cuisines_like && cuisines_dislike)', name=op.f('ck_user_preferences_cuisines_like_dislike_disjoint')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_preferences_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', name=op.f('pk_user_preferences'))
    )
    op.create_table('user_sessions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('refresh_token_hash', sa.Text(), nullable=False),
    sa.Column('user_agent', sa.Text(), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_sessions')),
    sa.UniqueConstraint('refresh_token_hash', name=op.f('uq_user_sessions_refresh_token_hash'))
    )
    op.create_index(op.f('ix_user_sessions_user_id'), 'user_sessions', ['user_id'], unique=False)
    op.create_table('user_signals',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('signal', sa.Text(), nullable=False),
    sa.Column('weight', sa.Numeric(precision=4, scale=3), nullable=False),
    sa.Column('evidence_count', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('evidence_count >= 1', name=op.f('ck_user_signals_evidence_count_positive')),
    sa.CheckConstraint('weight BETWEEN 0 AND 1', name=op.f('ck_user_signals_weight_range')),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_signals_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'signal', name=op.f('pk_user_signals'))
    )
    op.create_table('group_members',
    sa.Column('group_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('role', sa.Text(), server_default=sa.text("'member'"), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'invited'"), nullable=False),
    sa.Column('joined_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('left_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("role IN ('admin', 'member')", name=op.f('ck_group_members_role_valid')),
    sa.CheckConstraint("status IN ('invited', 'active', 'left')", name=op.f('ck_group_members_status_valid')),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], name=op.f('fk_group_members_group_id_groups'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_group_members_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('group_id', 'user_id', name=op.f('pk_group_members'))
    )
    op.create_index(op.f('ix_group_members_user_id'), 'group_members', ['user_id'], unique=False)
    op.create_index('uq_group_members_one_admin', 'group_members', ['group_id'], unique=True, postgresql_where=sa.text("role = 'admin'"))
    op.create_table('plans',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('organizer_id', sa.UUID(), nullable=False),
    sa.Column('group_id', sa.UUID(), nullable=True),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('status', sa.Text(), server_default=sa.text("'draft'"), nullable=False),
    sa.Column('revision', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('intent', sa.Text(), nullable=True),
    sa.Column('category', sa.Text(), nullable=True),
    sa.Column('subcategory', sa.Text(), nullable=True),
    sa.Column('occasion', sa.Text(), nullable=True),
    sa.Column('honoree_user_id', sa.UUID(), nullable=True),
    sa.Column('start_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('end_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('timezone', sa.Text(), server_default=sa.text("'America/Chicago'"), nullable=False),
    sa.Column('time_flexibility', sa.Text(), nullable=True),
    sa.Column('area_preference', sa.Text(), nullable=True),
    sa.Column('party_size', sa.Integer(), nullable=True),
    sa.Column('budget_tier', sa.SmallInteger(), nullable=True),
    sa.Column('vibes', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('selected_option_id', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("category IN ('dining', 'event')", name=op.f('ck_plans_category_valid')),
    sa.CheckConstraint("intent IN ('dining', 'event', 'surprise')", name=op.f('ck_plans_intent_valid')),
    sa.CheckConstraint("status IN ('draft', 'planning', 'ready_to_book', 'booked', 'completed', 'cancelled')", name=op.f('ck_plans_status_valid')),
    sa.CheckConstraint('budget_tier IS NULL OR budget_tier BETWEEN 1 AND 4', name=op.f('ck_plans_budget_tier_range')),
    sa.CheckConstraint('end_at IS NULL OR start_at IS NULL OR end_at > start_at', name=op.f('ck_plans_end_after_start')),
    sa.CheckConstraint('party_size IS NULL OR party_size > 0', name=op.f('ck_plans_party_size_positive')),
    sa.CheckConstraint('revision >= 1', name=op.f('ck_plans_revision_positive')),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], name=op.f('fk_plans_group_id_groups'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['honoree_user_id'], ['users.id'], name=op.f('fk_plans_honoree_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['organizer_id'], ['users.id'], name=op.f('fk_plans_organizer_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plans'))
    )
    op.create_index('ix_plans_group_status', 'plans', ['group_id', 'status'], unique=False)
    op.create_index('ix_plans_organizer_status', 'plans', ['organizer_id', 'status'], unique=False)
    op.create_table('activity_events',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=True),
    sa.Column('group_id', sa.UUID(), nullable=True),
    sa.Column('actor_type', sa.Text(), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("actor_type IN ('user', 'guest', 'agent', 'system')", name=op.f('ck_activity_events_actor_type_valid')),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], name=op.f('fk_activity_events_group_id_groups'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_activity_events_plan_id_plans'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_activity_events'))
    )
    op.create_index('ix_activity_events_group_id_id', 'activity_events', ['group_id', 'id'], unique=False)
    op.create_index('ix_activity_events_plan_id_id', 'activity_events', ['plan_id', 'id'], unique=False)
    op.create_table('conversations',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('owner_user_id', sa.UUID(), nullable=True),
    sa.Column('plan_id', sa.UUID(), nullable=True),
    sa.Column('group_id', sa.UUID(), nullable=True),
    sa.Column('last_message_id', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(kind = 'assistant' AND owner_user_id IS NOT NULL AND plan_id IS NULL AND group_id IS NULL) OR (kind = 'plan' AND plan_id IS NOT NULL AND owner_user_id IS NULL AND group_id IS NULL) OR (kind = 'group' AND group_id IS NOT NULL AND owner_user_id IS NULL AND plan_id IS NULL)", name=op.f('ck_conversations_key_matches_kind')),
    sa.CheckConstraint("kind IN ('assistant', 'plan', 'group')", name=op.f('ck_conversations_kind_valid')),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], name=op.f('fk_conversations_group_id_groups'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], name=op.f('fk_conversations_owner_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_conversations_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_conversations')),
    sa.UniqueConstraint('group_id', name=op.f('uq_conversations_group_id')),
    sa.UniqueConstraint('plan_id', name=op.f('uq_conversations_plan_id'))
    )
    op.create_index('uq_conversations_one_assistant_per_user', 'conversations', ['owner_user_id'], unique=True, postgresql_where=sa.text("kind = 'assistant'"))
    op.create_table('memory_suggestions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=True),
    sa.Column('field', sa.Text(), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('pending', 'accepted', 'dismissed')", name=op.f('ck_memory_suggestions_status_valid')),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_memory_suggestions_plan_id_plans'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_memory_suggestions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_memory_suggestions'))
    )
    op.create_index('ix_memory_suggestions_user_status', 'memory_suggestions', ['user_id', 'status'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=True),
    sa.Column('group_id', sa.UUID(), nullable=True),
    sa.Column('type', sa.Text(), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('batch_key', sa.Text(), nullable=True),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("type IN ('invited', 'rsvp_changed', 'suggestion_made', 'reminder', 'ready_to_book', 'booking_confirmed', 'booking_cancelled', 'plan_updated', 'plan_cancelled', 'calendar_reconnect', 'memory_suggestion')", name=op.f('ck_notifications_type_valid')),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], name=op.f('fk_notifications_group_id_groups'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_notifications_plan_id_plans'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notifications_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications'))
    )
    op.create_index('ix_notifications_user_read_created', 'notifications', ['user_id', 'read_at', sa.literal_column('created_at DESC')], unique=False)
    op.create_table('plan_invites',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('created_by', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), server_default=sa.text("now() + interval '7 days'"), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], name=op.f('fk_plan_invites_created_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_invites_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plan_invites')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_plan_invites_token_hash'))
    )
    op.create_index(op.f('ix_plan_invites_expires_at'), 'plan_invites', ['expires_at'], unique=False)
    op.create_index(op.f('ix_plan_invites_plan_id'), 'plan_invites', ['plan_id'], unique=False)
    op.create_table('plan_options',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('external_id', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('area', sa.Text(), nullable=True),
    sa.Column('price_tier', sa.SmallInteger(), nullable=True),
    sa.Column('rank', sa.SmallInteger(), nullable=False),
    sa.Column('match_score', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('match_reasons', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('snapshot_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('rejected_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("rejected_reason IN ('too_far', 'too_pricey', 'cuisine', 'vibe', 'dietary', 'been_there', 'other')", name=op.f('ck_plan_options_rejected_reason_valid')),
    sa.CheckConstraint("source IN ('google_places', 'luma')", name=op.f('ck_plan_options_source_valid')),
    sa.CheckConstraint('match_score BETWEEN 0 AND 100', name=op.f('ck_plan_options_match_score_range')),
    sa.CheckConstraint('price_tier IS NULL OR price_tier BETWEEN 1 AND 4', name=op.f('ck_plan_options_price_tier_range')),
    sa.CheckConstraint('rank >= 1', name=op.f('ck_plan_options_rank_positive')),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_options_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plan_options')),
    sa.UniqueConstraint('plan_id', 'id', name=op.f('uq_plan_options_plan_id_id')),
    sa.UniqueConstraint('plan_id', 'source', 'external_id', name=op.f('uq_plan_options_plan_id_source_external_id'))
    )
    op.create_index(op.f('ix_plan_options_plan_id'), 'plan_options', ['plan_id'], unique=False)
    op.create_table('venue_feedback',
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('rating', sa.SmallInteger(), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('comment IS NULL OR char_length(comment) <= 500', name=op.f('ck_venue_feedback_comment_length')),
    sa.CheckConstraint('rating IN (-1, 1)', name=op.f('ck_venue_feedback_rating_valid')),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_venue_feedback_plan_id_plans'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_venue_feedback_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'user_id', name=op.f('pk_venue_feedback'))
    )
    op.create_table('bookings',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('option_id', sa.UUID(), nullable=False),
    sa.Column('booked_by', sa.UUID(), nullable=False),
    sa.Column('provider', sa.Text(), server_default=sa.text("'mock'"), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'held'"), nullable=False),
    sa.Column('start_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('party_size', sa.Integer(), nullable=False),
    sa.Column('hold_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('booking_phone_e164', sa.Text(), nullable=False),
    sa.Column('confirmation_number', sa.Text(), nullable=True),
    sa.Column('deposit_required', sa.Boolean(), nullable=True),
    sa.Column('cancellation_policy', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('deep_link', sa.Text(), nullable=True),
    sa.Column('provider_venue_id', sa.Text(), nullable=True),
    sa.Column('provider_hold_id', sa.Text(), nullable=True),
    sa.Column('external_ref', sa.Text(), nullable=True),
    sa.Column('idempotency_key', sa.Text(), nullable=False),
    sa.Column('cancelled_reason', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("booking_phone_e164 ~ '^\\+[1-9][0-9]{6,14}$'", name=op.f('ck_bookings_booking_phone_e164_format')),
    sa.CheckConstraint("cancelled_reason IN ('by_user', 'by_venue')", name=op.f('ck_bookings_cancelled_reason_valid')),
    sa.CheckConstraint("provider IN ('mock', 'opentable')", name=op.f('ck_bookings_provider_valid')),
    sa.CheckConstraint("status IN ('held', 'confirmed', 'failed', 'not_reservable', 'cancelled')", name=op.f('ck_bookings_status_valid')),
    sa.CheckConstraint('party_size > 0', name=op.f('ck_bookings_party_size_positive')),
    sa.ForeignKeyConstraint(['booked_by'], ['users.id'], name=op.f('fk_bookings_booked_by_users'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['option_id'], ['plan_options.id'], name=op.f('fk_bookings_option_id_plan_options'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_bookings_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_bookings')),
    sa.UniqueConstraint('idempotency_key', name=op.f('uq_bookings_idempotency_key'))
    )
    op.create_index(op.f('ix_bookings_plan_id'), 'bookings', ['plan_id'], unique=False)
    op.create_index('ix_bookings_status_hold_expires_at', 'bookings', ['status', 'hold_expires_at'], unique=False)
    op.create_index('uq_bookings_one_active_per_option', 'bookings', ['plan_id', 'option_id'], unique=True, postgresql_where=sa.text("status IN ('held', 'confirmed')"))
    op.create_table('guests',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('display_name', sa.Text(), nullable=False),
    sa.Column('invite_id', sa.UUID(), nullable=True),
    sa.Column('invited_by', sa.UUID(), nullable=True),
    sa.Column('converted_user_id', sa.UUID(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('char_length(display_name) BETWEEN 1 AND 50', name=op.f('ck_guests_display_name_length')),
    sa.ForeignKeyConstraint(['converted_user_id'], ['users.id'], name=op.f('fk_guests_converted_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['invite_id'], ['plan_invites.id'], name=op.f('fk_guests_invite_id_plan_invites'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['invited_by'], ['users.id'], name=op.f('fk_guests_invited_by_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_guests'))
    )
    op.create_table('messages',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('conversation_id', sa.UUID(), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=True),
    sa.Column('sender_type', sa.Text(), nullable=False),
    sa.Column('sender_user_id', sa.UUID(), nullable=True),
    sa.Column('sender_guest_id', sa.UUID(), nullable=True),
    sa.Column('text', sa.Text(), nullable=True),
    sa.Column('card', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('card_type', sa.Text(), nullable=True),
    sa.Column('mentions_agent', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('reply_to_id', sa.BigInteger(), nullable=True),
    sa.Column('client_msg_id', sa.UUID(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(sender_type <> 'user' OR sender_user_id IS NOT NULL) AND (sender_type <> 'guest' OR sender_guest_id IS NOT NULL)", name=op.f('ck_messages_sender_matches_type')),
    sa.CheckConstraint("card_type IN ('options', 'vote', 'rsvp', 'suggestion', 'booking', 'availability')", name=op.f('ck_messages_card_type_valid')),
    sa.CheckConstraint("sender_type IN ('user', 'guest', 'agent', 'system')", name=op.f('ck_messages_sender_type_valid')),
    sa.CheckConstraint('deleted_at IS NOT NULL OR text IS NOT NULL OR card IS NOT NULL', name=op.f('ck_messages_has_content')),
    sa.CheckConstraint('text IS NULL OR char_length(text) <= 2000', name=op.f('ck_messages_text_length')),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_messages_conversation_id_conversations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_messages_plan_id_plans'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['reply_to_id'], ['messages.id'], name=op.f('fk_messages_reply_to_id_messages'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['sender_guest_id'], ['guests.id'], name=op.f('fk_messages_sender_guest_id_guests'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['sender_user_id'], ['users.id'], name=op.f('fk_messages_sender_user_id_users'), ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages')),
    sa.UniqueConstraint('conversation_id', 'client_msg_id', name=op.f('uq_messages_conversation_id_client_msg_id'))
    )
    op.create_index('ix_messages_conversation_id_id', 'messages', ['conversation_id', 'id'], unique=False)
    op.create_index(op.f('ix_messages_plan_id'), 'messages', ['plan_id'], unique=False)
    op.create_table('plan_participants',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('guest_id', sa.UUID(), nullable=True),
    sa.Column('is_organizer', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('response_status', sa.Text(), server_default=sa.text("'pending'"), nullable=False),
    sa.Column('responded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('plus_ones', sa.SmallInteger(), server_default=sa.text('0'), nullable=False),
    sa.Column('plan_prefs', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('plan_prefs_source', sa.Text(), nullable=True),
    sa.Column('invited_by', sa.UUID(), nullable=True),
    sa.Column('last_reminded_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('attended', sa.Boolean(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("plan_prefs_source IN ('self', 'stated_by_friend')", name=op.f('ck_plan_participants_plan_prefs_source_valid')),
    sa.CheckConstraint("response_status IN ('pending', 'accepted', 'declined')", name=op.f('ck_plan_participants_response_status_valid')),
    sa.CheckConstraint('(user_id IS NULL) <> (guest_id IS NULL)', name=op.f('ck_plan_participants_user_xor_guest')),
    sa.CheckConstraint('plus_ones BETWEEN 0 AND 10', name=op.f('ck_plan_participants_plus_ones_range')),
    sa.ForeignKeyConstraint(['guest_id'], ['guests.id'], name=op.f('fk_plan_participants_guest_id_guests'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['invited_by'], ['users.id'], name=op.f('fk_plan_participants_invited_by_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_participants_plan_id_plans'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_plan_participants_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plan_participants')),
    sa.UniqueConstraint('plan_id', 'guest_id', name=op.f('uq_plan_participants_plan_id_guest_id')),
    sa.UniqueConstraint('plan_id', 'id', name=op.f('uq_plan_participants_plan_id_id')),
    sa.UniqueConstraint('plan_id', 'user_id', name=op.f('uq_plan_participants_plan_id_user_id'))
    )
    op.create_index(op.f('ix_plan_participants_plan_id'), 'plan_participants', ['plan_id'], unique=False)
    op.create_index('ix_plan_participants_user_status', 'plan_participants', ['user_id', 'response_status'], unique=False)
    op.create_index('uq_plan_participants_one_organizer', 'plan_participants', ['plan_id'], unique=True, postgresql_where=sa.text('is_organizer'))
    op.create_table('availability_slots',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('participant_id', sa.UUID(), nullable=False),
    sa.Column('start_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('end_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('end_at > start_at', name=op.f('ck_availability_slots_end_after_start')),
    sa.ForeignKeyConstraint(['participant_id'], ['plan_participants.id'], name=op.f('fk_availability_slots_participant_id_plan_participants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_availability_slots_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_availability_slots'))
    )
    op.create_index(op.f('ix_availability_slots_plan_id'), 'availability_slots', ['plan_id'], unique=False)
    op.create_table('event_registrations',
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('participant_id', sa.UUID(), nullable=False),
    sa.Column('option_id', sa.UUID(), nullable=False),
    sa.Column('status', sa.Text(), server_default=sa.text("'not_registered'"), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("status IN ('not_registered', 'registered', 'waitlisted', 'approval_pending', 'rejected')", name=op.f('ck_event_registrations_status_valid')),
    sa.ForeignKeyConstraint(['option_id'], ['plan_options.id'], name=op.f('fk_event_registrations_option_id_plan_options'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['participant_id'], ['plan_participants.id'], name=op.f('fk_event_registrations_participant_id_plan_participants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_event_registrations_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'participant_id', name=op.f('pk_event_registrations'))
    )
    op.create_table('plan_suggestions',
    sa.Column('id', sa.UUID(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('participant_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('proposed_start_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('proposed_option_id', sa.UUID(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.Text(), server_default=sa.text("'open'"), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('time', 'venue', 'other')", name=op.f('ck_plan_suggestions_kind_valid')),
    sa.CheckConstraint("status IN ('open', 'accepted', 'dismissed')", name=op.f('ck_plan_suggestions_status_valid')),
    sa.CheckConstraint('note IS NULL OR char_length(note) <= 500', name=op.f('ck_plan_suggestions_note_length')),
    sa.ForeignKeyConstraint(['participant_id'], ['plan_participants.id'], name=op.f('fk_plan_suggestions_participant_id_plan_participants'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_suggestions_plan_id_plans'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['proposed_option_id'], ['plan_options.id'], name=op.f('fk_plan_suggestions_proposed_option_id_plan_options'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_plan_suggestions'))
    )
    op.create_index(op.f('ix_plan_suggestions_plan_id'), 'plan_suggestions', ['plan_id'], unique=False)
    op.create_table('plan_summaries',
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('covers_until_msg_id', sa.BigInteger(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['covers_until_msg_id'], ['messages.id'], name=op.f('fk_plan_summaries_covers_until_msg_id_messages'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_summaries_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', name=op.f('pk_plan_summaries'))
    )
    op.create_table('plan_votes',
    sa.Column('plan_id', sa.UUID(), nullable=False),
    sa.Column('participant_id', sa.UUID(), nullable=False),
    sa.Column('option_id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['plan_id', 'option_id'], ['plan_options.plan_id', 'plan_options.id'], name='fk_plan_votes_option_same_plan', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id', 'participant_id'], ['plan_participants.plan_id', 'plan_participants.id'], name='fk_plan_votes_participant_same_plan', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['plan_id'], ['plans.id'], name=op.f('fk_plan_votes_plan_id_plans'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('plan_id', 'participant_id', name=op.f('pk_plan_votes'))
    )
    op.create_index('ix_plan_votes_plan_option', 'plan_votes', ['plan_id', 'option_id'], unique=False)
    op.create_foreign_key('fk_plans_selected_option_id_plan_options', 'plans', 'plan_options', ['selected_option_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint('fk_plans_selected_option_id_plan_options', 'plans', type_='foreignkey')
    op.drop_table('plan_votes')
    op.drop_table('plan_summaries')
    op.drop_table('plan_suggestions')
    op.drop_table('event_registrations')
    op.drop_table('availability_slots')
    op.drop_table('plan_participants')
    op.drop_table('messages')
    op.drop_table('guests')
    op.drop_table('bookings')
    op.drop_table('venue_feedback')
    op.drop_table('plan_options')
    op.drop_table('plan_invites')
    op.drop_table('notifications')
    op.drop_table('memory_suggestions')
    op.drop_table('conversations')
    op.drop_table('activity_events')
    op.drop_table('plans')
    op.drop_table('group_members')
    op.drop_table('user_signals')
    op.drop_table('user_sessions')
    op.drop_table('user_preferences')
    op.drop_table('password_reset_tokens')
    op.drop_table('groups')
    op.drop_table('friends')
    op.drop_table('consents')
    op.drop_table('calendar_connections')
    op.drop_table('users')
