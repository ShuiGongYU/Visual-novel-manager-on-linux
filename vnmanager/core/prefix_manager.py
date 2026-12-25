import os
import subprocess
import json
import shutil
from core import config
import requests
import tarfile
import tempfile
import logging
from pathlib import Path
from datetime import datetime
from pathlib import Path
from core.model.prefix import Prefix
from core.execution_manager import ExecutionManager
from core.log_redaction import describe_env
from core.prefix_backup import delete_prefix_backups, rename_prefix_backups
from core.prefix_fonts import apply_font_configuration
from core.prefix_runtime import PrefixBusyError, is_prefix_running, prefix_busy, wait_prefix_idle
from core.system_utils import SystemUtils
from core.settings_manager import SettingsManager
from core.emulation_manager import EmulationManager

logger = logging.getLogger(__name__)

DXVK_DLLS = ("d3d9.dll", "d3d10core.dll", "d3d11.dll", "dxgi.dll")

class PrefixManager:
    CODEC_SH = config.CODEC_SCRIPT
    PREFIXES_FILE = config.PREFIXES_DATA
    DXVK_DIR = config.DXVK_DIR
    DXVK_API_URL = config.DXVK_API_URL

    def __init__(self, name: str):
        self.user_settings = SettingsManager()
        self.name = name
        self.prefix_path = self.DATA_ROOT / name
        self.runner_path = None
        self.type = None
        self.codecs = ""
        self.winetricks = ""
        self.env = SystemUtils.get_clean_env()
        self.env["WINEPREFIX"] = str(self.prefix_path)
        self.fonts = False
        self.dpi = False
        self.wayland_driver = False
        self.threetwop = False
        self.dxvk = ""
        self.envvar: dict[str, str] = {}
        
        # Automatically load data if it exists
        self._load_from_json()

    @property
    def DATA_ROOT(self) -> Path:
        """
        Dynamically retrieves the prefixes folder directory.
        """
        # Fetch from JSON settings, fallback to the hardcoded config path
        path_val = self.user_settings.get(config.USER_CONF_PREFIXES_PATH, config.PREFIXES_DIR)
        return Path(path_val)

    def _load_from_json(self):
        """Attempts to populate object attributes from the JSON file."""
        info = self.get_prefix_info(self.name)
        if info:
            self.card = Prefix.from_dict(self.name, info)
            self.prefix_path = Path(self.card.path)
            self.runner_path = Path(self.card.runner)
            self.type = self.card.type
            self.codecs = self.card.codecs
            self.winetricks = self.card.winetricks
            self.fonts = self.card.fonts
            self.dpi = self.card.dpi
            self.wayland_driver = self.card.wayland
            self.threetwop = self.card.threetwop
            self.dxvk = self.card.dxvk
            self.envvar = dict(self.card.envvar or {})
            self._setup_env()
            return True

        logger.debug(f"Prefix {self.name} does not exist yet")
        return False

    def _setup_env(self):
        """Configures the environment based on current runner_path and type."""
        if not self.runner_path:
            return

        if self.type == "proton":
            self.env["PROTONPATH"] = str(self.runner_path)
            self.env["GAMEID"] = "umu-default"
            self.env["STORE"] = "none"
            wine_bin = self.runner_path / "files" / "bin" / "wine"
            self.env["WINE"] = str(wine_bin)
            self.runner_command = [SystemUtils.get_tool_path("umu-run")]
        else:
            wine_bin = self.runner_path / "bin" / "wine"
            self.env["WINE"] = str(wine_bin)
            self.env["PATH"] = f"{wine_bin.parent}:{self.env.get('PATH', '')}"
            self.runner_command = [str(wine_bin)]
            if self.threetwop:
                self.env["WINEARCH"] = "win32"

    def create_prefix(self, runner_path: str, codecs: str = "", winetricks: str = "", dpi: bool = False, wayland: bool = False, threetwop: bool = False, executor=None, runner_type: str | None = None, envvar: dict[str, str] | None = None):
        """Physical creation and initialization of the prefix."""
        if self.is_virtual_prefix_name(self.name):
            raise RuntimeError(f"Prefix name '{self.name}' is reserved for a virtual prefix.")
        if not self.is_valid_prefix_name(self.name):
            raise RuntimeError(f"Invalid prefix name: {self.name!r}")

        logger.info(f"--- Creating Prefix: {self.name} ---")
        self.runner_path = Path(runner_path)
        if runner_type is not None:
            normalized_type = str(runner_type).strip().lower()
            if normalized_type not in ("proton", "wine"):
                raise ValueError(f"Unsupported runner_type: {runner_type}")
            self.type = normalized_type
        else:
            self.type = "proton" if (self.runner_path / "proton").exists() else "wine"
        self.codecs = codecs
        self.winetricks = ""
        self.dpi = dpi
        self.wayland_driver = wayland
        self.threetwop = threetwop
        self.envvar = (
            {str(k).strip(): str(v) for k, v in envvar.items() if str(k).strip()}
            if isinstance(envvar, dict)
            else {}
        )
        self._setup_env()

        try:
            self.prefix_path.mkdir(parents=True, exist_ok=True)
            
            logger.info("Initializing prefix (wineboot)...")
            cmd = self.runner_command + ["wineboot", "-u"]
            desc = f"Initializing prefix {self.name} (wineboot)"

            # Callback method
            def finalize_creation():
                self._save_metadata()
                logger.info(f"Prefix {self.name} ready.")

            if executor:
                # Add wineboot to the queue
                executor.add_task(cmd, self.env, desc, on_finished_callback=finalize_creation)

                # Add Codecs and Winetricks to the queue
                if self.codecs:
                    self.install_codecs(self.codecs, executor=executor)
                if winetricks:
                    self.install_winetricks(winetricks, executor=executor)
            else:
                ExecutionManager.run(cmd, self.env, wait=True)
                finalize_creation()
                if self.codecs:
                    self.install_codecs(self.codecs)
                if winetricks:
                    self.install_winetricks(winetricks)

            return True

        except Exception as e:
            logger.error(f"Creation failed: {e}", exc_info=True)
            # Clean up if it's a 'zombie' prefix (dir exists but no drive_c)
            if self.prefix_path.exists() and not (self.prefix_path / "drive_c").exists():
                shutil.rmtree(self.prefix_path)
            raise RuntimeError(f"Creation failed: {e}")

    def install_codecs(self, codecs_list: str, executor=None):
        """Installs or updates codecs in an existing prefix."""
        if not self.CODEC_SH.exists():
            logger.debug(f"Codec script missing at {self.CODEC_SH}")
            return False

        logger.info(f"Installing codecs into {self.name}: {codecs_list}")
        desc = f"Installing codecs: {codecs_list}"
        cmd = ["sh", str(self.CODEC_SH)] + codecs_list.split()

        def finalize():
            new_codecs = set(self.codecs.split()) | set(codecs_list.split())
            self.codecs = " ".join(sorted(new_codecs))
            self._save_metadata()

        if executor:
            executor.add_task(cmd, self.env, desc, on_finished_callback=finalize)
        else:
            ExecutionManager.run(cmd, self.env, wait=True, suppress_codes=[1])
            finalize()
        return True

    def install_winetricks(self, winetricks_list: str, executor=None):
        """Installs winetricks components into the prefix."""
        winetricks_bin = SystemUtils.get_tool_path("winetricks")

        logger.info(f"Installing winetricks into {self.name}: {winetricks_list}")
        desc = f"Installing winetricks: {winetricks_list}"
        cmd = [winetricks_bin, "-q", "--unattended"] + winetricks_list.split()

        # Isolate the internal AppImage libraries strictly to the winetricks environment scope
        winetricks_env = self.env.copy()
        appdir = os.environ.get("APPDIR")
        if appdir:
            bundled_libs = str(Path(appdir) / "usr" / "lib")
            winetricks_env["LD_LIBRARY_PATH"] = f"{bundled_libs}:{winetricks_env.get('LD_LIBRARY_PATH', '')}"

        logger.debug("Environment Variables Winetricks:")
        for var, val in describe_env(winetricks_env):
            logger.debug(f"   {var:<18}: {val}")

        def finalize():
            valid_verbs = [v for v in winetricks_list.split() if self.winetrick_exists(v, winetricks_bin, winetricks_env)]
            invalid_verbs = [v for v in winetricks_list.split() if v not in valid_verbs]
            if invalid_verbs:
                logger.warning(f"Unknown winetricks: {invalid_verbs}")
            
            if valid_verbs:
                new_tricks = set(self.winetricks.split()) | set(valid_verbs)
                self.winetricks = " ".join(sorted(new_tricks))
                self._save_metadata()

        if executor:
            executor.add_task(cmd, winetricks_env, desc, on_finished_callback=finalize)
        else:
            ExecutionManager.run(cmd, winetricks_env, wait=True)
            finalize()

        return True

    @staticmethod
    def winetrick_exists(verb: str, winetricks_bin: str, env_vars: dict) -> bool:
        """Returns True if the given winetricks verb is known/valid."""
        try:
            result = subprocess.run(
                [winetricks_bin, "list-all"],
                capture_output=True, 
                text=True,
                env=env_vars
            ) 
            
            for line in result.stdout.splitlines():
                parts = line.split()
                if parts and parts[0] == verb:
                    return True

            if result.stderr:
                logger.debug(f"winetricks list-all stderr: {result.stderr.strip()}")

            return False
        except Exception as e:
            logger.warning(f"winetrick_exists check failed for '{verb}': {e}", exc_info=True)
            return False

    def add_fonts(self, fonts_source_path: str = "", executor=None):
        """递归链接字体并写入中日文字体注册表映射。"""
        def run_fonts_task(logger=None, cancel_event=None):
            result = apply_font_configuration(
                prefix_path=self.prefix_path,
                runner_command=list(getattr(self, "runner_command", []) or []),
                env=dict(self.env),
                fonts_source_path=str(fonts_source_path or ""),
                is_proton=(self.type == "proton"),
                runner_path=self.runner_path,
                cancel_event=cancel_event,
                log=logger,
            )
            if result.configured:
                self.fonts = True
                self._save_metadata()
                if logger is not None:
                    logger("Chinese and Japanese fonts configured.")
            elif logger is not None:
                logger("[WARNING] Font configuration skipped because no CJK fonts were found.")
            return result

        if executor:
            executor.add_task(
                run_fonts_task,
                self.env,
                "Configuring Chinese and Japanese fonts...",
            )
        else:
            run_fonts_task()

        return True

    @staticmethod
    def _read_prefixes_for_write(target_path: Path | None = None) -> dict:
        """写入前读取容器配置；文件损坏时报错并保留原文件。"""
        path = Path(target_path) if target_path is not None else Path(config.PREFIXES_DATA)
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error("Prefixes metadata file is corrupted (%s): %s", path, e)
            raise RuntimeError(f"Prefixes metadata file is corrupted: {path}") from e
        if not isinstance(data, dict):
            logger.error("Prefixes metadata file root is not an object: %s", path)
            raise RuntimeError(f"Prefixes metadata file is corrupted: {path}")
        return data

    @staticmethod
    def _write_prefixes_file(data: dict, target_path: Path | None = None) -> None:
        """原子写入容器配置（同目录临时文件 + os.replace）。"""
        path = Path(target_path) if target_path is not None else Path(config.PREFIXES_DATA)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, indent=4)

        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _save_metadata(self):
        """Writes current state to the json file."""
        try:
            self.DATA_ROOT.mkdir(parents=True, exist_ok=True)
            json_file = self._read_prefixes_for_write(self.PREFIXES_FILE)

            card = Prefix(
                name=self.name,
                path=str(self.prefix_path),
                runner=str(self.runner_path),
                type=self.type,
                codecs=self.codecs,
                winetricks=self.winetricks,
                fonts=self.fonts,
                dpi=self.dpi,
                wayland=self.wayland_driver,
                threetwop=self.threetwop,
                dxvk=self.dxvk,
                envvar=dict(self.envvar or {}),
                update_date=(
                    self.card.update_date
                    if hasattr(self, "card") and getattr(self.card, "update_date", "")
                    else datetime.today().strftime("%Y-%m-%d %H:%M:%S")
                ),
            )
            json_file[self.name] = card.to_dict()

            self._write_prefixes_file(json_file, self.PREFIXES_FILE)
            self.card = card
            logger.info(f"Prefix {self.name} updated successfully.")
        except Exception as e:
            logger.error(f"Prefix saving failed: {e}", exc_info=True)
            raise RuntimeError(f"Prefix saving failed: {e}")

    def delete_prefix(self):
        """Wipes the folder, its backups and removes from json."""
        try:
            if is_prefix_running(self.prefix_path):
                raise RuntimeError(f"Prefix '{self.name}' is currently running.")
            with prefix_busy(self.prefix_path, reason="delete"):
                # 先读配置，损坏时不动磁盘目录
                json_file = self._read_prefixes_for_write(self.PREFIXES_FILE)
                if self.prefix_path.exists():
                    shutil.rmtree(self.prefix_path)
                delete_prefix_backups(self.prefix_path)

                if self.name in json_file:
                    del json_file[self.name]
                    self._write_prefixes_file(json_file, self.PREFIXES_FILE)
            logger.info(f"Prefix {self.name} deleted successfully.")
            return True
        except Exception as e:
            logger.error(f"Prefix deletion failed: {e}", exc_info=True)
            raise RuntimeError(f"Prefix deletion failed: {e}")

    def rename_prefix(self, new_name: str):
        """Renames the prefix folder, its backups and updates the json entry."""
        try:
            with prefix_busy(self.prefix_path, reason="rename"):
                return self._rename_prefix(new_name)
        except PrefixBusyError as e:
            logger.error("Cannot rename prefix: %s", e)
            return False

    def _rename_prefix(self, new_name: str):
        if self.is_virtual_prefix_name(new_name):
            logger.error(f"Prefix name '{new_name}' is reserved for a virtual prefix.")
            return False

        if not self.is_valid_prefix_name(new_name):
            logger.error("Invalid prefix name: %r", new_name)
            return False

        if self.get_prefix_info(new_name):
            logger.error(f"A prefix named '{new_name}' already exists in the json_file.")
            return False

        from core.game_manager import GameManager
        old_name = self.name
        old_path = Path(self.prefix_path)
        new_path = old_path.parent / new_name

        if is_prefix_running(old_path):
            logger.error("Cannot rename prefix '%s' while it is running.", old_name)
            return False

        folder_renamed = False
        backups_renamed: tuple[Path | None, Path | None] = (None, None)
        original_json = None
        try:
            folder_renamed = bool(SystemUtils.rename_folder(old_path, new_path))
            if not folder_renamed:
                logger.error("Failed to rename prefix folder from '%s' to '%s'.", old_path, new_path)
                return False

            backups_renamed = rename_prefix_backups(old_path, new_name)

            json_file = self._read_prefixes_for_write(self.PREFIXES_FILE)
            if old_name in json_file:
                snapshot = dict(json_file)
                json_file[new_name] = {
                    **json_file.pop(old_name),
                    "name": new_name,
                    "path": str(new_path),
                    "update_date": datetime.today().strftime('%Y-%m-%d %H:%M:%S'),
                }
                self._write_prefixes_file(json_file, self.PREFIXES_FILE)
                original_json = snapshot
                logger.info(f"json_file updated: '{old_name}' is now '{new_name}'")

            GameManager.update_prefix_references(old_name, new_name)

            self.name = new_name
            self.prefix_path = new_path
            if hasattr(self, "card") and self.card is not None:
                self.card.path = str(new_path)
                self.card.name = new_name
            return True

        except Exception as e:
            if original_json is not None:
                try:
                    self._write_prefixes_file(original_json, self.PREFIXES_FILE)
                except OSError as rollback_err:
                    logger.error("Failed to roll back prefixes metadata: %s", rollback_err)
            if backups_renamed[0] is not None and backups_renamed[1] is not None and backups_renamed[1].exists():
                try:
                    os.replace(backups_renamed[1], backups_renamed[0])
                except OSError as rollback_err:
                    logger.error("Failed to roll back prefix backups folder: %s", rollback_err)
            if folder_renamed:
                try:
                    rollback_ok = bool(SystemUtils.rename_folder(new_path, old_path))
                    if not rollback_ok:
                        logger.error("Failed to roll back prefix folder from '%s' to '%s'.", new_path, old_path)
                except Exception as rollback_err:
                    logger.error("Failed to roll back prefix folder from '%s' to '%s': %s", new_path, old_path, rollback_err, exc_info=True)
            logger.error(f"Failed to rename prefix: {e}", exc_info=True)
            return False

    def detect_dxvk_status(self) -> dict[str, str]:
        """检测容器 DXVK 状态；仅 Wine 支持，无版本记录时保守识别特征字节但不猜测版本号。"""
        if self.type != "wine":
            return {"status": "unsupported", "version": ""}
        recorded = str(self.dxvk or "").strip()
        if recorded:
            return {"status": "installed", "version": recorded}

        sys32 = self.prefix_path / "drive_c" / "windows" / "system32"
        if sys32.is_dir():
            for dll in DXVK_DLLS:
                dll_path = sys32 / dll
                if not dll_path.is_file():
                    continue
                try:
                    if b"dxvk" in dll_path.read_bytes().lower():
                        return {"status": "unknown", "version": ""}
                except OSError:
                    continue
        return {"status": "not_installed", "version": ""}

    def _find_builtin_dll_dir(self, arch: str) -> Path | None:
        if not self.runner_path:
            return None
        runner = Path(self.runner_path)
        if arch == "x64":
            candidates = (
                runner / "lib" / "wine" / "x86_64-windows",
                runner / "lib64" / "wine" / "x86_64-windows",
            )
        else:
            candidates = (
                runner / "lib" / "wine" / "i386-windows",
                runner / "lib32" / "wine" / "i386-windows",
            )
        for cand in candidates:
            if cand.is_dir():
                return cand
        return None

    @staticmethod
    def _replace_dll(src: Path, dst: Path) -> None:
        # 目标可能是指向运行器的符号链接，直接覆盖会改到运行器本体
        tmp = dst.with_name(f".{dst.name}.tmp")
        try:
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
        finally:
            tmp.unlink(missing_ok=True)

    def install_dxvk(self, executor=None, *, force_32bit: bool = False):
        """
        Download and install DXVK into prefix
        """
        logger.info(f"--- Installing DXVK into {self.name} ---")
        
        def run_dxvk_logic(logger=None):
            def log_to_ui(msg):
                if logger:
                    logger(msg)
                logging.getLogger(__name__).debug(f"[DXVK] {msg}")

            if self.type != "wine":
                raise RuntimeError("DXVK is only supported for Wine prefixes.")

            try:
                with prefix_busy(self.prefix_path, reason="dxvk"):
                    if not wait_prefix_idle(self.prefix_path):
                        raise RuntimeError(f"Prefix '{self.name}' is currently running.")

                    response = requests.get(self.DXVK_API_URL, timeout=10)
                    response.raise_for_status()
                    release_data = response.json()

                    version_tag = release_data["tag_name"]
                    cache_folder = self.DXVK_DIR / version_tag

                    if not cache_folder.exists():
                        log_to_ui(f"Downloading DXVK {version_tag}...")

                        download_url = next(
                            asset["browser_download_url"]
                            for asset in release_data["assets"]
                            if asset["name"].endswith(".tar.gz")
                        )

                        self.DXVK_DIR.mkdir(parents=True, exist_ok=True)
                        staging_dir = Path(tempfile.mkdtemp(prefix=f".dxvk-{version_tag}.", dir=str(self.DXVK_DIR)))
                        try:
                            with tempfile.TemporaryDirectory() as tmpdir:
                                tmp_path = Path(tmpdir)
                                archive_path = tmp_path / "dxvk.tar.gz"

                                with requests.get(download_url, stream=True, timeout=30) as r:
                                    r.raise_for_status()
                                    with open(archive_path, "wb") as f:
                                        shutil.copyfileobj(r.raw, f)

                                with tarfile.open(archive_path, "r:gz") as tar:
                                    tar.extractall(path=tmp_path, filter="tar")

                                extracted = next(tmp_path.glob("dxvk-*"))
                                staged_content = staging_dir / "content"
                                shutil.copytree(extracted, staged_content)
                            # 同文件系统原子移入缓存目录，避免中断留下残缺目录
                            os.replace(staged_content, cache_folder)
                            log_to_ui(f"Saved DXVK {version_tag} to {self.DXVK_DIR}")
                        finally:
                            shutil.rmtree(staging_dir, ignore_errors=True)
                    else:
                        log_to_ui(f"Using DXVK version: {version_tag}")

                    sys32 = self.prefix_path / "drive_c" / "windows" / "system32"
                    syswow64 = self.prefix_path / "drive_c" / "windows" / "syswow64"
                    sys32.mkdir(parents=True, exist_ok=True)

                    log_to_ui("Copying DXVK DLLs to prefix...")

                    if self.threetwop:
                        # 32 位容器的 system32 存放 x86 DLL
                        for dll in DXVK_DLLS:
                            src = cache_folder / "x32" / dll
                            if src.exists():
                                self._replace_dll(src, sys32 / dll)
                    else:
                        for dll in DXVK_DLLS:
                            src = cache_folder / "x64" / dll
                            if src.exists():
                                self._replace_dll(src, sys32 / dll)
                        if syswow64.exists():
                            for dll in DXVK_DLLS:
                                src = cache_folder / "x32" / dll
                                if src.exists():
                                    self._replace_dll(src, syswow64 / dll)

                    self.dxvk = version_tag
                    self._save_metadata()
                    log_to_ui("DXVK installed successfully.")
                    return True

            except Exception as e:
                log_to_ui(f"DXVK installation failed: {e}")
                raise RuntimeError(f"DXVK installation failed: {e}") from e

        if executor:
            if not self.threetwop or force_32bit:
                logger.debug("adding task: Downloading and Installing DXVK")
                executor.add_task(run_dxvk_logic, self.env, "Downloading and Installing DXVK")
        else:
            run_dxvk_logic()

    def uninstall_dxvk(self, executor=None):
        """使用运行器自带的 builtin DLL 覆盖卸载 DXVK，任一源文件缺失则整体报错不破坏现状。"""
        logger.info(f"--- Uninstalling DXVK from {self.name} ---")

        def run_uninstall_logic(logger=None):
            def log_to_ui(msg):
                if logger:
                    logger(msg)
                logging.getLogger(__name__).debug(f"[DXVK] {msg}")

            if self.type != "wine":
                raise RuntimeError("DXVK is only supported for Wine prefixes.")

            try:
                with prefix_busy(self.prefix_path, reason="dxvk"):
                    if not wait_prefix_idle(self.prefix_path):
                        raise RuntimeError(f"Prefix '{self.name}' is currently running.")

                    sys32 = self.prefix_path / "drive_c" / "windows" / "system32"
                    syswow64 = self.prefix_path / "drive_c" / "windows" / "syswow64"
                    copy_plan: list[tuple[Path, Path]] = []

                    if self.threetwop:
                        x32_dir = self._find_builtin_dll_dir("x32")
                        if x32_dir is None:
                            raise RuntimeError("Built-in 32-bit Wine DLL directory not found in runner.")
                        for dll in DXVK_DLLS:
                            src = x32_dir / dll
                            if not src.is_file():
                                raise RuntimeError(f"Missing built-in DLL: {src}")
                            copy_plan.append((src, sys32 / dll))
                    else:
                        x64_dir = self._find_builtin_dll_dir("x64")
                        if x64_dir is None:
                            raise RuntimeError("Built-in 64-bit Wine DLL directory not found in runner.")
                        for dll in DXVK_DLLS:
                            src = x64_dir / dll
                            if not src.is_file():
                                raise RuntimeError(f"Missing built-in DLL: {src}")
                            copy_plan.append((src, sys32 / dll))
                        if syswow64.exists():
                            x32_dir = self._find_builtin_dll_dir("x32")
                            if x32_dir is None:
                                raise RuntimeError("Built-in 32-bit Wine DLL directory not found in runner.")
                            for dll in DXVK_DLLS:
                                src = x32_dir / dll
                                if not src.is_file():
                                    raise RuntimeError(f"Missing built-in DLL: {src}")
                                copy_plan.append((src, syswow64 / dll))

                    log_to_ui("Restoring built-in Wine DLLs...")
                    for src, dst in copy_plan:
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        self._replace_dll(src, dst)

                    self.dxvk = ""
                    self._save_metadata()
                    log_to_ui("DXVK uninstalled successfully.")
                    return True
            except Exception as e:
                log_to_ui(f"DXVK uninstall failed: {e}")
                raise RuntimeError(f"DXVK uninstall failed: {e}") from e

        if executor:
            executor.add_task(run_uninstall_logic, self.env, "Uninstalling DXVK")
        else:
            run_uninstall_logic()

    def set_prefix_dpi(self, disable:bool = False, executor=None):
        """
        Sets the Wine prefix DPI based on the primary monitor's physical resolution.
        
        Thresholds:
        <= 1080p          → 96  DPI (Wine default, no change)
        1081p – 1439p     → 144 DPI
        >= 1440p (4K etc) → 168 DPI
        
        DPI is written to the registry key Wine reads on startup:
        HKCU\\Control Panel\\Desktop → LogPixels (DWORD)
        """
        resolution = SystemUtils.get_mainscreen_resolution()

        if disable:
            dpi = 96
            if not resolution:
                logger.warning("Primary monitor resolution could not be detected; resetting prefix '%s' DPI to 96.", self.name)
                logger.info(f"Setting DPI for prefix '{self.name}' to {dpi}")
            else:
                width, height = resolution
                logger.info(f"Setting DPI for prefix '{self.name}' to {dpi} (detected resolution: {width}x{height})")
        else:
            if not resolution:
                logger.warning("Auto DPI skipped for prefix '%s' because the primary monitor resolution could not be detected.", self.name)
                return
            width, height = resolution
            if height <= 1080:
                return
            elif height < 1440:
                dpi = 144
            else:
                dpi = 168
            logger.info(f"Setting DPI for prefix '{self.name}' to {dpi} (detected resolution: {width}x{height})")

        cmd = self.runner_command + [
            "reg", "add",
            r"HKCU\Control Panel\Desktop",
            "/v", "LogPixels",
            "/t", "REG_DWORD",
            "/d", str(dpi),
            "/f"
        ]

        def finalize():
            logger.info(f"DPI set to {dpi} successfully.")

        if executor:
            executor.add_task(cmd, self.env, f"Setting prefix DPI to {dpi}", on_finished_callback=finalize)
        else:
            ExecutionManager.run(cmd, self.env, wait=True)
            finalize()

    def enable_wayland_driver(self, executor=None):
        """
        Enables Wine's native Wayland driver by modifying the registry.
        Requires Wine 9.0+ built with Wayland support.
        """
        logger.info(f"Enabling native Wayland driver for prefix '{self.name}'")

        cmd = self.runner_command + [
            "reg", "add",
            r"HKCU\Software\Wine\Drivers",
            "/v", "Graphics",
            "/t", "REG_SZ",
            "/d", "wayland",
            "/f"
        ]

        def finalize():
            logger.info(f"Wayland driver enabled successfully for '{self.name}'.")

        if executor:
            executor.add_task(cmd, self.env, "Enabling Wayland driver", on_finished_callback=finalize)
        else:
            ExecutionManager.run(cmd, self.env, wait=True)
            finalize()

    def disable_wayland_driver(self, executor=None):
        """
        Disables the native Wayland driver by forcing it back to X11.
        """
        logger.info(f"Disabling native Wayland driver for prefix '{self.name}'")

        cmd = self.runner_command + [
            "reg", "add",
            r"HKCU\Software\Wine\Drivers",
            "/v", "Graphics",
            "/t", "REG_SZ",
            "/d", "x11",
            "/f"
        ]

        def finalize():
            logger.info(f"Wayland driver disabled successfully for '{self.name}'.")

        if executor:
            executor.add_task(cmd, self.env, "Disabling Wayland driver", on_finished_callback=finalize)
        else:
            ExecutionManager.run(cmd, self.env, wait=True)
            finalize()

    def check_prefix_exists(self):
        if Path(self.prefix_path).exists():
            return True
        
        return False

    @staticmethod
    def get_prefix_info(name: str):
        return PrefixManager.get_prefix_json().get(name)

    @staticmethod
    def get_prefix_json():
        path = Path(config.PREFIXES_DATA)
        if not path.exists():
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
            logger.error("Failed to read prefixes metadata (%s): %s", path, e)
            return {}
        if not isinstance(data, dict):
            logger.error("Prefixes metadata root is not an object: %s", path)
            return {}
        return data

    @staticmethod
    def relocate_metadata_paths(old_base_path: str, new_base_path: str):
        """
        Iterates through all prefixes in the JSON and updates 'path' or 'runner' 
        if they are sub-paths of the old_base_path.
        """
        if not Path(config.PREFIXES_DATA).exists():
            return

        try:
            prefixes_data = PrefixManager._read_prefixes_for_write(config.PREFIXES_DATA)

            updated = False
            old_p = Path(old_base_path).resolve()
            new_p = Path(new_base_path).resolve()

            for name, data in prefixes_data.items():
                # We check both 'runner' and 'path' fields
                for field in ["runner", "path"]:
                    current_val = data.get(field)
                    if not current_val:
                        continue
                    
                    p_current = Path(current_val).resolve()
                    try:
                        # Check if current path is inside old path
                        rel_path = p_current.relative_to(old_p)
                        # If no error, it is a subpath. Update
                        new_full_path = new_p / rel_path
                        data[field] = str(new_full_path)
                        updated = True
                        logger.info(f"Relocated {field} for prefix '{name}': {data[field]}")
                    except ValueError:
                        # Not a subpath of the directory being moved
                        continue

            if updated:
                PrefixManager._write_prefixes_file(prefixes_data, config.PREFIXES_DATA)
                logger.info("Prefix metadata paths updated successfully.")

        except Exception as e:
            logger.error(f"Failed to relocate metadata paths: {e}", exc_info=True)

    @staticmethod
    def get_all_prefixes() -> dict:
        """All selectable prefixes, emulation and native at bottom."""
        reversed_prefixes = dict(reversed(list(PrefixManager.get_prefix_json().items())))
        reversed_prefixes.pop(config.NATIVE_PREFIX_NAME, None)
        native_prefix = {
            config.NATIVE_PREFIX_NAME: {
                "type": config.NATIVE,
                "virtual": True,
            }
        }
        return {
            **reversed_prefixes,
            **EmulationManager.get_virtual_prefixes(),
            **native_prefix,
        }

    @staticmethod
    def resolve_prefix_info(prefix_name: str) -> dict | None:
        """Resolve either a physical Wine prefix or a selectable virtual prefix."""
        return PrefixManager.get_all_prefixes().get(prefix_name)

    @staticmethod
    def is_virtual_prefix_name(prefix_name: str) -> bool:
        """Whether a name is reserved for a built-in virtual prefix."""
        return prefix_name == config.NATIVE_PREFIX_NAME or prefix_name in EmulationManager.get_emulator_prefixes()

    @staticmethod
    def is_valid_prefix_name(prefix_name: str) -> bool:
        """名称会直接作为目录名，禁止路径分隔符与隐藏目录（.backups 等内部目录）。"""
        name = str(prefix_name or "")
        return bool(name.strip()) and not name.startswith(".") and "/" not in name and "\0" not in name

    @staticmethod
    def get_prefix_type(prefix_name: str) -> str | None:
        """Resolves a prefix name to its type real or virtual."""
        return PrefixManager.get_all_prefixes().get(prefix_name, {}).get("type")

    @staticmethod
    def is_wine_game(game_card) -> bool:
        """True if this game's prefix is an actual wine/proton prefix."""
        return PrefixManager.get_prefix_type(game_card.prefix) in ("wine", "proton")