from core.system_utils import SystemUtils


def test_render_tuning_is_not_inherited_by_child_processes(monkeypatch):
    names = ("QSG_TRANSIENT_IMAGES", "QSG_ATLAS_WIDTH", "QSG_ATLAS_HEIGHT")
    for name in names:
        monkeypatch.setenv(name, "1")

    env = SystemUtils.get_clean_env()

    assert not any(name in env for name in names)
