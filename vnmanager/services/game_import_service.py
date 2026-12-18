import json
import logging
import urllib.parse
from pathlib import Path
from typing import Any, Optional

import requests
from PySide6.QtCore import QCoreApplication

from core import config
from core.game_manager import GameManager
from core.model.game_card import GameCard
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.runner_manager_kron4ek import RunnerManagerKron4ek
from core.runner_manager_protonge import RunnerManagerProtonGE
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)


class GameImportService:
    """封装导出 JSON 解析、校验、环境变量登记及导入任务编排的纯服务类。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("GameImportService", text)

    @staticmethod
    def load(path: str | Path) -> Optional[dict[str, Any]]:
        """读取并解析游戏导出 JSON，返回包含 game 与 prefix 字典的结果；失败返回 None。"""
        try:
            with open(Path(path), "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                return None
            return {
                "game": dict(data.get("game") or {}),
                "prefix": dict(data.get("prefix") or {}),
            }
        except Exception as exc:
            logger.error("Failed to read import file: %s", exc)
            return None

    @classmethod
    def validate(cls, name: str, path: str) -> str:
        """校验游戏名与可执行路径是否合法；通过返回空串，失败返回错误文案。"""
        clean_name = (name or "").strip()
        clean_path = (path or "").strip()
        if not clean_name:
            return GameImportService._tr("Name is required")
        if not clean_path:
            return GameImportService._tr("Executable path is required")
        if GameManager.get_game(clean_name):
            logger.info("Already exists a game with that name")
            return GameImportService._tr("A game named '{name}' already exists in the library.").format(
                name=clean_name
            )
        return ""

    @staticmethod
    def register_env_vars(game_data: dict[str, Any], prefix_data: dict[str, Any]) -> None:
        """把导入配置中未登记的环境变量写入全局设置列表。"""
        imported_envvars = game_data.get("envvar") or {}
        if not imported_envvars:
            return

        user_settings = SettingsManager()
        current_vars = list(user_settings.get(config.USER_CONF_ENV_VARIABLE_LIST, []))
        existing_keys = {var.get("key") for var in current_vars if "key" in var}

        runner_type = str(prefix_data.get("type", "") or "")
        has_new_vars = False

        for key, value in imported_envvars.items():
            if key not in existing_keys:
                safe_id = str(key).lower().replace(" ", "_")
                new_var = {
                    "id": safe_id,
                    "name": key,
                    "key": key,
                    "value": value,
                }
                if runner_type in ("wine", "proton"):
                    new_var["req"] = runner_type
                current_vars.append(new_var)
                existing_keys.add(key)
                has_new_vars = True
                logger.info("Registered global environment variable from import: %s", key)

        if has_new_vars:
            user_settings.set(config.USER_CONF_ENV_VARIABLE_LIST, current_vars)

    @classmethod
    def build_tasks(
        cls,
        queue: Any,
        game_data: dict[str, Any],
        prefix_data: dict[str, Any],
    ) -> str:
        """向 TaskQueue 依次编排 runner、prefix、封面与注册任务；runner 类型未知时返回错误文案。"""
        runner_type = str(prefix_data.get("type", "") or "")
        runner_name = str(prefix_data.get("runner", "") or "")
        prefix_name = str(prefix_data.get("name", "") or "")
        game_name = str(game_data.get("name", "") or "")

        if runner_type not in ("proton", "wine"):
            logger.error("Unknown runner type '%s' in import file.", runner_type)
            return GameImportService._tr("Unknown runner type '{runner_type}' in import file.").format(
                runner_type=runner_type
            )

        user_settings = SettingsManager()
        base_path = (
            user_settings.get(config.USER_CONF_PROTON_RUNNERS_PATH, config.PROTON_RUNNERS_DIR)
            if runner_type == "proton"
            else user_settings.get(config.USER_CONF_WINE_RUNNERS_PATH, config.WINE_RUNNERS_DIR)
        )
        runner_path = Path(base_path) / runner_name
        runner_exists = RunnerManagerInterface.is_runner_valid(runner_path)
        shared_data: dict[str, Any] = {
            "runner_path": runner_path,
            "downloaded_path": None,
        }

        if not runner_exists:
            queue.add_task(
                lambda logger: cls._task_download_runner(logger, runner_type, runner_name, shared_data),
                {},
                GameImportService._tr("Downloading runner: {runner_name}").format(runner_name=runner_name),
            )
            queue.add_task(
                lambda logger: cls._task_extract_runner(logger, runner_type, runner_name, shared_data),
                {},
                GameImportService._tr("Extracting runner: {runner_name}").format(runner_name=runner_name),
            )
        else:
            queue.add_task(
                lambda logger, r=runner_name: logger(
                    f"Runner '{r}' already installed, skipping download."
                ),
                {},
                GameImportService._tr("Checking runner"),
            )

        if PrefixManager.get_prefix_info(prefix_name):
            queue.add_task(
                lambda logger, p=prefix_name: logger(
                    f"Prefix '{p}' already exists, skipping creation."
                ),
                {},
                GameImportService._tr("Checking prefix"),
            )
        else:
            cls._setup_prefix_tasks(queue, prefix_data, runner_type, runner_path)

        queue.add_task(
            lambda logger: cls._task_download_assets(logger, game_data),
            {},
            GameImportService._tr("Downloading game artwork"),
        )
        queue.add_task(
            lambda logger: cls._task_create_game(logger, game_data, prefix_data),
            {},
            GameImportService._tr("Registering game: {name}").format(name=game_name),
        )
        return ""

    @staticmethod
    def _task_download_runner(console_logger, runner_type: str, runner_name: str, shared_data: dict) -> None:
        last_percent = [-1]

        def progress(percent: int) -> None:
            if percent % 5 == 0 and percent != last_percent[0]:
                console_logger(f"[Progress] {percent}% complete...")
                last_percent[0] = percent

        try:
            if runner_type == "proton":
                manager = RunnerManagerProtonGE()
                path = manager.get_runner_download({"tag": runner_name}, progress_callback=progress)
            else:
                parts = runner_name.replace("wine-", "").split("-")
                tag = parts[0]
                arch = "wow64" if "wow64" in runner_name else "amd64"
                release_data = {
                    "tag": tag,
                    "has_wow64": arch == "wow64",
                    "has_amd64": arch == "amd64",
                }
                manager = RunnerManagerKron4ek()
                path = manager.get_runner_download(release_data, arch=arch, progress_callback=progress)

            if not path:
                raise RuntimeError("Download returned no path.")

            shared_data["downloaded_path"] = path
            console_logger(f"Download complete: {path.name}")
        except Exception as exc:
            console_logger(f"[FATAL ERROR] Runner download failed: {exc}")
            raise

    @staticmethod
    def _task_extract_runner(console_logger, runner_type: str, runner_name: str, shared_data: dict) -> None:
        path = shared_data.get("downloaded_path")
        if not path or not Path(path).exists():
            raise RuntimeError("No downloaded archive found to extract.")

        user_settings = SettingsManager()
        dest_dir = (
            user_settings.get(config.USER_CONF_PROTON_RUNNERS_PATH, config.PROTON_RUNNERS_DIR)
            if runner_type == "proton"
            else user_settings.get(config.USER_CONF_WINE_RUNNERS_PATH, config.WINE_RUNNERS_DIR)
        )
        compression = "xz" if Path(path).suffix == ".xz" else "gz"

        console_logger(f"Extracting {Path(path).name}...")
        success = RunnerManagerInterface.extract_tar(path, dest_dir, runner_name, compression=compression)
        if success:
            console_logger("Extraction complete.")
        else:
            raise RuntimeError("Extraction failed.")

    @classmethod
    def _setup_prefix_tasks(
        cls,
        queue: Any,
        prefix_data: dict[str, Any],
        runner_type: str,
        runner_path: Path,
    ) -> None:
        prefix_name = prefix_data.get("name")
        prefix = PrefixManager(prefix_name)
        user_settings = SettingsManager()

        success = prefix.create_prefix(
            runner_path=str(runner_path),
            codecs=prefix_data.get("codecs", ""),
            winetricks=prefix_data.get("winetricks", ""),
            threetwop=prefix_data.get("threetwop", False),
            executor=queue,
        )
        if not success:
            logger.error("Failed to prepare prefix creation tasks.")
            return

        if prefix_data.get("fonts", False):
            saved_fonts = user_settings.get(config.USER_CONF_FONT_FOLDER, "")
            if saved_fonts:
                prefix.add_fonts(saved_fonts, executor=queue)
            else:
                queue.add_task(
                    lambda logger: logger("[WARNING] Skipping font symlink. Not configured in Settings."),
                    {},
                    GameImportService._tr("Fonts"),
                )

        prefix.dpi = prefix_data.get("dpi", False)
        if prefix.dpi:
            prefix.set_prefix_dpi(executor=queue)

        prefix.wayland_driver = prefix_data.get("wayland", False)
        if prefix.wayland_driver:
            prefix.enable_wayland_driver(executor=queue)

        if runner_type == "wine":
            prefix.install_dxvk(executor=queue)

    @staticmethod
    def _task_download_assets(console_logger, game_data: dict[str, Any]) -> None:
        user_settings = SettingsManager()
        covers_dir = Path(user_settings.get(config.USER_CONF_COVERS_PATH, config.COVERS_DIR))
        covers_dir.mkdir(parents=True, exist_ok=True)

        for url_key, path_key, label in (
            ("cover_source_url", "cover_path", "Cover"),
            ("layout_source_url", "layout_path", "Layout"),
        ):
            url = game_data.get(url_key)
            if not url or not str(url).strip():
                continue

            console_logger(f"Downloading game {label.lower()} from URL...")
            try:
                parsed_url = urllib.parse.urlparse(str(url))
                filename = Path(parsed_url.path).name
                target_path = covers_dir / filename

                response = requests.get(str(url), timeout=5)
                response.raise_for_status()
                with open(target_path, "wb") as handle:
                    handle.write(response.content)

                game_data[path_key] = str(target_path)
                console_logger(f"Successfully saved {label.lower()} to: {filename}")
            except Exception as exc:
                console_logger(f"[WARNING] Could not download {label.lower()}: {exc}. Skipping artwork...")
                logger.warning("Failed to download artwork asset (%s) from %s: %s", label, url, exc)

    @staticmethod
    def _task_create_game(
        console_logger,
        game_data: dict[str, Any],
        prefix_data: dict[str, Any],
    ) -> None:
        name = game_data.get("name")
        path = game_data.get("path")
        prefix = prefix_data.get("name")
        vndb = game_data.get("vndb", "")

        console_logger(f"Creating game entry for '{name}'...")
        card = GameCard.from_dict(name, game_data)
        if prefix:
            card.prefix = prefix
        GameManager.add_game(exe=path, name=name, prefix=prefix, vndb=vndb)

        savedata_settings = SettingsManager().get(config.USER_CONF_SAVEDATA, {})
        if savedata_settings.get(config.USER_CONF_SAVEDATA_ENABLED, False) and savedata_settings.get(
            config.USER_CONF_SAVEDATA_GDRIVE_ALL_GAMES, False
        ):
            card.gdrive = True

        GameManager.update_game(name, card.to_dict())
        console_logger(f"Game '{name}' registered successfully.")
