"""Coalesce completed observation notifications for an already armed runtime.

No notification is permission. The runtime checks the queued arm identity under
its own lock and revalidates the program, gate and physical device as usual.
The installed HA gate remains closed until explicit commissioning is implemented.
"""
import asyncio

class AutomaticDispatch:
    def __init__(self,start_task=asyncio.create_task):
        self.start_task=start_task
        self.closed=False
        self.pending=None
        self.last=None
        self.task=None
        self.last_status=None

    def notify(self,runtime,observation):
        """Called synchronously after a published or failed observation."""
        if self.closed or runtime is None or type(observation) is not int or observation<=0:
            return
        ticket=runtime.dispatch_ticket()
        if ticket is None:
            return
        if self.last is not None:
            previous,previous_ticket,previous_observation=self.last
            if previous is runtime and previous_ticket==ticket and observation<=previous_observation:
                return
        self.last=self.pending=(runtime,ticket,observation)
        if self.task is None:
            work=self._drain()
            try:
                self.task=self.start_task(work)
            except Exception:
                work.close()
                self.pending=None
                runtime.revoke()
                self.last_status="dispatch_error"

    async def _drain(self):
        runtime=None
        try:
            # Leave the coordinator's publication stack before reading the plan.
            # Also avoid completing synchronously in an eager task factory.
            await asyncio.sleep(0)
            while not self.closed and self.pending is not None:
                runtime,ticket,_observation=self.pending
                self.pending=None
                if runtime.dispatch_ticket()!=ticket:
                    self.last_status="automatic_request_superseded"
                    continue
                result=await runtime.run_automatic(expected_ticket=ticket)
                self.last_status=result.status
        except asyncio.CancelledError:
            if runtime is not None:
                runtime.revoke()
            self.pending=None
            self.last_status="dispatch_cancelled"
            raise
        except Exception:
            if runtime is not None:
                runtime.revoke()
            self.pending=None
            self.last_status="dispatch_error"
        finally:
            self.task=None

    def status(self):
        return {"pending":self.pending is not None,"running":self.task is not None,
                "last_result":self.last_status}

    def stop(self):
        """Drop queued work; the owning lifecycle revokes the runtime first."""
        self.closed=True
        self.pending=None

    async def close(self):
        """Drain rather than cancel an accepted command's readback."""
        self.stop()
        task=self.task
        if task is not None:
            await asyncio.shield(task)
