"""glibc 堆内存调优：限制碎片并主动归还空闲页。"""
import ctypes
import logging
import sys

logger = logging.getLogger(__name__)

_M_TRIM_THRESHOLD = -1
_M_MMAP_THRESHOLD = -3
_M_ARENA_MAX = -8

_ARENA_MAX = 2
_BLOCK_THRESHOLD = 128 * 1024


def _libc_function(name: str):
    """取 glibc 函数；非 Linux 或 musl 等环境下返回 None。"""
    if not sys.platform.startswith("linux"):
        return None
    try:
        return getattr(ctypes.CDLL(None), name)
    except (AttributeError, OSError):
        return None


def configure_allocator() -> bool:
    """须在创建线程前调用；只影响本进程，不会像环境变量那样被游戏子进程继承。"""
    mallopt = _libc_function("mallopt")
    if mallopt is None:
        return False
    mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
    mallopt.restype = ctypes.c_int
    # 显式设置阈值会关闭 glibc 的动态上调，解码后的大图释放时直接还给系统
    results = [
        mallopt(_M_ARENA_MAX, _ARENA_MAX),
        mallopt(_M_MMAP_THRESHOLD, _BLOCK_THRESHOLD),
        mallopt(_M_TRIM_THRESHOLD, _BLOCK_THRESHOLD),
    ]
    return all(results)


def release_free_memory() -> bool:
    """把堆中空闲页归还系统，返回是否有内存被释放。"""
    malloc_trim = _libc_function("malloc_trim")
    if malloc_trim is None:
        return False
    malloc_trim.argtypes = [ctypes.c_size_t]
    malloc_trim.restype = ctypes.c_int
    return bool(malloc_trim(0))
