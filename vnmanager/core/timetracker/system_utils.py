"""Select the time-tracker system backend for the current platform."""

from core.timetracker.linux_system_utils import LinuxSystemUtils as SystemUtils

__all__ = ["SystemUtils", "collect_game_pids"]


def collect_game_pids(process_name, cmdline_hint=None, pid_provider=None) -> list[str]:
    """按名称查找游戏进程，并补上启动器拉起的其他主程序。"""
    pids = list(SystemUtils.get_pids_by_name(process_name, cmdline_hint=cmdline_hint))
    if pid_provider is not None:
        pids.extend(pid for pid in map(str, pid_provider()) if pid not in pids)
    return pids
