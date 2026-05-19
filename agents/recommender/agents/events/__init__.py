"""
recommender.agents.events
~~~~~~~~~~~~~~~~~~~~~~~~~
All FloraMind custom event dataclasses for use with AgentEventEmitter.

Import from here:
    from recommender.agents.events import SupervisorToolCalledEvent, PlantSearchCompleteEvent
"""

from recommender.agents.events.definitions import (
    # Supervisor
    SupervisorLlmStartEvent,
    SupervisorLlmEndEvent,
    SupervisorToolCalledEvent,
    SupervisorPushbackEvent,
    SupervisorOverrideAcceptedEvent,
    SupervisorClarificationRequestedEvent,
    SupervisorResponseEvent,
    # Classification
    ClassificationStartedEvent,
    ClassificationCompleteEvent,
    # Extraction
    ExtractionStartedEvent,
    ExtractionCompleteEvent,
    # Image analysis
    ImageAnalysisStartedEvent,
    ImageAnalysisCompleteEvent,
    # Merge
    MergeIntentResolvedEvent,
    MergeZoneTransitionEvent,
    MergeWorkspaceClearedEvent,
    MergeRefinementAppliedEvent,
    # Plant search (core level)
    PlantSearchStartedEvent,
    PlantSearchCompleteEvent,
    PlantSearchErrorEvent,
    # Plant search (subagent level)
    PlantDbFilterStartedEvent,
    PlantDbFilterCompleteEvent,
    # Placement detection (core level)
    PlacementDetectionStartedEvent,
    PlacementDetectionCompleteEvent,
    PlacementDetectionErrorEvent,
    # Placement detection (subagent level)
    DesignAreasFoundEvent,
    DesignSlotsBestEvent,
    # Strategic placement (core level)
    PlacementStrategyStartedEvent,
    PlacementStrategyCompleteEvent,
    PlacementStrategyErrorEvent,
    # Strategic placement (subagent level)
    StrategyLlmStartEvent,
    StrategyLlmCompleteEvent,
    # Inpaint (core level)
    InpaintStartedEvent,
    InpaintCompleteEvent,
    InpaintErrorEvent,
    # Inpaint (subagent level)
    InpaintSpotDoneEvent,
    # Full pipeline
    PipelineStartedEvent,
    PipelineStepCompleteEvent,
    PipelineCompleteEvent,
    PipelineErrorEvent,
)

__all__ = [
    "SupervisorLlmStartEvent",
    "SupervisorLlmEndEvent",
    "SupervisorToolCalledEvent",
    "SupervisorPushbackEvent",
    "SupervisorOverrideAcceptedEvent",
    "SupervisorClarificationRequestedEvent",
    "SupervisorResponseEvent",
    "ClassificationStartedEvent",
    "ClassificationCompleteEvent",
    "ExtractionStartedEvent",
    "ExtractionCompleteEvent",
    "ImageAnalysisStartedEvent",
    "ImageAnalysisCompleteEvent",
    "MergeIntentResolvedEvent",
    "MergeZoneTransitionEvent",
    "MergeWorkspaceClearedEvent",
    "MergeRefinementAppliedEvent",
    "PlantSearchStartedEvent",
    "PlantSearchCompleteEvent",
    "PlantSearchErrorEvent",
    "PlantDbFilterStartedEvent",
    "PlantDbFilterCompleteEvent",
    "PlacementDetectionStartedEvent",
    "PlacementDetectionCompleteEvent",
    "PlacementDetectionErrorEvent",
    "DesignAreasFoundEvent",
    "DesignSlotsBestEvent",
    "PlacementStrategyStartedEvent",
    "PlacementStrategyCompleteEvent",
    "PlacementStrategyErrorEvent",
    "StrategyLlmStartEvent",
    "StrategyLlmCompleteEvent",
    "InpaintStartedEvent",
    "InpaintCompleteEvent",
    "InpaintErrorEvent",
    "InpaintSpotDoneEvent",
    "PipelineStartedEvent",
    "PipelineStepCompleteEvent",
    "PipelineCompleteEvent",
    "PipelineErrorEvent",
]
