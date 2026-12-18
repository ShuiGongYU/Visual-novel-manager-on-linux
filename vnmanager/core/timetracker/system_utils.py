"""Select the time-tracker system backend for the current platform."""

from core.timetracker.linux_system_utils import LinuxSystemUtils as SystemUtils

__all__ = ["SystemUtils"]
