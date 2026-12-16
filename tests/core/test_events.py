import threading

from core.events import Event


def test_subscribe_and_emit():
    event = Event()
    received = []

    event.subscribe(lambda a, b: received.append((a, b)))
    event.emit("hello", 42)

    assert received == [("hello", 42)]


def test_unsubscribe():
    event = Event()
    received = []
    cb = lambda x: received.append(x)

    event.subscribe(cb)
    event.emit(1)
    event.unsubscribe(cb)
    event.unsubscribe(cb)  # 重复取消订阅不应报错
    event.emit(2)

    assert received == [1]


def test_duplicate_subscribe_only_runs_once():
    event = Event()
    calls = []
    cb = lambda x: calls.append(x)

    event.subscribe(cb)
    event.subscribe(cb)
    event.emit("once")

    assert calls == ["once"]


def test_callback_exception_does_not_block_others(caplog):
    event = Event()
    calls = []

    def bad_cb(x):
        raise RuntimeError("boom")

    def good_cb(x):
        calls.append(x)

    event.subscribe(bad_cb)
    event.subscribe(good_cb)
    event.emit("ok")

    assert calls == ["ok"]
    assert "boom" in caplog.text


def test_multithreaded_emit():
    event = Event()
    lock = threading.Lock()
    results = []

    def cb(idx):
        with lock:
            results.append(idx)

    event.subscribe(cb)
    threads = [threading.Thread(target=event.emit, args=(i,)) for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == list(range(50))
