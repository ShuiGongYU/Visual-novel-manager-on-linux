import concurrent.futures
import logging
import os

import requests
from PySide6.QtCore import Signal

from core import config
from core.steamgrid_manager import SteamGridDbManager
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)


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


class SgdbAutocompleteWorker(ManagedThread):
    """Searches SteamGridDB and fetches 1 grid per result to use as a thumbnail."""
    results_ready = Signal(str, list)

    def __init__(self, search_term):
        super().__init__()
        self.search_term = search_term
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        api_key = SteamGridDbManager._get_api_key()
        if not api_key:
            if not self._cancelled:
                self.results_ready.emit(self.search_term, [])
            return

        # Search games natively through SGDB manager
        games = SteamGridDbManager.search_games(self.search_term, api_key)
        if self._cancelled or not games:
            if not self._cancelled:
                self.results_ready.emit(self.search_term, [])
            return

        games = games[:6]

        temp_dir = config.TEMP_COVERS
        temp_dir.mkdir(parents=True, exist_ok=True)
        session = requests.Session()

        def fetch_and_download_grid(game):
            if self._cancelled:
                return game

            game_id = game["id"]

            # Fetch grids for this game to get a thumbnail
            try:
                grid_url = f"{SteamGridDbManager.SGDB_API_URL}/grids/game/{game_id}"

                api_headers = SteamGridDbManager._headers(api_key)
                res = session.get(grid_url, headers=api_headers, timeout=5)
                res.raise_for_status()
                data = res.json()

                if data.get("success") and data.get("data"):
                    first_grid = data["data"][0]
                    thumb_url = first_grid.get("thumb") or first_grid.get("url")

                    if thumb_url:
                        ext = os.path.splitext(thumb_url)[1] or ".jpg"
                        target = temp_dir / f"sgdb_thumb_{game_id}{ext}"

                        if target.exists():
                            game["local_temp_path"] = str(target)
                        else:
                            # Fetch the actual image without the API key header
                            img_res = session.get(thumb_url, timeout=5)
                            img_res.raise_for_status()
                            with open(target, 'wb') as f:
                                f.write(img_res.content)
                            game["local_temp_path"] = str(target)
            except Exception as e:
                logger.debug(f"[SGDB Autocomplete] Failed to fetch grid thumb for {game.get('name')}: {e}")

            return game

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(fetch_and_download_grid, games))

        if not self._cancelled:
            self.results_ready.emit(self.search_term, results)
