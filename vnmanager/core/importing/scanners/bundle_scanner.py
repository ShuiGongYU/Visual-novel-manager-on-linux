from __future__ import annotations

from pathlib import Path
from typing import Optional

from core.importing.bundle_parser import ConfigBundleParser
from core.importing.models import EnvironmentPlan, ImportCandidate, SourceType
from core.importing.scanners.base import build_reuse_environment_plan


class ConfigBundleScanner:
    """解析导出配置包并生成带环境预检与风险告警的导入候选项。"""

    @staticmethod
    def scan(bundle_path: str | Path) -> tuple[Optional[ImportCandidate], str]:
        bundle, err = ConfigBundleParser.load(bundle_path)
        if bundle is None:
            return (None, err)

        game_data = bundle["game"]
        prefix_data = dict(bundle.get("prefix") or {})
        risk_warnings = list(bundle.get("risk_warnings") or [])

        environment: Optional[EnvironmentPlan] = None
        if prefix_data:
            environment, plan_err = ConfigBundleParser.plan_environment(prefix_data)
            if environment is None:
                return (None, plan_err)
        elif game_data.get("prefix"):
            environment = build_reuse_environment_plan(str(game_data["prefix"]))

        exe_path = str(game_data.get("path", "") or "")
        root_dir = str(Path(exe_path).parent) if exe_path else ""
        raw_name = str(game_data.get("name", "") or "").strip()
        clean_name = raw_name or Path(bundle_path).stem

        candidate = ImportCandidate(
            source_id=SourceType.CONFIG_BUNDLE,
            source_type=SourceType.CONFIG_BUNDLE,
            root_dir=root_dir,
            executable_path=exe_path,
            candidate_executables=[exe_path] if exe_path else [],
            raw_name=raw_name or clean_name,
            clean_name=clean_name,
            vndb_id=str(game_data.get("vndb", "") or ""),
            local_meta_loaded=False,
            game_data=game_data,
            environment=environment,
            risk_warnings=risk_warnings,
        )
        return (candidate, "")
