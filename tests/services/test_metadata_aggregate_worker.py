import threading

from core.metadata.models import MetadataHit, MetadataRecord
from services.metadata.workers import MetadataAggregateWorker


class _FastProvider:
    def __init__(self, source: str, title: str, description: str):
        self.source = source
        self._title = title
        self._description = description

    def search(self, name: str):
        return [MetadataHit(source=self.source, id="1", title=self._title)]

    def fetch(self, item_id: str):
        return MetadataRecord(
            source=self.source,
            id=item_id,
            title=self._title,
            description=self._description,
        )


class _SlowProvider:
    source = "ymgal"

    def __init__(self):
        self.release = threading.Event()
        self.finished = threading.Event()

    def search(self, name: str):
        self.release.wait(timeout=10)
        self.finished.set()
        return [MetadataHit(source="ymgal", id="9", title=name)]

    def fetch(self, item_id: str):
        return MetadataRecord(source="ymgal", id=item_id, title="CLANNAD", description="YMGAL desc")


def test_aggregate_worker_preserves_slow_provider_without_wall_clock_kill(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "services.metadata.workers._download_cover_image",
        lambda url, prefix, timeout=10.0: "",
    )

    slow = _SlowProvider()
    worker = MetadataAggregateWorker(
        "CLANNAD",
        enabled_sources=["vndb", "bangumi", "ymgal"],
        language="zh_CN",
        timeout_seconds=1,
        providers={
            "vndb": _FastProvider("vndb", "CLANNAD", "VNDB desc"),
            "bangumi": _FastProvider("bangumi", "CLANNAD", "BGM desc"),
            "ymgal": slow,
        },
    )

    results = []
    worker.finished.connect(lambda name, payload: results.append((name, payload)))
    timer = threading.Timer(0.15, slow.release.set)
    timer.start()
    try:
        worker.run()
    finally:
        timer.cancel()
        slow.release.set()
        assert slow.finished.wait(timeout=5)

    assert len(results) == 1
    name, payload = results[0]
    assert name == "CLANNAD"
    record = payload["record"]
    assert record.description == "BGM desc"
    assert record.detail.descriptions["ymgal"] == "YMGAL desc"
    assert set(record.source_ids) == {"vndb", "bangumi", "ymgal"}
