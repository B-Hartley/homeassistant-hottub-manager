import unittest
from datetime import datetime,timedelta,timezone
from custom_components.hottub_manager.advisory import forecast
from custom_components.hottub_manager.schedule import Occurrence
from custom_components.hottub_manager.thermal import ThermalModel
from custom_components.hottub_manager.thermostat_model import Hysteresis,simulate
from custom_components.hottub_manager.shadow_control import shadow
from custom_components.hottub_manager.grid_inputs import GridInputs
from custom_components.hottub_manager.event_inputs import Feed
from custom_components.hottub_manager.tariff_windows import Event

class ThermostatForecastTests(unittest.TestCase):
    def test_forecast_exposes_simulated_setpoints(self):
        now=datetime(2026,12,8,17,0,tzinfo=timezone.utc)
        model=ThermalModel(.01,3,3)
        band=Hysteresis(.5,-.5)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        r=forecast(model,37.5,8,now,[session],"Europe/London",.07,.35,heating=False,band=band)
        self.assertEqual(r["status"],"advisory")
        self.assertEqual(r["method"],"thermostat")
        self.assertEqual(r["target"],r["timeline"][0]["setpoint"])
        water=37.5
        heating=False
        cost=0
        for row in r["timeline"]:
            a=datetime.fromisoformat(row["start"])
            b=datetime.fromisoformat(row["end"])
            water,heating,minutes=simulate(model,water,8,row["setpoint"],heating,(b-a).total_seconds()/60,band)
            self.assertAlmostEqual(water,row["temperature"],delta=.006)
            self.assertAlmostEqual(minutes,row["heating_minutes"],delta=.006)
            cost+=minutes/60*3*row["price"]
        self.assertAlmostEqual(cost,r["cost"],delta=.000051)

    def test_active_deadband_shortfall_is_not_hidden_by_other_setpoints(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        model=ThermalModel(.01,3,3)
        band=Hysteresis(1,-.5)
        session=Occurrence("active",now-timedelta(minutes=5),now+timedelta(hours=1),38.5)
        r=forecast(model,38.2,8,now,[session],"Europe/London",.1,.4,
                   heating=False,band=band)
        # An unconstrained target program previously claimed success by
        # raising to39 C, which the active shadow policy never requests.
        water,_,_=simulate(model,38.2,8,38.5,False,60,band)
        self.assertLess(water,38)
        self.assertEqual(r["status"],"active_session")
        self.assertEqual(r["target"],38.5)
        self.assertEqual(r["maintenance_forecast"],"infeasible")
        self.assertEqual(r["method"],"thermostat")
        self.assertIsNone(r["cost"])

    def test_active_forecast_replays_the_same_targets_as_shadow(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        model=ThermalModel(.01,3,3)
        band=Hysteresis(1,-.5)
        session=Occurrence("active",now-timedelta(minutes=5),now+timedelta(minutes=30),38.5)
        r=forecast(model,38.5,8,now,[session],"Europe/London",.1,.4,
                   heating=False,band=band)
        self.assertEqual(r["maintenance_forecast"],"modeled")
        water=38.5
        heating=False
        cost=0
        for row in r["timeline"]:
            a=datetime.fromisoformat(row["start"])
            b=datetime.fromisoformat(row["end"])
            suggestion=shadow(a,physical={"spa_status":"fresh_high_range",
                "spa_target_agreement":"match","spa_physical_target":38.5},
                grid=GridInputs(.1,.4,"clear","clear"),feed=Feed(status="fresh"),
                event_down=False,paused=False,active_target=38.5,advice=r,
                water=water,session_target=38.5,use_blocks=True)
            self.assertEqual(row["setpoint"],suggestion.target)
            water,heating,minutes=simulate(model,water,8,suggestion.target,
                                           heating,(b-a).total_seconds()/60,band)
            self.assertAlmostEqual(water,row["temperature"],delta=.006)
            cost+=minutes/60*model.power*row["price"]
        self.assertAlmostEqual(cost,r["cost"],delta=.000051)

    def test_power_down_overrides_fixed_active_target(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("active",now-timedelta(minutes=5),now+timedelta(minutes=30),38.5)
        event=Event(now,now+timedelta(minutes=15),"down",True)
        r=forecast(ThermalModel(.01,3,3),38.5,8,now,[session],
                   "Europe/London",.1,.4,[event],heating=False,band=Hysteresis(1,-.5))
        self.assertEqual([row["setpoint"] for row in r["timeline"]],[28,38.5])
        self.assertEqual(r["timeline"][0]["heating_minutes"],0)

    def test_ordinary_preheat_uses_only_booked_target_or_standby(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        r=forecast(ThermalModel(.01,3,3),37.5,8,now,[session],
                   "Europe/London",.1,.4,heating=False,band=Hysteresis(.5,-.5))
        self.assertEqual(r["status"],"advisory")
        targets=[row["setpoint"] for row in r["timeline"]]
        self.assertIn(38.5,targets)
        self.assertTrue(all(t in (28,38.5) for t in targets))
        start=targets.index(38.5)
        self.assertTrue(all(t==38.5 for t in targets[start:]))

    def test_sustained_target_does_not_hide_infeasible_arrival(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        r=forecast(ThermalModel(.01,3,3),36.5,8,now,[session],
                   "Europe/London",.1,.4,heating=False,band=Hysteresis(.5,-.5))
        self.assertEqual(r["status"],"infeasible")
        self.assertIsNone(r["cost"])

    def test_started_commitment_is_included_in_reforecast(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        key=("a",session.start.timestamp(),38.5,session.start.timestamp(),
             .4,(),"session_target","thermostat")
        commitment=(key,now.timestamp()-30,38.5,True)
        r=forecast(ThermalModel(.01,3,3),37.5,8,now,[session],
                   "Europe/London",.1,.4,heating=False,band=Hysteresis(.5,-.5),
                   committed=commitment)
        self.assertEqual(r["status"],"advisory")
        self.assertTrue(all(row["setpoint"]==38.5 for row in r["timeline"]))

    def test_changed_tariff_does_not_constrain_new_forecast(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        key=("a",session.start.timestamp(),38.5,session.start.timestamp(),
             .35,(),"session_target","thermostat")
        commitment=(key,now.timestamp()-30,38.5,True)
        args=(ThermalModel(.01,3,3),37.5,8,now,[session],"Europe/London",.1,.4)
        kwargs={"heating":False,"band":Hysteresis(.5,-.5)}
        self.assertEqual(forecast(*args,**kwargs,committed=commitment),
                         forecast(*args,**kwargs))

    def test_new_power_down_invalidates_existing_commitment(self):
        now=datetime(2026,1,1,18,tzinfo=timezone.utc)
        session=Occurrence("a",now+timedelta(hours=1),now+timedelta(hours=1.5),38.5)
        key=("a",session.start.timestamp(),38.5,session.start.timestamp(),
             .4,(),"session_target","thermostat")
        commitment=(key,now.timestamp()-30,38.5,True)
        event=Event(now+timedelta(minutes=30),now+timedelta(minutes=45),"down",True)
        args=(ThermalModel(.01,3,3),37.5,8,now,[session],"Europe/London",.1,.4,[event])
        kwargs={"heating":False,"band":Hysteresis(.5,-.5)}
        self.assertEqual(forecast(*args,**kwargs,committed=commitment),
                         forecast(*args,**kwargs))
