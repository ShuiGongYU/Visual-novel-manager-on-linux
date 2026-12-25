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


def test_aggregate_worker_auto_match_uses_configured_threshold():
    base = "abcdefghijklmnopqrst"
    cand_085 = "abcdefghijklmnopqzzz"  # 0.85

    class _MatchProvider:
        source = "vndb"

        def search(self, _name: str):
            return [MetadataHit(source="vndb", id="v1", title=cand_085)]

        def fetch(self, item_id: str, cancel_event=None):
            return MetadataRecord(source="vndb", id=item_id, title=cand_085)

    worker_ok = MetadataAggregateWorker(base, match_threshold=0.85, providers={"vndb": _MatchProvider()})
    rec_ok, reason_ok = worker_ok._auto_match_and_fetch("vndb", _MatchProvider(), [base])
    assert rec_ok is not None and reason_ok == ""

    worker_fail = MetadataAggregateWorker(base, match_threshold=0.90, providers={"vndb": _MatchProvider()})
    rec_fail, reason_fail = worker_fail._auto_match_and_fetch("vndb", _MatchProvider(), [base])
    assert rec_fail is None and reason_fail == "no_match"
