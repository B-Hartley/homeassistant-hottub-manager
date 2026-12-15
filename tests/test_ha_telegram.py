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

    async def test_unverified_bot_never_claims_source(self):
        for obj, key, invalid in (
            (self.bot_entry, "state", "unloaded"),
            (self.runtime, "app", None),
            (self.runtime.bot, "id", True),
            (self.bot_entry, "subentries", {}),
        ):
            with self.subTest(field=key), patch.object(obj, key, invalid):
                self.adapter.reconcile()
                self.assertEqual(self.adapter.status, "source_unavailable_or_not_allowed")
                self.assertFalse(self.callbacks)

    async def test_binding_failure_releases_claim_and_hides_credentials(self):
        with patch.object(self.module, "async_dispatcher_connect", side_effect=OSError("secret")):
            with self.assertLogs(self.module.__name__, level="WARNING") as logs:
                self.adapter.reconcile()
            self.assertNotIn("secret", str(logs.output))
            self.assertEqual(self.adapter.status, "adapter_unavailable")
        self.adapter.reconcile()
        self.adapter.reconcile()
        self.assertEqual(self.adapter.status, "listening")
        with patch.object(self.adapter, "_resolve", side_effect=OSError()):
            self.send()
        with patch.object(self.adapter.inbound, "receive", side_effect=ValueError()):
            self.send()
        self.observer.telegram_command.assert_not_awaited()
        await self.adapter.close()

    async def test_receipt_rejections_never_offer_a_menu(self):
        self.adapter.reconcile()
        for status, expected in (("duplicate", "Already processed"), ("receipt_capacity", "Planner busy"),
                                 ("unauthorized_or_stale", None)):
            self.runtime.send_message.reset_mock()
            self.observer.telegram_command.return_value = (Outcome(status, "pause", 1), "Saved")
            self.send(message_thread_id=3)
            await self.drain()
            if expected is None:
                self.runtime.send_message.assert_not_awaited()
                continue
            reply = self.runtime.send_message.await_args.kwargs
            self.assertIn(expected, reply["message"])
            self.assertEqual(reply["message_thread_id"], 3)
            self.assertNotIn("inline_keyboard", reply)
        self.observer.async_request_refresh.assert_not_awaited()
        await self.adapter.close()

    async def test_reply_failure_removes_menu_without_replaying_mutation(self):
        self.adapter.reconcile()
        self.runtime.send_message.side_effect = OSError("secret")
        self.observer.async_request_refresh.side_effect = RuntimeError()
        with self.assertLogs(self.module.__name__, level="WARNING") as logs:
            self.send()
            await self.drain()
        self.assertNotIn("secret", str(logs.output))
        self.assertFalse(self.adapter.inbound.menus)
        self.observer.telegram_command.assert_awaited_once()
        self.observer.async_request_refresh.assert_awaited_once()
        await self.adapter.close()

    async def test_menu_acknowledgement_failure_does_not_replay(self):
        self.adapter.reconcile()
        self.send()
        await self.drain()
        keyboard = self.runtime.send_message.await_args.kwargs["inline_keyboard"]
        data = {
            "chat_id": -20, "user_id": 7, "id": "cb1", "data": keyboard[0][0][1],
            "message": {"from": {"id": 10, "is_bot": True}, "chat": {"id": -20}, "date": NOW},
        }
        self.runtime.answer_callback_query.side_effect = OSError()
        for _ in range(2):
            self.callbacks["signal:10"]("telegram_callback", data)
            await self.drain()
        self.runtime.answer_callback_query.assert_awaited_once()
        self.assertEqual(self.observer.telegram_command.await_count, 2)
        self.assertEqual(self.runtime.send_message.await_count, 2)
        await self.adapter.close()
