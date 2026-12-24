import os
import stat
import tarfile
import time
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from core import config
from core.importing.models import EnvironmentMode, EnvironmentPlan
from core.prefix_manager import PrefixManager
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from services.importing.environment_executor import EnvironmentExecutor
from services.task_queue import TaskQueue


def _wait_until(predicate, timeout_ms: int = 4000) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return predicate()


def _create_runner_tar_gz(tar_path: Path, top_folder_name: str, is_proton: bool = True) -> None:
    tar_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "w:gz") as tar:
        marker_rel = f"{top_folder_name}/proton" if is_proton else f"{top_folder_name}/bin/wine"
        payload = b"#!/bin/sh\nexit 0\n"
        info = tarfile.TarInfo(name=marker_rel)
        info.size = len(payload)
        info.mode = 0o755
        tar.addfile(info, BytesIO(payload))


def test_environment_executor_proton_download_extract_and_real_create_prefix(
    qapp, tmp_path, monkeypatch
):
    # 准备可执行的假 umu-run，不 mock PrefixManager.create_prefix 内部逻辑
    fake_bin = tmp_path / "fake_bin"
    fake_bin.mkdir(parents=True, exist_ok=True)
    umu_script = fake_bin / "umu-run"
    umu_script.write_text(
        "#!/bin/sh\nmkdir -p \"$WINEPREFIX/drive_c\"\nexit 0\n",
        encoding="utf-8",
    )
    umu_script.chmod(umu_script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ.get('PATH', '')}")

    # 模拟下载动作：生成顶层目录名与 runner_name 不同的真实 tar.gz，验证实际顶层目录解析
    def _fake_proton_download(self, release_data, progress_callback=None, cancel_event=None):
        if progress_callback:
            progress_callback(50)
            progress_callback(100)
        archive_path = self.PROTON_RUNNER_DIR / f"{release_data['tag']}-x86_64.tar.gz"
        _create_runner_tar_gz(archive_path, top_folder_name="GE-Proton9-27-ActualDir", is_proton=True)
        return archive_path

    monkeypatch.setattr(RunnerManagerProtonGE, "get_runner_download", _fake_proton_download)

    env_plan = EnvironmentPlan(
        mode=EnvironmentMode.CREATE_FROM_BUNDLE,
        prefix_name="pfx-proton-e2e",
        runner_type="proton",
        runner_name="GE-Proton9-27",
        runner_installed=False,
        prefix_exists=False,
        prefix_data={
            "name": "pfx-proton-e2e",
            "type": "proton",
            "runner": "GE-Proton9-27",
        },
    )

    q = TaskQueue()
    trailing_ran = []
    done = []
    q.finished_all.connect(lambda: done.append(True))

    err = EnvironmentExecutor.enqueue(q, env_plan)
    assert err == ""
    q.add_task(lambda logger: trailing_ran.append(True), {}, "Register trailing step")

    q.start_queue()
    assert _wait_until(lambda: done == [True])
    assert q.completed_successfully is True
    assert trailing_ran == [True]

    # 端到端验证 PrefixManager 持久化后的真实配置
    pm = PrefixManager("pfx-proton-e2e")
    assert pm.type == "proton"
    assert pm.runner_command == ["umu-run"]
    assert pm.runner_path == config.PROTON_RUNNERS_DIR / "GE-Proton9-27-ActualDir"
    assert (pm.prefix_path / "drive_c").is_dir()


def test_environment_executor_wine_tag_parsing_preserves_hyphens(qapp, tmp_path, monkeypatch):
    assert EnvironmentExecutor.parse_wine_runner_name("wine-9.21-staging-amd64") == (
        "9.21-staging",
        "amd64",
    )
    assert EnvironmentExecutor.parse_wine_runner_name("wine-9.21-staging-amd64-wow64") == (
        "9.21-staging",
        "wow64",
    )

    captured_calls = []

    def _fake_wine_download(self, release_data, arch="wow64", progress_callback=None, cancel_event=None):
        captured_calls.append((dict(release_data), arch))
        archive_path = self.WINE_RUNNERS_PATH / f"wine-{release_data['tag']}-{arch}.tar.gz"
        _create_runner_tar_gz(archive_path, top_folder_name="wine-9.21-staging-amd64", is_proton=False)
        return archive_path

    # 将 wine 二进制替换成可创建 drive_c 的可执行脚本（不 mock PrefixManager.create_prefix）
    def _fake_extract(tar_path, dest_dir, tag, compression="gz", cancel_event=None):
        runner_dir = Path(dest_dir) / "wine-9.21-staging-amd64"
        wine_bin = runner_dir / "bin" / "wine"
        wine_bin.parent.mkdir(parents=True, exist_ok=True)
        wine_bin.write_text("#!/bin/sh\nmkdir -p \"$WINEPREFIX/drive_c\"\nexit 0\n", encoding="utf-8")
        wine_bin.chmod(0o755)
        if Path(tar_path).exists():
            Path(tar_path).unlink()
        return True

    monkeypatch.setattr(RunnerManagerKron4ek, "get_runner_download", _fake_wine_download)
    monkeypatch.setattr(
        "services.importing.environment_executor.RunnerManagerInterface.extract_tar",
        staticmethod(_fake_extract),
    )

    env_plan = EnvironmentPlan(
        mode=EnvironmentMode.CREATE_FROM_BUNDLE,
        prefix_name="pfx-wine-staging",
        runner_type="wine",
        runner_name="wine-9.21-staging-amd64",
        runner_installed=False,
        prefix_exists=False,
        prefix_data={
            "name": "pfx-wine-staging",
            "type": "wine",
            "runner": "wine-9.21-staging-amd64",
            "threetwop": True,
        },
    )

    q = TaskQueue()
    done = []
    q.finished_all.connect(lambda: done.append(True))

    assert EnvironmentExecutor.enqueue(q, env_plan) == ""
    q.start_queue()
    assert _wait_until(lambda: done == [True])

    assert captured_calls == [
        ({"tag": "9.21-staging", "has_wow64": False, "has_amd64": True}, "amd64")
    ]
    pm = PrefixManager("pfx-wine-staging")
    assert pm.type == "wine"
    assert pm.threetwop is True
    assert pm.runner_command == [str(config.WINE_RUNNERS_DIR / "wine-9.21-staging-amd64" / "bin" / "wine")]


