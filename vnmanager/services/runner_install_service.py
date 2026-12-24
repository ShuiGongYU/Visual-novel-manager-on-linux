import logging
import threading
from pathlib import Path
from typing import Any, Optional

from core.runner_manager import RunnerDownloadCancelled

logger = logging.getLogger(__name__)


class RunnerInstallService:
    """将 Runner 下载与解压任务排入 TaskQueue。"""

    @staticmethod
    def enqueue_install(
        queue: Any,
        manager: Any,
        base_dir: Path | str,
        runner_type: str,
        release: dict[str, Any],
        arch: Optional[str] = None,
    ) -> None:
        """往任务队列追加下载与解压两步可调用任务，与旧 RunnerSubTab 行为一致。"""
        shared_data: dict[str, Optional[Path]] = {"downloaded_path": None}
        tag = release["tag"]
        target_dir = Path(base_dir)

        def download_task(logger, cancel_event: Optional[threading.Event] = None) -> None:
            RunnerInstallService._task_download(
                logger,
                manager,
                runner_type,
                release,
                arch,
                shared_data,
                cancel_event=cancel_event,
            )

        def extract_task(logger, cancel_event: Optional[threading.Event] = None) -> None:
            RunnerInstallService._task_extract(
                logger,
                manager,
                target_dir,
                release,
                shared_data,
                cancel_event=cancel_event,
            )

        queue.add_task(download_task, {}, f"Downloading Version {tag}")
        queue.add_task(extract_task, {}, "Extracting runner")

    @staticmethod
    def _task_download(
        console_logger: Any,
        manager: Any,
        runner_type: str,
        rel_data: dict[str, Any],
        arch: Optional[str],
        shared_data: dict[str, Optional[Path]],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        last_percent = -1

        def internal_progress(percent: int) -> None:
            nonlocal last_percent
            if percent % 5 == 0 and percent != last_percent:
                console_logger(f"[Progress] {percent}% complete...")
                last_percent = percent

        try:
            console_logger(f"Initiating download for version {rel_data['tag']}...")
            if runner_type == "wine":
                result_path = manager.get_runner_download(
                    rel_data,
                    arch,
                    progress_callback=internal_progress,
                    cancel_event=cancel_event,
                )
            else:
                result_path = manager.get_runner_download(
                    rel_data,
                    progress_callback=internal_progress,
                    cancel_event=cancel_event,
                )

            if result_path:
                shared_data["downloaded_path"] = Path(result_path)
            else:
                raise Exception("Download failed or returned no path.")

            console_logger("Download finished.")
        except RunnerDownloadCancelled:
            raise
        except Exception as exc:
            console_logger(f"\nFATAL ERROR {str(exc)}")
            logger.error("Installation error: %s", exc, exc_info=True)
            raise RuntimeError(f"Installation failed: {exc}") from exc

    @staticmethod
    def _task_extract(
        console_logger: Any,
        manager: Any,
        base_dir: Path,
        rel_data: dict[str, Any],
        shared_data: dict[str, Optional[Path]],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        path = shared_data.get("downloaded_path")
        if not path or not Path(path).exists():
            raise Exception("No downloaded file found to extract.")

        tar_path = Path(path)
        console_logger(f"Extracting {tar_path.name}...")
        ext = "xz" if tar_path.suffix == ".xz" else "gz"
        success = manager.extract_tar(
            tar_path,
            base_dir,
            rel_data["tag"],
            compression=ext,
            cancel_event=cancel_event,
        )
        if success:
            console_logger("\nExtraction complete.")
        else:
            raise Exception("Extraction failed.")
