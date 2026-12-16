"""Central operating-system capabilities used by the UI and backends."""
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

class Feature(Enum):
    ADVANCED_SETTINGS = auto()
    EMULATION = auto()
    PREFIXES = auto()
    RUNNERS = auto()
    WINE_CONFIGURATION = auto()
    REGISTRY_MANAGEMENT = auto()
    NETWORK_ISOLATION = auto()
    GAMESCOPE = auto()
    RT_UPSCALER = auto()
    STEAM_SHORTCUTS = auto()
    DESKTOP_SHORTCUTS = auto()
    TIMETRACKING = auto()
    SAVEDATA = auto()
    GDRIVE = auto()

@dataclass(frozen=True)
class PlatformProfile:
    name: str
    features: frozenset[Feature]

    def supports(self, feature: Feature) -> bool:
        return feature in self.features

LINUX_PROFILE = PlatformProfile("linux", frozenset(Feature))

CURRENT_PLATFORM = LINUX_PROFILE

def get_data_dir() -> Path:
    """Return a stable writable data location without changing Linux installs."""
    return Path.home() / ".local" / "share" / "lvnm"
