"""Spans for waits that are usually over at once.

A tool call waits for its run's sandbox: for the thread to be bound to it, for it to boot,
for its checkouts to be brought up to date, for the turn's git baseline. Almost every call
finds all of that done, so a span around each wait would add several to every tool call of
every run. A wait is given a span only once it has lasted ``SLOW_WAIT_SECONDS``, so the
trace of a call held up for a minute says what held it, and the trace of one that was not
is as it was.
"""

import asyncio
from collections.abc import Awaitable
from typing import Final

from langsmith import trace

# A shorter wait is not what made a tool call slow.
SLOW_WAIT_SECONDS: Final = 0.25


async def traced_if_slow[T](name: str, wait: Awaitable[T]) -> T:
    """``wait``'s result, or what it raises, in a ``name`` span on the run's trace once it has
    lasted ``SLOW_WAIT_SECONDS``.

    The span opens that long after the wait began, which its ``opened_after_seconds`` says.
    """
    waiting = asyncio.ensure_future(wait)
    try:
        done, _ = await asyncio.wait({waiting}, timeout=SLOW_WAIT_SECONDS)
        if done:
            return waiting.result()
        async with trace(
            name, run_type="chain", metadata={"opened_after_seconds": SLOW_WAIT_SECONDS}
        ):
            return await waiting
    finally:
        # Cancelling the call does not reach a wait it is not awaiting directly.
        if not waiting.done():
            waiting.cancel()
