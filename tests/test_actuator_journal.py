"""Durable thermostat recovery follows its original physical source."""
import asyncio
from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import AsyncMock,patch

from custom_components.hottub_manager.actuator import Actuator,Reading
from custom_components.hottub_manager.policy import Decision


SOURCE="a"*64
REPLACEMENT="b"*64


class Store:
    def __init__(self):
        self.data=None
        self.failure=None

    async def async_load(self):
        return deepcopy(self.data)

    async def async_save(self,data):
        self.data=deepcopy(data)
        if self.failure is not None:
            raise self.failure


class JournalFixture:
    def setUp(self):
        self.store=Store()
        storage=ModuleType("homeassistant.helpers.storage")
        storage.Store=lambda *args:self.store
        path=Path(__file__).resolve().parents[1]/"custom_components/hottub_manager/actuator_journal.py"
        spec=importlib.util.spec_from_file_location("_actuator_journal_test",path)
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{storage.__name__:storage}):
            spec.loader.exec_module(module)
        self.Journal=module.Journal
        self.journal=self.new_journal()

    def new_journal(self,source=SOURCE):
        journal=self.Journal(object(),"manager")
        if source is not None:
            journal.bind_source(source)
        return journal


class JournalTests(JournalFixture,unittest.IsolatedAsyncioTestCase):
    async def test_same_target_observation_never_replaces_prior_acknowledgement(self):
        await self.journal.begin("actual",38.5)
        await self.journal.complete("actual","acknowledged")
        previous=await self.journal.acknowledged_record()
        await self.journal.begin("probe",28)
        await self.journal.complete("probe","unchanged_observed")
        self.assertFalse(await self.journal.pending())
        self.assertEqual(await self.new_journal().acknowledged_record(),previous)
        self.assertEqual(self.store.data["outcome"],"unchanged_observed")

    async def test_source_is_required_before_new_intent(self):
        with self.assertRaisesRegex(ValueError,"source"):
            await self.new_journal(None).begin("command",35.5)
        self.assertIsNone(self.store.data)

    async def test_acknowledgement_survives_restart_as_source_bound_history(self):
        await self.journal.begin("heating",38.5)
        await self.journal.complete("heating","acknowledged")
        expected={"operation":"heating","target":38.5,"source":SOURCE}
        self.assertIsNone(self.store.data["pending"])
        self.assertEqual(self.store.data["last_acknowledged"],expected)
        restarted=self.new_journal()
        self.assertFalse(await restarted.pending())
        record=await restarted.acknowledged_record()
        self.assertEqual(record,expected)
        record["target"]=28
        self.assertEqual(await restarted.acknowledged_record(),expected)
        # Reading through a replacement or an unbound source never relabels
        # the history as belonging to the new device.
        self.assertEqual(await self.new_journal(REPLACEMENT).acknowledged_record(),expected)
        self.assertEqual(await self.new_journal(None).acknowledged_record(),expected)

    async def test_pending_and_definitely_unsent_intent_preserve_previous_acknowledgement(self):
        await self.journal.begin("heating",38.5)
        await self.journal.complete("heating","acknowledged")
        previous=await self.journal.acknowledged_record()
        await self.journal.begin("standby",28)
        restarted=self.new_journal()
        self.assertEqual(await restarted.acknowledged_record(),previous)
        self.assertEqual((await restarted.pending_record())["target"],28)
        await restarted.complete("standby","not_sent")
        self.assertFalse(await restarted.pending())
        self.assertEqual(await self.new_journal().acknowledged_record(),previous)

    async def test_recovery_review_does_not_claim_a_new_acknowledgement(self):
        await self.journal.begin("heating",38.5)
        await self.journal.complete("heating","acknowledged")
        previous=await self.journal.acknowledged_record()
        for observed in (28,36):
            await self.journal.begin("uncertain",28)
            await self.journal.resolve_reviewed("uncertain",observed,"admin")
            self.assertEqual(await self.journal.acknowledged_record(),previous)
            self.assertEqual(await self.new_journal().acknowledged_record(),previous)

    async def test_acknowledgement_only_replaced_by_an_actual_acknowledged_completion(self):
        await self.journal.begin("heating",38.5)
        await self.journal.complete("heating","acknowledged")
        await self.journal.begin("standby",28)
        await self.journal.complete("standby","acknowledged")
        self.assertEqual(await self.new_journal().acknowledged_record(),
                         {"operation":"standby","target":28,"source":SOURCE})

    async def test_legacy_or_reviewed_journal_does_not_invent_acknowledgement_history(self):
        for stored in (None,{"pending":None},
                       {"pending":None,"last_operation":"old","outcome":"acknowledged","source":SOURCE},
                       {"pending":None,"last_operation":"old","outcome":"reviewed_target_matches",
                        "requested_target":38.5,"observed_target":38.5,"source":SOURCE}):
            self.store.data=stored
            with self.subTest(stored=stored):
                self.assertIsNone(await self.new_journal().acknowledged_record())
        self.store.data=None
        self.journal=self.new_journal()
        await self.journal.begin("not-sent",35.5)
        await self.journal.complete("not-sent","not_sent")
        self.assertIsNone(await self.new_journal().acknowledged_record())
        await self.journal.begin("reviewed",35.5)
        await self.journal.resolve_reviewed("reviewed",35.5,"admin")
        self.assertIsNone(await self.new_journal().acknowledged_record())

    async def test_malformed_acknowledgement_blocks_read_and_new_intent(self):
        valid={"operation":"heating","target":38.5,"source":SOURCE}
        invalid=(True,[],{},valid|{"target":True},valid|{"target":float("nan")},
                 valid|{"target":28.2},valid|{"source":None},valid|{"source":REPLACEMENT[:-1]},
                 {"operation":"heating","target":38.5},valid|{"unexpected":True})
        for record in invalid:
            self.store.data={"pending":None,"last_acknowledged":record}
            journal=self.new_journal()
            with self.subTest(record=record):
                with self.assertRaises(ValueError):
                    await journal.acknowledged_record()
                with self.assertRaises(ValueError):
                    await journal.begin("new",28)
                self.assertFalse(journal.loaded)

    async def test_changed_or_legacy_source_cannot_be_marked_acknowledged(self):
        for record in ({"operation":"old","target":35.5,"source":REPLACEMENT},
                       {"operation":"old","target":35.5}):
            self.store.data={"pending":record}
            journal=self.new_journal()
            with self.subTest(record=record),self.assertRaisesRegex(ValueError,"source"):
                await journal.complete("old","acknowledged")
            self.assertTrue(await journal.pending())
            self.assertIsNone(await journal.acknowledged_record())

    async def test_restart_preserves_source_and_review(self):
        await self.journal.begin("command",35.5)
        self.assertEqual(self.store.data["pending"]["source"],SOURCE)
        restarted=self.new_journal()
        self.assertEqual((await restarted.pending_record())["source"],SOURCE)
        self.assertEqual(await restarted.resolve_reviewed("command",35.5,"admin"),"reviewed_target_matches")
        self.assertFalse(await restarted.pending())
        self.assertEqual(self.store.data["source"],SOURCE)
        self.assertEqual(self.store.data["reviewed_by"],"admin")

    async def test_replacement_source_cannot_clear_original_record(self):
        await self.journal.begin("command",35.5)
        replacement=self.new_journal(REPLACEMENT)
        with self.assertRaisesRegex(ValueError,"recovery"):
            await replacement.resolve_reviewed("command",35.5,"admin")
        self.assertTrue(await replacement.pending())
        self.assertEqual(self.store.data["pending"]["source"],SOURCE)

    async def test_legacy_record_retained_without_guessing_source(self):
        self.store.data={"pending":{"operation":"old","target":35.5}}
        self.assertTrue(await self.journal.pending())
        self.assertNotIn("source",await self.journal.pending_record())
        with self.assertRaisesRegex(ValueError,"recovery"):
            await self.journal.resolve_reviewed("old",35.5,"admin")
        self.assertTrue(await self.journal.pending())

    async def test_ambiguous_begin_requires_reload_not_cached_empty_record(self):
        self.store.failure=OSError("save response lost")
        with self.assertRaises(OSError):
            await self.journal.begin("uncertain",35.5)
        with self.assertRaisesRegex(RuntimeError,"reload"):
            await self.journal.pending()
        self.store.failure=None
        restarted=self.new_journal()
        self.assertEqual((await restarted.pending_record())["operation"],"uncertain")

    async def test_cancelled_save_also_requires_reload(self):
        self.store.failure=asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.journal.begin("interrupted",35.5)
        with self.assertRaisesRegex(RuntimeError,"reload"):
            await self.journal.pending_record()
        self.store.failure=None
        self.assertTrue(await self.new_journal().pending())

    async def test_uncertain_completion_does_not_reuse_stale_pending_cache(self):
        await self.journal.begin("command",35.5)
        self.store.failure=OSError("completion response lost")
        with self.assertRaises(OSError):
            await self.journal.complete("command","acknowledged")
        with self.assertRaisesRegex(RuntimeError,"reload"):
            await self.journal.pending_record()
        with self.assertRaisesRegex(RuntimeError,"reload"):
            await self.journal.acknowledged_record()
        self.store.failure=None
        restarted=self.new_journal()
        self.assertFalse(await restarted.pending())
        self.assertEqual(await restarted.acknowledged_record(),
                         {"operation":"command","target":35.5,"source":SOURCE})

    async def test_ambiguous_new_intent_does_not_erase_previous_acknowledgement(self):
        await self.journal.begin("heating",38.5)
        await self.journal.complete("heating","acknowledged")
        previous=await self.journal.acknowledged_record()
        self.store.failure=OSError("save response lost")
        with self.assertRaises(OSError):
            await self.journal.begin("standby",28)
        with self.assertRaisesRegex(RuntimeError,"reload"):
            await self.journal.acknowledged_record()
        self.store.failure=None
        restarted=self.new_journal()
        self.assertTrue(await restarted.pending())
        self.assertEqual(await restarted.acknowledged_record(),previous)

    async def test_source_cannot_change_within_one_instance(self):
        with self.assertRaisesRegex(ValueError,"source changed"):
            self.journal.bind_source(REPLACEMENT)
        await self.journal.begin("command",35.5)
        self.assertEqual(self.store.data["pending"]["source"],SOURCE)

    async def test_malformed_persisted_source_is_rejected(self):
        for source in (None,True,"",42,"not-a-source"):
            self.store.data={"pending":{"operation":"old","target":35.5,"source":source}}
            with self.subTest(source=source),self.assertRaises(ValueError):
                await self.new_journal().pending()


