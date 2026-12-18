from core.metadata.base import MetadataProvider
from core.metadata.matching import (
    SAME_GAME_SIMILARITY_THRESHOLD,
    are_same_game,
    max_title_similarity,
    normalize_title,
    title_similarity,
)
from core.metadata.merger import (
    METADATA_FIELDS,
    SUPPORTED_SOURCES,
    MetadataMerger,
    default_field_priorities,
    normalize_field_priorities,
    normalize_priority_order,
)
from core.metadata.models import MetadataHit, MetadataRecord

__all__ = [
    "METADATA_FIELDS",
    "MetadataHit",
    "MetadataMerger",
    "MetadataProvider",
    "MetadataRecord",
    "SAME_GAME_SIMILARITY_THRESHOLD",
    "SUPPORTED_SOURCES",
    "are_same_game",
    "default_field_priorities",
    "max_title_similarity",
    "normalize_field_priorities",
    "normalize_priority_order",
    "normalize_title",
    "title_similarity",
]
