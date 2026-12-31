"""Filings read in helper processes (text/readers.py) give what reading them here gives."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import textwrap

from tearsheet.text.parse import filing_sections
from tearsheet.text.readers import FilingReaders
from tests.test_text import TEN_K, html


def test_a_helper_reads_a_filing_as_the_engine_does():
    body = html(TEN_K)

    async def go():
        readers = FilingReaders(2)
        try:
            return await asyncio.gather(*(readers(body, "10-K") for _ in range(4)))
        finally:
            readers.close()

    here = filing_sections(body, "10-K")
    assert here and all(found == here for found in asyncio.run(go()))


def test_a_reader_that_breaks_is_replaced_by_reading_here():
    body = html(TEN_K)

    async def go():
        readers = FilingReaders(1)
        try:
            await readers(body, "10-K")
            for process in list(readers._pool._processes.values()):
                process.kill()
                process.join()
            first = await readers(body, "10-K")
            return first, await readers(body, "10-K")  # a new helper, or here again
        finally:
            readers.close()

    here = filing_sections(body, "10-K")
    assert asyncio.run(go()) == (here, here)


def test_helpers_never_write_to_the_protocol_stream_and_end_with_a_killed_engine(tmp_path):
    script = tmp_path / "engine.py"
    script.write_text(
        textwrap.dedent(
            """
            import asyncio, os, sys
            from tearsheet.text import readers

            async def go():
                pool = readers.FilingReaders(1)
                await pool(b"<html><p>x</p></html>", "8-K")
                print(*pool._pool._processes, file=sys.stderr, flush=True)
                await asyncio.get_running_loop().run_in_executor(pool._pool, print, "noise")
                os.kill(os.getpid(), 9)

            if __name__ == "__main__":
                asyncio.run(go())
            """
        )
    )
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60)
    assert done.stdout == ""
    helper = int(done.stderr.split()[0])
    # subprocess.run returned, so nothing holds the pipes any more: the helper is gone.
    try:
        os.kill(helper, 0)
    except ProcessLookupError:
        return
    raise AssertionError("the helper outlived the engine")
