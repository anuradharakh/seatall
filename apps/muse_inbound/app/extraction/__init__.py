from app.config import Settings
from app.extraction.base import EventExtractor, ExtractedEvent, ExtractionError
from app.extraction.heuristic import HeuristicEventExtractor


def build_extractor(settings: Settings) -> EventExtractor:
    if settings.event_extractor == "gemini":
        from app.extraction.gemini import GeminiEventExtractor  # needs requirements-llm.txt

        return GeminiEventExtractor(timezone=settings.timezone)
    return HeuristicEventExtractor(timezone=settings.timezone)


__all__ = ["EventExtractor", "ExtractedEvent", "ExtractionError", "build_extractor"]
