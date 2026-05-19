"""
State Translator — Backend SupervisorState → Intelligence Layer SupervisorState.

Called by AIOrchestrator before graph.ainvoke() when AI_MOCK_MODE=False.
Converts the backend's dataclass-based state into the intelligence layer's
TypedDict + Pydantic model shape.

Responsibilities:
  1. Convert message dicts to LangChain HumanMessage/AIMessage objects
  2. Build intelligence layer SessionContext Pydantic model
  3. Restore InteractionState from _interaction_state in world_model JSON
  4. Build TurnExtraction with computed image signal fields
  5. Build intelligence layer WorldModel including all fields
  6. Return fully assembled intelligence layer SupervisorState TypedDict

Never raises — errors produce safe defaults and are logged.
"""

import logging
from typing import Optional, Any

from langchain_core.messages import AIMessage, HumanMessage

from app.ai.state import SupervisorState as BackendSupervisorState
from app.services.image_path_resolver import ImagePathResolver
from app.services.storage import infer_image_source_from_path

logger = logging.getLogger(__name__)


class BackendToIntelligenceTranslator:
    """
    Converts a backend SupervisorState dataclass to the intelligence layer's
    SupervisorState TypedDict for graph.ainvoke().

    One instance can be reused across turns — it holds only stateless helpers.
    """

    def __init__(self):
        self._image_resolver = ImagePathResolver()

    async def translate(
        self,
        backend_state: BackendSupervisorState,
    ) -> dict:
        """
        Translate a backend SupervisorState to an intelligence layer SupervisorState.

        Returns a plain dict matching the SupervisorState TypedDict shape.
        graph.ainvoke() accepts this dict directly.

        Args:
            backend_state: Fully assembled backend state from ContextAssembler.
                           Must have raw_world_model_json populated (PRD v2.5 Change 2).

        Returns:
            dict matching intelligence layer SupervisorState TypedDict.
        """
        # Import intelligence layer types here — not at module level.
        # This is intentional: the intelligence layer is imported only when
        # AI_MOCK_MODE=False. Importing at module level would crash Sub-Phase 1.
        from recommender.agents.supervisor.state import (
            ExecutionMetadata,
            InteractionState,
            PendingPushback,
            SessionContext as ILSessionContext,
            TurnExtraction,
            WorldModel as ILWorldModel,
            ZoneSession,
        )
        from recommender.graph_schema import ImageRecord, ImageSchema

        raw = backend_state.raw_world_model_json or {}

        messages = self._build_messages(backend_state)
        session = self._build_session(backend_state, ILSessionContext)
        interaction = self._build_interaction(
            raw, backend_state, InteractionState, PendingPushback, ZoneSession
        )
        turn_extraction = self._build_turn_extraction(
            backend_state, raw, interaction, TurnExtraction
        )
        world_model = await self._build_world_model(
            backend_state, raw, ImageRecord, ImageSchema, ILWorldModel, ZoneSession
        )

        return {
            "messages": messages,
            "session": session,
            "interaction": interaction,
            "turn_extraction": turn_extraction,
            "world_model": world_model,
            "metadata": ExecutionMetadata(),
            "last_tool_agent_error": None,
        }

    # ══════════════════════════════════════════════════════════════════════════
    # Field builders
    # ══════════════════════════════════════════════════════════════════════════

    def _build_messages(self, backend_state: BackendSupervisorState) -> list:
        """
        Convert backend message dicts to LangChain message objects.

        Backend messages: {"role": "user"|"assistant", "content": "...", "created_at": "..."}

        Conversion rules:
          role="user"      → HumanMessage(content=content)
          role="assistant" → AIMessage(content=content)
          role="system"    → SKIP (injected by supervisor_node via MCP at runtime)
          content=""       → SKIP for assistant (defence in depth after Change 2.2)
        """
        messages = []
        for msg in backend_state.messages:
            role = msg.get("role", "")
            content = msg.get("content", "")

            if role == "user":
                messages.append(HumanMessage(content=content))
            elif role == "assistant":
                if not content:
                    continue
                messages.append(AIMessage(content=content))
            # system → skip

        return messages

    def _build_session(self, backend_state: BackendSupervisorState, ILSessionContext):
        """
        Build intelligence layer SessionContext from backend SessionContext.

        Field mapping (backend → intelligence layer):
          session.user_id     → user_id     (str, direct copy)
          session.tier        → tier        (str, direct copy — same Literal values)
          session.preferences → preferences (dict, direct copy; None → {})
        """
        return ILSessionContext(
            user_id=backend_state.session.user_id,
            tier=backend_state.session.tier,
            preferences=backend_state.session.preferences or {},
        )

    def _build_interaction(
        self,
        raw: dict,
        backend_state: BackendSupervisorState,
        InteractionState,
        PendingPushback,
        ZoneSession,
    ):
        """
        Restore InteractionState from _interaction_state in raw world_model JSON.

        First turn (no _interaction_state stored): returns a fresh InteractionState
        with turn_count from backend TurnSignals.

        Subsequent turns: restores all stored fields. PendingPushback is a nested
        Pydantic model and is validated separately.

        current_zone, pending_zones, and active_zone_ids are ALWAYS re-derived
        from the restored zone_sessions — they are never read directly from
        _interaction_state. This guarantees consistency and prevents drift when
        zone_sessions are updated by the graph between turns.
        """
        stored = raw.get("_interaction_state", {})
        zone_sessions_raw = raw.get("_zone_sessions", {})

        # Parse zone_sessions for deriving current_zone and pending_zones
        zone_sessions: dict = {}
        for zid, zdata in zone_sessions_raw.items():
            try:
                zone_sessions[zid] = ZoneSession.model_validate(zdata)
            except Exception:
                logger.warning(
                    "StateTranslator._build_interaction: "
                    "failed to parse ZoneSession for zone_id='%s' — skipping",
                    zid,
                )

        if not stored:
            # First turn — fresh InteractionState
            return InteractionState(
                turn_count=backend_state.turn_signals.turn_count,
                active_zone_id=None,
                clarification_needed=False,
                clarification_question=None,
                pending_pushback=None,
                pending_zones=[],
                active_zone_ids=[],
                current_zone=None,
                intent=None,
                query_relation=None,
            )

        active_zone_id: Optional[str] = stored.get("active_zone_id")

        # Restore PendingPushback (nested Pydantic model)
        pending_pushback = None
        pb_data = stored.get("pending_pushback")
        if pb_data:
            try:
                pending_pushback = PendingPushback.model_validate(pb_data)
            except Exception:
                logger.warning(
                    "StateTranslator._build_interaction: "
                    "failed to parse PendingPushback — clearing it"
                )

        # Derive current_zone from zone_sessions (authoritative source)
        current_zone: Optional[dict] = None
        if active_zone_id and active_zone_id in zone_sessions:
            current_zone = zone_sessions[active_zone_id].zone_request

        # Derive pending_zones from zone_sessions (authoritative source)
        pending_zones: list[dict] = [
            s.zone_request
            for s in zone_sessions.values()
            if s.status == "unstarted" and s.zone_request is not None
        ]

        # Derive active_zone_ids from active_zone_id
        active_zone_ids: list[str] = [active_zone_id] if active_zone_id else []

        return InteractionState(
            turn_count=stored.get("turn_count", backend_state.turn_signals.turn_count),
            active_zone_id=active_zone_id,
            clarification_needed=stored.get("clarification_needed", False),
            clarification_question=stored.get("clarification_question"),
            pending_pushback=pending_pushback,
            pending_zones=pending_zones,
            active_zone_ids=active_zone_ids,
            current_zone=current_zone,
            intent=stored.get("intent"),
            query_relation=stored.get("query_relation"),
        )

    def _build_turn_extraction(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        interaction,
        TurnExtraction,
    ):
        """
        Build TurnExtraction with image signal fields computed fresh each turn.

        Fields set:
          new_image_detected       ← backend turn_signals.has_new_image
          current_image_hash       ← file_hash of first image in current_attachments;
                                     None if no image attachments this turn
          active_zone_image_changed ← computed (see logic below)
          query_relation           ← "continuation" (default; classification_node sets)
          raw_result               ← None (extraction_node sets)
          target_zone_id           ← None (classification_node sets on zone_transition)
          switch_back_to_turn      ← None (classification_node sets on context_switch_back)

        active_zone_image_changed logic:
          None  — no active zone; comparison not applicable
          False — no new image this turn (has_new_image=False)
          None  — active zone has no prior hash; merge_node treats as first-ever
                  image for this zone and links it
          False — new image hash matches stored hash for active zone
          True  — new image hash differs from stored hash for active zone
        """
        current_image_hash: Optional[str] = None
        for att in backend_state.current_attachments:
            if att.get("mime_type", "").startswith("image/"):
                current_image_hash = att.get("file_hash")
                break

        active_zone_id = getattr(interaction, "active_zone_id", None)
        zone_image_hashes = raw.get("_zone_image_hashes", {})
        active_zone_image_changed: Optional[bool] = None

        if active_zone_id is None:
            active_zone_image_changed = None
        elif not backend_state.turn_signals.has_new_image:
            active_zone_image_changed = False
        elif active_zone_id not in zone_image_hashes:
            active_zone_image_changed = None  # First image for this zone
        else:
            active_zone_image_changed = (
                current_image_hash != zone_image_hashes[active_zone_id]
            )

        return TurnExtraction(
            raw_result=None,
            query_relation="continuation",
            new_image_detected=backend_state.turn_signals.has_new_image,
            active_zone_image_changed=active_zone_image_changed,
            current_image_hash=current_image_hash,
            switch_back_to_turn=None,
            target_zone_id=None,
        )

    async def _build_world_model(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        ImageRecord,
        ImageSchema,
        ILWorldModel,
        ZoneSession,
    ):
        """
        Build intelligence layer WorldModel from backend WorldModel + raw JSON.

        Every field is accounted for — see the persistence table in the PRD header
        for the authoritative source of each field.
        """
        wm = backend_state.world_model

        # Fields copied directly from backend WorldModel
        current_extraction = wm.current_extraction
        extraction_history = wm.extraction_history or {}
        entities = wm.entities or {}
        constraints = wm.constraints or {}
        current_recommendation = wm.current_recommendation
        result_history = wm.result_history or []

        # Fields restored from _prefixed JSON keys
        zone_image_hashes: dict = raw.get("_zone_image_hashes", {})
        zones_surface_objects_bbox: dict = raw.get("_zones_surface_objects_bbox", {})
        inpainted_images: Optional[dict] = raw.get("_inpainted_images") or None

        # placement_slots: persistent across turns (NOT ephemeral).
        # cleanup_node does NOT clear this. Restored from _placement_slots.
        placement_slots: Optional[dict] = raw.get("_placement_slots") or None

        # Zone sessions
        zone_sessions_raw = raw.get("_zone_sessions", {})
        zone_sessions: Optional[dict] = None
        if zone_sessions_raw:
            zone_sessions = {}
            for zone_id, zone_data in zone_sessions_raw.items():
                try:
                    zone_sessions[zone_id] = ZoneSession.model_validate(zone_data)
                except Exception:
                    logger.warning(
                        "StateTranslator._build_world_model: "
                        "failed to parse ZoneSession for zone_id='%s' — skipping",
                        zone_id,
                    )

        # Images dict — built from prior metadata + current attachments
        images = await self._build_images(
            backend_state, raw, ImageRecord, ImageSchema
        )

        return ILWorldModel(
            current_extraction=current_extraction,
            extraction_history=extraction_history,
            zone_image_hashes=zone_image_hashes,
            images=images if images else None,
            current_recommendation=current_recommendation,
            result_history=result_history,
            entities=entities,
            constraints=constraints,
            zones_surface_objects_bbox=zones_surface_objects_bbox,
            inpainted_images=inpainted_images,
            placement_slots=placement_slots,
            zone_sessions=zone_sessions,
            # Ephemeral — always None at turn start (cleanup_node clears per zone):
            plant_candidates=None,
            plant_placement=None,
        )

    async def _build_images(
        self,
        backend_state: BackendSupervisorState,
        raw: dict,
        ImageRecord,
        ImageSchema,
    ) -> Optional[dict]:
        """
        Build the intelligence layer images dict from two sources:

        SOURCE 1 — _images_metadata (prior turns)
        -----------------------------------------
        Each entry in _images_metadata is keyed by string image index and contains:
          image_id         — string identifier for the image
          file_url         — original upload URL
          file_hash        — SHA-256 hex digest
          image_analysed   — bool; True if image_analysis_node has run on it
          depth_image_path — local filesystem path to the generated depth map.
                             Null/absent if depth map generation has not run or
                             failed. Must be restored into ImageSchema.depth_image
                             so downstream tools (perform_placement_identification,
                             inpainting) can access the depth map on turn 2+.

        The original_image local path is re-resolved via ImagePathResolver every
        turn because S3/MySQL temp file paths may change across server restarts.
        The depth_image_path is stable on local disk — no re-resolution needed.

        SOURCE 2 — current_attachments (this turn)
        ------------------------------------------
        Only image attachments (mime_type starts with "image/") are included.
        Deduplicated against _images_metadata by file_hash.
        New images get index = max(prior_indices) + 1; first image gets index 0.

        ImageRecord fields set on every record:
          image_id        — from metadata or derived from upload_id
          image_path      — resolved local filesystem path; empty string "" (not
                            None) if resolution fails — prevents AttributeError
                            before FileNotFoundError in the intelligence layer
          image_hash      — SHA-256 file_hash from upload metadata
          image_analysed  — True for prior analysed images; False for all new uploads

        ImageSchema fields set:
          original_image   — ImageRecord for the room photo
          depth_image      — ImageRecord pointing to the depth map; restored from
                             depth_image_path in _images_metadata for prior images;
                             None for current-turn images (not yet analysed)
          mask_image       — None (set by inpainting pipeline, not by translator)
          compressed_image — None (set by pipeline, not by translator)

        Returns None if no images exist.
        """
        images_metadata: dict = raw.get("_images_metadata", {})
        known_hashes: set[str] = set()
        images: dict = {}
        max_existing_index = -1

        # ── Build from prior _images_metadata ─────────────────────────────────
        for idx_str, meta in images_metadata.items():
            try:
                idx = int(idx_str)
            except (ValueError, TypeError):
                logger.warning(
                    "StateTranslator._build_images: "
                    "non-integer image index '%s' in _images_metadata — skipping",
                    idx_str,
                )
                continue

            max_existing_index = max(max_existing_index, idx)

            image_path = meta.get("image_path") or meta.get("file_url", "")
            file_url = meta.get("file_url") or image_path
            file_hash = meta.get("file_hash", "")
            image_id = meta.get("image_id", file_hash or f"img_{idx}")
            image_analysed = bool(meta.get("image_analysed", False))
            depth_image_path: Optional[str] = meta.get("depth_image_path") or None
            image_source = meta.get("image_source") or infer_image_source_from_path(image_path)
            dimensions = meta.get("dimensions") or {"width": 0, "height": 0}

            if file_hash:
                known_hashes.add(file_hash)

            # Re-resolve local path — S3/MySQL temp paths may change across restarts
            local_path: str = await self._image_resolver.resolve(
                file_url=file_url,
                file_hash=file_hash or None,
            ) or ""
            # "" not None — prevents AttributeError before FileNotFoundError

            if not local_path:
                logger.warning(
                    "StateTranslator._build_images: "
                    "could not resolve local path for prior image idx=%d url='%s' "
                    "— image_analysis_node will fail for this image if it re-runs",
                    idx,
                    file_url[:80],
                )

            original_record = self._build_image_record(
                ImageRecord=ImageRecord,
                image_id=image_id,
                image_path=image_path,
                image_hash=file_hash or None,
                image_analysed=image_analysed,
                image_source=image_source,
                image_base64=None,
                image_dimension=(
                    int(dimensions.get("width", 0)),
                    int(dimensions.get("height", 0)),
                ),
            )

            # Restore depth_image from stored path (required by downstream tools)
            depth_record = None
            if depth_image_path:
                depth_record = self._build_image_record(
                    ImageRecord=ImageRecord,
                    image_id=f"{image_id}_depthmap",
                    image_path=depth_image_path,
                    image_hash=None,
                    image_analysed=True,
                    image_source="local",
                    image_base64=None,
                    image_dimension=(0, 0),
                )

            images[idx] = ImageSchema(
                original_image=original_record,
                depth_image=depth_record,
                mask_image=None,
                compressed_image=None,
            )

        # ── Add new images from current turn attachments ───────────────────────
        next_index = max_existing_index + 1

        for att in backend_state.current_attachments:
            mime = att.get("mime_type", "")
            if not mime.startswith("image/"):
                continue

            file_hash = att.get("file_hash", "")
            if file_hash and file_hash in known_hashes:
                logger.debug(
                    "StateTranslator._build_images: "
                    "attachment hash '%s' already in images dict — deduplicating",
                    file_hash[:16] if file_hash else "?",
                )
                continue

            image_path = att.get("image_path") or att.get("file_url") or ""
            image_source = att.get("image_source") or infer_image_source_from_path(image_path)
            if not image_path:
                logger.warning(
                    "StateTranslator._build_images: "
                    "attachment upload_id='%s' has no image_path — "
                    "image_analysis_node will fail if it tries to open this image",
                    att.get("upload_id", "?"),
                )

            upload_id = att.get("upload_id", "")
            image_id = f"img_{upload_id}" if upload_id else f"img_{next_index}"

            images[next_index] = ImageSchema(
                original_image=self._build_image_record(
                    ImageRecord=ImageRecord,
                    image_id=image_id,
                    image_path=image_path,
                    image_hash=file_hash or None,
                    image_analysed=False,
                    image_source=image_source,
                    image_base64=None,
                    image_dimension=(
                        int(att.get("dimensions", {}).get("width", 0)),
                        int(att.get("dimensions", {}).get("height", 0)),
                    ),
                ),
                depth_image=None,  # Not yet generated
                mask_image=None,
                compressed_image=None,
            )

            if file_hash:
                known_hashes.add(file_hash)

            next_index += 1

        return images if images else None

    def _build_image_record(self, ImageRecord, **kwargs):
        """Build ImageRecord while tolerating schema differences between package versions."""
        fields = getattr(ImageRecord, "model_fields", {})
        filtered = {k: v for k, v in kwargs.items() if k in fields}
        return ImageRecord(**filtered)

