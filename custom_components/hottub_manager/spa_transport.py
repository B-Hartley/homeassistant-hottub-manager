"""Spa Client temperature transport with independently verified status frames.

The frame supplier is deliberately injectable: upstream Spa Client currently
does not expose a reliable packet timestamp. Do not substitute HA last_updated
or last_reported, which may reflect a poll of cached data.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from .actuator import Reading,valid,packet_thermal_ready,packet_native_ready,probe_idle,PreTransmissionRejected

@dataclass(frozen=True)
class Frame:
    sequence: int
    received: float
    target: float
    minimum: float
    maximum: float
    connected: bool
    scale: str
    range_name: str
    pump1: str|None=None
    pump2: str|None=None
    water: float|None=None
    heating: bool|None=None
    thermal_supported: bool=False
    native_mode: str|None=None
    circulation: bool|None=None
    light1: bool|None=None
    light2: bool|None=None

def reading(frame,now,max_age=10):
    if frame is None:
        return Reading(0,0,0,.5,False,False,False)
    fresh=(type(frame.sequence) is int and frame.sequence>=0
           and type(frame.received) in (float,int) and isfinite(frame.received)
           and 0<=now-frame.received<=max_age)
    return Reading(frame.target,frame.minimum,frame.maximum,.5,
                   frame.connected is True and frame.range_name=="High",
                   fresh,frame.scale=="Celsius",frame.pump1,frame.pump2,frame.native_mode,
                   frame.water,frame.heating,frame.thermal_supported,frame.circulation)

class SpaTransport:
    def __init__(self,frames,send,clock,*,max_age=10,poll_interval=.25,require_native_ready=False):
        self.frames=frames
        self.send=send
        self.clock=clock
        self.max_age=max_age
        self.poll_interval=poll_interval
        self.require_native_ready=require_native_ready
        self.sent=None

    async def read(self):
        return reading(await self.frames(),self.clock(),self.max_age)

    async def set_temperature(self,target,*,expected_before=None,require_thermal=False,require_native=False,require_idle=False):
        self.sent=None
        try:
            frame=await self.frames()
            now=self.clock()
            current=reading(frame,now,self.max_age)
            if not valid(current,target):
                raise ValueError("Spa status unavailable, stale or incompatible")
            if self.require_native_ready and current.native_mode!="ready":
                raise ValueError("Native Ready mode not confirmed")
            if require_thermal and not packet_thermal_ready(current):
                raise ValueError("Current packet thermal evidence unavailable")
            if require_native and not packet_native_ready(current):
                raise ValueError("Current native thermostat evidence unavailable")
            if require_idle and (not probe_idle(current) or current.target!=target or expected_before!=target):
                raise ValueError("Same-target probe requires verified idle state")
            if expected_before is not None and abs(current.target-expected_before)>1e-6:
                raise ValueError("Physical target changed before transmission")
        except Exception as err:
            raise PreTransmissionRejected(str(err)) from err
        # No intervening await between the pinned frame check and starting send.
        # Failures within send itself remain uncertain, never declared not sent.
        self.sent=(frame.sequence,now)
        await self.send(target)

    async def wait_readback(self,operation,target):
        if self.sent is None:
            raise RuntimeError("No command sent")
        sequence,sent_at=self.sent
        while True:
            frame=await self.frames()
            now=self.clock()
            r=reading(frame,now,self.max_age)
            if frame is not None and r.fresh and frame.sequence>sequence and frame.received>sent_at:
                if not valid(r,target):
                    return r
                if abs(r.target-target)<1e-6:
                    self.sent=None
                    return r
            await asyncio.sleep(self.poll_interval)
