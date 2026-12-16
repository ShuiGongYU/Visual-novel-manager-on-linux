from PySide6.QtCore import Signal

from core.steamgrid_manager import SteamGridDbManager
from services.managed_thread import ManagedThread


class SteamGridDbSearchWorker(ManagedThread):
    """Searches SteamGridDB by game name. Emits a list of game dicts."""
    results_ready = Signal(list)

    def __init__(self, search_term: str, api_key: str = ""):
        super().__init__()
        self.search_term = search_term
        self.api_key = api_key
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        results = SteamGridDbManager.search_games(self.search_term, self.api_key)
        if not self._cancelled:
            self.results_ready.emit(results)


class SteamGridDbImagesWorker(ManagedThread):
    """
    Fetches vertical grids and horizontal heroes for a given SteamGridDB game ID.
    Emits two lists: (grid_results, hero_results) where each item is a dict with
    local_path, full_url, style, author, etc.
    """
    images_ready = Signal(list, list)

    def __init__(self, game_id: int, game_name: str, api_key: str = ""):
        super().__init__()
        self.game_id = game_id
        self.game_name = game_name
        self.api_key = api_key
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        grids = SteamGridDbManager.fetch_grids_temp(
            self.game_id, self.api_key, is_cancelled=lambda: self._cancelled
        )
        heroes = SteamGridDbManager.fetch_heroes_temp(
            self.game_id, self.api_key, is_cancelled=lambda: self._cancelled
        )
        steam = SteamGridDbManager.fetch_steam_assets_temp(
            self.game_id, self.game_name, self.api_key, is_cancelled=lambda: self._cancelled
        )
        if not self._cancelled:
            self.images_ready.emit(grids, heroes + steam)


class SteamGridDbCoverWorker(ManagedThread):
    """Fetches and stores one automatic vertical cover for a saved game."""
    cover_ready = Signal(str, str, str)

    def __init__(self, game_name: str, game_id: int, api_key: str = ""):
        super().__init__()
        self.game_name = game_name
        self.game_id = game_id
        self.api_key = api_key

    def run(self):
        cover_path, source_url = SteamGridDbManager.fetch_and_store_primary_cover(
            self.game_id, self.api_key
        )
        self.cover_ready.emit(self.game_name, cover_path, source_url)
