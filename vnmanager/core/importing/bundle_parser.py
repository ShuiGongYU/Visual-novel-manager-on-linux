from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

from core import config
from core.importing.models import EnvironmentMode, EnvironmentPlan
from core.prefix_manager import PrefixManager
from core.runner_manager import RunnerManagerInterface
from core.settings_manager import SettingsManager

logger = logging.getLogger(__name__)

_RISK_FIELDS = (
    ("pre_launch_script", "启动前脚本 (pre_launch_script)"),
    ("exit_script", "退出后脚本 (exit_script)"),
    ("pre_launch_args", "启动前包装参数 (pre_launch_args)"),
    ("registry_path", "注册表导入路径 (registry_path)"),
)


def _normalize_bool_str(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return "true" if value.strip().lower() == "true" else "false"
    return "false"


def _has_illegal_prefix_chars(prefix_name: str) -> bool:
    if not prefix_name or prefix_name in (".", ".."):
        return True
    if "/" in prefix_name or "\\" in prefix_name or ".." in prefix_name or "\x00" in prefix_name:
        return True
    return False


class ConfigBundleParser:
    """解析与校验游戏配置包（.json）及内置导入模板。"""

    @staticmethod
    def extract_risk_warnings(game_data: dict[str, Any]) -> list[str]:
        warnings: list[str] = []
        if not isinstance(game_data, dict):
            return warnings
        for field_name, label in _RISK_FIELDS:
            raw_val = game_data.get(field_name)
            if isinstance(raw_val, str) and raw_val.strip():
                warnings.append(f"包含高风险配置 {label}: {raw_val.strip()}")
        return warnings

    @staticmethod
    def load(path: str | Path) -> tuple[Optional[dict[str, Any]], str]:
        bundle_path = Path(path)
        if not bundle_path.is_file():
            return (None, f"配置包文件不存在: {bundle_path}")

        try:
            with open(bundle_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except json.JSONDecodeError as e:
            return (None, f"配置包 JSON 解析失败: {e}")
        except OSError as e:
            return (None, f"读取配置包失败: {e}")

        if not isinstance(raw, dict):
            return (None, "配置包顶层结构必须为 JSON 对象")

        raw_game = raw.get("game")
        if not isinstance(raw_game, dict):
            return (None, "配置包缺少有效的 'game' 对象")

        raw_prefix = raw.get("prefix")
        if raw_prefix is not None and not isinstance(raw_prefix, dict):
            return (None, "配置包中的 'prefix' 字段必须为 JSON 对象")

        game_data = dict(raw_game)
        if "coverpath" in game_data:
            legacy_cover = game_data.pop("coverpath")
            if not game_data.get("cover_path"):
                game_data["cover_path"] = legacy_cover

        for toggle_key in ("gamescope", "rtUpscaler"):
            section = game_data.get(toggle_key)
            if isinstance(section, dict):
                normalized_section = dict(section)
                normalized_section["enabled"] = _normalize_bool_str(normalized_section.get("enabled", "false"))
                game_data[toggle_key] = normalized_section

        prefix_data = dict(raw_prefix) if isinstance(raw_prefix, dict) else {}
        risk_warnings = ConfigBundleParser.extract_risk_warnings(game_data)

        return (
            {
                "game": game_data,
                "prefix": prefix_data,
                "risk_warnings": risk_warnings,
            },
            "",
        )

    @staticmethod
    def list_builtin_templates() -> list[dict[str, Any]]:
        templates_dir = Path(config.IMPORT_TEMPLATES_DIR)
        if not templates_dir.exists() or not templates_dir.is_dir():
            return []

        templates: list[dict[str, Any]] = []
        for json_file in sorted(templates_dir.glob("*.json"), key=lambda p: p.name.lower()):
            bundle, err = ConfigBundleParser.load(json_file)
            if bundle is None:
                logger.warning(f"跳过无效内置导入模板 {json_file}: {err}")
                continue
            game = bundle["game"]
            prefix = bundle["prefix"]
            raw_runner = str(prefix.get("runner", "") or "")
            templates.append(
                {
                    "id": json_file.stem,
                    "name": str(game.get("name") or json_file.stem),
                    "path": str(json_file),
                    "prefix_name": str(prefix.get("name") or game.get("prefix") or ""),
                    "runner_name": Path(raw_runner).name if raw_runner else "",
                    "runner_type": str(prefix.get("type") or ""),
                    "codecs": str(prefix.get("codecs") or ""),
                    "winetricks": str(prefix.get("winetricks") or ""),
                    "fonts": bool(prefix.get("fonts", False)),
                    "dpi": bool(prefix.get("dpi", False)),
                    "wayland": bool(prefix.get("wayland", False)),
                    "threetwop": bool(prefix.get("threetwop", False)),
                    "envvar": dict(game.get("envvar")) if isinstance(game.get("envvar"), dict) else {},
                }
            )
        return templates

    @staticmethod
    def _is_runner_installed(runner_type: str, runner_name: str, raw_runner: str) -> bool:
        settings = SettingsManager()
        if runner_type == "wine":
            runners_dir = Path(settings.get(config.USER_CONF_WINE_RUNNERS_PATH, config.WINE_RUNNERS_DIR))
        else:
            runners_dir = Path(settings.get(config.USER_CONF_PROTON_RUNNERS_PATH, config.PROTON_RUNNERS_DIR))

        if RunnerManagerInterface.is_runner_valid(runners_dir / runner_name):
            return True
        if raw_runner and Path(raw_runner).is_absolute():
            return RunnerManagerInterface.is_runner_valid(raw_runner)
        return False

    @staticmethod
    def _diff_prefix_configs(existing: dict[str, Any], target: dict[str, Any], target_type: str, target_runner: str) -> list[str]:
        conflicts: list[str] = []

        existing_type = str(existing.get("type", "")).strip().lower()
        if existing_type and existing_type != target_type:
            conflicts.append(f"运行类型不一致: 本地={existing_type}, 配置={target_type}")

        existing_runner_raw = str(existing.get("runner", "") or "")
        existing_runner = Path(existing_runner_raw).name if existing_runner_raw else ""
        if existing_runner != target_runner:
            conflicts.append(f"Runner 不一致: 本地={existing_runner or '(空)'}, 配置={target_runner}")

        existing_codecs = set(str(existing.get("codecs", "") or "").split())
        target_codecs = set(str(target.get("codecs", "") or "").split())
        if existing_codecs != target_codecs:
            conflicts.append(
                f"Codecs 不一致: 本地={' '.join(sorted(existing_codecs)) or '(无)'}, "
                f"配置={' '.join(sorted(target_codecs)) or '(无)'}"
            )

        existing_tricks = set(str(existing.get("winetricks", "") or "").split())
        target_tricks = set(str(target.get("winetricks", "") or "").split())
        if existing_tricks != target_tricks:
            conflicts.append(
                f"Winetricks 不一致: 本地={' '.join(sorted(existing_tricks)) or '(无)'}, "
                f"配置={' '.join(sorted(target_tricks)) or '(无)'}"
            )

        existing_32 = bool(existing.get("threetwop", False))
        target_32 = bool(target.get("threetwop", False))
        if existing_32 != target_32:
            conflicts.append(f"32位前缀(threetwop) 不一致: 本地={existing_32}, 配置={target_32}")

        return conflicts

    @staticmethod
    def plan_environment(prefix_data: dict[str, Any]) -> tuple[Optional[EnvironmentPlan], str]:
        if not isinstance(prefix_data, dict):
            return (None, "Prefix 配置必须为字典")

        prefix_name = str(prefix_data.get("name", "") or "").strip()
        if not prefix_name:
            return (None, "缺少有效的 Prefix 名称")

        if _has_illegal_prefix_chars(prefix_name):
            return (None, f"Prefix 名称包含非法路径字符: {prefix_name}")

        raw_type = str(prefix_data.get("type", "") or "").strip().lower()
        if PrefixManager.is_virtual_prefix_name(prefix_name) or raw_type == config.NATIVE or raw_type.startswith("emulation-"):
            resolved = PrefixManager.resolve_prefix_info(prefix_name)
            resolved_type = str(resolved.get("type", raw_type)) if isinstance(resolved, dict) else (raw_type or config.NATIVE)
            is_available = resolved is not None or raw_type == config.NATIVE
            return (
                EnvironmentPlan(
                    mode=EnvironmentMode.VIRTUAL,
                    prefix_name=prefix_name,
                    runner_type=resolved_type,
                    runner_name=prefix_name,
                    runner_installed=is_available,
                    prefix_exists=is_available,
                    prefix_conflict_details=[],
                    prefix_data=dict(resolved) if isinstance(resolved, dict) else dict(prefix_data),
                ),
                "",
            )

        if raw_type not in ("wine", "proton"):
            return (None, f"不支持的 Prefix 类型: {raw_type or '(空)'}")

        raw_runner = str(prefix_data.get("runner", "") or "").strip()
        runner_name = Path(raw_runner).name if raw_runner else ""
        if not runner_name:
            return (None, f"Prefix '{prefix_name}' 缺少 Runner 名称")

        runner_installed = ConfigBundleParser._is_runner_installed(raw_type, runner_name, raw_runner)
        existing_prefix = PrefixManager.get_prefix_info(prefix_name)
        prefix_exists = isinstance(existing_prefix, dict)

        if prefix_exists:
            conflicts = ConfigBundleParser._diff_prefix_configs(existing_prefix, prefix_data, raw_type, runner_name)
            mode = EnvironmentMode.REUSE_EXISTING
        else:
            conflicts = []
            mode = EnvironmentMode.CREATE_FROM_BUNDLE

        return (
            EnvironmentPlan(
                mode=mode,
                prefix_name=prefix_name,
                runner_type=raw_type,
                runner_name=runner_name,
                runner_installed=runner_installed,
                prefix_exists=prefix_exists,
                prefix_conflict_details=conflicts,
                prefix_data=dict(prefix_data),
            ),
            "",
        )
