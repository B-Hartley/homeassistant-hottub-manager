"""Protocol normalization, strict scope and single-use fresh menus."""
import unittest
from datetime import datetime,timezone
from custom_components.hottub_manager.telegram_adapter import Inbound,normalize_options,command_text
from custom_components.hottub_manager.telegram_dispatch import Event,dispatch
from custom_components.hottub_manager.session_state import State

NOW=1796904000
class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.adapter=Inbound("bot",10,{(-20,7),(-21,8)})
    def command(self,**changes):
        return {"chat_id":-20,"user_id":7,"id":12,"date":NOW,"command":"/htm",
                "args":[],**changes}
    def callback(self,**changes):
        event=Event("bot",-20,7,"msg:-20:12",NOW,"/tub")
        nonce,keyboard=self.adapter.menu("status",event,NOW)
        return {"chat_id":-20,"user_id":7,"id":"cb1","data":keyboard[1][0][1],
                "message":{"from":{"id":10,"is_bot":True},"chat":{"id":-20},"date":NOW},**changes}

    def test_options_reject_broad_or_invalid_identity(self):
        self.assertEqual(normalize_options({}),(False,None,frozenset()))
        self.assertEqual(normalize_options({"telegram_planner_enabled":True,"telegram_source":"event.bot",
            "telegram_allowed_pairs":"-20:7\n-21:8"})[2],{(-20,7),(-21,8)})
        for bad in ("-20:*","0:7","-20:0","-20:7\n-20:7","-20:7:9","hello"):
            with self.assertRaises(ValueError):
                normalize_options({"telegram_allowed_pairs":bad})
        with self.assertRaises(ValueError):
            normalize_options({"telegram_planner_enabled":True})
        with self.assertRaises(ValueError):
            normalize_options({"telegram_source":"sensor.bot"})

    def test_only_explicit_namespace_and_bounded_arguments(self):
        self.assertEqual(command_text("/htm_now",["38.5"]),"/tub_temp_38.5")
        self.assertEqual(command_text("/htm_ready",["38.5","19:00"]),"set hot tub to 38.5 c at 19:00")
        for cmd,args in (("/tub",[]),("/chlorine_added",[]),("/htm",["extra"]),
                         ("/htm_now",["34"]),("/htm_ready",["38.5","19:00","x"]),
                         ("/htm_now",["nan"]),("/htm@otherbot",[])):
            self.assertIsNone(command_text(cmd,args))
        self.assertIsNone(self.adapter.receive("telegram_text",self.command(),NOW))

    def test_fresh_message_and_chat_scoped_identity(self):
        event,callback,thread=self.adapter.receive("telegram_command",self.command(message_thread_id=4),NOW)
        self.assertEqual((event.update_id,event.message,callback,thread),("msg:-20:12","/tub",None,4))
        other=self.adapter.receive("telegram_command",self.command(chat_id=-21,user_id=8),NOW)[0]
        self.assertNotEqual(other.update_id,event.update_id)
        for changes in ({"chat_id":-21},{"user_id":8},{"date":NOW-121},{"date":NOW+1},
                        {"id":True},{"message_thread_id":True},{"date":"unknown"}):
            self.assertIsNone(self.adapter.receive("telegram_command",self.command(**changes),NOW))

    def test_menu_nonce_one_choice_and_receipt(self):
        callback=self.callback()
        event,callback_id,thread=self.adapter.receive("telegram_callback",callback,NOW+20)
        self.assertEqual((event.message,event.timestamp,callback_id,thread),("/tub_sched_off",NOW,"cb1",None))
        self.assertIsNone(self.adapter.receive("telegram_callback",{**callback,"id":"cb2"},NOW+21))
        state,outcome=dispatch(State(),(),event,self.adapter.allowed,
                               datetime.fromtimestamp(NOW+20,timezone.utc),"UTC")
        self.assertTrue(state.paused)
        self.assertEqual(outcome.status,"accepted")
        self.assertEqual(len(state.telegram_receipts),1)

    def test_foreign_and_stale_menu_cannot_mutate_or_consume(self):
        for change in ({"chat_id":-21,"user_id":8},{"user_id":8},
                       {"message":{"from":{"id":11,"is_bot":True},"chat":{"id":-20},"date":NOW}},
                       {"message":{"from":{"id":10,"is_bot":False},"chat":{"id":-20},"date":NOW}},
                       {"message":{"from":{"id":10,"is_bot":True},"chat":{"id":-21},"date":NOW}},
                       {"message":{"from":{"id":10,"is_bot":True},"chat":{"id":-20},"date":NOW-10}},
                       {"message":{"from":{"id":10,"is_bot":True},"chat":{"id":-20},"date":NOW,"message_thread_id":1}}):
            original=self.callback()
            self.assertIsNone(self.adapter.receive("telegram_callback",{**original,**change},NOW+1))
            self.assertIsNotNone(self.adapter.receive("telegram_callback",original,NOW+2))
        old=self.callback()
        self.assertIsNone(self.adapter.receive("telegram_callback",old,NOW+121))
        self.assertIsNone(self.adapter.receive("telegram_callback",old,NOW-1))
        self.adapter.clear()
        self.assertIsNone(self.adapter.receive("telegram_callback",old,NOW+1))

    def test_old_legacy_callback_and_flood_not_accepted(self):
        self.assertIsNone(self.adapter.receive("telegram_callback",self.callback(data="/tub_sched_off"),NOW))
        e=Event("bot",-20,7,"msg:-20:12",NOW,"/tub")
        self.adapter.clear()
        for _ in range(32):
            self.assertIsNotNone(self.adapter.menu("status",e,NOW)[0])
        self.assertEqual(self.adapter.menu("status",e,NOW),(None,None))
        self.assertIsNotNone(self.adapter.menu("status",e,NOW+121)[0])

    def test_malformed_payloads_and_scoped_menu_choices(self):
        with self.assertRaises(ValueError):
            normalize_options({"telegram_planner_enabled": "true"})
        self.assertEqual(normalize_options({"telegram_allowed_pairs": "  "}), normalize_options({}))
        for invalid in (None, self.callback(data=123)):
            self.assertIsNone(self.adapter.receive("telegram_callback", invalid, NOW))
        event = Event("bot", -20, 7, "msg:-20:12", NOW, "/tub")
        for action, first in (("time_menu", "08:00"), ("temperature_menu", "39°C")):
            _, rows = self.adapter.menu(action, event, NOW, minimum=39)
            self.assertEqual(rows[0][0][0], first)
