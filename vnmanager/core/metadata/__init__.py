from core.metadata.base import MetadataProvider
from core.metadata.matching import (
    SAME_GAME_SIMILARITY_THRESHOLD,
    are_same_game,
    max_title_similarity,
    normalize_title,
    title_similarity,
)
from core.metadata.merger import (
    SUPPORTED_SOURCES,
    MetadataMerger,
)
from core.metadata.models import MetadataHit, MetadataRecord

__all__ = [
    "MetadataHit",
    "MetadataMerger",
    "MetadataProvider",
    "MetadataRecord",
    "SAME_GAME_SIMILARITY_THRESHOLD",
    "SUPPORTED_SOURCES",
    "are_same_game",
    "max_title_similarity",
    "normalize_title",
    "title_similarity",
]
