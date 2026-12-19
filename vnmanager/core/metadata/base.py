from typing import Protocol, runtime_checkable

from core.metadata.models import MetadataHit, MetadataRecord


@runtime_checkable
class MetadataProvider(Protocol):
    """元数据源统一协议。"""

    source: str

    def search(self, name: str) -> list[MetadataHit]:
        """按游戏名称搜索候选列表；失败时记日志并返回空列表。"""
        ...

    def fetch(self, item_id: str) -> MetadataRecord | None:
        """按数据源条目 ID 拉取完整元数据；失败或不存在时记日志并返回 None。"""
        ...
