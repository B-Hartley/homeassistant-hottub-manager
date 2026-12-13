"""Volatile HA authority for an explicitly reviewed automatic acceptance run.

Only an explicit owner review can grant authority; no startup or diagnostics path does. This adapter cannot
arm a runtime or send commands. The owner pins configuration and the physical
transport; the independent release path never depends on heating eligibility.
"""
from math import isfinite

from .actuator import valid
from .commissioning_gate import Evidence
from .demand_release import ReleaseEvidence
from .ha_supervised_evidence import age_grid_sample,grid_blockers,writers_suspended,planned_power_down

AUTH_SECONDS=5


class AutomaticAuthority:
    def __init__(self,hass,entry,transport,entity,clock,now,grid_reader,
                 *,configuration_current,review_ready,proof_reader,allow_planned_pause=False):
        self.hass=hass
        self.entry=entry
        self.transport=transport
        self.entity=entity
        self.source=transport.source_identity
        self.clock=clock
        self.now=now
        self.grid_reader=grid_reader
        self.configuration_current=configuration_current
        self.review_ready=review_ready
        self.proof_reader=proof_reader
        self.allow_planned_pause=allow_planned_pause is True
        self.generation=0
        self.actor=None
        self.reviewed=False
        self._user=None
        self._user_at=None
        self._grid=None
        self._grid_at=None
        self._heating_sample=False
        self._physical_target=None
        self._physical_at=None

    def revoke(self):
        self.generation+=1
        self.actor=None
        self.reviewed=False
        self._clear_sample()

    def _clear_sample(self):
        self._user=self._user_at=None
        self._grid=self._grid_at=None
        self._heating_sample=False
        self._physical_target=None
        self._physical_at=None

    @staticmethod
    def _admin(user,actor):
        return (user is not None and getattr(user,"id",None)==actor
                and user.is_admin is True and user.is_active is True)

    @staticmethod
    def _age(now,then):
        if (type(now) not in (float,int) or type(then) not in (float,int)
                or not isfinite(now) or not isfinite(then) or then>now):
            return None
        return now-then

    def _base(self,actor,source):
        return (isinstance(actor,str) and bool(actor.strip()) and actor==self.actor
                and isinstance(source,str) and bool(source)
                and source==self.source==self.transport.source_identity
                and self.configuration_current() is True
                and writers_suspended(self.hass.states,self.entry.options))

    def _admin_current(self,actor):
        age=self._age(self.clock(),self._user_at)
        return age is not None and age<AUTH_SECONDS and self._admin(self._user,actor)

    def _aged_grid(self):
        if self._grid is None:
            return None
        elapsed=self._age(self.clock(),self._grid_at)
        if elapsed is None:
            return None
        return {**self._grid,"age_seconds":self._grid["age_seconds"]+elapsed}

    def _release_current(self,actor,source):
        return self._base(actor,source) and self._admin_current(actor)

    def release_current(self,actor,source):
        """Synchronous final guard for reducing demand, even on grid loss."""
        try:
            return self.reviewed and self._release_current(actor,source)
        except Exception:
            return False

    def _physical_current(self,actor,source):
        try:
            age=self._age(self.clock(),self._physical_at)
            state=self.hass.states.get(self.entity)
            target=state.attributes.get("temperature") if state is not None else None
            return (self._release_current(actor,source) and self._heating_sample
                    and age is not None and age<AUTH_SECONDS
                    and state is not None and state.state not in ("unknown","unavailable")
                    and type(target) in (float,int) and isfinite(target)
                    and target==self._physical_target)
        except Exception:
            return False

    def _heating_current(self,actor,source):
        try:
            return (self._physical_current(actor,source)
                    and not grid_blockers(self.hass.states,self.entry.options,self.now(),
                                          grid_sample=self._aged_grid()))
        except Exception:
            return False

    def pause_current(self,actor,source):
        """Separate evidence for retaining ownership in a confirmed Power Down."""
        try:
            return (self.allow_planned_pause and self.reviewed and self._physical_current(actor,source)
                    and planned_power_down(self.hass.states,self.entry.options,self.now(),
                                           grid_sample=self._aged_grid()))
        except Exception:
            return False

    def current(self,actor,source):
        """Final heating guard; a review in progress grants no permission."""
        return self.reviewed and self._heating_current(actor,source)

    def _agreement(self,physical):
        state=self.hass.states.get(self.entity)
        target=state.attributes.get("temperature") if state is not None else None
        return (physical is not None and state is not None
                and state.state not in ("unknown","unavailable")
                and valid(physical,target) and physical.native_mode=="ready"
                and physical.step==.5 and abs(physical.target-target)<1e-6)

    async def _sample(self,actor,*,heating):
        """Refresh independent evidence, then expose it only if still current."""
        generation=self.generation
        if actor!=self.actor:
            return None
        self._clear_sample()
        if not self._base(actor,self.source):
            return None
        physical=None
        physical_at=None
        grid=None
        grid_at=None
        if heating:
            started=self.clock()
            raw=await self.grid_reader()
            grid_at=self.clock()
            grid=age_grid_sample(raw,started,grid_at)
            physical_at=self.clock()
            physical=await self.transport.read()
        started=self.clock()
        user=await self.hass.auth.async_get_user(actor)
        if (generation!=self.generation or not self._base(actor,self.source)
                or not self._admin(user,actor)):
            return None
        self._user,self._user_at=user,started
        self._grid,self._grid_at=grid,grid_at
        if heating:
            if not self._agreement(physical):
                return None
            self._physical_target=physical.target
            self._physical_at=physical_at
            self._heating_sample=True
            return physical if (self._heating_current(actor,self.source)
                                or self.pause_current(actor,self.source)) else None
        return self._release_current(actor,self.source)

    async def review(self,actor):
        """Explicit internal review, tied to actual same-runtime test proof.

        A passing advisory checklist, even with a matching physical target,
        cannot invoke this method or turn itself into review authority.
        """
        self.revoke()
        generation=self.generation
        try:
            proof=self.proof_reader()
            if (not isinstance(actor,str) or not actor.strip()
                    or not isinstance(proof,tuple) or len(proof)!=3 or proof[0]!=actor
                    or not isinstance(proof[2],str) or not proof[2]
                    or self.review_ready() is not True):
                return False
            self.actor=actor
            physical=await self._sample(actor,heating=True)
            if (generation==self.generation and self.proof_reader()==proof
                    and self.review_ready() is True and self._heating_current(actor,self.source)
                    and self._agreement(physical) and physical.target==proof[1]):
                self.reviewed=True
                return True
        except Exception:
            pass
        except BaseException:
            if generation==self.generation:
                self.revoke()
            raise
        if generation==self.generation:
            self.revoke()
        return False

    async def evidence(self,actor):
        """Heating gate rechecks the administrator, inventory, grid and spa."""
        generation=self.generation
        if not self.reviewed:
            return None
        try:
            physical=await self._sample(actor,heating=True)
            if (generation==self.generation and self._agreement(physical)
                    and (self.current(actor,self.source) or self.pause_current(actor,self.source))):
                return Evidence(True,True,True,True,True,self.entity)
        except Exception:
            pass
        return None

    async def release_evidence(self,actor):
        """Independent release evidence; numeric water/grid clearance not needed."""
        generation=self.generation
        if not self.reviewed:
            return None
        try:
            if (await self._sample(actor,heating=False) is True
                    and generation==self.generation and self.release_current(actor,self.source)):
                return ReleaseEvidence(True,True,True,self.source)
        except Exception:
            pass
        return None
