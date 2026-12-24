import json
import time

from PySide6.QtCore import QMetaObject, QObject, Qt, Signal
from PySide6.QtTest import QTest

from app import QML_DIR
from core import config
from core.prefix_manager import PrefixManager
from services.prefix_service import PrefixService


def _wait_until(predicate, timeout_ms: int = 2000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        if predicate():
            return True
        QTest.qWait(15)
    return predicate()


def _seed_wine_and_proton():
    w = config.WINE_RUNNERS_DIR / "wine-10-amd64"
    (w / "bin").mkdir(parents=True)
    (w / "bin" / "wine").touch()

    p = config.PROTON_RUNNERS_DIR / "GE-Proton9-20"
    p.mkdir(parents=True)
    (p / "proton").touch()
    return w, p


def test_prefixes_page_and_editor_sheet_smoke_and_delete(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    w, p = _seed_wine_and_proton()
    nav = shell_fakes["nav"]
    win_ctrl = shell_fakes["win_ctrl"]
    prefixes = shell_fakes["prefixes"]
    editor = shell_fakes["prefix_editor"]
    console = shell_fakes["console"]

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        win_ctrl.set_environment_tab("prefixes")
        nav.activate("environment")
        assert _wait_until(lambda: main_win.findChild(QObject, "emptyPrefixesCard") is not None)
        empty_card = main_win.findChild(QObject, "emptyPrefixesCard")
        assert _wait_until(lambda: empty_card.property("visible") is True)

        # 写入测试 prefix 并刷新
        pfx_dir = config.PREFIXES_DIR / "vn-prefix"
        pfx_dir.mkdir(parents=True)
        config.PREFIXES_DATA.write_text(
            json.dumps(
                {
                    "vn-prefix": {
                        "name": "vn-prefix",
                        "path": str(pfx_dir),
                        "runner": str(w),
                        "type": "wine",
                        "codecs": "lavfilters",
                        "winetricks": "quartz",
                        "fonts": False,
                        "dpi": False,
                        "wayland": False,
                        "threetwop": True,
                        "update_date": "2026-12-10 12:00:00",
                    }
                }
            ),
            encoding="utf-8",
        )
        prefixes.refresh()
        list_view = main_win.findChild(QObject, "prefixesListView")
        assert _wait_until(lambda: list_view.property("visible") is True)

        # 搜索无结果提示
        prefixes.set_search_text("nonexistent")
        no_match = main_win.findChild(QObject, "noMatchPrefixesCard")
        assert _wait_until(lambda: no_match.property("visible") is True)
        prefixes.set_search_text("")
        assert _wait_until(lambda: list_view.property("visible") is True)

        # 选中打开右侧检查器与编辑弹窗
        inspector = main_win.findChild(QObject, "prefixInspectorDrawer")
        prefixes.select("vn-prefix")
        QMetaObject.invokeMethod(inspector, "open")
        assert _wait_until(lambda: inspector.property("opened") is True)

        edit_btn = main_win.findChild(QObject, "editPrefixButton")
        QMetaObject.invokeMethod(edit_btn, "click")
        sheet = main_win.findChild(QObject, "prefixEditorSheet")
        assert _wait_until(lambda: sheet.property("opened") is True)
        assert editor.mode == "edit"
        assert editor.threetwopVisible is True
        assert editor.threetwopLocked is True

        cancel_btn = main_win.findChild(QObject, "cancelPrefixEditorButton")
        QMetaObject.invokeMethod(cancel_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)

        # 创建模式下 proton runner 隐藏 32 位选项；提交进入控制台并关闭弹窗
        editor.openCreate()
        assert _wait_until(lambda: sheet.property("opened") is True)
        proton_idx = editor.runnerOptions.index("GE-Proton9-20")
        editor.set_runner_index(proton_idx)
        assert editor.threetwopVisible is False
        editor.set_name("new-pfx")
        monkeypatch.setattr(
            PrefixService,
            "plan_create",
            staticmethod(lambda data, ex: (ex.add_task(lambda logger: logger("ok"), {}, "Init"), PrefixManager(data["name"]))[1]),
        )
        submit_btn = main_win.findChild(QObject, "submitPrefixEditorButton")
        QMetaObject.invokeMethod(submit_btn, "click")
        assert _wait_until(lambda: sheet.property("opened") is False)
        assert _wait_until(lambda: console.succeeded is True)
        console.close()

        # 删除确认交互
        prefixes.select("vn-prefix")
        QMetaObject.invokeMethod(inspector, "open")
        assert _wait_until(lambda: inspector.property("opened") is True)
        del_btn = main_win.findChild(QObject, "deletePrefixButton")
        del_dlg = main_win.findChild(QObject, "deletePrefixDialog")
        QMetaObject.invokeMethod(del_btn, "click")
        assert _wait_until(lambda: del_dlg.property("opened") is True)
        confirm_btn = main_win.findChild(QObject, "confirmDeletePrefixButton")
        confirm_btn.confirmed.emit()
        assert _wait_until(lambda: prefixes.count == 0)
        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)


def test_runners_page_download_sheet_and_toolbar_search_sync(
    qapp, qml_engine, qml_create, shell_fakes, monkeypatch
):
    _seed_wine_and_proton()
    nav = shell_fakes["nav"]
    lib_vm = shell_fakes["library_vm"]
    prefixes = shell_fakes["prefixes"]
    runners = shell_fakes["runners"]

    class _FakeWorker(QObject):
        releasesReady = Signal(int, list, str)
        finished = Signal()

        def cancel(self):
            pass

        def start(self):
            pass

    workers: list[_FakeWorker] = []
    monkeypatch.setattr(
        "viewmodels.runners_vm.RunnerReleasesWorker",
        lambda mgr, page: (workers.append(w := _FakeWorker()), w)[1],
    )

    warnings = []
    conn = qml_engine.warnings.connect(lambda lst: warnings.extend(lst))
    try:
        main_win = qml_create(QML_DIR / "Main.qml")
        assert QTest.qWaitForWindowExposed(main_win)
        main_win.requestActivate()
        assert QTest.qWaitForWindowActive(main_win)

        # 验证工具栏按页与运行环境分段切换、搜索框内容回填
        search_field = main_win.findChild(QObject, "searchField")
        lib_vm.set_search_text("clannad")
        assert _wait_until(lambda: search_field.property("text") == "clannad")

        win_ctrl = shell_fakes["win_ctrl"]
        win_ctrl.set_environment_tab("prefixes")
        nav.activate("environment")
        assert _wait_until(lambda: main_win.findChild(QObject, "createPrefixToolbarButton").property("visible") is True)
        assert search_field.property("text") == ""
        search_field.setProperty("text", "alpha")
        assert prefixes.searchText == "alpha"

        env_seg = main_win.findChild(QObject, "environmentSegmented")
        assert env_seg is not None and env_seg.property("visible") is True
        env_seg.activated.emit(1)
        assert _wait_until(lambda: win_ctrl.environmentTab == "runners")
        assert _wait_until(lambda: main_win.findChild(QObject, "downloadRunnerToolbarButton").property("visible") is True)
        assert search_field.property("text") == ""
        search_field.setProperty("text", "wine")
        assert runners.searchText == "wine"

        # 切回 library 回填原搜索文本
        nav.activate("library")
        assert _wait_until(lambda: search_field.property("text") == "clannad")
        lib_vm.set_search_text("")

        # Runners 页面合并列表与下载弹窗（弹窗内切换 Proton -> 加载中 -> 列表 -> 空页）
        nav.activate("environment")
        win_ctrl.set_environment_tab("runners")
        runners.set_search_text("")
        assert _wait_until(lambda: runners.count >= 2)

        dl_btn = main_win.findChild(QObject, "downloadRunnerToolbarButton")
        QMetaObject.invokeMethod(dl_btn, "click")
        dl_sheet = main_win.findChild(QObject, "runnerDownloadSheet")
        prog_bar = main_win.findChild(QObject, "runnerDownloadProgressBar")
        assert _wait_until(lambda: dl_sheet.property("opened") is True)
        dl_seg = main_win.findChild(QObject, "runnerDownloadTypeSegmented")
        assert dl_seg is not None
        dl_seg.activated.emit(1)
        assert _wait_until(lambda: runners.download.runnerType == "proton")
        assert _wait_until(lambda: prog_bar.property("visible") is True)

        workers[-1].releasesReady.emit(1, [{"tag": "GE-Proton9-21"}], "")
        assert _wait_until(lambda: prog_bar.property("visible") is False)
        dl_list = main_win.findChild(QObject, "runnerDownloadListView")
        assert dl_list.property("count") == 1

        next_btn = main_win.findChild(QObject, "runnerNextPageButton")
        QMetaObject.invokeMethod(next_btn, "click")
        workers[-1].releasesReady.emit(2, [], "")
        assert _wait_until(lambda: dl_list.property("count") == 0)

        cancel_dl = main_win.findChild(QObject, "cancelDownloadRunnerButton")
        QMetaObject.invokeMethod(cancel_dl, "click")
        assert _wait_until(lambda: dl_sheet.property("opened") is False)

        # 删除 Runner 确认弹窗
        del_row_btn = main_win.findChild(QObject, "deleteRunnerRowButton")
        if del_row_btn is not None:
            runners.select("GE-Proton9-20")
            del_dlg = main_win.findChild(QObject, "deleteRunnerDialog")
            QMetaObject.invokeMethod(del_row_btn, "click")
            assert _wait_until(lambda: del_dlg.property("opened") is True)
            confirm_btn = main_win.findChild(QObject, "confirmDeleteRunnerButton")
            confirm_btn.confirmed.emit()
            assert _wait_until(lambda: runners.count == 0)

        assert warnings == []
    finally:
        qml_engine.warnings.disconnect(conn)
