import logging
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QCoreApplication

from core.launchers.launcher_wine_game import LauncherWineGame
from core.prefix_backup import (
    BACKUP_TYPE_AUTO,
    BACKUP_TYPE_MANUAL,
    clone_prefix as core_clone_prefix,
    create_backup as core_create_backup,
    delete_backup as core_delete_backup,
    list_backups as core_list_backups,
    restore_backup as core_restore_backup,
)
from core.prefix_manager import PrefixManager
from core.prefix_runtime import (
    is_prefix_busy,
    is_prefix_running,
    kill_prefix_processes,
    prefix_busy,
    wait_prefix_idle,
)
from core.runner_manager import RunnerManagerInterface
from services.desktop_service import DesktopService

logger = logging.getLogger(__name__)


def _run_cancellable_command(
    cmd: list[str],
    env: dict[str, str],
    cancel_event: Optional[threading.Event] = None,
    log: Optional[Callable[[str], None]] = None,
) -> None:
    proc = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    tail: deque[str] = deque(maxlen=10)

    def _drain() -> None:
        with proc.stdout:
            for line in proc.stdout:
                text = line.strip()
                if text:
                    tail.append(text)
                    if log is not None:
                        log(text)

    # wineserver 会继承管道并晚于主进程退出，只能独立读取，不能等到 EOF
    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()

    while proc.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            raise RuntimeError("Operation cancelled.")
        time.sleep(0.05)

    if proc.returncode != 0:
        reader.join(timeout=1)
        detail = "\n".join(tail) or f"exit code {proc.returncode}"
        raise RuntimeError(f"wineboot failed: {detail}")


