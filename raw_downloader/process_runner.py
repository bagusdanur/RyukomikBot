"""Run memory-heavy Pillow work in short-lived spawned processes.

The bot is long-lived. Native image allocators may keep large arenas after an
operation finishes, so merely closing Pillow objects does not reliably lower
the bot's RSS. A spawned child gives that memory back to the OS on exit.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
from multiprocessing.connection import Connection
from typing import Any, Iterable

from .image_processing import (
    MAX_MERGED_HEIGHT,
    MAX_RAW_IMAGE_HEIGHT,
    ResizeResult,
    merge_images_lossless,
    convert_images_to_webp,
    resize_for_editor,
)

log = logging.getLogger(__name__)
IMAGE_PROCESS_TIMEOUT_SECONDS = int(os.getenv("RAW_IMAGE_PROCESS_TIMEOUT", "600"))
_IMAGE_PROCESS_LOCK = asyncio.Lock()


def _rss_mb() -> float | None:
    """Return current process RSS on Linux without adding a dependency."""
    try:
        with open("/proc/self/statm", encoding="ascii") as statm:
            resident_pages = int(statm.read().split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def _worker(send: Connection, operation: str, payload: dict[str, Any]) -> None:
    try:
        if operation == "resize_batch":
            results = [
                resize_for_editor(path, max_height=int(payload["max_height"]))
                for path in payload["paths"]
            ]
            value: Any = [
                (result.resized, result.original_height, result.final_height)
                for result in results
            ]
        elif operation == "merge":
            value = merge_images_lossless(
                payload["paths"],
                payload["output_dir"],
                payload["stem"],
                max_height=int(payload["max_height"]),
            )
        elif operation == "webp_batch":
            value = convert_images_to_webp(
                payload["paths"], payload["output_dir"], quality=int(payload["quality"])
            )
        else:
            raise ValueError(f"Unknown image operation: {operation}")
        send.send((True, value))
    except BaseException as error:  # child must report failures to the parent
        send.send((False, f"{type(error).__name__}: {error}"))
    finally:
        send.close()


def _run_spawned(operation: str, payload: dict[str, Any]) -> Any:
    context = multiprocessing.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(
        target=_worker,
        args=(send, operation, payload),
        name=f"raw-image-{operation}",
    )
    process.start()
    send.close()
    try:
        if not receive.poll(IMAGE_PROCESS_TIMEOUT_SECONDS):
            process.kill()
            process.join(timeout=5)
            raise TimeoutError(
                f"Image process exceeded {IMAGE_PROCESS_TIMEOUT_SECONDS} seconds"
            )
        ok, value = receive.recv()
    finally:
        receive.close()
        process.join(timeout=5)
        if process.is_alive():
            process.kill()
            process.join(timeout=5)
    if not ok:
        raise RuntimeError(value)
    if process.exitcode not in (0, None):
        raise RuntimeError(f"Image process exited with code {process.exitcode}")
    return value


async def resize_images_isolated(
    image_paths: Iterable[str], max_height: int = MAX_RAW_IMAGE_HEIGHT
) -> list[ResizeResult]:
    paths = list(image_paths)
    before = _rss_mb()
    async with _IMAGE_PROCESS_LOCK:
        raw_results = await asyncio.to_thread(
            _run_spawned,
            "resize_batch",
            {"paths": paths, "max_height": max_height},
        )
    after = _rss_mb()
    log.info(
        "RAW resize subprocess completed: files=%s parent_rss_before_mb=%s parent_rss_after_mb=%s",
        len(paths),
        f"{before:.1f}" if before is not None else "unknown",
        f"{after:.1f}" if after is not None else "unknown",
    )
    return [ResizeResult(*result) for result in raw_results]


async def merge_images_isolated(
    image_paths: Iterable[str],
    output_dir: str,
    stem: str,
    max_height: int = MAX_MERGED_HEIGHT,
) -> list[str]:
    paths = list(image_paths)
    before = _rss_mb()
    async with _IMAGE_PROCESS_LOCK:
        outputs = await asyncio.to_thread(
            _run_spawned,
            "merge",
            {
                "paths": paths,
                "output_dir": output_dir,
                "stem": stem,
                "max_height": max_height,
            },
        )
    after = _rss_mb()
    log.info(
        "RAW merge subprocess completed: files=%s outputs=%s parent_rss_before_mb=%s parent_rss_after_mb=%s",
        len(paths),
        len(outputs),
        f"{before:.1f}" if before is not None else "unknown",
        f"{after:.1f}" if after is not None else "unknown",
    )
    return outputs


async def convert_webp_isolated(
    image_paths: Iterable[str], output_dir: str, quality: int = 95
) -> list[str]:
    paths = list(image_paths)
    async with _IMAGE_PROCESS_LOCK:
        return await asyncio.to_thread(
            _run_spawned,
            "webp_batch",
            {"paths": paths, "output_dir": output_dir, "quality": quality},
        )
