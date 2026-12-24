from core import memory


def test_allocator_helpers_are_noop_without_glibc(monkeypatch):
    monkeypatch.setattr(memory, "_libc_function", lambda name: None)
    assert memory.configure_allocator() is False
    assert memory.release_free_memory() is False


def test_configure_allocator_sets_all_limits(monkeypatch):
    calls = []

    class _FakeMallopt:
        def __call__(self, option, value):
            calls.append((option, value))
            return 1

    monkeypatch.setattr(memory, "_libc_function", lambda name: _FakeMallopt())
    assert memory.configure_allocator() is True
    assert {option for option, _ in calls} == {-1, -3, -8}


def test_libc_function_missing_symbol_returns_none():
    assert memory._libc_function("vnmanager_no_such_symbol") is None