def test_environment_executor_virtual_reuse_and_failure_abort(qapp, tmp_path, monkeypatch):
    # 虚拟前缀跳过下载和新建
    q_virtual = TaskQueue()
    virtual_logs = []
    virtual_done = []
    q_virtual.output.connect(virtual_logs.append)
    q_virtual.finished_all.connect(lambda: virtual_done.append(True))
    assert (
        EnvironmentExecutor.enqueue(
            q_virtual,
            EnvironmentPlan(
                mode=EnvironmentMode.VIRTUAL,
                prefix_name=config.NATIVE_PREFIX_NAME,
                runner_type=config.NATIVE,
                runner_name=config.NATIVE_PREFIX_NAME,
                runner_installed=True,
                prefix_exists=True,
            ),
        )
        == ""
    )
    q_virtual.start_queue()
    assert _wait_until(lambda: virtual_done == [True])
    assert any("skipping runner and prefix creation" in line for line in virtual_logs)

    # 已有前缀输出冲突详情但不重新创建
    q_reuse = TaskQueue()
    reuse_logs = []
    reuse_done = []
    q_reuse.output.connect(reuse_logs.append)
    q_reuse.finished_all.connect(lambda: reuse_done.append(True))
    assert (
        EnvironmentExecutor.enqueue(
            q_reuse,
            EnvironmentPlan(
                mode=EnvironmentMode.REUSE_EXISTING,
                prefix_name="shared-pfx",
                runner_type="wine",
                runner_name="wine-10-amd64",
                runner_installed=True,
                prefix_exists=True,
                prefix_conflict_details=["Codecs 不一致: 本地=(无), 配置=wmp11"],
            ),
        )
        == ""
    )
    q_reuse.start_queue()
    assert _wait_until(lambda: reuse_done == [True])
    assert any("Codecs 不一致" in line for line in reuse_logs)

    # create_prefix 返回 False 或抛异常时中止整个队列，绝不执行后续注册
    runner_dir = config.WINE_RUNNERS_DIR / "wine-10-amd64"
    (runner_dir / "bin").mkdir(parents=True, exist_ok=True)
    (runner_dir / "bin" / "wine").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    monkeypatch.setattr(PrefixManager, "create_prefix", lambda self, **kwargs: False)

    q_fail = TaskQueue()
    failed = []
    registered = []
    q_fail.failed.connect(failed.append)

    err = EnvironmentExecutor.enqueue(
        q_fail,
        EnvironmentPlan(
            mode=EnvironmentMode.CREATE_FROM_BUNDLE,
            prefix_name="broken-pfx",
            runner_type="wine",
            runner_name="wine-10-amd64",
            runner_installed=True,
            prefix_exists=False,
            prefix_data={"name": "broken-pfx", "type": "wine", "runner": "wine-10-amd64"},
        ),
    )
    assert err == ""
    q_fail.add_task(lambda logger: registered.append(True), {}, "Register broken game")

    q_fail.start_queue()
    assert _wait_until(lambda: len(failed) == 1)
    assert q_fail.completed_successfully is False
    assert registered == []


def test_environment_executor_maps_fonts_even_without_font_folder(qapp, tmp_path, monkeypatch):
    from core.settings_manager import SettingsManager

    runner_dir = config.WINE_RUNNERS_DIR / "wine-10-amd64"
    (runner_dir / "bin").mkdir(parents=True, exist_ok=True)
    (runner_dir / "bin" / "wine").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")

    SettingsManager().set(config.USER_CONF_FONT_FOLDER, "")
    font_calls = []
    monkeypatch.setattr(
        PrefixManager,
        "create_prefix",
        lambda self, **kwargs: (setattr(self, "type", kwargs.get("runner_type")), True)[1],
    )
    monkeypatch.setattr(PrefixManager, "install_dxvk", lambda self, executor=None: None)
    monkeypatch.setattr(
        PrefixManager,
        "add_fonts",
        lambda self, path="", executor=None: font_calls.append(path) or True,
    )

    q = TaskQueue()
    done = []
    q.finished_all.connect(lambda: done.append(True))

    err = EnvironmentExecutor.enqueue(
        q,
        EnvironmentPlan(
            mode=EnvironmentMode.CREATE_FROM_BUNDLE,
            prefix_name="fonts-no-dir",
            runner_type="wine",
            runner_name="wine-10-amd64",
            runner_installed=True,
            prefix_exists=False,
            prefix_data={"name": "fonts-no-dir", "type": "wine", "runner": "wine-10-amd64", "fonts": True},
        ),
    )
    assert err == ""
    q.start_queue()
    assert _wait_until(lambda: done == [True])
    assert font_calls == [""]
