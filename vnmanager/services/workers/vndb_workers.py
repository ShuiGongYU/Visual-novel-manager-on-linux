from PySide6.QtCore import Signal

from core.vndb_manager import VndbManager
from services.managed_thread import ManagedThread


class VndbWorker(ManagedThread):
    # Signal that sends (game_name, results_list)
    finished = Signal(str, list)

    def __init__(self, game_name, vndb_id, current_cover_path=""):
        super().__init__()
        self.game_name = game_name
        self.vndb_id = vndb_id
        self.current_cover_path = current_cover_path

    def run(self):
        # Fetch by vndb id individually
        results = VndbManager.fetch_and_store_vn(vndb_id=self.vndb_id, current_cover_path=self.current_cover_path)
        self.finished.emit(self.game_name, results or [])


class VndbSearchWorker(ManagedThread):
    results_ready = Signal(str, list, bool)

    def __init__(self, search_term):
        super().__init__()
        self.search_term = search_term
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        # Fetch using the name parameter
        results, has_more = VndbManager.search_vn_temp(self.search_term, is_cancelled=lambda: self._cancelled)
        if not self._cancelled:
            self.results_ready.emit(self.search_term, results, has_more)


class VndbReleaseImagesWorker(ManagedThread):
    images_ready = Signal(list)

    def __init__(self, vndb_id, main_cover_url=None):
        super().__init__()
        self.vndb_id = vndb_id
        self.main_cover_url = main_cover_url
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        paths = VndbManager.fetch_release_images_temp(
            self.vndb_id,
            self.main_cover_url,
            is_cancelled=lambda: self._cancelled,
        )
        if not self._cancelled:
            self.images_ready.emit(paths)


class VndbDevelopersBatchWorker(ManagedThread):
    """后台按批次从 VNDB 查询开发商名称列表。"""

    batch_finished = Signal(object)

    def __init__(self, vndb_ids: list[str]):
        super().__init__()
        self.vndb_ids = list(vndb_ids)

    def run(self):
        result = VndbManager.fetch_developers_batch(self.vndb_ids)
        self.batch_finished.emit(result)
