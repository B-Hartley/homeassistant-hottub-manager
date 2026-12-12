"""Bounded spa-light flash execution, deliberately not registered with HA.

A reviewed caller must authorize each edge independently. Physical state
agreement is not exclusive ownership or proof of who changed the light.
Interrupted or uncertain flashes are never replayed or cleaned up blindly.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from .actuator import PreTransmissionRejected
from .spa_transport import reading

def number(value):
    return type(value) in (int,float) and isfinite(value)

@dataclass(frozen=True)
class LightSample:
    sequence: int
    received: float
    physical: bool
    reported: bool

def valid(sample,now,expected=None):
    return (isinstance(sample,LightSample) and type(sample.sequence) is int
            and sample.sequence>=1 and number(sample.received) and number(now)
            and 0<=now-sample.received<=10 and type(sample.physical) is bool
            and type(sample.reported) is bool and sample.physical is sample.reported
            and (expected is None or sample.physical is expected))

class LightTransport:
    """Use pinned frames, current entity state, and one public light service."""
    def __init__(self,frames,reported,send,clock,channel,*,poll=.2):
        if type(channel) is not int or channel not in (1,2):
            raise ValueError("Expected a fitted light channel")
        self.frames,self.reported,self.send,self.clock=frames,reported,send,clock
        self.channel,self.poll=channel,poll

    async def read(self):
        frame=await self.frames()
        r=reading(frame,self.clock())
        if not (r.available and r.fresh and r.celsius and r.native_mode=="ready"
                and r.pump1=="Off" and r.pump2=="Off"):
            return None
        value=getattr(frame,"light"+str(self.channel))
        reported=self.reported()
        if type(value) is not bool or type(reported) is not bool:
            return None
        return LightSample(frame.sequence,frame.received,value,reported)

    async def edge(self,expected,target,*,guard=lambda:True):
        if type(expected) is not bool or type(target) is not bool or expected is target:
            raise PreTransmissionRejected("Invalid light edge")
        try:
            sample=await self.read()
            sent_at=self.clock()
            if not valid(sample,sent_at,expected):
                raise ValueError("Physical and HA light state must agree before transmission")
            if guard() is not True:
                raise ValueError("Light request revoked before transmission")
        except Exception as exc:
            raise PreTransmissionRejected("Light evidence changed") from exc
        # No intervening await before invoking the already pinned sender.
        await self.send(target)
        return sample.sequence,sent_at

    async def readback(self,edge,target):
        sequence,sent_at=edge
        seen=False
        while True:
            sample=await self.read()
            if sample is None or sample.sequence<sequence:
                return None
            if sample.sequence>sequence and sample.received>sent_at:
                if sample.physical is target:
                    seen=True
                    if valid(sample,self.clock(),target):
                        return sample
                elif seen:
                    # The desired state was observed and then reversed.
                    return None
            await asyncio.sleep(self.poll)

@dataclass(frozen=True)
class FlashRequest:
    event_id: str
    created: float
    count: int
    source: str|None=None

def eligible(request,now):
    return (isinstance(request,FlashRequest) and isinstance(request.event_id,str)
            and 1<=len(request.event_id)<=128 and number(request.created)
            and number(now) and 0<=now-request.created<=30
            and type(request.count) is int and request.count in (1,2)
            and (request.source is None or isinstance(request.source,str) and 1<=len(request.source)<=128))

class FlashRunner:
    """Serialize one or two flashes. Journal the event before any write.

    If a later edge becomes unsafe, stop even if that leaves the light on.
    No unverified compensating command, retry, or startup replay is allowed.
    """
    def __init__(self,transport,journal,authorize,wall_clock,*,sleep=asyncio.sleep):
        self.transport,self.journal,self.authorize=transport,journal,authorize
        self.wall_clock,self.sleep=wall_clock,sleep
        self.lock=asyncio.Lock()
        self.faulted=False
        self.closed=False

    async def allowed(self,request,target):
        return (not self.closed and eligible(request,self.wall_clock())
                and await self.authorize(request,target) is True and not self.closed
                and eligible(request,self.wall_clock()))

    async def run(self,request):
        async with self.lock:
            if self.closed or self.faulted:
                return "inhibited"
            if not eligible(request,self.wall_clock()):
                return "expired_or_invalid"
            begun=False
            possible_write=False
            try:
                async with asyncio.timeout(25):
                    if await self.journal.pending():
                        self.faulted=True
                        return "recovery_required"
                    if not await self.allowed(request,True):
                        return "not_authorized"
                    sample=await self.transport.read()
                    if not valid(sample,self.transport.clock(),False):
                        return "not_confirmed_off"
                    # A failed or cancelled save may have persisted the event.
                    begun=True
                    if not await self.journal.begin(request,self.wall_clock()):
                        begun=False
                        return "already_consumed"
                    expected=False
                    for index in range(request.count*2):
                        target=not expected
                        if not await self.allowed(request,target):
                            if not possible_write:
                                await self.journal.complete(request.event_id,"not_sent")
                                return "not_authorized"
                            self.faulted=True
                            return "interrupted_review_required"
                        try:
                            async with asyncio.timeout(5):
                                edge=await self.transport.edge(expected,target,
                                    guard=lambda:not self.closed and eligible(request,self.wall_clock()))
                        except PreTransmissionRejected:
                            if not possible_write:
                                await self.journal.complete(request.event_id,"not_sent")
                                return "pre_transmission_rejected"
                            self.faulted=True
                            return "interrupted_review_required"
                        possible_write=True
                        async with asyncio.timeout(5):
                            after=await self.transport.readback(edge,target)
                        if (not valid(after,self.transport.clock(),target)
                                or after.sequence<=edge[0] or after.received<=edge[1]):
                            self.faulted=True
                            return "unconfirmed_review_required"
                        expected=target
                        if index<request.count*2-1:
                            await self.sleep(1)
                    await self.journal.complete(request.event_id,"confirmed_sequence")
                    return "confirmed_sequence"
            except asyncio.CancelledError:
                if begun:
                    self.faulted=True
                raise
            except Exception:
                if begun:
                    self.faulted=True
                    return "uncertain_review_required"
                return "evidence_unavailable"

    def close(self):
        # A later authorization check prevents any further edge. Never
        # transmit a cleanup command during shutdown or reload.
        self.closed=True
