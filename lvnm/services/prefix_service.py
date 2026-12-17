import logging
from datetime import datetime
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication

from core.launchers.launcher_wine_game import LauncherWineGame
from core.prefix_manager import PrefixManager
from services.desktop_service import DesktopService

logger = logging.getLogger(__name__)


class PrefixService:
    """编排 Prefix 创建、编辑任务队列及生命周期操作，无任何界面依赖。"""

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("PrefixService", text)

    @staticmethod
    def plan_create(data: dict[str, Any], executor: Any) -> Optional[PrefixManager]:
        """校验名称并向任务队列追加 Prefix 初始化、字体、DPI、Wayland 与 DXVK 任务。"""
        name = str(data.get("name") or "").strip()
        if PrefixManager.get_prefix_info(name) or PrefixManager.is_virtual_prefix_name(name):
            raise ValueError(PrefixService._tr("Prefix '{}' already exists.").format(name))

        fonts_path = data.get("fonts", None)
        dpi = bool(data.get("dpi", False))
        wayland = bool(data.get("wayland", False))
        threetwop = bool(data.get("32bit", False))

        prefix = PrefixManager(name)
        success = prefix.create_prefix(
            runner_path=data["runner_path"],
            codecs=data.get("codecs", ""),
            winetricks=data.get("winetricks", ""),
            dpi=dpi,
            wayland=wayland,
            threetwop=threetwop,
            executor=executor,
        )
        if not success:
            return None

        if fonts_path:
            prefix.add_fonts(fonts_path, executor=executor)
        if dpi:
            prefix.set_prefix_dpi(executor=executor)
        if wayland:
            prefix.enable_wayland_driver(executor=executor)
        if prefix.type == "wine":
            prefix.install_dxvk(executor=executor)
        return prefix

    @staticmethod
    def plan_edit(manager: PrefixManager, data: dict[str, Any], executor: Any) -> bool:
        """校验目录与改名后仅把变更项排入队列，返回是否存在待执行任务。"""
        if manager.check_prefix_exists() is False:
            logger.error("Prefix Path doesn't exist")
            raise ValueError(PrefixService._tr("Prefix Path does not exist"))

        target_name = str(data.get("name") or "")
        if target_name != manager.name:
            if not manager.rename_prefix(target_name):
                raise ValueError(
                    PrefixService._tr("Could not rename prefix. Name might already exist.")
                )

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
    def finalize_edit(manager: PrefixManager) -> None:
        """更新 update_date 并持久化 Prefix 元数据，失败时透传 RuntimeError。"""
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if hasattr(manager, "card") and manager.card is not None:
            manager.card.update_date = now_str
        manager._save_metadata()

    @staticmethod
    def delete(name: str) -> None:
        """删除指定 Prefix 的磁盘目录与元数据记录。"""
        try:
            PrefixManager(name).delete_prefix()
        except RuntimeError:
            raise
        except Exception as exc:
            raise RuntimeError(str(exc)) from exc

    @staticmethod
    def run_tool(name: str, tool: str) -> None:
        """在指定 Prefix 内运行 Wine 工具（regedit / winecfg / winefile / wineconsole）。"""
        try:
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