def _snapshot_prefix_metadata(manager: PrefixManager) -> dict[str, Any]:
    if hasattr(manager, "card") and manager.card is not None:
        return manager.card.to_dict()
    return {
        "name": manager.name,
        "path": str(manager.prefix_path),
        "runner": str(manager.runner_path or ""),
        "type": str(manager.type or ""),
        "codecs": str(manager.codecs or ""),
        "winetricks": str(manager.winetricks or ""),
        "fonts": bool(manager.fonts),
        "dpi": bool(manager.dpi),
        "wayland": bool(manager.wayland_driver),
        "threetwop": bool(manager.threetwop),
        "dxvk": str(manager.dxvk or ""),
        "envvar": dict(manager.envvar),
        "update_date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _write_single_prefix_metadata(name: str, metadata: dict[str, Any]) -> None:
    data = PrefixManager._read_prefixes_for_write(PrefixManager.PREFIXES_FILE)
    data[name] = dict(metadata)
    PrefixManager._write_prefixes_file(data, PrefixManager.PREFIXES_FILE)


class PrefixService:
    """编排 Prefix 创建、编辑任务队列及生命周期操作，无任何界面依赖。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("PrefixService", text)

    @staticmethod
    def _ensure_available(name: str, prefix_path: str | Path) -> None:
        """容器正在运行或被其他操作占用时抛出可读错误。"""
        PrefixService._ensure_not_busy(name, prefix_path)
        if is_prefix_running(prefix_path):
            raise RuntimeError(PrefixService._tr("Prefix '{}' is currently running.").format(name))

    @staticmethod
    def _ensure_not_busy(name: str, prefix_path: str | Path) -> None:
        if is_prefix_busy(prefix_path):
            raise RuntimeError(
                PrefixService._tr("Prefix '{}' is busy with another operation.").format(name)
            )

    @staticmethod
    def _validate_new_name(name: str) -> None:
        if not name:
            raise ValueError(PrefixService._tr("Prefix Name is required."))
        if not PrefixManager.is_valid_prefix_name(name):
            raise ValueError(
                PrefixService._tr("Prefix name cannot start with '.' or contain '/'.")
            )
        if PrefixManager.get_prefix_info(name) or PrefixManager.is_virtual_prefix_name(name):
            raise ValueError(PrefixService._tr("Prefix '{}' already exists.").format(name))

    @staticmethod
    def _build_create_tasks(
        prefix: PrefixManager,
        runner_path: str,
        data: dict[str, Any],
        executor: Any,
        runner_type: str | None = None,
    ) -> bool:
        fonts_path = data.get("fonts", None)
        dpi = bool(data.get("dpi", False))
        wayland = bool(data.get("wayland", False))
        threetwop = bool(data.get("32bit", False))
        envvar = data.get("envvar") if isinstance(data.get("envvar"), dict) else {}

        success = prefix.create_prefix(
            runner_path=runner_path,
            codecs=data.get("codecs", ""),
            winetricks=data.get("winetricks", ""),
            dpi=dpi,
            wayland=wayland,
            threetwop=threetwop,
            executor=executor,
            runner_type=runner_type,
            envvar=envvar,
        )
        if not success:
            return False

        if fonts_path:
            prefix.add_fonts(fonts_path, executor=executor)
        if dpi:
            prefix.set_prefix_dpi(executor=executor)
        if wayland:
            prefix.enable_wayland_driver(executor=executor)
        if prefix.type == "wine" and not threetwop:
            prefix.install_dxvk(executor=executor)
        return True

    @staticmethod
    def plan_create(data: dict[str, Any], executor: Any) -> Optional[PrefixManager]:
        """校验名称并向任务队列追加（可选的运行器自动下载、）初始化、字体、DPI、Wayland 与 DXVK 任务。"""
        name = str(data.get("name") or "").strip()
        PrefixService._validate_new_name(name)

        prefix = PrefixManager(name)
        download_spec = data.get("download_runner")
        if isinstance(download_spec, dict) and download_spec.get("runner_name"):
            from services.importing.environment_executor import EnvironmentExecutor

            runner_type = str(download_spec.get("runner_type") or "").strip().lower()
            runner_name = str(download_spec.get("runner_name") or "").strip()
            if runner_type not in ("wine", "proton"):
                raise ValueError(PrefixService._tr("Unknown runner type: '{}'.").format(runner_type))

            shared_data: dict[str, Any] = {
                "downloaded_path": None,
                "actual_runner_path": None,
            }
            executor.add_task(
                lambda logger, cancel_event=None: EnvironmentExecutor._task_download_runner(
                    logger, runner_type, runner_name, shared_data, cancel_event=cancel_event
                ),
                {},
                PrefixService._tr("Downloading runner: {}").format(runner_name),
            )
            executor.add_task(
                lambda logger, cancel_event=None: EnvironmentExecutor._task_extract_runner(
                    logger, runner_type, runner_name, shared_data, cancel_event=cancel_event
                ),
                {},
                PrefixService._tr("Extracting runner: {}").format(runner_name),
            )

            def _build_after_download(sub_queue: Any) -> None:
                actual_runner = shared_data.get("actual_runner_path")
                if not actual_runner:
                    raise RuntimeError(f"Runner '{runner_name}' path could not be resolved.")
                if not PrefixService._build_create_tasks(
                    prefix,
                    str(actual_runner),
                    data,
                    sub_queue,
                    runner_type=runner_type,
                ):
                    raise RuntimeError(f"Prefix creation returned False for '{name}'.")

            # 下载或解压失败/取消时 lazy 节点不会执行，避免留下半成品容器目录或元数据
            executor.add_lazy_task(
                _build_after_download,
                PrefixService._tr("Preparing prefix: {}").format(name),
            )
            return prefix

        if not PrefixService._build_create_tasks(prefix, data["runner_path"], data, executor):
            return None
        return prefix

    @staticmethod
    def change_runner_task(
        manager: PrefixManager,
        new_runner_path: str | Path,
        *,
        console_logger: Any = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        """占用容器 → 自动备份 → 用新运行器执行 wineboot -u → 成功后写入元数据，失败或取消则还原。"""
        def log(msg: str) -> None:
            if console_logger:
                console_logger(msg)
            logger.info("[ChangeRunner] %s", msg)

        target_runner = Path(new_runner_path)
        if not RunnerManagerInterface.is_runner_valid(target_runner):
            raise RuntimeError(f"Selected runner is invalid or missing: {target_runner}")
        if is_prefix_running(manager.prefix_path):
            raise RuntimeError(f"Prefix '{manager.name}' is currently running.")

        original_meta = _snapshot_prefix_metadata(manager)

        with prefix_busy(manager.prefix_path, reason="change_runner"):
            if is_prefix_running(manager.prefix_path):
                raise RuntimeError(f"Prefix '{manager.name}' is currently running.")

            log(f"Creating automatic backup for '{manager.name}'...")
            backup_dir = core_create_backup(
                manager.name,
                manager.prefix_path,
                original_meta,
                backup_type=BACKUP_TYPE_AUTO,
                cancel_event=cancel_event,
                acquire_lock=False,
            )
            backup_id = backup_dir.name
            log(f"Automatic backup created: {backup_id}")

            updated = PrefixManager(manager.name)
            updated.runner_path = target_runner
            updated._setup_env()
            cmd = updated.runner_command + ["wineboot", "-u"]
            log(f"Updating prefix with runner '{target_runner.name}' (wineboot -u)...")
            try:
                _run_cancellable_command(cmd, updated.env, cancel_event=cancel_event, log=log)
                if not wait_prefix_idle(manager.prefix_path, cancel_event=cancel_event):
                    raise RuntimeError("Prefix processes did not exit after the runner update.")
                manager.runner_path = target_runner
                manager._setup_env()
                if hasattr(manager, "card") and manager.card is not None:
                    manager.card.runner = str(target_runner)
                    manager.card.update_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                manager._save_metadata()
                log(f"Runner switched to '{target_runner.name}'.")
            except Exception as exc:
                log(f"Runner change failed ({exc}), restoring automatic backup '{backup_id}'...")
                # 残留的 Wine 进程会占用容器，先清掉再还原
                kill_prefix_processes(manager.prefix_path)
                # 还原过程不得被取消中断，且仍在 prefix_busy 作用域内
                core_restore_backup(
                    manager.name,
                    manager.prefix_path,
                    backup_id,
                    cancel_event=None,
                    update_metadata_fn=lambda meta: _write_single_prefix_metadata(manager.name, meta),
                    acquire_lock=False,
                )
                manager._load_from_json()
                log("Automatic backup restored.")
                raise

    @staticmethod
    def _plan_edit_option_tasks(manager: PrefixManager, data: dict[str, Any], executor: Any) -> bool:
        has_tasks = False

        if data.get("codecs"):
            manager.install_codecs(data["codecs"], executor=executor)
            has_tasks = True

        if data.get("winetricks"):
            manager.install_winetricks(data["winetricks"], executor=executor)
            has_tasks = True

        fonts_path = data.get("fonts", None)
        if fonts_path and manager.fonts is False:
            manager.add_fonts(fonts_path, executor=executor)
            has_tasks = True

        target_dpi = bool(data.get("dpi", False))
        if target_dpi != bool(manager.dpi):
            if target_dpi:
                manager.set_prefix_dpi(disable=False, executor=executor)
                manager.dpi = True
            else:
                manager.set_prefix_dpi(disable=True, executor=executor)
                manager.dpi = False
            has_tasks = True

        target_wayland = bool(data.get("wayland", False))
        if target_wayland != bool(manager.wayland_driver):
            if target_wayland:
                manager.enable_wayland_driver(executor=executor)
                manager.wayland_driver = True
            else:
                manager.disable_wayland_driver(executor=executor)
                manager.wayland_driver = False
            has_tasks = True

        return has_tasks

    @staticmethod
    def plan_edit(manager: PrefixManager, data: dict[str, Any], executor: Any) -> bool:
        """校验目录与改名后仅把变更项排入队列，返回是否存在待执行任务。"""
        if manager.check_prefix_exists() is False:
            logger.error("Prefix Path doesn't exist")
            raise ValueError(PrefixService._tr("Prefix Path does not exist"))

        target_runner = str(data.get("runner_path") or "").strip()
        current_runner = str(manager.runner_path or "").strip()
        runner_changed = bool(target_runner) and target_runner != current_runner

        if "envvar" in data and isinstance(data["envvar"], dict):
            manager.envvar = {
                str(k).strip(): str(v) for k, v in data["envvar"].items() if str(k).strip()
            }

        target_name = str(data.get("name") or "")
        if runner_changed or target_name != manager.name:
            PrefixService._ensure_available(manager.name, manager.prefix_path)
        else:
            PrefixService._ensure_not_busy(manager.name, manager.prefix_path)

        if target_name != manager.name:
            PrefixService._validate_new_name(target_name)
            if not manager.rename_prefix(target_name):
                raise ValueError(
                    PrefixService._tr("Could not rename prefix. Name might already exist.")
                )

        if runner_changed:
            def _do_change(logger, cancel_event: Optional[threading.Event] = None) -> None:
                PrefixService.change_runner_task(
                    manager,
                    target_runner,
                    console_logger=logger,
                    cancel_event=cancel_event,
                )

            executor.add_task(
                _do_change,
                manager.env,
                PrefixService._tr("Changing runner to {}").format(Path(target_runner).name),
            )
            # 后续选项必须等换运行器完成后基于新环境构建
            has_follow_up = bool(
                data.get("codecs")
                or data.get("winetricks")
                or (data.get("fonts") and manager.fonts is False)
                or (bool(data.get("dpi", False)) != bool(manager.dpi))
                or (bool(data.get("wayland", False)) != bool(manager.wayland_driver))
            )
            if has_follow_up:
                executor.add_lazy_task(
                    lambda sub_queue: PrefixService._plan_edit_option_tasks(manager, data, sub_queue),
                    PrefixService._tr("Applying prefix options"),
                )
            return True

        return PrefixService._plan_edit_option_tasks(manager, data, executor)

    @staticmethod
    def finalize_edit(manager: PrefixManager) -> None:
        """更新 update_date 并持久化 Prefix 元数据，失败时透传 RuntimeError。"""
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if hasattr(manager, "card") and manager.card is not None:
            manager.card.update_date = now_str
        manager._save_metadata()

    @staticmethod
    def delete(name: str) -> None:
        """删除指定 Prefix 的磁盘目录、备份与元数据记录。"""
        try:
            manager = PrefixManager(name)
            PrefixService._ensure_available(name, manager.prefix_path)
            manager.delete_prefix()
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc

    @staticmethod
    def list_backups(name: str, *, include_size: bool = False) -> list[dict[str, Any]]:
        info = PrefixManager.get_prefix_info(name)
        if not info or not info.get("path"):
            return []
        return core_list_backups(info["path"], include_size=include_size)

    @staticmethod
    def delete_backup(name: str, backup_id: str) -> None:
        info = PrefixManager.get_prefix_info(name)
        if not info or not info.get("path"):
            raise RuntimeError(PrefixService._tr("Prefix '{}' not found.").format(name))
        PrefixService._ensure_not_busy(name, info["path"])
        core_delete_backup(info["path"], backup_id)

    @staticmethod
    def enqueue_create_backup(name: str, executor: Any) -> None:
        manager = PrefixManager(name)
        PrefixService._ensure_available(name, manager.prefix_path)

        def _task(logger, cancel_event: Optional[threading.Event] = None) -> None:
            logger(f"Creating backup for '{name}'...")
            meta = _snapshot_prefix_metadata(manager)
            backup_dir = core_create_backup(
                manager.name,
                manager.prefix_path,
                meta,
                backup_type=BACKUP_TYPE_MANUAL,
                cancel_event=cancel_event,
            )
            logger(f"Backup created: {backup_dir.name}")

        executor.add_task(_task, manager.env, PrefixService._tr("Backing up prefix {}").format(name))

    @staticmethod
    def enqueue_restore_backup(name: str, backup_id: str, executor: Any) -> None:
        manager = PrefixManager(name)
        PrefixService._ensure_available(name, manager.prefix_path)

        def _task(logger, cancel_event: Optional[threading.Event] = None) -> None:
            logger(f"Restoring backup '{backup_id}' into '{name}'...")
            core_restore_backup(
                manager.name,
                manager.prefix_path,
                backup_id,
                cancel_event=cancel_event,
                update_metadata_fn=lambda meta: _write_single_prefix_metadata(manager.name, meta),
            )
            logger("Backup restored successfully.")

        executor.add_task(
            _task,
            manager.env,
            PrefixService._tr("Restoring backup {} for {}").format(backup_id, name),
        )

    @staticmethod
    def enqueue_clone(source_name: str, target_name: str, executor: Any) -> None:
        target = str(target_name or "").strip()
        PrefixService._validate_new_name(target)

        manager = PrefixManager(source_name)
        PrefixService._ensure_available(source_name, manager.prefix_path)

        def _task(logger, cancel_event: Optional[threading.Event] = None) -> None:
            logger(f"Cloning prefix '{source_name}' to '{target}'...")
            meta = _snapshot_prefix_metadata(manager)
            core_clone_prefix(
                manager.name,
                manager.prefix_path,
                target,
                meta,
                cancel_event=cancel_event,
                write_metadata_fn=lambda cloned_meta: _write_single_prefix_metadata(target, cloned_meta),
            )
            logger(f"Cloned prefix created: '{target}'")

        executor.add_task(
            _task,
            manager.env,
            PrefixService._tr("Cloning prefix {} to {}").format(source_name, target),
        )

    @staticmethod
    def enqueue_install_dxvk(name: str, executor: Any) -> None:
        manager = PrefixManager(name)
        if manager.type != "wine":
            raise RuntimeError(PrefixService._tr("DXVK is only supported for Wine prefixes."))
        PrefixService._ensure_available(name, manager.prefix_path)
        manager.install_dxvk(executor=executor, force_32bit=True)

    @staticmethod
    def enqueue_uninstall_dxvk(name: str, executor: Any) -> None:
        manager = PrefixManager(name)
        if manager.type != "wine":
            raise RuntimeError(PrefixService._tr("DXVK is only supported for Wine prefixes."))
        PrefixService._ensure_available(name, manager.prefix_path)
        manager.uninstall_dxvk(executor=executor)

    @staticmethod
    def run_tool(name: str, tool: str) -> None:
        """在指定 Prefix 内运行 Wine 工具（regedit / winecfg / winefile / wineconsole）。"""
        try:
            PrefixService._ensure_not_busy(name, PrefixManager(name).prefix_path)
            runner = LauncherWineGame("UtilityMode")
            runner.run_in_prefix(tool, name)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc

    @staticmethod
    def open_terminal(name: str) -> None:
        """在系统终端中打开已预置 Prefix 环境的 Bash 会话。"""
        try:
            PrefixService._ensure_not_busy(name, PrefixManager(name).prefix_path)
            runner = LauncherWineGame("UtilityMode")
            opened = runner.open_terminal(name)
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc
        if opened is False:
            raise RuntimeError(PrefixService._tr("Could not find a terminal emulator."))

    @staticmethod
    def browse(name: str) -> None:
        """调用系统文件管理器打开指定 Prefix 目录。"""
        try:
            prefix = PrefixManager(name)
            DesktopService.browse_files(str(prefix.prefix_path))
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc
