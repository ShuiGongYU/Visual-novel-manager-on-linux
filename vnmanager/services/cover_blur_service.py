"""封面预烘焙模糊底图缓存服务：低分辨率高斯近似模糊 + 提饱和，异步生成与按需清理。"""

from collections import deque
import hashlib
import logging
import os
from pathlib import Path
import threading
from typing import Iterable, Optional

from PySide6.QtCore import QObject, QUrl, Qt, Signal
from PySide6.QtGui import QImage

from core import config
from services.managed_thread import ManagedThread

logger = logging.getLogger(__name__)

_ALGO_VERSION = "v1"
_TARGET_LONG_EDGE = 64
_BLUR_RADIUS = 5
_BLUR_PASSES = 3
_SATURATION_BOOST = 1.25
_TRANSPARENT_BG = (30, 30, 30)


def _compute_cache_key(source_path: Path) -> Optional[tuple[str, str]]:
    """根据规范路径、mtime 与文件大小生成缓存键；不可用返回 None。"""
    try:
        resolved = source_path.resolve(strict=True)
        if not resolved.is_file():
            return None
        stat = resolved.stat()
    except OSError:
        return None
    raw = f"{_ALGO_VERSION}|{resolved}|{stat.st_mtime_ns}|{stat.st_size}"
    digest = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:24]
    return str(resolved), digest


def _box_blur_1d(
    src: list[float],
    dst: list[float],
    length: int,
    stride: int,
    offset: int,
    radius: int,
) -> None:
    """对单行或单列执行边缘夹紧的一维 box blur。"""
    if length <= 0 or radius <= 0:
        for i in range(length):
            dst[offset + i * stride] = src[offset + i * stride]
        return

    inv = 1.0 / (2 * radius + 1)
    first = src[offset]
    last = src[offset + (length - 1) * stride]

    # 初始化滑动窗口（含左侧 radius 个夹紧像素）
    acc = first * (radius + 1)
    for i in range(1, radius + 1):
        idx = i if i < length else length - 1
        acc += src[offset + idx * stride]

    for i in range(length):
        dst[offset + i * stride] = acc * inv
        right = i + radius + 1
        left = i - radius
        right_val = src[offset + right * stride] if right < length else last
        left_val = src[offset + left * stride] if left >= 0 else first
        acc += right_val - left_val


def _box_blur_rgb(
    channels: list[list[float]],
    width: int,
    height: int,
    radius: int,
    passes: int,
) -> None:
    """对 RGB 三通道执行多遍可分离 box blur（3 遍逼近高斯模糊）。"""
    size = width * height
    if size <= 0 or radius <= 0 or passes <= 0:
        return

    scratch = [0.0] * size
    for ch in channels:
        for _ in range(passes):
            for y in range(height):
                row_offset = y * width
                _box_blur_1d(ch, scratch, width, 1, row_offset, radius)
            for x in range(width):
                _box_blur_1d(scratch, ch, height, width, x, radius)


def _boost_saturation_rgb(r: float, g: float, b: float, factor: float) -> tuple[int, int, int]:
    """在 HSL 空间提升单个像素饱和度并返回 0..255 整型 RGB。"""
    rf = max(0.0, min(1.0, r / 255.0))
    gf = max(0.0, min(1.0, g / 255.0))
    bf = max(0.0, min(1.0, b / 255.0))

    mx = max(rf, gf, bf)
    mn = min(rf, gf, bf)
    delta = mx - mn
    if delta < 1e-6:
        v = int(round(mx * 255.0))
        return v, v, v

    lig = 0.5 * (mx + mn)
    if lig <= 0.5:
        sat = delta / (mx + mn)
    else:
        sat = delta / (2.0 - mx - mn)

    if mx == rf:
        hue = ((gf - bf) / delta) % 6.0
    elif mx == gf:
        hue = (bf - rf) / delta + 2.0
    else:
        hue = (rf - gf) / delta + 4.0
    hue /= 6.0

    sat = min(1.0, max(0.0, sat * factor))
    q = lig * (1.0 + sat) if lig < 0.5 else lig + sat - lig * sat
    p = 2.0 * lig - q

    def _hue_to_rgb(t: float) -> float:
        t = t % 1.0
        if t < 1.0 / 6.0:
            return p + (q - p) * 6.0 * t
        if t < 0.5:
            return q
        if t < 2.0 / 3.0:
            return p + (q - p) * (2.0 / 3.0 - t) * 6.0
        return p

    return (
        int(round(max(0.0, min(1.0, _hue_to_rgb(hue + 1.0 / 3.0))) * 255.0)),
        int(round(max(0.0, min(1.0, _hue_to_rgb(hue))) * 255.0)),
        int(round(max(0.0, min(1.0, _hue_to_rgb(hue - 1.0 / 3.0))) * 255.0)),
    )


def render_blur_image(
    source_image: QImage,
    *,
    long_edge: int = _TARGET_LONG_EDGE,
    radius: int = _BLUR_RADIUS,
    passes: int = _BLUR_PASSES,
    saturation_boost: float = _SATURATION_BOOST,
) -> QImage:
    """将源 QImage 缩放并执行多遍可分离模糊与提饱和，返回 RGB 模糊小图。"""
    if source_image.isNull() or source_image.width() <= 0 or source_image.height() <= 0:
        return QImage()

    src_w = source_image.width()
    src_h = source_image.height()
    target_long = max(8, int(long_edge))
    if src_w >= src_h:
        dst_w = target_long
        dst_h = max(1, int(round(src_h * target_long / src_w)))
    else:
        dst_h = target_long
        dst_w = max(1, int(round(src_w * target_long / src_h)))

    scaled = source_image.scaled(
        dst_w,
        dst_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).convertToFormat(QImage.Format.Format_RGBA8888)

    w = scaled.width()
    h = scaled.height()
    bpl = scaled.bytesPerLine()
    raw = bytes(scaled.constBits())

    size = w * h
    r_ch = [0.0] * size
    g_ch = [0.0] * size
    b_ch = [0.0] * size
    bg_r, bg_g, bg_b = _TRANSPARENT_BG

    for y in range(h):
        row_start = y * bpl
        dst_start = y * w
        for x in range(w):
            p = row_start + x * 4
            a = raw[p + 3] / 255.0
            idx = dst_start + x
            if a >= 1.0:
                r_ch[idx] = float(raw[p])
                g_ch[idx] = float(raw[p + 1])
                b_ch[idx] = float(raw[p + 2])
            else:
                inv_a = 1.0 - a
                r_ch[idx] = raw[p] * a + bg_r * inv_a
                g_ch[idx] = raw[p + 1] * a + bg_g * inv_a
                b_ch[idx] = raw[p + 2] * a + bg_b * inv_a

    _box_blur_rgb([r_ch, g_ch, b_ch], w, h, radius, passes)

    out_bytes = bytearray(size * 4)
    for idx in range(size):
        rr, gg, bb = _boost_saturation_rgb(r_ch[idx], g_ch[idx], b_ch[idx], saturation_boost)
        p = idx * 4
        out_bytes[p] = rr
        out_bytes[p + 1] = gg
        out_bytes[p + 2] = bb
        out_bytes[p + 3] = 255

    result = QImage(bytes(out_bytes), w, h, w * 4, QImage.Format.Format_RGBA8888)
    # copy() 脱离临时 bytes 缓冲区，避免返回悬空引用
    return result.copy()


def _atomic_save_png(image: QImage, target_path: Path) -> bool:
    """将 QImage 原子写入 PNG 目标路径。"""
    tmp_path = target_path.with_name(f".{target_path.stem}.{os.getpid()}.{threading.get_ident()}.tmp.png")
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if not image.save(str(tmp_path), "PNG"):
            logger.warning("保存封面模糊缓存失败: %s", target_path)
            return False
        os.replace(tmp_path, target_path)
        return True
    except OSError as exc:
        logger.warning("写入封面模糊缓存异常 %s: %s", target_path, exc)
        return False
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


