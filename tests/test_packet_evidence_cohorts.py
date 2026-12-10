"""Migration and source continuity tests with isolated HA storage."""
import importlib
import sys
import unittest
from copy import deepcopy
from types import ModuleType,SimpleNamespace
from unittest.mock import patch
from custom_components.hottub_manager.model_validation import Reading
from custom_components.hottub_manager.hysteresis_learning import Observation

class MemoryStore:
    def __init__(self,hass,version,key):
        self.hass,self.key=hass,key
    async def async_load(self):
        return deepcopy(self.hass.data.get(self.key))
    async def async_save(self,data):
        self.hass.data[self.key]=deepcopy(data)

def store_class(name,klass):
    module_name="custom_components.hottub_manager."+name
    storage=ModuleType("homeassistant.helpers.storage")
    storage.Store=MemoryStore
    with patch.dict(sys.modules,{storage.__name__:storage}):
        previous=sys.modules.pop(module_name,None)
        try:
            return getattr(importlib.import_module(module_name),klass)
        finally:
            sys.modules.pop(module_name,None)
            if previous is not None:
                sys.modules[module_name]=previous

class CohortTests(unittest.IsolatedAsyncioTestCase):
    async def test_validation_migrates_legacy_and_persists_packet_separately(self):
        key="hottub_manager.manager.validation"
        old={"cooling":[.1]*20,"heating":[.3]*10}
        hass=SimpleNamespace(data={key:deepcopy(old)})
        cls=store_class("validation_store","ValidationStore")
        store=cls(hass,"manager")
        await store.load()
        self.assertEqual(store.summary()["validation_heating_count"],10)
        self.assertEqual(store.summary()["validation_source"],"legacy_entity")
        for t in range(0,1801,30):
            await store.observe(Reading(t,36,10,False),.01,3,source="packet")
        result=store.summary()
        self.assertEqual(result["validation_source"],"packet")
        self.assertEqual(result["validation_cooling_count"],1)
        self.assertEqual(result["validation_heating_count"],0)
        self.assertEqual(result["legacy_validation_heating_count"],10)
        self.assertEqual(hass.data[key]["heating"],old["heating"])
        self.assertEqual(hass.data[key]["cooling"],old["cooling"])
        self.assertEqual(hass.data[key+".packet"]["heating"],[])
        self.assertEqual(len(hass.data[key+".packet"]["cooling"]),1)
        reloaded=cls(hass,"manager")
        await reloaded.load()
        self.assertEqual(reloaded.summary(),result)

    async def test_validation_source_switch_does_not_join_partial_windows(self):
        cls=store_class("validation_store","ValidationStore")
        store=cls(SimpleNamespace(data={}),"manager")
        for t in range(0,1771,30):
            await store.observe(Reading(t,36,10,False),.01,3,source="legacy_entity")
        await store.observe(Reading(1800,36,10,False),.01,3,source="packet")
        self.assertEqual(store.summary()["validation_cooling_count"],0)
        self.assertEqual(store.summary()["legacy_validation_cooling_count"],0)
        await store.observe(None,source="unavailable")
        self.assertIsNone(store.packet.start)

    async def test_switching_cohorts_preserve_offsets_and_command_counts(self):
        key="hottub_manager.manager.hysteresis"
        old={"starts":[.5]*3,"stops":[-.5]*3,"command_starts":7,"command_stops":7}
        hass=SimpleNamespace(data={key:deepcopy(old)})
        cls=store_class("hysteresis_store","HysteresisStore")
        store=cls(hass,"manager")
        await store.load()
        self.assertEqual(store.summary()["hysteresis_status"],"provisional")
        for t in range(0,301,30):
            await store.observe(Observation(t,37.5,38.5,t==300),source="packet")
        result=store.summary()
        self.assertEqual(result["hysteresis_source"],"packet")
        self.assertEqual(result["hysteresis_start_count"],1)
        self.assertEqual(result["hysteresis_stop_count"],0)
        self.assertEqual(result["hysteresis_status"],"insufficient_evidence")
        self.assertEqual(result["legacy_hysteresis_stop_count"],3)
        for k,v in old.items():
            self.assertEqual(hass.data[key][k],v)
        self.assertEqual(hass.data[key+".packet"]["starts"],[1.0])
        reloaded=cls(hass,"manager")
        await reloaded.load()
        self.assertEqual(reloaded.summary(),result)

    async def test_switching_source_change_cannot_manufacture_transition(self):
        cls=store_class("hysteresis_store","HysteresisStore")
        store=cls(SimpleNamespace(data={}),"manager")
        for t in range(0,301,30):
            await store.observe(Observation(t,37.5,38.5,False),source="legacy_entity")
        await store.observe(Observation(330,37.5,38.5,True),source="packet")
        self.assertEqual(store.summary()["hysteresis_start_count"],0)
        self.assertEqual(store.summary()["legacy_hysteresis_start_count"],0)
