from datetime import datetime
import re
from typing import Any

from PySide6.QtCore import QCoreApplication

_COLUMNS = (
    "Timestamp_Start",
    "Timestamp_End",
    "Duration",
    "ActiveTime",
    "App",
    "Title",
    "Status",
    "Tags",
)


def _duration_to_seconds(duration_str: str) -> int:
    if not duration_str or duration_str == "None":
        return 0
    try:
        parts = [int(p) for p in str(duration_str).split(":")]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return 0
    except (ValueError, TypeError):
        return 0


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    raw = str(value or "")
    parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    if parsed.strftime("%Y-%m-%d %H:%M:%S") != raw:
        raise ValueError
    return parsed


class TrackingEntriesService:
    """时长记录校验、手动记录构建、应用名校验与按天分组逻辑服务。"""

    COLUMNS = _COLUMNS

    @staticmethod
    def _tr(text: str) -> str:
        return QCoreApplication.translate("TrackingEntriesService", text)

    @staticmethod
    def validate_row(row: dict[str, Any], loaded_app: str, log_manager: Any) -> None:
        """逐条校验编辑后的 CSV 行，失败时抛出带原界面文案的 ValueError。"""
        for label in ("Timestamp_Start", "Timestamp_End"):
            raw = str(row.get(label) or "")
            try:
                parsed = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
                if parsed.strftime("%Y-%m-%d %H:%M:%S") != raw:
                    raise ValueError
            except ValueError:
                raise ValueError(
                    TrackingEntriesService._tr("{} must use YYYY-MM-DD HH:MM:SS.").format(label)
                ) from None

        start = datetime.strptime(str(row["Timestamp_Start"]), "%Y-%m-%d %H:%M:%S")
        end = datetime.strptime(str(row["Timestamp_End"]), "%Y-%m-%d %H:%M:%S")
        if end < start:
            raise ValueError(TrackingEntriesService._tr("End time must be after start time."))

        for label in ("Duration", "ActiveTime"):
            val = str(row.get(label) or "")
            if not re.fullmatch(r"\d+:[0-5]\d:[0-5]\d", val):
                raise ValueError(
                    TrackingEntriesService._tr("{} must use H:MM:SS.").format(label)
                )

        dur_fn = getattr(log_manager, "_duration_to_seconds", _duration_to_seconds)
        if dur_fn(row["ActiveTime"]) > dur_fn(row["Duration"]):
            raise ValueError(TrackingEntriesService._tr("Active time cannot exceed duration."))

        if any(any(ch in str(value) for ch in ";\r\n") for value in row.values()):
            raise ValueError(TrackingEntriesService._tr("Entries cannot contain semicolons or line breaks."))

        if row.get("App") != loaded_app:
            raise ValueError(TrackingEntriesService._tr("The app column cannot be changed in this log."))

    @staticmethod
    def build_manual_session(
        app: str,
        start: datetime | str,
        end: datetime | str,
        active_text: str,
        title: str,
        tags: str,
        log_manager: Any = None,
    ) -> dict[str, Any]:
        """校验手动录入时长参数并构造供 LogManager.save_session 使用的字典。"""
        try:
            start_dt = _parse_timestamp(start)
            end_dt = _parse_timestamp(end)
        except ValueError:
            raise ValueError(
                TrackingEntriesService._tr(
                    "Choose a valid time range and enter active time as H:MM:SS."
                )
            ) from None

        duration = int((end_dt - start_dt).total_seconds())
        active_clean = str(active_text or "").strip()
        if duration < 0 or not re.fullmatch(r"\d+:[0-5]\d:[0-5]\d", active_clean):
            raise ValueError(
                TrackingEntriesService._tr(
                    "Choose a valid time range and enter active time as H:MM:SS."
                )
            )

        dur_fn = getattr(log_manager, "_duration_to_seconds", _duration_to_seconds)
        active_seconds = dur_fn(active_clean)
        if active_seconds > duration:
            raise ValueError(
                TrackingEntriesService._tr(
                    "Active time cannot exceed the time between start and end."
                )
            )

        clean_title = str(title or "").strip() or app
        clean_tags = str(tags or "").strip()
        if any(ch in value for value in (clean_title, clean_tags) for ch in ";\r\n"):
            raise ValueError(
                TrackingEntriesService._tr(
                    "Title and tags cannot contain semicolons or line breaks."
                )
            )

        return {
            "start": start_dt,
            "end": end_dt,
            "duration": duration,
            "active_time": active_seconds,
            "app": app,
            "title": clean_title,
            "status": "Manual",
            "tags": clean_tags,
        }

    @staticmethod
    def validate_app_name(name: str) -> str:
        """去空白并拒绝空串或含分号、换行的应用名。"""
        cleaned = str(name or "").strip()
        if not cleaned or any(ch in cleaned for ch in ";\r\n"):
            raise ValueError(
                TrackingEntriesService._tr("Enter an app name without semicolons or line breaks.")
            )
        return cleaned

    @staticmethod
    def group_by_day(
        sessions: list[dict[str, str]],
        unknown_date_label: str = "Unknown date",
    ) -> list[tuple[str, list[tuple[int, dict[str, str]]]]]:
        """按 Timestamp_Start 倒序并按天分组，保留每条记录在 CSV 中的原始行号。"""
        groups: dict[str, list[tuple[int, dict[str, str]]]] = {}
        for row_index, row in sorted(
            enumerate(sessions),
            key=lambda entry: entry[1].get("Timestamp_Start") or "",
            reverse=True,
        ):
            day = (row.get("Timestamp_Start") or "").split(" ")[0] or unknown_date_label
            groups.setdefault(day, []).append((row_index, row))
        return list(groups.items())
