"""Persist separate packet and legacy switching evidence; never mix cohorts."""
from math import isfinite
from homeassistant.helpers.storage import Store
from .hysteresis_learning import LiveTransitions,summarize
from .switching_candidates import SwitchingCandidates,decode_rows as decode_candidates,export_rows,summary as candidate_summary,MAX_ROWS

def decode_rows(data):
    result={"starts":[],"stops":[],"command_starts":0,"command_stops":0}
    if isinstance(data,dict):
        for key in ("command_starts","command_stops"):
            value=data.get(key,0)
            if type(value) is int and 0<=value<=1000000:
                result[key]=value
        for key in ("starts","stops"):
            rows=data.get(key)
            if isinstance(rows,list):
                result[key]=[v for v in rows[-100:] if type(v) in (int,float) and isfinite(v) and -1<=v<=2]
    return result

class HysteresisStore:
    def __init__(self,hass,entry_id):
        self.store=Store(hass,1,f"hottub_manager.{entry_id}.hysteresis")
        self.packet_store=Store(hass,1,f"hottub_manager.{entry_id}.hysteresis.packet")
        self.live=LiveTransitions()
        self.candidate_live=SwitchingCandidates()
        self.candidate_store=Store(hass,1,f"hottub_manager.{entry_id}.switching_candidates")
        self.candidates=decode_candidates(None)
        self.legacy=decode_rows(None)
        self.packet=decode_rows(None)
        self.source="legacy_entity"

    async def load(self):
        self.candidates=decode_candidates(await self.candidate_store.async_load())
        self.legacy=decode_rows(await self.store.async_load())
        raw=await self.packet_store.async_load()
        self.packet=decode_rows(raw)
        if isinstance(raw,dict):
            self.source="packet"

    async def observe(self,observation,*,source="legacy_entity"):
        if source not in ("legacy_entity","packet") or source!=self.source:
            self.live=LiveTransitions()
        if source not in ("legacy_entity","packet"):
            return
        self.source=source
        event=self.live.push(observation)
        command=self.live.command_transition
        if event is None and command is None:
            return
        current=dict(self.packet if source=="packet" else self.legacy)
        if event is not None:
            heating,delta=event
            key="starts" if heating else "stops"
            current[key]=(current[key]+[delta])[-100:]
        current["command_starts"]=min(1000000,current["command_starts"]+int(command=="start"))
        current["command_stops"]=min(1000000,current["command_stops"]+int(command=="stop"))
        legacy=current if source=="legacy_entity" else self.legacy
        packet=current if source=="packet" else self.packet
        # Independent storage keys survive even a rollback that records
        # new legacy switching samples.
        await (self.packet_store if source=="packet" else self.store).async_save(current)
        self.legacy,self.packet=legacy,packet

    async def observe_candidate(self,packet):
        event=self.candidate_live.push(packet)
        if event is None:
            return
        heating,candidate=event
        key="starts" if heating else "stops"
        current={**self.candidates,key:(self.candidates[key]+[candidate])[-MAX_ROWS:]}
        await self.candidate_store.async_save(export_rows(current))
        self.candidates=current

    def summary(self):
        current=self.packet if self.source=="packet" else self.legacy
        return {**summarize(current["starts"],current["stops"]),**candidate_summary(self.candidates),
                "hysteresis_command_start_count":current["command_starts"],
                "hysteresis_command_stop_count":current["command_stops"],
                "hysteresis_source":self.source,
                "legacy_hysteresis_start_count":len(self.legacy["starts"]),
                "legacy_hysteresis_stop_count":len(self.legacy["stops"])}