class RecoveryTests(JournalFixture,unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        class Transport:
            source_identity=SOURCE
            async def read(self):
                return Reading(35.5,26.5,40,.5,True,True,True)
        self.transport=Transport()
        self.transport.set_temperature=AsyncMock()
        self.actuator=Actuator(self.transport,self.journal,AsyncMock(return_value=True))

    async def test_inspection_and_review_block_replacement_without_writing(self):
        await self.journal.begin("command",35.5)
        self.transport.source_identity=REPLACEMENT
        self.actuator.journal=self.new_journal(REPLACEMENT)
        self.assertEqual((await self.actuator.inspect_recovery()).status,"recovery_source_changed")
        result=await self.actuator.review_recovery("command",35.5,"admin",AsyncMock(return_value=True))
        self.assertEqual(result.status,"recovery_source_changed")
        self.assertTrue(await self.actuator.journal.pending())
        self.transport.set_temperature.assert_not_awaited()

    async def test_legacy_inspection_explains_missing_source_without_clearing(self):
        self.store.data={"pending":{"operation":"legacy","target":35.5}}
        self.assertEqual((await self.actuator.inspect_recovery()).status,"recovery_source_unbound")
        result=await self.actuator.review_recovery("legacy",35.5,"admin",AsyncMock(return_value=True))
        self.assertEqual(result.status,"recovery_source_unbound")
        self.assertTrue(await self.journal.pending())
        self.transport.set_temperature.assert_not_awaited()

    async def test_current_source_review_never_rearms_or_resends(self):
        await self.journal.begin("command",35.5)
        result=await self.actuator.review_recovery("command",35.5,"admin",AsyncMock(return_value=True))
        self.assertEqual(result.status,"reviewed_target_matches")
        self.assertFalse(await self.journal.pending())
        result=await self.actuator.apply(Decision(35,"supervised_test",True))
        self.assertEqual(result.status,"fault_latched")
        self.transport.set_temperature.assert_not_awaited()

    async def test_final_transport_rejection_consumes_unsent_intent(self):
        from custom_components.hottub_manager.actuator import PreTransmissionRejected
        self.transport.set_temperature.side_effect=PreTransmissionRejected("permission revoked")
        result=await self.actuator.apply(Decision(35,"supervised_test",True))
        self.assertEqual(result.status,"pre_transmission_rejected")
        self.assertFalse(await self.journal.pending())
        self.assertEqual(self.store.data["outcome"],"not_sent")
        self.assertFalse(self.actuator.faulted)
