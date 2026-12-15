"""Single, epoch-bound automatic loop owned by explicit HA acceptance.

The driver owns timing, never authorization or device commands. Runtime
remains the sole command path. A caller must explicitly arm and then run
this driver, and drain its task on retirement.
"""
import asyncio
from math import isfinite

from .actuator import Result

CONTINUE=frozenset(("acknowledged","already_set","awaiting_observation","grid_paused","source_paused","manual_hold"))
POLL_SECONDS=5
CYCLE_TIMEOUT=60


class AutomaticDriver:
    def __init__(self,runtime,*,poll_seconds=POLL_SECONDS,cycle_timeout=CYCLE_TIMEOUT):
        if (type(poll_seconds) not in (int,float) or not isfinite(poll_seconds)
                or not 0<poll_seconds<=POLL_SECONDS
                or type(cycle_timeout) not in (int,float) or not isfinite(cycle_timeout)
                or not 0<cycle_timeout<=CYCLE_TIMEOUT):
            raise ValueError("Invalid automatic driver timing")
        self.runtime=runtime
        self.poll_seconds=poll_seconds
        self.cycle_timeout=cycle_timeout
        self._epoch=None
        self._stop=asyncio.Event()
        self.last_result=None

    @property
    def running(self):
        return self._epoch is not None

    def stop(self):
        """Synchronously revoke our arm before waking an idle driver.

        A command already transmitted must finish through the ordinary
        acknowledgment/recovery path. An old driver cannot revoke a new arm.
        """
        if self._epoch is not None:
            self.runtime.revoke_automatic_epoch(self._epoch)
            self._stop.set()

    async def run(self,epoch):
        """Run one explicit arm, returning the terminal outcome.

        Never arm, retry an ambiguous command, or resurrect revoked authority.
        The caller owns this task; duplicate runners are rejected.
        """
        if self.running:
            return Result("driver_already_running")
        if epoch is None or self.runtime.automatic_epoch is not epoch:
            return Result("automatic_disarmed")
        if not self.runtime.claim_automatic_driver(epoch):
            return Result("driver_already_running")
        self._epoch=epoch
        self._stop.clear()
        self.last_result=None
        try:
            while not self._stop.is_set() and self.runtime.automatic_epoch is epoch:
                # Serial cycles, bounded independently of the ordinary poll.
                # Timeout cancels through the runtime's journal/fault handling.
                try:
                    result=await asyncio.wait_for(
                        self.runtime.run_automatic(expected_epoch=epoch),
                        self.cycle_timeout)
                except asyncio.TimeoutError:
                    result=Result("driver_cycle_timeout")
                except Exception:
                    result=Result("driver_error")
                if not isinstance(result,Result):
                    result=Result("driver_invalid_result")
                self.last_result=result
                if result.status not in CONTINUE:
                    return result
                if self._stop.is_set() or self.runtime.automatic_epoch is not epoch:
                    break
                try:
                    await asyncio.wait_for(self._stop.wait(),self.poll_seconds)
                except asyncio.TimeoutError:
                    pass
            return Result("driver_stopped" if self._stop.is_set() else "automatic_disarmed")
        finally:
            self.runtime.revoke_automatic_epoch(epoch)
            self.runtime.release_automatic_driver(epoch)
            self._epoch=None
            self._stop.clear()
