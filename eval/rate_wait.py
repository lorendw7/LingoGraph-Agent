"""Time spent waiting in the shared rate limiter (MODEL_RPM).

The limiter keeps a free-tier API under its requests-per-minute limit. Its waits are part of the time a
user sees, but they say nothing about how fast the model is, so the evaluations report both.
"""
import time

from agent import models


class WaitClock:
    """Adds up the time every model call of this process spends waiting for the rate limiter."""

    def __init__(self):
        self.seconds = 0.0
        limiter = models.rate_limiter()  # the one instance every model shares
        if limiter is None:
            return
        acquire, aacquire = limiter.acquire, limiter.aacquire

        def timed_acquire(*args, **kwargs):
            start = time.time()
            try:
                return acquire(*args, **kwargs)
            finally:
                self.seconds += time.time() - start

        async def timed_aacquire(*args, **kwargs):
            start = time.time()
            try:
                return await aacquire(*args, **kwargs)
            finally:
                self.seconds += time.time() - start

        limiter.acquire, limiter.aacquire = timed_acquire, timed_aacquire

    def take(self) -> float:
        """The waiting time since the last call, in seconds; starts counting again from zero."""
        seconds, self.seconds = self.seconds, 0.0
        return round(seconds, 1)
