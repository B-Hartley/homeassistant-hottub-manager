"""Optional HA adapter using the selected Telegram Bot's internal dispatcher.

No generic HA event listener or public service can construct an inbound
Telegram identity. The existing Telegram integration remains responsible for
receiving/authenticating updates. No legacy command namespace is registered.
"""
import asyncio
from datetime import datetime,timezone
import logging
from homeassistant.core import callback
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from .telegram_adapter import Inbound,normalize_options
from .source_config import runtime_options,source_config

_LOGGER=logging.getLogger(__name__)
CLAIMS="hottub_manager.telegram_owners"
MAX_TASKS=8

class TelegramPlanner:
    def __init__(self,hass,entry,observer,*,now=None):
        self.hass,self.entry,self.observer=hass,entry,observer
        self.now=now or (lambda:datetime.now(timezone.utc))
        self.options=runtime_options(entry.options)
        self.enabled,self.entity,self.allowed=normalize_options(entry.options)
        self.binding=None
        self.source_identity=None
        self.remove=None
        self.inbound=None
        self.closed=False
        self.tasks=set()
        self.lock=asyncio.Lock()
        self.status="waiting_for_bot" if self.enabled else "disabled"

    def _resolve(self):
        if (self.closed or getattr(self.observer,"closed",False) or not self.enabled
                or runtime_options(self.entry.options)!=self.options):
            return None
        selected=er.async_get(self.hass).async_get(self.entity)
        if selected is None or selected.platform!="telegram_bot":
            return None
        entry=self.hass.config_entries.async_get_entry(selected.config_entry_id)
        if entry is None or entry.domain!="telegram_bot" or entry.state!=ConfigEntryState.LOADED:
            return None
        runtime=getattr(entry,"runtime_data",None)
        bot=getattr(runtime,"bot",None)
        if getattr(runtime,"app",None) is None or bot is None:
            return None
        bot_id=bot.id
        if type(bot_id) is not int or bot_id<=0:
            return None
        identity=(entry.entry_id,bot_id)
        if self.source_identity is not None and identity!=self.source_identity:
            return None
        chats={sub.data.get("chat_id") for sub in entry.subentries.values()}
        if not all(chat in chats for chat,_ in self.allowed):
            return None
        return entry,runtime,bot_id

    def _current(self,binding):
        try:
            current=self._resolve()
            return (binding is not None and current is not None
                    and current[0] is binding[0] and current[1] is binding[1]
                    and current[2]==binding[2]
                    and self.binding is binding
                    and self.hass.data.get(CLAIMS,{}).get(binding[2]) is self)
        except Exception:
            return False

    @callback
    def _detach(self):
        if self.remove is not None:
            self.remove()
            self.remove=None
        if self.binding is not None:
            owners=self.hass.data.get(CLAIMS,{})
            if owners.get(self.binding[2]) is self:
                owners.pop(self.binding[2],None)
        if self.inbound is not None:
            self.inbound.clear()
        self.binding=self.inbound=None

    @callback
    def reconcile(self):
        if not self.enabled or self.closed:
            return
        if self._current(self.binding):
            return
        self._detach()
        try:
            binding=self._resolve()
            if binding is None:
                self.status="source_unavailable_or_not_allowed"
                return
            owners=self.hass.data.setdefault(CLAIMS,{})
            if binding[2] in owners and owners[binding[2]] is not self:
                self.status="bot_already_claimed"
                return
            from homeassistant.components.telegram_bot.helpers import signal
            self.source_identity=(binding[0].entry_id,binding[2])
            self.binding=binding
            self.inbound=Inbound(binding[0].entry_id,binding[2],self.allowed)
            owners[binding[2]]=self
            self.remove=async_dispatcher_connect(self.hass,signal(binding[1].bot),self._on_event)
            self.status="listening"
        except Exception:
            self._detach()
            self.status="adapter_unavailable"
            # Never log raw Telegram exceptions, which may include tokens.
            _LOGGER.warning("Hot Tub Manager Telegram source could not be bound")

    @callback
    def _on_event(self,event_type,data):
        binding=self.binding
        if not self._current(binding) or len(self.tasks)>=MAX_TASKS:
            return
        try:
            normalized=self.inbound.receive(event_type,data,self.now().timestamp())
        except Exception:
            return
        if normalized is None:
            return
        task=self.hass.async_create_task(self._handle(binding,normalized))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _handle(self,binding,normalized):
        event,callback_id,thread=normalized
        async with self.lock:
            if not self._current(binding):
                return
            try:
                # The observer holds the common mutation lock and rechecks
                # binding validity after acquiring it. Receipt+session save is
                # atomic. It returns an already durable outcome.
                outcome,message=await self.observer.telegram_command(
                    event,self.inbound.allowed,lambda:self._current(binding))
            except Exception:
                # Save failure may be ambiguous; never claim that it failed
                # without effect, and never retry a mutation automatically.
                outcome=None
                message="Request not confirmed. Review the current planner using /htm."
            if not self._current(binding):
                return
            if outcome is not None and outcome.status=="unauthorized_or_stale":
                return
            if outcome is not None and outcome.status=="duplicate":
                message="Already processed; use /htm to review the current plan."
            if outcome is not None and outcome.status=="receipt_capacity":
                message="Planner busy; no change accepted."
            runtime=binding[1]
            nonce=None
            try:
                if callback_id is not None:
                    try:
                        await asyncio.wait_for(runtime.answer_callback_query(
                            message="Received",callback_query_id=callback_id),5)
                    except Exception:
                        pass
                if not self._current(binding):
                    return
                kwargs={}
                if thread is not None:
                    kwargs["message_thread_id"]=thread
                if outcome is not None and outcome.status in ("read_only","accepted"):
                    nonce,keyboard=self.inbound.menu(outcome.action,event,self.now().timestamp(),thread,
                        source_config(self.entry)["finish_threshold"])
                    if keyboard is not None:
                        kwargs["inline_keyboard"]=keyboard
                await asyncio.wait_for(runtime.send_message(message=message,chat_id=event.chat,
                    parse_mode="plain_text",**kwargs),10)
            except Exception:
                if nonce is not None and self.inbound is not None:
                    self.inbound.menus.pop(nonce,None)
                _LOGGER.warning("Hot Tub Manager Telegram reply unavailable")
            if outcome is not None and outcome.status=="accepted" and self._current(binding):
                try:
                    await self.observer.async_request_refresh()
                except Exception:
                    pass

    async def close(self):
        self.closed=True
        self._detach()
        self.status="closed"
        if self.tasks:
            # In-progress durable saves are allowed to finish, not cancelled
            # and replayed. Waiting handlers recheck the revoked binding.
            await asyncio.gather(*tuple(self.tasks),return_exceptions=True)
