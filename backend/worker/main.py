from __future__ import annotations

import logging
import os
import signal
import time
from concurrent.futures import ThreadPoolExecutor

from platform_core.bootstrap import prepare_database
from platform_core.errors import PlatformError
from platform_core.jobs import run_job, take_job
from platform_core.runtime import build_context
from platform_core.settings import Settings

logger = logging.getLogger("worker")
_stop = False


def _request_stop(_signum, _frame) -> None:
    global _stop
    _stop = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    pool_name = os.environ.get("WORKER_POOL", "").strip()
    if not pool_name:
        raise SystemExit("Set WORKER_POOL to a pool name from config/platform.yaml.")
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    ctx = build_context(Settings())
    prepare_database(ctx)
    logger.info("worker pool %s started", pool_name)
    executor: ThreadPoolExecutor | None = None
    concurrency = 0
    inflight: set = set()
    while not _stop:
        try:
            pool = ctx.read_config().pool(pool_name)
        except PlatformError as exc:
            logger.error("%s", exc.message)
            time.sleep(2)
            continue
        if executor is None or concurrency != pool.concurrency:
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=False)
            concurrency = pool.concurrency
            executor = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix=pool.name)
        inflight = {item for item in inflight if not item.done()}
        if len(inflight) >= concurrency:
            time.sleep(0.5)
            continue
        job_id = take_job(ctx, pool.services)
        if job_id is None:
            time.sleep(2)
            continue
        inflight.add(executor.submit(run_job, ctx, job_id))
    if executor is not None:
        executor.shutdown(wait=True, cancel_futures=False)