class _CoverBlurWorker(ManagedThread):
    """串行消费待生成封面模糊任务的后台线程。"""

    task_ready = Signal(str, str, str)   # cache_key, resolved_source, blur_path
    task_failed = Signal(str, str, str)  # cache_key, resolved_source, error_msg

    def __init__(self, service: "CoverBlurService", parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._service = service

    def run(self) -> None:
        while not self.isInterruptionRequested():
            task = self._service._pop_next_task()
            if task is None:
                return
            if len(task) == 2 and task[0] == "prune":
                self._service.prune_orphans(task[1])
                continue
            cache_key, resolved_source, target_path = task
            if target_path.is_file():
                self.task_ready.emit(cache_key, resolved_source, str(target_path))
                continue
            saved = self._service._generate_to_target(resolved_source, target_path)
            if saved:
                self.task_ready.emit(cache_key, resolved_source, saved)
            else:
                self.task_failed.emit(cache_key, resolved_source, "Failed to generate cover blur")


class CoverBlurService(QObject):
    """封面模糊底图异步生成与缓存管理单例服务。"""

    _instance: Optional["CoverBlurService"] = None

    blur_ready = Signal(str, str)   # source_path_resolved, blur_file_path
    blur_failed = Signal(str, str)  # source_path_resolved, error_message

    @classmethod
    def get_instance(cls) -> "CoverBlurService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._pending: deque[tuple] = deque()
        self._inflight_keys: set[str] = set()
        self._worker: Optional[_CoverBlurWorker] = None
        self._retired_workers: set[_CoverBlurWorker] = set()

    @staticmethod
    def cache_dir() -> Path:
        return Path(config.COVER_BLUR_CACHE_DIR)

    @classmethod
    def _target_for_key(cls, cache_key: str) -> Path:
        return cls.cache_dir() / f"{cache_key}.png"

    @classmethod
    def get_cached_path(cls, source_path: str | Path) -> str:
        """查询封面模糊缓存；命中返回文件路径，否则返回空串。"""
        if not source_path:
            return ""
        key_info = _compute_cache_key(Path(source_path))
        if key_info is None:
            return ""
        _, cache_key = key_info
        target = cls._target_for_key(cache_key)
        return str(target) if target.is_file() else ""

    @classmethod
    def get_cached_url(cls, source_path: str | Path) -> str:
        """查询封面模糊缓存的 file:// URL；未命中返回空串。"""
        cached = cls.get_cached_path(source_path)
        if not cached:
            return ""
        return QUrl.fromLocalFile(cached).toString()

    @classmethod
    def _generate_to_target(cls, resolved_source: str, target_path: Path) -> str:
        img = QImage(resolved_source)
        if img.isNull():
            logger.warning("封面不是有效图片，跳过模糊缓存生成: %s", resolved_source)
            return ""
        blurred = render_blur_image(img)
        if blurred.isNull():
            logger.warning("封面模糊处理结果为空: %s", resolved_source)
            return ""
        if not _atomic_save_png(blurred, target_path):
            return ""
        return str(target_path)

    @classmethod
    def generate_blur_sync(cls, source_path: str | Path) -> str:
        """同步生成并返回缓存文件路径；失败记录日志并返回空串。"""
        if not source_path:
            return ""
        key_info = _compute_cache_key(Path(source_path))
        if key_info is None:
            logger.warning("封面文件不存在或不可读取，跳过模糊缓存生成: %s", source_path)
            return ""
        resolved_source, cache_key = key_info
        target = cls._target_for_key(cache_key)
        if target.is_file():
            return str(target)
        return cls._generate_to_target(resolved_source, target)

    def _pop_next_task(self) -> Optional[tuple[str, str, Path]]:
        with self._lock:
            if not self._pending:
                return None
            return self._pending.popleft()

    def request_blur(self, source_path: str | Path) -> str:
        """命中直接返回缓存路径；未命中则异步入队并返回空串。"""
        if not source_path:
            return ""
        key_info = _compute_cache_key(Path(source_path))
        if key_info is None:
            logger.warning("请求模糊缓存失败，源文件不存在或不可读取: %s", source_path)
            return ""
        resolved_source, cache_key = key_info
        target = self._target_for_key(cache_key)
        if target.is_file():
            return str(target)

        with self._lock:
            if cache_key in self._inflight_keys:
                return ""
            self._inflight_keys.add(cache_key)
            self._pending.append((cache_key, resolved_source, target))
            should_start = self._worker is None

        if should_start:
            self._start_worker()
        return ""

    def schedule_prune_orphans(self, valid_cover_paths: Iterable[str | Path]) -> None:
        """将孤儿缓存清理任务排入 worker 队列，与生成任务串行执行。"""
        paths_snapshot = list(valid_cover_paths)
        with self._lock:
            self._pending.append(("prune", paths_snapshot))
            should_start = self._worker is None
        if should_start:
            self._start_worker()

    def _start_worker(self) -> None:
        with self._lock:
            if self._worker is not None or not self._pending:
                return
            worker = _CoverBlurWorker(self)
            self._worker = worker
        worker.task_ready.connect(self._on_task_ready)
        worker.task_failed.connect(self._on_task_failed)
        worker.finished.connect(lambda w=worker: self._on_worker_finished(w))
        worker.start()

    def _on_task_ready(self, cache_key: str, resolved_source: str, blur_path: str) -> None:
        with self._lock:
            self._inflight_keys.discard(cache_key)
        self.blur_ready.emit(resolved_source, blur_path)

    def _on_task_failed(self, cache_key: str, resolved_source: str, error_msg: str) -> None:
        with self._lock:
            self._inflight_keys.discard(cache_key)
        self.blur_failed.emit(resolved_source, error_msg)

    def _on_worker_finished(self, worker: _CoverBlurWorker) -> None:
        self._retired_workers.discard(worker)
        with self._lock:
            if self._worker is worker:
                self._worker = None
            has_more = bool(self._pending)
        if has_more:
            self._start_worker()

    def cancel_pending(self) -> None:
        """清空待执行队列并请求当前后台线程中断。"""
        with self._lock:
            self._pending.clear()
            self._inflight_keys.clear()
            worker = self._worker
            if worker is not None:
                self._retired_workers.add(worker)
                self._worker = None
        if worker is not None:
            worker.requestInterruption()

    @classmethod
    def prune_orphans(cls, valid_cover_paths: Iterable[str | Path]) -> int:
        """清理不再对应任何有效封面的缓存文件，返回删除数量。"""
        cache_dir = cls.cache_dir()
        if not cache_dir.is_dir():
            return 0

        valid_names: set[str] = set()
        for path in valid_cover_paths:
            if not path:
                continue
            key_info = _compute_cache_key(Path(path))
            if key_info is None:
                continue
            _, cache_key = key_info
            valid_names.add(f"{cache_key}.png")

        removed = 0
        try:
            entries = list(cache_dir.iterdir())
        except OSError as exc:
            logger.warning("读取封面模糊缓存目录失败 %s: %s", cache_dir, exc)
            return 0

        for entry in entries:
            if not entry.is_file():
                continue
            if entry.suffix.lower() != ".png":
                continue
            # 跳过原子写入中的临时文件，避免与正在生成的缓存冲突
            if entry.name.startswith(".") or ".tmp." in entry.name:
                continue
            if entry.name in valid_names:
                continue
            try:
                entry.unlink()
                removed += 1
            except OSError as exc:
                logger.warning("删除无主封面模糊缓存失败 %s: %s", entry, exc)
        return removed
