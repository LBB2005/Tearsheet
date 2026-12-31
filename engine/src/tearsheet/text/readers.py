"""Reading filings in helper processes, for the engine.

Splitting one 10-K into sections takes a second or more of one processor core. On the engine's
own thread that stops every report being written side by side, and every AI answer coming in, for
as long. Here the same function (`parse.filing_sections`) runs in a few helper processes, so what
it returns can't differ. A reader that breaks is replaced by reading in the engine itself.
"""

from __future__ import annotations

import asyncio
import logging
import multiprocessing
import os
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from tearsheet.text.parse import Section, filing_sections

log = logging.getLogger(__name__)

# Helper processes at a time. Each holds the filing parser, about 200 MB.
READERS = min(4, max(1, (os.cpu_count() or 2) // 3))


def _start() -> None:
    """In a new helper: nothing it prints may reach the engine's protocol stream, and it ends
    when the engine does, however that happens."""
    os.dup2(2, 1)
    engine = multiprocessing.parent_process()

    def follow() -> None:
        engine.join()
        os._exit(0)

    if engine is not None:
        threading.Thread(target=follow, daemon=True).start()


def _read(body: bytes, form: str, exhibit_13: bytes | None) -> dict[str, Section]:
    return filing_sections(body, form, exhibit_13=exhibit_13)


class FilingReaders:
    """`await readers(body, form, exhibit_13)`: a filing's sections, read in a helper process.
    The helpers start with the first filing and end with `close`."""

    def __init__(self, count: int = READERS):
        self.count = count
        self._pool: ProcessPoolExecutor | None = None

    async def __call__(
        self, body: bytes, form: str, exhibit_13: bytes | None = None
    ) -> dict[str, Section]:
        if self._pool is None:
            self._pool = ProcessPoolExecutor(
                self.count, mp_context=multiprocessing.get_context("spawn"), initializer=_start
            )
        pool = self._pool
        try:
            return await asyncio.get_running_loop().run_in_executor(
                pool, _read, body, form, exhibit_13
            )
        except (BrokenProcessPool, OSError, RuntimeError):
            # RuntimeError: the pool was closed while this filing waited for its turn.
            log.warning("a filing reader stopped; reading in the engine", exc_info=True)
            if self._pool is pool:
                self.close()
            return _read(body, form, exhibit_13)

    def close(self) -> None:
        """End the helpers (they start again with the next filing)."""
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
