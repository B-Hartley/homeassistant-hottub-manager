"""Serialized controller lifecycle. No HA registration or autonomous scheduler.

Own exactly one supervised harness and its actuator/journal. Revocation is
synchronous; close drains in-flight work before the caller replaces sources.
"""
import asyncio
from dataclasses import dataclass
from math import isfinite
from .actuator import Result,valid,packet_thermal_ready,packet_native_ready
from .policy import Decision
from .target_program import TargetProgram,MAX_AGE,native_baseline
from .observation_cycle import ProgramSnapshot
from .demand_release import ReleaseClaim,ReleaseEvidence,RELEASE_SECONDS
from .supervised_test import SupervisedTest,Evidence as SupervisedEvidence
from .restart_review import acknowledged_setpoint

MANUAL_HOLD_SECONDS=30*60

@dataclass(frozen=True)
class AcknowledgedDemand:
    """A same-runtime command history, never permission to restore or retry."""
    operation: str
    target: float
    source: str

class ControllerRuntime:
    def __init__(self,transport,journal,gate,evidence,clock,*,program_reader=None,program_current=None,
                 program_status=None,release_evidence=None,release_current=None,automatic_current=None,
                 strategy="optimized",planned_pause_current=None,local_evidence=None):
        if strategy not in ("optimized","native"):
            raise ValueError("Unknown automatic strategy")
        self.strategy=strategy
        self.planned_pause_current=planned_pause_current
        self.gate=gate
        self.closed=False
        self.lock=asyncio.Lock()
        self.generation=0
        self.active_generation=None
        self.supervised=SupervisedTest(transport,journal,self._evidence,clock,
                                       local_evidence=self._local_evidence)
        self.evidence=evidence
        self.local_evidence=local_evidence
        self.journal=journal
        self.transport=transport
        self.clock=clock
        self.program_reader=program_reader
        self.program_current=program_current
        self.program_status=program_status
        self.release_evidence=release_evidence
        self.release_current=release_current
        self.automatic_current=automatic_current
        self.automatic_epoch=None
        self._driver_epoch=None
        self._release_epoch=None
        self.release_claim=None
        self.release_reason=None
        self.release_status=None
        self.refresh_deadline=None
        self.baseline_deadline=None
        self._program_withdrawn=False
        self.automatic_baseline=None
        self.automatic_actor=None
        self.automatic_program=None
        self.supervised_pass=None
        self.restart_pass=None
        self.restart_observed_record=None
        self.reacceptance_blocker=None
        self.acknowledged_demand=None
        self.demand_state="none"
        self.external_target=None
        self.manual_hold=False
        self.manual_hold_until=None
        # One actuator, fault latch and journal for both execution paths.
        self.supervised.actuator.authorize=self._authorize_decision

    def _revoke_automatic(self):
        self.gate.disarm()
        self.automatic_epoch=None
        self.automatic_baseline=None
        self.automatic_actor=None
        self.supervised_pass=None
        self.restart_pass=None
        self.restart_observed_record=None
        self._clear_manual_hold()
        self.refresh_deadline=None
        self.baseline_deadline=None
        self._withhold_demand()

    def _withhold_demand(self):
        if self.acknowledged_demand is None:
            return
        if self.supervised.actuator.faulted:
            self.demand_state="uncertain"
        elif (self.acknowledged_demand.target>28
                and self.demand_state not in ("external_override","uncertain")):
            self.demand_state="review_required"

    def _record_demand(self,operation,target,*,authorized,source=None):
        previous=self.acknowledged_demand
        if operation is None and previous is not None:
            operation=previous.operation
        if not isinstance(operation,str) or not operation:
            return
        if source is None:
            source=self._source_identity()
        self.acknowledged_demand=AcknowledgedDemand(operation,target,source)
        self._clear_manual_hold()
        self.external_target=None
        self.demand_state=("standby" if target==28 else "owned" if authorized else "review_required")

    def demand_status(self):
        """Keep acknowledged history visible after authority has been revoked."""
        record=self.acknowledged_demand
        return {"state":self.demand_state,
                "last_acknowledged_target":record.target if record is not None else None,
                "operation":record.operation if record is not None else None,
                "source":record.source if record is not None else None,
                "external_target":self.external_target,
                "manual_hold":self.manual_hold,
                "manual_hold_remaining_seconds":max(0,self.manual_hold_until-self.clock())
                    if self.manual_hold_until is not None else None,
                "observation_deferred":(self.refresh_deadline is not None or
                                        self.baseline_deadline is not None),
                "review_required":self.demand_state in ("review_required","uncertain"),
                "release_reason":self.release_reason,
                "release_status":self.release_status,
                "release_in_progress":self.release_claim is not None,
                "cleanup_authorized":False}

    def revoke(self):
        """Invalidate pending and in-flight permission before waiting for locks."""
        self.generation+=1
        self._release_epoch=None
        self.release_claim=None
        self.supervised.permit=None
        self._revoke_automatic()

    def claim_automatic_driver(self,epoch):
        """One driver per runtime, including while an older owner drains."""
        if (self.closed or epoch is None or epoch is not self.automatic_epoch
                or self._driver_epoch is not None):
            return False
        self._driver_epoch=epoch
        return True

    def release_automatic_driver(self,epoch):
        if epoch is not None and self._driver_epoch is epoch:
            self._driver_epoch=None

    def revoke_automatic_epoch(self,epoch):
        """Retire only the scheduler's own arm, including an in-flight release."""
        if epoch is not None and (epoch is self.automatic_epoch or epoch is self._release_epoch):
            self.revoke()
            return True
        return False

    def _authority_current(self,actor,source):
        try:
            return (isinstance(actor,str) and bool(actor.strip())
                    and isinstance(source,str) and bool(source.strip())
                    and self.automatic_current is not None
                    and self.automatic_current(actor,source) is True)
        except Exception:
            return False

    def _automatic_authority_current(self):
        record=self.acknowledged_demand
        return (self.automatic_epoch is not None and record is not None
                and self.automatic_actor is not None
                and self.gate.actor==self.automatic_actor
                and record.source==self._source_identity()
                and self._authority_current(self.automatic_actor,record.source))

    def transmission_current(self):
        """Synchronous final-boundary check; independent evidence is checked earlier."""
        if self.closed or self.active_generation is None or self.active_generation!=self.generation:
            return False
        if self.release_claim is not None:
            return self._release_current()
        if self.automatic_program is not None:
            program=self.automatic_program
            if (not self._automatic_authority_current()
                    or self.automatic_baseline!=program.before or not program.usable(self.clock())
                    or self.manual_hold and not self._manual_hold_ready(program)):
                return False
            if self._program_current(program):
                return True
            self._note_program_withdrawn()
            return False
        permit=self.supervised.executing
        return permit is not None and self.clock()<permit.expires

    def _source_identity(self):
        return getattr(self.transport,"source_identity",self.gate.source)

    def _release_claim_current(self):
        """Check local ownership before sampling independent release evidence."""
        claim=self.release_claim
        record=self.acknowledged_demand
        try:
            return (claim is not None and record is not None and not self.closed
                    and claim.generation==self.generation==self.active_generation
                    and claim.usable(self.clock())
                    and self.gate.source==claim.entity and self._source_identity()==claim.source
                    and self.release_current is not None
                    and (record.operation,record.target,record.source)==
                        (claim.operation,claim.before,claim.source)
                    and self.demand_state not in ("external_override","uncertain")
                    and not self.supervised.actuator.faulted)
        except Exception:
            return False

    def _water_change_active(self):
        try:
            snapshot=self.program_status() if self.program_status is not None else None
            return (isinstance(snapshot,ProgramSnapshot) and snapshot.source==self.gate.source
                    and snapshot.status=="water_change")
        except Exception:
            return False

    def _release_current(self):
        """Final synchronous release guard, after the transport's last read."""
        try:
            return (not self._water_change_active() and self._release_claim_current()
                    and self.release_current(self.release_claim.actor,self.release_claim.source) is True)
        except Exception:
            return False

    async def _authorize_release(self,decision):
        claim=self.release_claim
        # A failed heating sample can leave no fresh administrator evidence.
        # Obtain independent release evidence before checking its freshness.
        if (not self._release_claim_current() or self.release_evidence is None
                or decision.target!=28 or decision.reason!="owned_demand_release"):
            return False
        evidence=await self.release_evidence(claim.actor)
        if (not self._release_current() or not isinstance(evidence,ReleaseEvidence)
                or not evidence.permits(claim.source)):
            return False
        actual=await self.transport.read()
        if (not self._release_current() or not valid(actual,28)
                or actual.native_mode!="ready" or actual.step!=.5):
            return False
        if actual.target!=claim.before:
            self.demand_state="external_override"
            self.external_target=actual.target
            return False
        return True

    async def _stop_automatic(self,cause,generation,*,preserve_pause=False):
        """Disarm heating, then optionally reduce one still-owned target once.

        This is only reached by the internal automatic acceptance path. It is
        not a recovery action, a retry, or permission supplied by old history.
        Independent release evidence is absent in the installed HA runtime.
        """
        record=self.acknowledged_demand
        epoch=self.automatic_epoch
        claim=None
        if (self.release_evidence is not None and self.release_current is not None
                and record is not None
                and self.automatic_baseline==record.target
                and self.automatic_actor is not None
                and not self.closed and generation==self.generation
                and self.demand_state=="owned" and not self.supervised.actuator.faulted
                and self._source_identity()==record.source):
            try:
                now=self.clock()
                candidate=ReleaseClaim(self.automatic_actor,record.operation,record.target,
                    record.source,self.gate.source,generation,now,now+RELEASE_SECONDS)
                if candidate.usable(now):
                    claim=candidate
            except Exception:
                pass
        if not preserve_pause or claim is None:
            self._revoke_automatic()
        if claim is None:
            return cause
        self.release_claim=claim
        self._release_epoch=epoch
        self.release_reason=cause.status
        self.release_status="checking"
        self.automatic_program=None
        self.active_generation=generation
        try:
            # Bound evidence, durable intent, transmission and acknowledgement
            # together. The synchronous guard independently checks the deadline.
            result=await asyncio.wait_for(self.supervised.actuator.apply(
                Decision(28,"owned_demand_release",True),expected_before=claim.before),
                RELEASE_SECONDS)
            self.release_status=result.status
            if result.status=="acknowledged":
                # A planned pause retains the same volatile ownership only
                # after an acknowledged standby write, never after a fault.
                self._record_demand(result.operation,28,authorized=False,source=claim.source)
                if (preserve_pause and not self.closed and generation==self.generation
                        and self.automatic_epoch is epoch and self.gate.actor==claim.actor):
                    self.automatic_baseline=28
                    self.refresh_deadline=self.baseline_deadline=None
                    return Result("grid_paused",result.operation)
                return Result("demand_released",result.operation)
            self._withhold_demand()
            return Result("demand_release_withheld",result.operation)
        except asyncio.CancelledError:
            self.release_status="cancelled"
            self._withhold_demand()
            raise
        except Exception:
            self.release_status="failed"
            self._withhold_demand()
            return Result("demand_release_failed")
        finally:
            # The eligibility is consumed even when definitely not sent.
            self.release_claim=None
            self._release_epoch=None
            self.active_generation=None
            if preserve_pause and self.release_status!="acknowledged":
                self._revoke_automatic()

    def _pause_authority_current(self):
        record=self.acknowledged_demand
        try:
            return (self.strategy=="native" and self.automatic_epoch is not None
                    and self.automatic_actor is not None and self.gate.actor==self.automatic_actor
                    and record is not None and record.source==self._source_identity()
                    and self.automatic_baseline==record.target
                    and self.demand_state in ("owned","standby")
                    and self.planned_pause_current is not None
                    and self.planned_pause_current(self.automatic_actor,record.source) is True)
        except Exception:
            return False

    async def _pause_or_stop(self,cause,generation):
        """Continue only a verified same-epoch planned restraint at standby."""
        if (self.closed or generation!=self.generation or not self._pause_authority_current()
                or self.supervised.actuator.faulted or await self.journal.pending()):
            return await self._stop_automatic(cause,generation)
        actual=await asyncio.wait_for(self.transport.read(),15)
        baseline=self.automatic_baseline
        if not valid(actual,baseline) or actual.native_mode!="ready" or not packet_native_ready(actual):
            self._revoke_automatic()
            return Result("automatic_source_unverified")
        if actual.target!=baseline:
            self.demand_state="external_override"
            self.external_target=actual.target
            self._revoke_automatic()
            return Result("external_target_changed")
        if (self.closed or generation!=self.generation or not self._pause_authority_current()):
            return await self._stop_automatic(cause,generation)
        if baseline==28:
            self.refresh_deadline=self.baseline_deadline=None
            return Result("grid_paused")
        return await self._stop_automatic(cause,generation,preserve_pause=True)

    def _program_current(self,program):
        """Never await between verifying the observer's intent and service entry."""
        try:
            return self.program_current is not None and self.program_current(program) is True
        except Exception:
            return False

    def _observation_can_defer(self,*,allow_ready=False):
        """Bound a normal refresh without retaining its withdrawn program."""
        try:
            snapshot=self.program_status() if self.program_status is not None else None
            if not isinstance(snapshot,ProgramSnapshot) or snapshot.source!=self.gate.source:
                return False
            now=self.clock()
            if self._observation_wait_expired(now):
                return False
            if snapshot.may_defer(now,self.gate.source):
                if self.refresh_deadline is None:
                    self.refresh_deadline=snapshot.deadline
                # Consecutive refreshes cannot renew a suspended owner's wait.
                return now<self.refresh_deadline
            program=snapshot.program
            if (allow_ready and snapshot.status=="ready" and isinstance(program,TargetProgram)
                    and program.source==self.gate.source
                    and program.before==self.automatic_baseline
                    and program.usable(now) and self._program_current(program)):
                self.refresh_deadline=None
                self.baseline_deadline=None
                return True
        except Exception:
            pass
        return False

    def _note_program_withdrawn(self):
        # Record the cause at the authorization boundary. A physical packet or
        # native-mode rejection must not be mistaken for a planning refresh.
        if self._observation_can_defer(allow_ready=True):
            self._program_withdrawn=True

    async def _defer_unsent(self,result,program,generation):
        """Only a proven-unsent command may wait for a completed observation."""
        if (result.status not in ("authorization_changed","pre_transmission_rejected")
                or not self._program_withdrawn
                or self.closed or generation!=self.generation
                or self.automatic_baseline!=program.before
                or self.supervised.actuator.faulted
                or not self._observation_can_defer(allow_ready=True)):
            return False
        if (await self.journal.pending() or not await self.gate.permits(
                retain_on_failure=self._native_epoch_current(generation))
                or not self._automatic_authority_current()):
            return False
        actual=await asyncio.wait_for(self.transport.read(),15)
        return (not self.closed and generation==self.generation
                and self.automatic_baseline==program.before
                and self._automatic_authority_current()
                and valid(actual,program.before) and actual.native_mode=="ready"
                and actual.target==program.before
                and self._observation_can_defer(allow_ready=True))

    def _observation_wait_expired(self,now):
        return any(deadline is not None and now>=deadline
                   for deadline in (self.refresh_deadline,self.baseline_deadline))

    async def _program(self):
        try:
            if self._observation_wait_expired(self.clock()):
                return None
            p=await self.program_reader() if self.program_reader is not None else None
            now=self.clock()
            # An awaited observation must not renew an already expired wait.
            if self._observation_wait_expired(now):
                return None
            if (isinstance(p,TargetProgram) and p.usable(now)
                    and p.source==self.gate.source and p.strategy==self.strategy and self._program_current(p)):
                if p.before==self.automatic_baseline:
                    self.refresh_deadline=None
                    self.baseline_deadline=None
                return p
        except Exception:
            pass
        return None

    async def _authorize_decision(self,decision):
        if self.release_claim is not None:
            return await self._authorize_release(decision)
        program=self.automatic_program
        if program is None:
            return await self.supervised._authorize(decision)
        generation=self.active_generation
        if (self.closed or generation!=self.generation
                or self.automatic_baseline!=program.before
                or decision.target!=program.target or decision.reason!=program.reason):
            return False
        if self.manual_hold and not self._manual_hold_ready(program):
            return False
        if not await self.gate.permits(retain_on_failure=self._native_epoch_current(generation)) or not self._automatic_authority_current():
            return False
        latest=await self._program()
        permission_current=(not self.closed and generation==self.generation
                and self.automatic_baseline==program.before
                and self._automatic_authority_current()
                and program.usable(self.clock()))
        if permission_current and (latest!=program or not self._program_current(program)):
            self._note_program_withdrawn()
            return False
        return permission_current and latest==program

    def _arm_reading_ready(self,actual):
        return (packet_native_ready(actual) if self.strategy=="native"
                else packet_thermal_ready(actual))

    @property
    def acceptance_proof(self):
        return self.supervised_pass or self.restart_pass

    async def prepare_reacceptance(self,actor,*,locally_witnessed=False,continuation_reader=None):
        """Explicit owner path after checking a separate stored review.

        Require the last acknowledged command and fresh independent physical
        agreement. A different, lower setpoint at or below standby may be
        accepted as a manual hold, never as a command acknowledgement.
        An elevated baseline still requires the exact acknowledged target.
        This method neither sends a command nor arms the controller.
        """
        async with self.lock:
            self.reacceptance_blocker=None
            self.resume_grid_only = False
            def blocked(reason):
                self.reacceptance_blocker=reason
                return False
            if (self.closed or self.strategy!="native" or self.automatic_epoch is not None
                    or self.supervised.actuator.faulted or not isinstance(actor,str) or not actor.strip()):
                return blocked("controller_not_ready")
            self._revoke_automatic()
            generation=self.generation
            source=self._source_identity()
            try:
                await self.supervised.cancel()
                if await self.journal.pending():
                    return blocked("unresolved_operation")
                record=await self.journal.acknowledged_record()
                if not acknowledged_setpoint(record,source):
                    return blocked("acknowledgement_missing_or_source_changed")
                before=record["target"]
                # Local witnessing retains exactly the original safety checks.
                if type(locally_witnessed) is not bool:
                    return blocked("invalid_confirmation")
                reader=self.local_evidence if locally_witnessed else self.evidence
                if continuation_reader is not None:
                    reader = continuation_reader
                if reader is None:
                    return blocked("safety_evidence_unavailable")
                e=await reader(actor)
                if not isinstance(e,SupervisedEvidence):
                    return blocked("safety_evidence_unavailable")
                checks = ("administrator", "writers_suspended", "grid_clear",
                          "unoccupied", "lid_closed", "physical_agreement")
                missing = [key for key in checks if getattr(e, key) is not True]
                if missing:
                    self.resume_grid_only = missing == ["grid_clear"]
                    return blocked("safety_checks: " + ", ".join(missing))
                p=await self._program()
                actual=await asyncio.wait_for(self.transport.read(),15)
                if (self.closed or generation!=self.generation or source!=self._source_identity()):
                    return blocked("authorization_changed")
                if (not native_baseline(actual.target) or not valid(actual,actual.target)
                        or actual.step!=.5 or not packet_native_ready(actual)):
                    return blocked("physical_setpoint_does_not_match_acknowledgement")
                manual=(actual.target<before and actual.target<=28)
                if actual.target!=before and not manual:
                    return blocked("physical_setpoint_does_not_match_acknowledgement")
                if manual:
                    before=actual.target
                if (p is None or p.strategy!="native" or p.before!=before
                        or not self._program_current(p) or not p.usable(self.clock())):
                    return blocked("current_native_program_unverified")
                if before>28 and p.target not in (28,before):
                    return blocked("acknowledged_target_differs_from_booking")
                if (await self.journal.pending()
                        or await self.journal.acknowledged_record()!=record
                        or self.closed or generation!=self.generation
                        or source!=self._source_identity() or not self._program_current(p)):
                    return blocked("authorization_or_journal_changed")
                self.restart_observed_record=dict(record) if manual else None
                self.restart_pass=(actor,before,record["operation"])
                return True
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                return blocked("reacceptance_evidence_unavailable")

    async def arm_automatic(self,actor,*,persistent=False):
        """Arm only an explicitly reviewed current acceptance proof."""
        async with self.lock:
            proof=self.acceptance_proof
            if self.closed or proof is None or proof[0]!=actor:
                return False
            generation=self.generation
            before=proof[1]
            observed_record=self.restart_observed_record
            self.gate.disarm()
            self.automatic_epoch=None
            self.automatic_baseline=None
            self.automatic_actor=None
            self.refresh_deadline=None
            self.baseline_deadline=None
            self._withhold_demand()
            await self.supervised.cancel()
            try:
                source=self._source_identity()
                if not self._authority_current(actor,source):
                    return False
                p=await self._program()
                if (p is None or p.before!=before or self.supervised.actuator.faulted
                        or await self.journal.pending()):
                    return False
                actual=await asyncio.wait_for(self.transport.read(),15)
                if not valid(actual,before) or not self._arm_reading_ready(actual) or actual.target!=before:
                    return False
                if not await self.gate.arm(actor):
                    return False
                latest=await self._program()
                actual=await asyncio.wait_for(self.transport.read(),15)
                if observed_record is not None and (await self.journal.pending()
                        or await self.journal.acknowledged_record()!=observed_record):
                    self._revoke_automatic()
                    return False
                if (self.closed or generation!=self.generation or latest!=p
                        or self.acceptance_proof!=proof or self.gate.actor!=actor or self._source_identity()!=source
                        or not self._authority_current(actor,source)
                        or not p.usable(self.clock()) or not self._program_current(p)
                        or not valid(actual,before)
                        or not self._arm_reading_ready(actual) or actual.target!=before):
                    self._revoke_automatic()
                    return False
                self.automatic_baseline=before
                self.automatic_actor=actor
                self.automatic_epoch=object()
                self.release_reason=None
                self.release_status=None
                if observed_record is not None:
                    self._record_demand(proof[2],observed_record["target"],authorized=False,
                                        source=observed_record["source"])
                    # A low setpoint already present at persistent startup is
                    # a verified baseline, not a newly observed adjustment.
                    if persistent is True and observed_record["target"] == 28 and before < 28:
                        self.demand_state = "external_override"
                        self.external_target = before
                    else:
                        self._begin_manual_hold(before)
                else:
                    self._record_demand(proof[2],before,authorized=True)
                self.restart_observed_record=None
                self.restart_pass=None
                return True
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                self._revoke_automatic()
                return False

    def _clear_manual_hold(self):
        self.manual_hold=False
        self.manual_hold_until=None

    def _begin_manual_hold(self,target):
        """Use observed target as baseline, not as an acknowledged write."""
        now=self.clock()
        if not isfinite(now):
            raise ValueError("Invalid manual adjustment clock")
        self.automatic_baseline=target
        self.demand_state="external_override"
        self.external_target=target
        self.manual_hold=True
        self.manual_hold_until=now+MANUAL_HOLD_SECONDS
        self.refresh_deadline=self.baseline_deadline=None
        self.release_reason=self.release_status=None

    def _manual_hold_ready(self,program):
        """Never write until the latest distinct adjustment is 30 minutes old.

        Only the current plan for the actual baseline can resume; a previous
        booking or a cached desired target is not replayed.
        """
        now=self.clock()
        return (self.manual_hold_until is not None and isfinite(now)
                and now>=self.manual_hold_until
                and program is not None and program.before==self.automatic_baseline)

    def _native_epoch_current(self,generation):
        record=self.acknowledged_demand
        return (self.strategy=="native" and not self.closed
                and generation==self.generation and self.automatic_epoch is not None
                and self.automatic_actor is not None and self.gate.actor==self.automatic_actor
                and record is not None and record.source==self._source_identity()
                and not self.supervised.actuator.faulted)

    async def _accept_manual_adjustment(self,actual,generation):
        """Recognize any independently verified native physical adjustment."""
        if (not self._native_epoch_current(generation)
                or not native_baseline(actual.target) or actual.target==self.automatic_baseline
                or actual.step!=.5 or not valid(actual,actual.target)
                or not packet_native_ready(actual)
                or await self.journal.pending()
                or not await self.gate.permits(retain_on_failure=True)):
            return False
        # Recheck independent agreement and the exact physical target. No
        # acknowledgement, command, or ownership is inferred from a change.
        latest=await asyncio.wait_for(self.transport.read(),15)
        if (not self._native_epoch_current(generation)
                or not self._automatic_authority_current()
                or latest.target!=actual.target or latest.step!=.5
                or not valid(latest,actual.target) or not packet_native_ready(latest)):
            return False
        self._begin_manual_hold(actual.target)
        return True

    async def _standby_source_paused(self,generation,actual=None):
        """Retain reviewed intent without write permission during missing evidence.

        Stale packets are deferrable at acknowledged standby or during a
        manual hold. A fresh changed target while HA catches up can also
        suspend commands. Independent identity, administrator, writer and
        journal checks remain mandatory; no physical demand is adopted here.
        """
        if (not self._native_epoch_current(generation)
                or self.release_evidence is None or self.release_current is None
                or await self.journal.pending()):
            return False
        if actual is None:
            actual=await asyncio.wait_for(self.transport.read(),15)
        idle=(self.automatic_baseline==28 and self.demand_state=="standby"
              or self.manual_hold and self.external_target==self.automatic_baseline)
        if actual.available is False or actual.fresh is False:
            if not idle:
                return False
        elif (not packet_native_ready(actual) or actual.step!=.5
                or not native_baseline(actual.target)
                or not valid(actual,actual.target)
                or not (self.manual_hold or actual.target!=self.automatic_baseline)):
            return False
        record=self.acknowledged_demand
        actor=self.automatic_actor
        evidence=await self.release_evidence(actor)
        return (isinstance(evidence,ReleaseEvidence) and evidence.permits(record.source)
                and not await self.journal.pending()
                and self._native_epoch_current(generation)
                and self.release_current(actor,record.source) is True)

    async def run_automatic(self,*,expected_epoch=None):
        """Apply at most one current target with the shared actuator.

        The driver must own the current epoch. A paused source cannot issue commands.
        """
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            if (self.automatic_baseline is None or self.automatic_epoch is None
                    or expected_epoch is not None and expected_epoch is not self.automatic_epoch):
                return Result("automatic_disarmed")
            if self._water_change_active():
                # Explicit maintenance is not a fault or a cancellation.
                # Neither preheat nor a standby release is authorised here.
                return Result("source_paused")
            generation=self.generation
            owned=self.acknowledged_demand
            try:
                retain=self._native_epoch_current(generation)
                if not await self.gate.permits(retain_on_failure=retain):
                    if retain and await self._standby_source_paused(generation):
                        return Result("source_paused")
                    return await self._stop_automatic(Result("authorization_changed"),generation)
                if not self._automatic_authority_current():
                    if retain and await self._standby_source_paused(generation):
                        return Result("source_paused")
                    return await self._pause_or_stop(Result("authorization_changed"),generation)
                baseline=self.automatic_baseline
                if baseline is None or generation!=self.generation:
                    return Result("authorization_changed")
                if self.strategy!="native" and self._observation_can_defer():
                    return Result("awaiting_observation")
                actual=await asyncio.wait_for(self.transport.read(),15)
                if not valid(actual,baseline) or actual.native_mode!="ready":
                    if await self._standby_source_paused(generation,actual):
                        return Result("source_paused")
                    self._revoke_automatic()
                    return Result("automatic_source_unverified")
                if actual.target!=baseline:
                    if await self._accept_manual_adjustment(actual,generation):
                        return Result("manual_hold")
                    if await self._standby_source_paused(generation):
                        return Result("source_paused")
                    self.demand_state="external_override"
                    self.external_target=actual.target
                    self._revoke_automatic()
                    return Result("external_target_changed")
                if self.manual_hold:
                    if await self.journal.pending() or self.supervised.actuator.faulted:
                        self._revoke_automatic()
                        return Result("unresolved_operation")
                    self.refresh_deadline=self.baseline_deadline=None
                p=await self._program()
                if self.manual_hold and not self._manual_hold_ready(p):
                    return Result("manual_hold")
                if not self.manual_hold and self._observation_can_defer():
                    return Result("awaiting_observation")
                if p is None:
                    if self._water_change_active():
                        return Result("source_paused")
                    if self._observation_can_defer():
                        return Result("awaiting_observation")
                    return await self._stop_automatic(Result("program_unavailable"),generation)
                if p.before!=actual.target:
                    # A normal observer may lag an acknowledged setpoint, but
                    # successive wrong-baseline programs must not keep demand
                    # owned indefinitely. Allow one observation-age window
                    # (30-second poll plus 15-second refresh), never renew it.
                    if self.closed or generation!=self.generation:
                        return Result("authorization_changed")
                    if self.baseline_deadline is None:
                        self.baseline_deadline=self.clock()+MAX_AGE
                    return Result("awaiting_observation")
                if p.requires_thermal and not packet_thermal_ready(actual):
                    return await self._stop_automatic(Result("automatic_source_unverified"),generation)
                if p.requires_native and not packet_native_ready(actual):
                    return await self._stop_automatic(Result("automatic_source_unverified"),generation)
                if self.closed or generation!=self.generation:
                    return Result("authorization_changed")
                self.automatic_program=p
                self.active_generation=generation
                self._program_withdrawn=False
                result=await self.supervised.actuator.apply(
                    Decision(p.target,p.reason,True),expected_before=p.before,
                    require_thermal=p.requires_thermal,require_native=p.requires_native)
                if result.status in ("acknowledged","already_set"):
                    authorized=not self.closed and generation==self.generation
                    if result.status=="already_set" and self.demand_state=="external_override":
                        # A manual target equal to the plan is not proof that
                        # the Manager ever commanded it. Preserve history.
                        self._clear_manual_hold()
                    else:
                        self._record_demand(result.operation,p.target,authorized=authorized,
                            source=owned.source if owned is not None else None)
                    if authorized:
                        self.automatic_baseline=p.target
                        if p.target>28:
                            # A new acknowledged demand supersedes the old
                            # standby release display, including after Power Down.
                            self.release_reason=self.release_status=None
                else:
                    if await self._defer_unsent(result,p,generation):
                        return Result("awaiting_observation",result.operation)
                    # The actuator has positively classified these outcomes as
                    # unsent. A racing manual adjustment can be handled by
                    # a later fresh observation, never by replaying this write.
                    if (result.status in ("physical_target_changed","pre_transmission_rejected","authorization_changed")
                            and self._native_epoch_current(generation) and not await self.journal.pending()):
                        if await self.gate.permits(retain_on_failure=True):
                            actual=await asyncio.wait_for(self.transport.read(),15)
                            if actual.target!=self.automatic_baseline and await self._accept_manual_adjustment(actual,generation):
                                return Result("manual_hold",result.operation)
                        if await self._standby_source_paused(generation):
                            return Result("source_paused",result.operation)
                    if self.supervised.actuator.faulted:
                        self.demand_state="uncertain"
                    if result.status=="authorization_changed":
                        return await self._pause_or_stop(result,generation)
                    if result.status in ("physical_thermal_unverified","physical_native_unverified"):
                        return await self._stop_automatic(result,generation)
                    self._revoke_automatic()
                return result
            except asyncio.CancelledError:
                self._revoke_automatic()
                raise
            except Exception:
                self._revoke_automatic()
                return Result("automatic_error")
            finally:
                self.active_generation=None
                self.automatic_program=None
                self._program_withdrawn=False

    async def _evidence(self,actor):
        generation=self.generation
        if self.closed or generation!=self.active_generation:
            return None
        result=await self.evidence(actor)
        return result if not self.closed and generation==self.generation else None

    async def _local_evidence(self,actor):
        generation=self.generation
        if (self.closed or generation!=self.active_generation or self.strategy!="native"
                or self.local_evidence is None):
            return None
        result=await self.local_evidence(actor)
        return result if not self.closed and generation==self.generation else None

    async def prepare(self,actor,target,*,locally_witnessed=False,measurement_probe=False):
        async with self.lock:
            if self.closed:
                raise RuntimeError("Controller closed")
            self._revoke_automatic()
            generation=self.generation
            self.active_generation=generation
            try:
                permit=await self.supervised.prepare(actor,target,locally_witnessed=locally_witnessed,
                    **({"measurement_probe":True} if measurement_probe is True else {}))
                if self.closed or generation!=self.generation:
                    await self.supervised.cancel()
                    raise RuntimeError("Controller revoked")
                return permit
            finally:
                self.active_generation=None

    async def execute(self,actor,token,*,locally_witnessed=False,measurement_probe=False):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            self.active_generation=self.generation
            permit=self.supervised.permit
            try:
                result=await self.supervised.execute(actor,token,locally_witnessed=locally_witnessed,
                    **({"measurement_probe":True} if measurement_probe is True else {}))
                if (result.status=="acknowledged" and permit is not None and not getattr(permit,"measurement_probe",False)
                        and not self.closed and self.active_generation==self.generation):
                    self.supervised_pass=(actor,permit.target,result.operation)
                return result
            finally:
                self.active_generation=None

    async def cancel(self):
        # Revoke an in-flight authorization before waiting for its lock.
        self.revoke()
        async with self.lock:
            await self.supervised.cancel()

    async def inspect_recovery(self):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            await self.supervised.cancel()
            return await self.supervised.actuator.inspect_recovery()

    async def review_recovery(self,operation,target,actor,authorize):
        async with self.lock:
            if self.closed:
                return Result("controller_closed")
            self._revoke_automatic()
            await self.supervised.cancel()
            generation=self.generation
            async def current(identity):
                return (not self.closed and generation==self.generation
                        and await authorize(identity) is True
                        and not self.closed and generation==self.generation)
            return await self.supervised.actuator.review_recovery(operation,target,actor,current)

    async def close(self):
        self.closed=True
        self.revoke()
        async with self.lock:
            await self.supervised.cancel()
