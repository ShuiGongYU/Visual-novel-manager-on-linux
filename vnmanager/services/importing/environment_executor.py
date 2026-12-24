import logging
import tarfile
import threading
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication

from core import config
from core.importing.models import EnvironmentMode, EnvironmentPlan
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from core.settings_manager import SettingsManager
from services.task_queue import TaskQueue

logger = logging.getLogger(__name__)


class EnvironmentExecutor:
    """将导入环境规划（Runner 下载解压 + 延迟两段式 Prefix 构建）编排进 TaskQueue。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("EnvironmentExecutor", text)

    @staticmethod
    def parse_wine_runner_name(runner_name: str) -> tuple[str, str]:
        """从 Kron4ek Wine Runner 名称剥离前缀与架构后缀，保留完整 tag。"""
        name = str(runner_name or "").strip()
        arch = "wow64" if name.endswith("-amd64-wow64") or "wow64" in name else "amd64"
        tag = name
        if tag.startswith("wine-"):
            tag = tag[len("wine-") :]
        for suffix in ("-amd64-wow64", "-amd64"):
            if tag.endswith(suffix):
                tag = tag[: -len(suffix)]
                break
        return (tag, arch)

    @staticmethod
    def _runner_base_dir(runner_type: str) -> Path:
        settings = SettingsManager()
        if runner_type == "proton":
            return Path(settings.get(config.USER_CONF_PROTON_RUNNERS_PATH, config.PROTON_RUNNERS_DIR))
        return Path(settings.get(config.USER_CONF_WINE_RUNNERS_PATH, config.WINE_RUNNERS_DIR))

    @staticmethod
    def _detect_tar_top_dir(tar_path: Path, compression: str) -> str:
        mode = f"r:{compression}"
        try:
            with tarfile.open(tar_path, mode) as tar:
                for member in tar.getmembers():
                    parts = [part for part in Path(member.name).parts if part not in ("", ".")]
                    if parts:
                        return parts[0]
        except (tarfile.TarError, OSError, EOFError):
            return ""
        return ""

    @staticmethod
    def _task_download_runner(
        console_logger: Any,
        runner_type: str,
        runner_name: str,
        shared_data: dict[str, Any],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Runner download cancelled.")

        last_percent = [-1]

        def progress(percent: int) -> None:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("Runner download cancelled.")
            if percent % 5 == 0 and percent != last_percent[0]:
                console_logger(f"[Progress] {percent}% complete...")
                last_percent[0] = percent

        EnvironmentExecutor._runner_base_dir(runner_type).mkdir(parents=True, exist_ok=True)

        if runner_type == "proton":
            manager = RunnerManagerProtonGE()
            path = manager.get_runner_download(
                {"tag": runner_name},
                progress_callback=progress,
                cancel_event=cancel_event,
            )
        else:
            tag, arch = EnvironmentExecutor.parse_wine_runner_name(runner_name)
            release_data = {
                "tag": tag,
                "has_wow64": arch == "wow64",
                "has_amd64": arch == "amd64",
            }
            manager = RunnerManagerKron4ek()
            path = manager.get_runner_download(
                release_data,
                arch=arch,
                progress_callback=progress,
                cancel_event=cancel_event,
            )

        if not path:
            raise RuntimeError("Download returned no path.")

        shared_data["downloaded_path"] = Path(path)
        console_logger(f"Download complete: {Path(path).name}")

    @staticmethod
    def _task_extract_runner(
        console_logger: Any,
        runner_type: str,
        runner_name: str,
        shared_data: dict[str, Any],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Runner extraction cancelled.")

        archive = shared_data.get("downloaded_path")
        if not archive or not Path(archive).exists():
            raise RuntimeError("No downloaded archive found to extract.")

        tar_path = Path(archive)
        dest_dir = EnvironmentExecutor._runner_base_dir(runner_type)
        dest_dir.mkdir(parents=True, exist_ok=True)
        compression = "xz" if tar_path.suffix == ".xz" else "gz"

        existing_dirs = {p.name for p in dest_dir.iterdir() if p.is_dir()}
        top_dir = EnvironmentExecutor._detect_tar_top_dir(tar_path, compression)

        console_logger(f"Extracting {tar_path.name}...")
        success = RunnerManagerInterface.extract_tar(
            tar_path,
            dest_dir,
            runner_name,
            compression=compression,
            cancel_event=cancel_event,
        )
        if not success:
            raise RuntimeError("Extraction failed.")

        # 优先使用压缩包真实顶层目录，其次探测新落盘目录，兜底 runner_name
        resolved_path: Optional[Path] = None
        if top_dir and (dest_dir / top_dir).is_dir():
            resolved_path = dest_dir / top_dir
        else:
            new_dirs = [p for p in dest_dir.iterdir() if p.is_dir() and p.name not in existing_dirs]
            valid_new = [p for p in new_dirs if RunnerManagerInterface.is_runner_valid(p)]
            if valid_new:
                resolved_path = valid_new[0]
            elif len(new_dirs) == 1:
                resolved_path = new_dirs[0]
            elif (dest_dir / runner_name).is_dir():
                resolved_path = dest_dir / runner_name
            elif top_dir:
                resolved_path = dest_dir / top_dir
            else:
                resolved_path = dest_dir / runner_name

        shared_data["actual_runner_path"] = resolved_path
        console_logger(f"Extraction complete: {resolved_path}")

    @classmethod
    def enqueue(cls, queue: TaskQueue, env_plan: EnvironmentPlan) -> str:
        """按 EnvironmentPlan 编排环境准备任务；参数无效返回错误文案，成功返回空串。"""
        if env_plan is None:
            return EnvironmentExecutor._tr("Environment plan is missing.")

        mode = str(env_plan.mode or "")
        prefix_name = str(env_plan.prefix_name or "").strip()

        if mode == EnvironmentMode.VIRTUAL:
            queue.add_task(
                lambda logger, p=prefix_name: logger(
                    f"Using virtual prefix '{p}', skipping runner and prefix creation."
                ),
                {},
                EnvironmentExecutor._tr("Checking virtual prefix"),
            )
            return ""

        if mode == EnvironmentMode.REUSE_EXISTING:
            conflicts = list(env_plan.prefix_conflict_details or [])

            def _check_existing(logger, p=prefix_name, details=conflicts, installed=env_plan.runner_installed) -> None:
                logger(f"Prefix '{p}' already exists, skipping creation.")
                if not installed:
                    logger(f"[WARNING] Configured runner for prefix '{p}' is not installed.")
                for detail in details:
                    logger(f"[WARNING] {detail}")

            queue.add_task(
                _check_existing,
                {},
                EnvironmentExecutor._tr("Checking prefix"),
            )
            return ""

        if mode != EnvironmentMode.CREATE_FROM_BUNDLE:
            return EnvironmentExecutor._tr("Unsupported environment mode '{mode}'.").format(mode=mode)

        runner_type = str(env_plan.runner_type or "").strip().lower()
        runner_name = str(env_plan.runner_name or "").strip()
        if runner_type not in ("proton", "wine"):
            return EnvironmentExecutor._tr("Unknown runner type '{runner_type}' in import file.").format(
                runner_type=runner_type
            )
        if not runner_name:
            return EnvironmentExecutor._tr("Runner name is required.")
        if not prefix_name:
            return EnvironmentExecutor._tr("Prefix name is required.")

        prefix_data = dict(env_plan.prefix_data or {})
        raw_runner = str(prefix_data.get("runner", "") or "").strip()
        base_path = cls._runner_base_dir(runner_type)
        candidate_path = base_path / runner_name

        already_installed = RunnerManagerInterface.is_runner_valid(candidate_path)
        if not already_installed and raw_runner and Path(raw_runner).is_absolute():
            if RunnerManagerInterface.is_runner_valid(raw_runner):
                candidate_path = Path(raw_runner)
                already_installed = True

        shared_data: dict[str, Any] = {
            "downloaded_path": None,
            "actual_runner_path": candidate_path if already_installed else None,
        }

        if already_installed:
            queue.add_task(
                lambda logger, r=runner_name: logger(
                    f"Runner '{r}' already installed, skipping download."
                ),
                {},
                EnvironmentExecutor._tr("Checking runner"),
            )
        else:
            queue.add_task(
                lambda logger, cancel_event=None: cls._task_download_runner(
                    logger, runner_type, runner_name, shared_data, cancel_event=cancel_event
                ),
                {},
                EnvironmentExecutor._tr("Downloading runner: {runner_name}").format(runner_name=runner_name),
            )
            queue.add_task(
                lambda logger, cancel_event=None: cls._task_extract_runner(
                    logger, runner_type, runner_name, shared_data, cancel_event=cancel_event
                ),
                {},
                EnvironmentExecutor._tr("Extracting runner: {runner_name}").format(runner_name=runner_name),
            )

        def _build_prefix_tasks(sub_queue: Any) -> None:
            actual_runner = shared_data.get("actual_runner_path")
            if not actual_runner:
                raise RuntimeError(f"Runner '{runner_name}' path could not be resolved.")

            prefix = PrefixManager(prefix_name)
            codecs = str(prefix_data.get("codecs", "") or "")
            winetricks = str(prefix_data.get("winetricks", "") or "")
            dpi = bool(prefix_data.get("dpi", False))
            wayland = bool(prefix_data.get("wayland", False))
            threetwop = bool(prefix_data.get("threetwop", False))

            try:
                created = prefix.create_prefix(
                    runner_path=str(actual_runner),
                    codecs=codecs,
                    winetricks=winetricks,
                    dpi=dpi,
                    wayland=wayland,
                    threetwop=threetwop,
                    runner_type=runner_type,
                    executor=sub_queue,
                )
            except Exception as exc:
                raise RuntimeError(f"Prefix creation failed for '{prefix_name}': {exc}") from exc

            if not created:
                raise RuntimeError(f"Prefix creation returned False for '{prefix_name}'.")

            if prefix_data.get("fonts", False):
                saved_fonts = SettingsManager().get(config.USER_CONF_FONT_FOLDER, "")
                if saved_fonts:
                    prefix.add_fonts(saved_fonts, executor=sub_queue)
                else:
                    sub_queue.add_task(
                        lambda logger: logger("[WARNING] Skipping font symlink. Not configured in Settings."),
                        {},
                        EnvironmentExecutor._tr("Fonts"),
                    )

            if dpi:
                prefix.set_prefix_dpi(executor=sub_queue)
            if wayland:
                prefix.enable_wayland_driver(executor=sub_queue)
            if runner_type == "wine" and not threetwop:
                prefix.install_dxvk(executor=sub_queue)

        queue.add_lazy_task(
            _build_prefix_tasks,
            EnvironmentExecutor._tr("Preparing prefix: {prefix_name}").format(prefix_name=prefix_name),
        )
        return ""
