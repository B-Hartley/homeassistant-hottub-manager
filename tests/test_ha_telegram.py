"""Actual HA adapter lifecycle/dispatch with isolated bot and HA boundaries."""
import asyncio
import importlib
import sys
import unittest
from datetime import datetime,timezone
from types import ModuleType,SimpleNamespace
from unittest.mock import AsyncMock,Mock,patch
from custom_components.hottub_manager.telegram_dispatch import Outcome

NOW=1796904000
class HAAdapterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.callbacks={}
        self.removals=0
        def connect(hass,signal,listener):
            self.callbacks[signal]=listener
            def remove():
                self.removals+=1
                self.callbacks.pop(signal,None)
            return remove
        modules={name:ModuleType(name) for name in (
            "homeassistant.core","homeassistant.config_entries","homeassistant.helpers",
            "homeassistant.helpers.entity_registry","homeassistant.helpers.dispatcher",
            "homeassistant.components.telegram_bot.helpers")}
        modules["homeassistant.core"].callback=lambda f:f
        modules["homeassistant.config_entries"].ConfigEntryState=SimpleNamespace(LOADED="loaded")
        modules["homeassistant.helpers.entity_registry"].async_get=lambda hass:hass.registry
        modules["homeassistant.helpers"].entity_registry=modules["homeassistant.helpers.entity_registry"]
        modules["homeassistant.helpers.dispatcher"].async_dispatcher_connect=connect
        modules["homeassistant.components.telegram_bot.helpers"].signal=lambda bot:"signal:"+str(bot.id)
        name="custom_components.hottub_manager.ha_telegram"
        with patch.dict(sys.modules,modules):
            previous=sys.modules.pop(name,None)
            try:
                self.module=importlib.import_module(name)
            finally:
                sys.modules.pop(name,None)
                if previous is not None:
                    sys.modules[name]=previous
        self.modules=patch.dict(sys.modules,modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        self.runtime=SimpleNamespace(app=object(),bot=SimpleNamespace(id=10),send_message=AsyncMock(),
                                     answer_callback_query=AsyncMock())
        self.bot_entry=SimpleNamespace(entry_id="bot_entry",domain="telegram_bot",state="loaded",
            runtime_data=self.runtime,subentries={"a":SimpleNamespace(data={"chat_id":-20})})
        self.registry_entry=SimpleNamespace(platform="telegram_bot",config_entry_id="bot_entry")
        self.hass=SimpleNamespace(data={},registry=SimpleNamespace(async_get=lambda entity:self.registry_entry),
            config_entries=SimpleNamespace(async_get_entry=lambda ident:self.bot_entry),
            async_create_task=asyncio.create_task)
        self.entry=SimpleNamespace(options={"telegram_planner_enabled":True,"telegram_source":"event.bot",
            "telegram_allowed_pairs":"-20:7"},data={"finish_threshold":35.5})
        self.observer=SimpleNamespace(telegram_command=AsyncMock(return_value=(Outcome("accepted","pause",1),"Saved")),
                                     async_request_refresh=AsyncMock())
        self.adapter=self.make()
    def make(self):
        return self.module.TelegramPlanner(self.hass,self.entry,self.observer,
            now=lambda:datetime.fromtimestamp(NOW,timezone.utc))
    async def drain(self):
        await asyncio.gather(*tuple(self.adapter.tasks))
    def send(self,**kw):
        data={"chat_id":-20,"user_id":7,"command":"/htm_pause","args":[],"id":12,"date":NOW,**kw}
        self.callbacks["signal:10"]("telegram_command",data)
    async def test_disabled_and_wrong_source_do_not_subscribe(self):
        self.entry.options["telegram_planner_enabled"]=False
        disabled=self.make()
        disabled.reconcile()
        self.assertEqual(disabled.status,"disabled")
        self.assertFalse(self.callbacks)
        self.registry_entry.platform="template"
        self.entry.options["telegram_planner_enabled"]=True
        self.adapter.reconcile()
        self.assertFalse(self.callbacks)
        self.assertNotEqual(self.adapter.status,"listening")
    async def test_pinned_dispatch_and_reply_only_after_durable_outcome(self):
        self.adapter.reconcile()
        self.assertEqual(self.adapter.status,"listening")
        self.send(user_id=8)
        self.send(command="/tub")
        self.send(date=NOW-121)
        self.send()
        await self.drain()
        self.observer.telegram_command.assert_awaited_once()
        event,allowed,current=self.observer.telegram_command.await_args.args
        self.assertEqual((event.message,event.bot,event.chat),("/tub_sched_off","bot_entry",-20))
        self.assertIn(("bot_entry",-20,7),allowed)
        self.assertTrue(current())
        reply=self.runtime.send_message.await_args.kwargs
        self.assertEqual((reply["message"],reply["chat_id"],reply["parse_mode"]),("Saved",-20,"plain_text"))
        self.assertTrue(reply["inline_keyboard"])
        self.observer.async_request_refresh.assert_awaited_once()
        await self.adapter.close()
        self.assertFalse(current())
        self.assertFalse(self.callbacks)
    async def test_one_manager_per_bot_and_rebind_same_identity_only(self):
        self.adapter.reconcile()
        other=self.make()
        other.reconcile()
        self.assertEqual(other.status,"bot_already_claimed")
        old=self.adapter.binding
        replacement=SimpleNamespace(app=object(),bot=SimpleNamespace(id=10),
            send_message=AsyncMock(),answer_callback_query=AsyncMock())
        self.bot_entry.runtime_data=replacement
        self.assertFalse(self.adapter._current(old))
        self.adapter.reconcile()
        self.assertEqual(self.adapter.status,"listening")
        self.assertIs(self.adapter.binding[1],replacement)
        self.bot_entry.runtime_data.bot=SimpleNamespace(id=11)
        self.adapter.reconcile()
        self.assertFalse(self.callbacks)
        self.assertNotEqual(self.adapter.status,"listening")
        await other.close()
        await self.adapter.close()
    async def test_close_during_save_suppresses_reply_and_drains(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        async def save(*args):
            entered.set()
            await release.wait()
            return Outcome("accepted","pause",1),"Saved"
        self.observer.telegram_command.side_effect=save
        self.adapter.reconcile()
        self.send()
        await entered.wait()
        close=asyncio.create_task(self.adapter.close())
        await asyncio.sleep(0)
        self.assertTrue(self.adapter.closed)
        self.assertFalse(close.done())
        release.set()
        await close
        self.runtime.send_message.assert_not_awaited()
        self.observer.async_request_refresh.assert_not_awaited()

    async def test_observer_retirement_revokes_bot_before_adapter_cleanup(self):
        self.adapter.reconcile()
        self.observer.closed=True
        self.send()
        await self.drain()
        self.observer.telegram_command.assert_not_awaited()
        self.runtime.send_message.assert_not_awaited()
        await self.adapter.close()
    async def test_uncertain_save_never_claims_success_or_retries(self):
        self.adapter.reconcile()
        self.observer.telegram_command.side_effect=OSError("ambiguous")
        self.send()
        await self.drain()
        self.observer.telegram_command.assert_awaited_once()
        reply=self.runtime.send_message.await_args.kwargs
        self.assertIn("Request not confirmed",reply["message"])
        self.assertNotIn("inline_keyboard",reply)
        self.observer.async_request_refresh.assert_not_awaited()
        await self.adapter.close()
