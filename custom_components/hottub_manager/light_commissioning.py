"""Explicit two-step, actor-bound supervised one-flash commissioning.

No automatic session events are connected. A confirmed flash sequence proves
readback, not ownership or command authorship. A separate reviewed caller
must keep all external light writers suspended during the test.
"""
import asyncio
from dataclasses import dataclass
from secrets import token_urlsafe,compare_digest
from .light_flash import FlashRunner,FlashRequest,valid

def validate_request(command,data,confirmed):
    expected={"prepare":set(),"cancel":set(),"inspect_recovery":set(),
              "execute":{"token"},"review_recovery":{"event","observed"}}
    if command not in expected or set(data)!=expected[command]:
        raise ValueError("Invalid lighting test arguments")
    if command in ("execute","review_recovery") and confirmed is not True:
        raise ValueError("Explicit confirmation required")
    for key in ("token","event"):
        if key in data and (not isinstance(data[key],str) or not data[key].isascii()
                            or not 1<=len(data[key])<=128):
            raise ValueError("Invalid lighting test identity")
    if "observed" in data and type(data["observed"]) is not bool:
        raise ValueError("Expected explicit observed light state")

@dataclass(frozen=True)
class Permit:
    token: str
    actor: str
    expires: float
    configuration: object
    transport: object

class LightCommissioning:
    def __init__(self,journal,transport_factory,administrator,evidence,configuration,clock,wall_clock):
        self.journal,self.transport_factory=journal,transport_factory
        self.administrator,self.evidence,self.configuration=administrator,evidence,configuration
        self.clock,self.wall_clock=clock,wall_clock
        self.lock=asyncio.Lock()
        self.permit=None
        self.runner=None
        self.closed=False
        self.faulted=False
        self.generation=0
        self.active_generation=None
        self.executing=None

    def cancel_pending(self):
        """Revoke prepared/in-flight permission without waiting for an action."""
        self.generation+=1
        self.permit=None
        if self.runner is not None:
            self.runner.close()

    def revoke(self):
        self.closed=True
        self.cancel_pending()

    def transmission_current(self):
        """Final synchronous permission check after the last physical read."""
        p=self.executing
        return (not self.closed and self.active_generation is not None
                and self.active_generation==self.generation and p is not None
                and self.clock()<p.expires and self.configuration()==p.configuration
                and self.runner is not None and not self.runner.closed)

    async def close(self):
        self.revoke()
        async with self.lock:
            pass

    async def authorized(self,actor,configuration,generation):
        return (not self.closed and self.generation==generation and self.configuration()==configuration
                and await self.administrator(actor) is True
                and await self.evidence(actor) is True
                and not self.closed and self.generation==generation and self.configuration()==configuration)

    async def status(self):
        # A snapshot is not a permit and never constructs a writer.
        if self.lock.locked():
            return {"state":"busy","pending_event":None,"authorization":False}
        async with self.lock:
            try:
                record=await self.journal.record()
                return {"state":"closed" if self.closed else
                        "recovery_required" if record is not None or self.faulted else "disarmed",
                        "pending_event":record["event"] if record else None,"authorization":False}
            except Exception:
                return {"state":"journal_unavailable","pending_event":None,"authorization":False}

    async def prepare(self,actor):
        async with self.lock:
            self.permit=None
            generation=self.generation
            if self.closed or self.faulted or await self.journal.pending():
                raise ValueError("Lighting recovery or reload required")
            configuration=self.configuration()
            async with asyncio.timeout(10):
                if not await self.authorized(actor,configuration,generation):
                    raise ValueError("Lighting test disabled or independent evidence incomplete")
                transport=self.transport_factory(actor)
                source=getattr(transport,"source",None)
                if not isinstance(source,str) or not 1<=len(source)<=128:
                    raise ValueError("Light source identity unavailable")
                if not valid(await transport.read(),transport.clock(),False):
                    raise ValueError("Fresh agreeing physical and HA light off required")
                if not await self.authorized(actor,configuration,generation):
                    raise ValueError("Lighting evidence changed")
            p=Permit(token_urlsafe(24),actor,self.clock()+60,configuration,transport)
            self.permit=p
            return {"status":"prepared","token":p.token,"expires_in_seconds":60,
                    "count":1,"before":"off","expected_after":"off"}

    async def execute(self,actor,token):
        async with self.lock:
            p=self.permit
            if (p is None or p.actor!=actor or not isinstance(token,str) or not token.isascii()
                    or not compare_digest(p.token,token)):
                return {"status":"invalid_permit"}
            self.permit=None
            if self.closed or self.faulted or self.clock()>=p.expires:
                return {"status":"expired_or_inhibited"}
            generation=self.generation
            self.active_generation=generation
            self.executing=p
            request=FlashRequest("test:"+token_urlsafe(24),self.wall_clock(),1,p.transport.source)
            async def authorize(req,target):
                return (req==request and self.clock()<p.expires
                        and await self.authorized(actor,p.configuration,generation)
                        and self.clock()<p.expires)
            self.runner=FlashRunner(p.transport,self.journal,authorize,self.wall_clock)
            try:
                outcome=await self.runner.run(request)
                return {"status":outcome,"event":request.event_id}
            finally:
                if self.runner.faulted:
                    self.faulted=True
                self.runner.close()
                self.runner=None
                self.executing=None
                self.active_generation=None

    async def cancel(self):
        self.cancel_pending()
        async with self.lock:
            self.permit=None
            return {"status":"cancelled"}

    async def recovery(self,actor,*,event=None,observed=None,review=False):
        async with self.lock:
            if self.closed or not await self.administrator(actor):
                raise PermissionError("Active administrator required")
            self.permit=None
            record=await self.journal.record()
            if record is None:
                return {"status":"reload_required" if self.faulted else "no_pending_event"}
            result={"event":record["event"]}
            configuration=self.configuration()
            try:
                async with asyncio.timeout(10):
                    transport=self.transport_factory(actor)
                    if record["source"] is None or record["source"]!=transport.source:
                        return {**result,"status":"source_changed"}
                    sample=await transport.read()
                    if not valid(sample,transport.clock()):
                        return {**result,"status":"readback_unavailable"}
                    if self.closed or self.configuration()!=configuration or not await self.administrator(actor):
                        return {**result,"status":"review_inhibited"}
                    if not review:
                        return {**result,"status":"current_state_observed","observed":sample.physical}
                    if type(observed) is not bool or event!=record["event"] or observed is not sample.physical:
                        return {**result,"status":"recovery_record_or_state_changed"}
                    # Re-read after async administrator validation. A matching
                    # current state never proves that the earlier flash worked.
                    sample=await transport.read()
                    if (self.closed or self.configuration()!=configuration
                            or not valid(sample,transport.clock(),observed)):
                        return {**result,"status":"recovery_record_or_state_changed"}
                    await self.journal.resolve_reviewed(event,transport.source,actor,observed,self.wall_clock())
                    self.faulted=True
                    return {**result,"status":"reviewed_reload_required","observed":observed}
            except asyncio.CancelledError:
                raise
            except Exception:
                return {**result,"status":"recovery_unavailable"}
