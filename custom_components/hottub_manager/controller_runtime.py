"""Isolated controller lifecycle. No HA registration or autonomous writer.

Own exactly one supervised harness and its actuator/journal. Revocation is
synchronous; close drains in-flight work before the caller replaces sources.
"""
import asyncio
from .actuator import Result
from .supervised_test import SupervisedTest

class ControllerRuntime:
    def __init__(self,transport,journal,gate,evidence,clock):
        self.gate=gate
        self.closed=False
        self.lock=asyncio.Lock()
        self.generation=0
        self.active_generation=None
        self.supervised=SupervisedTest(transport,journal,self._evidence,clock)
        self.evidence=evidence
        self.journal=journal

    async def _evidence(self,actor):
        generation=self.generation
        if self.closed or generation!=self.active_generation:
            return None
        result=await self.evidence(actor)
        return result if not self.closed and generation==self.generation else None

    async def prepare(self,actor,target):
        async with self.lock:
            if self.closed:
                raise RuntimeError("Controller closed")
            self.gate.disarm()
            generation=self.generation
            self.active_generation=generation
            try:
                permit=await self.supervised.prepare(actor,target)
                if self.closed or generation!=self.generation:
                    await self.supervised.cancel()
                    raise RuntimeError("Controller revoked")
                return permit
            finally:
                self.active_generation=None

    async def execute(self,actor,token):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self.gate.disarm()
            self.active_generation=self.generation
            try:
                return await self.supervised.execute(actor,token)
            finally:
                self.active_generation=None

    async def cancel(self):
        # Revoke an in-flight authorization before waiting for its lock.
        self.generation+=1
        self.gate.disarm()
        async with self.lock:
            await self.supervised.cancel()

    async def inspect_recovery(self):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self.gate.disarm()
            await self.supervised.cancel()
            return await self.supervised.actuator.inspect_recovery()

    async def review_recovery(self,operation,target,actor,authorize):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self.gate.disarm()
            await self.supervised.cancel()
            generation=self.generation
            async def current(identity):
                return (not self.closed and generation==self.generation
                        and await authorize(identity) is True
                        and not self.closed and generation==self.generation)
            return await self.supervised.actuator.review_recovery(operation,target,actor,current)

    async def close(self):
        self.closed=True
        self.generation+=1
        self.gate.disarm()
        async with self.lock:
            await self.supervised.cancel()
