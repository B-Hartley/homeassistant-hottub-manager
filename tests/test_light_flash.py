import asyncio
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock
from custom_components.hottub_manager.light_flash import FlashRunner,FlashRequest,LightTransport,LightSample
from custom_components.hottub_manager.light_journal import FlashJournal,decode
from custom_components.hottub_manager.spa_transport import Frame
from custom_components.hottub_manager.ha_light_transport import create_light_transport
from custom_components.hottub_manager.actuator import PreTransmissionRejected

class Store:
    def __init__(self):
        self.raw=None
        self.fail=False
    async def async_load(self):
        return self.raw
    async def async_save(self,raw):
        self.raw=raw
        if self.fail:
            raise OSError("uncertain save")

class RunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.t=100.
        self.state=False
        self.seq=1
        self.store=Store()
        self.journal=FlashJournal(self.store)
        self.calls=[]
        self.auth=True
        self.transport=NS(clock=lambda:self.t,read=self.read,edge=self.edge,readback=self.readback)
        self.runner=FlashRunner(self.transport,self.journal,self.authorize,lambda:self.t,sleep=self.sleep)
        self.request=FlashRequest("accepted-1",100,2)
    async def sleep(self,seconds):
        self.t+=seconds
    async def authorize(self,request,target):
        return self.auth
    async def read(self):
        return LightSample(self.seq,self.t,self.state,self.state)
    async def edge(self,expected,target,*,guard=lambda:True):
        if guard() is not True:
            raise PreTransmissionRejected()
        self.assertEqual(self.state,expected)
        self.assertEqual(self.store.raw["pending"],self.request.event_id)
        self.calls.append(target)
        self.state=target
        before=self.seq,self.t
        self.seq+=1
        self.t+=.1
        return before
    async def readback(self,edge,target):
        return await self.read()

    async def test_two_flashes_and_replay_protection(self):
        self.assertEqual(await self.runner.run(self.request),"confirmed_sequence")
        self.assertEqual(self.calls,[True,False,True,False])
        self.assertIsNone(self.store.raw["pending"])
        self.runner.journal=FlashJournal(self.store)
        self.assertEqual(await self.runner.run(self.request),"already_consumed")
        self.assertEqual(len(self.calls),4)

    async def test_no_write_if_occupied_or_already_on(self):
        self.auth=False
        self.assertEqual(await self.runner.run(self.request),"not_authorized")
        self.auth=True
        self.state=True
        self.assertEqual(await self.runner.run(self.request),"not_confirmed_off")
        self.assertFalse(self.calls)
        self.assertIsNone(self.store.raw)

    async def test_authorization_loss_after_on_never_sends_off(self):
        async def revoke(seconds):
            self.auth=False
        self.runner.sleep=revoke
        self.assertEqual(await self.runner.run(self.request),"interrupted_review_required")
        self.assertEqual(self.calls,[True])
        self.assertTrue(self.state)
        self.assertTrue(await FlashJournal(self.store).pending())
        self.assertEqual(await self.runner.run(self.request),"inhibited")

    async def test_uncertain_readback_never_retries_or_cleans_up(self):
        self.transport.readback=AsyncMock(return_value=None)
        self.assertEqual(await self.runner.run(self.request),"unconfirmed_review_required")
        self.assertEqual(self.calls,[True])
        self.assertTrue(await FlashJournal(self.store).pending())

    async def test_cancelled_after_on_retains_pending(self):
        self.runner.sleep=AsyncMock(side_effect=asyncio.CancelledError)
        with self.assertRaises(asyncio.CancelledError):
            await self.runner.run(self.request)
        self.assertEqual(self.calls,[True])
        self.assertTrue(await FlashJournal(self.store).pending())

    async def test_uncertain_journal_save_no_write(self):
        self.store.fail=True
        self.assertEqual(await self.runner.run(self.request),"uncertain_review_required")
        self.assertFalse(self.calls)
        self.assertTrue(await FlashJournal(self.store).pending())

    async def test_final_preflight_rejection_is_consumed_no_write(self):
        self.transport.edge=AsyncMock(side_effect=PreTransmissionRejected())
        self.assertEqual(await self.runner.run(self.request),"pre_transmission_rejected")
        self.assertFalse(await self.journal.pending())
        self.assertEqual(await self.runner.run(self.request),"already_consumed")

    async def test_expired_invalid_closed_requests(self):
        for req in (replace(self.request,created=69),replace(self.request,created=101),
                    replace(self.request,count=3),replace(self.request,count=True)):
            self.assertEqual(await self.runner.run(req),"expired_or_invalid")
        self.runner.close()
        self.assertEqual(await self.runner.run(self.request),"inhibited")
        self.assertFalse(self.calls)

    async def test_restart_with_pending_never_sends(self):
        await self.journal.begin(self.request,self.t)
        self.runner.journal=FlashJournal(self.store)
        self.assertEqual(await self.runner.run(self.request),"recovery_required")
        self.assertFalse(self.calls)

    async def test_clock_reversal_and_bad_storage(self):
        for raw in ({"pending":"missing","receipts":{}},{"pending":None,"receipts":{"x":True}}):
            with self.assertRaises(ValueError):
                decode(raw)
        self.store.raw={"pending":None,"receipts":{"future":101}}
        with self.assertRaises(ValueError):
            await self.journal.begin(self.request,self.t)

class TransportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now=100.
        self.frame=Frame(1,99,38.5,26.5,40,True,"Celsius","High","Off","Off",
                         native_mode="ready",light1=False)
        self.reported=False
        self.send=AsyncMock()
        self.transport=LightTransport(self.frames,lambda:self.reported,self.send,lambda:self.now,1,poll=0)
    async def frames(self):
        return self.frame

    async def test_send_requires_matching_fresh_physical_off(self):
        original=self.frame
        for frame,reported in ((replace(original,received=80),False),
                                (replace(original,light1=None),False),
                                (replace(original,pump1="Low"),False),
                                (replace(original,native_mode="rest"),False),
                                (replace(original,light1=True),False),(original,True)):
            self.frame,self.reported=frame,reported
            with self.assertRaises(PreTransmissionRejected):
                await self.transport.edge(False,True)
        self.send.assert_not_awaited()
        self.frame,self.reported=original,False
        self.assertEqual(await self.transport.edge(False,True),(1,100))
        self.send.assert_awaited_once_with(True)

    async def test_readback_requires_later_sequence_receipt_and_state_match(self):
        original=self.frame
        self.now=103
        states=iter([(replace(original,light1=True),True),
                     (replace(original,sequence=2,received=100,light1=True),True),
                     (replace(original,sequence=3,received=101,light1=True),False),
                     (replace(original,sequence=4,received=102,light1=True),True)])
        async def frames():
            self.frame,self.reported=next(states)
            return self.frame
        self.transport.frames=frames
        result=await self.transport.readback((1,100),True)
        self.assertEqual(result.sequence,4)

    async def test_reversal_or_missing_readback_aborts(self):
        self.now=103
        original=self.frame
        states=iter([(replace(original,sequence=2,received=101,light1=True),False),
                     (replace(original,sequence=3,received=102,light1=False),False)])
        async def frames():
            self.frame,self.reported=next(states)
            return self.frame
        self.transport.frames=frames
        self.assertIsNone(await self.transport.readback((1,100),True))
        self.transport.frames=AsyncMock(return_value=None)
        self.assertIsNone(await self.transport.readback((1,100),True))

    async def test_ha_bridge_only_pinned_channel(self):
        climate=NS(platform="spaclient",config_entry_id="spa",device_id="dev",unique_id="spa")
        light=NS(platform="spaclient",config_entry_id="spa",device_id="dev",unique_id="spa#light_1")
        registry=NS(async_get={"climate.spa":climate,"light.spa":light}.get)
        hass=NS(states={"light.spa":NS(state="off")},services=NS(async_call=AsyncMock()))
        context=object()
        from custom_components.hottub_manager.spa_frames import provider
        client=NS(get_control_status_snapshot=lambda:{"sequence":1,"received":99,"target":38.5,
            "minimum":26.5,"maximum":40,"connected":True,"scale":"Celsius","range_name":"High",
            "pump1":"Off","pump2":"Off","native_mode":"ready","light1":False},get_light=lambda _:False)
        selected=[client]
        frames=provider(lambda:selected[0])
        transport=create_light_transport(hass,registry,"climate.spa","light.spa",frames,lambda:self.now,context)
        await transport.edge(False,True)
        hass.services.async_call.assert_awaited_once_with("light","turn_on",{"entity_id":"light.spa"},blocking=True,context=context)
        light.unique_id="spa#light_2"
        with self.assertRaises(PreTransmissionRejected):
            await transport.edge(False,True)
        self.assertEqual(hass.services.async_call.await_count,1)
        light.unique_id="spa#light_1"
        client.get_light=lambda _:True
        with self.assertRaises(PreTransmissionRejected):
            await transport.edge(False,True)
        self.assertEqual(hass.services.async_call.await_count,1)
        client.get_light=lambda _:False
        selected[0]=NS(get_control_status_snapshot=client.get_control_status_snapshot,get_light=client.get_light)
        with self.assertRaises(PreTransmissionRejected):
            await transport.edge(False,True)
        self.assertEqual(hass.services.async_call.await_count,1)

    async def test_following_provider_not_accepted_for_commands(self):
        from custom_components.hottub_manager.spa_frames import provider
        with self.assertRaisesRegex(ValueError,"pinned"):
            create_light_transport(None,None,"climate.spa","light.spa",
                provider(lambda:None,follow_replacements=True),lambda:100,None)


class HATransportRecoveryTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the actual HA bridge and journal at the transmission boundary."""
    def setUp(self):
        from custom_components.hottub_manager.spa_frames import provider
        self.now=100.
        self.cache=False
        self.calls=[]
        self.fail_after_send=False
        self.light=NS(platform="spaclient",config_entry_id="spa",device_id="dev",unique_id="spa#light_1")
        climate=NS(platform="spaclient",config_entry_id="spa",device_id="dev",unique_id="spa")
        self.registry=NS(async_get={"climate.spa":climate,"light.spa":self.light}.get)
        self.hass=NS(states={"light.spa":NS(state="off")},services=NS(async_call=AsyncMock(side_effect=self.send)))
        self.packet={"sequence":1,"received":99,"target":38.5,"minimum":26.5,"maximum":40,
            "connected":True,"scale":"Celsius","range_name":"High","pump1":"Off","pump2":"Off",
            "native_mode":"ready","light1":False}
        self.client=NS(get_control_status_snapshot=lambda:dict(self.packet),get_light=lambda _:self.cache)
        self.frames=provider(lambda:self.client)
        self.guard=lambda:True
        self.transport=create_light_transport(self.hass,self.registry,"climate.spa","light.spa",
            self.frames,lambda:self.now,object(),guard=lambda:self.guard())
        self.store=Store()
        self.journal=FlashJournal(self.store)
        self.runner=FlashRunner(self.transport,self.journal,AsyncMock(return_value=True),
            lambda:self.now,sleep=self.sleep)
        self.request=FlashRequest("reviewed-1",100,1,self.transport.source)

    async def send(self,domain,service,data,**kwargs):
        self.calls.append(service)
        self.now+=.1
        self.cache=service=="turn_on"
        self.hass.states["light.spa"].state="on" if self.cache else "off"
        self.packet.update(sequence=self.packet["sequence"]+1,received=self.now,light1=self.cache)
        if self.fail_after_send:
            raise OSError("Failure after a possible write")

    async def sleep(self,seconds):
        self.now+=seconds

    async def test_initial_cache_disagreement_consumes_without_false_recovery(self):
        self.cache=True
        self.assertEqual(await self.runner.run(self.request),"pre_transmission_rejected")
        self.assertEqual(self.calls,[])
        self.assertFalse(await self.journal.pending())
        self.assertFalse(self.runner.faulted)
        self.cache=False
        self.assertEqual(await self.runner.run(self.request),"already_consumed")
        self.assertEqual(self.calls,[])

    async def test_initial_guard_or_source_failure_is_definitely_unsent(self):
        def replace_source():
            self.light.config_entry_id="replacement"
            return True
        for guard in (lambda:False,replace_source):
            with self.subTest(guard=guard):
                self.setUp()
                self.guard=guard
                self.assertEqual(await self.runner.run(self.request),"pre_transmission_rejected")
                self.assertFalse(await self.journal.pending())
                self.assertEqual(self.calls,[])

    async def test_service_failure_keeps_uncertain_intent_and_never_retries(self):
        self.fail_after_send=True
        self.assertEqual(await self.runner.run(self.request),"uncertain_review_required")
        self.assertEqual(self.calls,["turn_on"])
        self.assertTrue(await FlashJournal(self.store).pending())
        self.assertEqual(await self.runner.run(self.request),"inhibited")
        self.assertEqual(self.calls,["turn_on"])

    async def test_later_unsent_edge_cannot_clear_an_earlier_write(self):
        async def lose_cache_agreement(seconds):
            await self.sleep(seconds)
            self.cache=False
        self.runner.sleep=lose_cache_agreement
        self.assertEqual(await self.runner.run(self.request),"interrupted_review_required")
        self.assertEqual(self.calls,["turn_on"])
        self.assertTrue(await FlashJournal(self.store).pending())
        self.assertTrue(self.packet["light1"])

    async def test_runner_close_during_final_physical_read_prevents_service_entry(self):
        entered,release=asyncio.Event(),asyncio.Event()
        original=self.transport.frames
        reads=0
        async def frames():
            nonlocal reads
            reads+=1
            if reads==2:
                entered.set()
                await release.wait()
            return await original()
        self.transport.frames=frames
        execute=asyncio.create_task(self.runner.run(self.request))
        await entered.wait()
        self.runner.close()
        release.set()
        self.assertEqual(await execute,"pre_transmission_rejected")
        self.assertEqual(self.calls,[])
        self.hass.services.async_call.assert_not_awaited()
        self.assertFalse(await self.journal.pending())
        self.assertFalse(self.runner.faulted)

    async def test_close_during_final_off_read_retains_the_first_on_edge(self):
        entered,release=asyncio.Event(),asyncio.Event()
        original=self.transport.frames
        reads=0
        async def frames():
            nonlocal reads
            reads+=1
            if reads==4:
                entered.set()
                await release.wait()
            return await original()
        self.transport.frames=frames
        execute=asyncio.create_task(self.runner.run(self.request))
        await entered.wait()
        self.runner.close()
        release.set()
        self.assertEqual(await execute,"interrupted_review_required")
        self.assertEqual(self.calls,["turn_on"])
        self.assertTrue(await self.journal.pending())
        self.assertTrue(self.runner.faulted)

    async def test_request_expiry_during_final_read_cannot_send(self):
        original=self.transport.frames
        reads=0
        async def frames():
            nonlocal reads
            reads+=1
            if reads==2:
                self.now=131.
                self.packet.update(sequence=2,received=self.now)
            return await original()
        self.transport.frames=frames
        self.assertEqual(await self.runner.run(self.request),"pre_transmission_rejected")
        self.assertEqual(self.calls,[])
        self.assertFalse(await self.journal.pending())

    async def test_late_replacement_or_changed_light_blocks_delivery(self):
        await self.transport.read()
        self.hass.states["light.spa"].state = "on"
        with self.assertRaises(PreTransmissionRejected):
            await self.transport.send(True)
        self.hass.states["light.spa"].state = "off"
        self.client = None
        with self.assertRaises(PreTransmissionRejected):
            await self.transport.send(True)
        self.assertFalse(self.calls)

    def test_reject_invalid_mapping_or_unrecognised_channel(self):
        self.light.unique_id = "unknown"
        for entity in ("switch.spa", "light.spa"):
            with self.subTest(entity=entity), self.assertRaises(ValueError):
                create_light_transport(self.hass, self.registry, "climate.spa", entity,
                                       self.frames, lambda: self.now, object())

    async def test_wrong_review_keeps_pending_intent(self):
        await self.journal.begin(self.request, self.now)
        with self.assertRaises(ValueError):
            await self.journal.begin(self.request, self.now)
        with self.assertRaises(ValueError):
            await self.journal.complete("different", "not_sent")
        with self.assertRaises(ValueError):
            await self.journal.resolve_reviewed(self.request.event_id, "other", "admin", False, self.now)
        self.assertTrue(await self.journal.pending())
        self.assertFalse(self.calls)

    async def test_corrupt_or_full_journal_cannot_authorize_flash(self):
        from custom_components.hottub_manager.light_journal import MAX_RECEIPTS

        for raw in ({}, {"pending": None, "receipts": {}, "last_review": {"observed": True}}):
            with self.assertRaises(ValueError):
                decode(raw)
        self.store.raw = {"pending": None, "receipts": {str(i): self.now for i in range(MAX_RECEIPTS)}}
        with self.assertRaisesRegex(ValueError, "capacity"):
            await self.journal.begin(self.request, self.now)
        self.assertFalse(self.calls)
