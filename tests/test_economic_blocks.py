import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.economic_blocks import EconomicBlocks
from custom_components.hottub_manager.tariff_windows import Event

class ObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.b=EconomicBlocks()
        self.now=datetime(2026,1,1,tzinfo=timezone.utc)
        self.deadline=self.now+timedelta(hours=1)

    def at(self,minutes):
        return self.now+timedelta(minutes=minutes)

    def tick(self,seconds=0,minutes=15,*,water=36,target=38.5,price=.1,
             next_price=None,endpoint=38.6,events=(),eligible=True,
             allowed=True,method="ideal_duty",setpoint=None,booking="booking"):
        now=self.now+timedelta(seconds=seconds)
        boundary=self.at((seconds//900+1)*15)
        end=min(boundary,self.deadline)
        rows=[]
        a=now
        while a<self.deadline:
            b=min(end,self.deadline)
            index=len(rows)
            rows.append({"start":a.isoformat(),"end":b.isoformat(),
                         "allowed":allowed if index==0 else not any(e.confirmed and e.kind=="down" and e.start<=a<e.end for e in events),
                         "price":price if next_price is None or a<self.at(30) else next_price,
                         "heating_minutes":minutes if index==0 else 0,
                         "temperature":endpoint,"setpoint":setpoint})
            a=b
            end+=timedelta(minutes=15)
        advice={"status":"advisory","method":method,"target":setpoint,"timeline":rows}
        return self.b.update(now,advice,water,booking,target,eligible=eligible,
                             session_start=self.deadline,events=events)

    def test_booked_target_not_incremental_setpoint(self):
        self.assertEqual(self.tick(water=38.7,target=38.5),38.5)
        self.assertEqual(self.b.reason,"session_target")
        self.assertEqual(self.b.deadline,self.deadline.timestamp())
        self.assertEqual(self.tick(30,0,water=39),38.5)
        for seconds in range(60,901,30):
            self.assertEqual(self.tick(seconds,0,water=38.5),38.5)

    def test_pending_start_does_not_move_with_replanning(self):
        self.assertIsNone(self.tick(minutes=14))
        self.assertIsNone(self.tick(30,0))
        self.assertEqual(self.tick(60,0),38.5)

    def test_pending_start_advances_if_new_forecast_requires_immediate_heat(self):
        self.assertIsNone(self.tick(minutes=13))
        self.assertEqual(self.tick(30,14.5,water=35.5),38.5)
        self.assertEqual(self.b.block[1],self.now.timestamp()+30)
        self.assertEqual(self.tick(60,0),38.5)

    def test_pending_start_advances_but_cannot_be_postponed_again(self):
        self.assertIsNone(self.tick(minutes=12))
        self.assertIsNone(self.tick(30,13.5))
        self.assertEqual(self.b.block[1],self.now.timestamp()+90)
        self.assertIsNone(self.tick(60,0))
        self.assertEqual(self.tick(90,0),38.5)

    def test_earlier_storage_start_uses_revised_objective(self):
        self.assertIsNone(self.tick(minutes=12,next_price=.35,endpoint=38.6))
        self.assertEqual(self.tick(30,14.5,next_price=.35,endpoint=39.6),40)
        self.assertEqual(self.tick(60,0,next_price=.35,endpoint=38.5),40)

    def test_pending_start_advance_cannot_bypass_safety(self):
        self.assertIsNone(self.tick(minutes=12))
        self.assertIsNone(self.tick(30,14.5,eligible=False))
        self.assertIsNone(self.b.block)
        self.assertIsNone(self.tick(60,0))

    def test_storage_target_is_an_objective_at_cheaper_window_end(self):
        self.assertEqual(self.tick(next_price=.35,endpoint=39.1),39.5)
        self.assertEqual(self.b.reason,"stored_heat")
        self.assertEqual(self.b.deadline,self.at(30).timestamp())
        self.assertEqual(self.tick(30,0,next_price=.35,endpoint=37.9),39.5)

    def test_power_down_preparation_uses_start_temperature(self):
        down=Event(self.at(30),self.at(45),"down",True)
        self.assertEqual(self.tick(events=(down,),endpoint=39.2),39.5)
        self.assertEqual(self.b.reason,"power_down_preparation")
        self.assertEqual(self.b.deadline,down.start.timestamp())
        self.assertEqual(self.tick(30,0,events=(down,),endpoint=38.4),39.5)
        self.assertIsNone(self.tick(1800,0,events=(down,),allowed=False))

    def test_new_power_down_changes_objective(self):
        self.assertEqual(self.tick(),38.5)
        down=Event(self.at(30),self.at(45),"down",True)
        self.assertEqual(self.tick(30,14.5,events=(down,),endpoint=39.2),39.5)

    def test_power_down_extension_invalidates_old_objective(self):
        down=Event(self.at(30),self.at(45),"down",True)
        self.assertEqual(self.tick(events=(down,),endpoint=39.2),39.5)
        extended=Event(self.at(30),self.at(60),"down",True)
        self.assertEqual(self.tick(30,14.5,events=(extended,),endpoint=39.6),40)

    def test_unconfirmed_event_does_not_change_objective(self):
        down=Event(self.at(30),self.at(45),"down",False)
        self.assertEqual(self.tick(events=(down,),endpoint=39.2),38.5)
        self.assertEqual(self.b.reason,"session_target")

    def test_active_power_down_cannot_recommend_heat(self):
        down=Event(self.at(0),self.at(15),"down",True)
        self.assertIsNone(self.tick(events=(down,)))
        self.assertIsNone(self.b.block)

    def test_invalid_storage_temperature_clears_intent(self):
        self.assertIsNone(self.tick(next_price=.35,endpoint=None))
        self.assertIsNone(self.b.block)

    def test_safety_and_communication_gap_clear_commitment(self):
        self.assertEqual(self.tick(),38.5)
        self.assertIsNone(self.tick(30,14.5,eligible=False))
        self.assertIsNone(self.tick(60,0))
        self.assertEqual(self.tick(90,13.5),38.5)
        self.assertIsNone(self.tick(210,0))

    def test_tariff_or_booking_changes_clear_old_commitment(self):
        self.assertEqual(self.tick(),38.5)
        self.assertIsNone(self.tick(30,0,price=.3))
        self.assertEqual(self.tick(60,14,price=.3),38.5)
        self.assertIsNone(self.tick(90,0,price=.3,booking="other"))

    def test_thermostat_forecast_is_not_a_fractional_target_command(self):
        self.assertEqual(self.tick(method="thermostat",setpoint=39.5),38.5)
        self.assertEqual(self.tick(30,0,method="thermostat",setpoint=28),38.5)
        self.assertIsNone(self.tick(60,0,method="thermostat",setpoint=38.3))

    def test_objective_method_change_invalidates_old_commitment(self):
        self.assertEqual(self.tick(method="thermostat",setpoint=39),38.5)
        self.assertIsNone(self.tick(30,0))

    def test_no_heat_or_unknown_eligibility(self):
        self.assertIsNone(self.tick(minutes=0))
        self.assertIsNone(self.tick(30,14.5,eligible=None))
