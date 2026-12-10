"""Bounded, opt-in Telegram planner transport. No generic event-bus listener.

The HA adapter resolves a particular loaded bot and connects to its internal
dispatcher. HA admins/custom integrations are inside the trust boundary.
Never accept a user-supplied event via a public service.
"""
from dataclasses import dataclass
from datetime import datetime
from secrets import token_urlsafe
import re
from .telegram_dispatch import Event,MAX_AGE,authorize
from .maintenance import timestamp

PREFIX="/htm"
MAX_MENUS=32
FIXED={
    "/htm":"/tub","/htm_status":"/tub",
    "/htm_pause":"/tub_sched_off","/htm_resume":"/tub_sched_on",
    "/htm_end":"/tub_temp_34","/htm_time":"/tub_set_time",
    "/htm_temp":"/tub_set_temp","/htm_chlorine":"/chlorine_added",
}

def normalize_options(options):
    enabled=options.get("telegram_planner_enabled",False)
    entity=options.get("telegram_source")
    pairs=options.get("telegram_allowed_pairs","")
    if type(enabled) is not bool or not isinstance(pairs,str) or len(pairs)>2048:
        raise ValueError("Invalid Telegram options")
    if entity is not None and (not isinstance(entity,str) or not re.fullmatch(r"(event|notify)\.[a-z0-9_]+",entity)):
        raise ValueError("Select a Telegram event or notify entity")
    allowed=set()
    for line in pairs.splitlines():
        line=line.strip()
        if not line:
            continue
        m=re.fullmatch(r"(-?[0-9]{1,16}):([0-9]{1,16})",line)
        if not m or int(m[1])==0 or int(m[2])<=0:
            raise ValueError("Use one chat_id:sender_id pair per line")
        pair=(int(m[1]),int(m[2]))
        if pair in allowed:
            raise ValueError("Duplicate Telegram pair")
        allowed.add(pair)
    if len(allowed)>32 or (enabled and (not entity or not allowed)):
        raise ValueError("Select a source and explicit chat/sender allowlist")
    return enabled,entity,frozenset(allowed)

def command_text(command,args):
    if not isinstance(command,str) or not isinstance(args,list) or len(args)>2 or any(
            not isinstance(a,str) or len(a)>32 for a in args):
        return None
    command=command.lower()
    if command in FIXED and not args:
        return FIXED[command]
    if command=="/htm_now" and len(args)==1 and re.fullmatch(r"[0-9]{2}(?:\.5)?",args[0]):
        # 34 is the legacy End preset, not a valid Use Now target.
        return "/tub_temp_"+args[0] if float(args[0])>=35 else None
    if command=="/htm_ready" and len(args)==2 and re.fullmatch(r"[0-9]{2}(?:\.5)?",args[0]) and re.fullmatch(r"[0-9]{2}:[0-9]{2}",args[1]):
        return f"set hot tub to {args[0]} c at {args[1]}"
    return None

@dataclass(frozen=True)
class Menu:
    chat: int
    sender: int
    thread: int|None
    issued: float
    commands: tuple

class Inbound:
    """One volatile menu ledger per pinned bot/manager. Restart invalidates menus."""
    def __init__(self,bot,bot_id,allowed):
        self.bot=bot
        self.bot_id=bot_id
        self.allowed=frozenset((bot,c,s) for c,s in allowed)
        self.menus={}

    def clear(self):
        self.menus.clear()

    def menu(self,action,event,now,thread=None,minimum=35.5):
        # All callbacks have our namespace, an unpredictable menu nonce and a
        # fixed index. A whole menu is consumed on the first valid choice.
        if action=="time_menu":
            rows=[[(f"{h}:00",f"/tub_time_{h}") for h in ("08","16")],
                  [(f"{h}:00",f"/tub_time_{h}") for h in ("19","20")]]
        elif action=="temperature_menu":
            values=[v for v in (36,38,38.5,39,40) if v>=minimum]
            rows=[[(f"{v:g}°C",f"/tub_temp_{v:g}") for v in values[i:i+3]]
                  for i in range(0,len(values),3)]
            rows.append([("End session","/tub_temp_34")])
        else:
            rows=[[("Set time","/tub_set_time"),("Use now","/tub_set_temp")],
                  [("Pause","/tub_sched_off"),("Resume","/tub_sched_on")],
                  [("End session","/tub_temp_34"),("Chlorine added","/chlorine_added")]]
        self.menus={k:v for k,v in self.menus.items() if 0<=now-v.issued<=MAX_AGE}
        if len(self.menus)>=MAX_MENUS:
            return None,None
        nonce=token_urlsafe(12)
        commands=[]
        keyboard=[]
        for row in rows:
            buttons=[]
            for label,command in row:
                buttons.append((label,f"/htm_m_{nonce}_{len(commands)}"))
                commands.append(command)
            keyboard.append(buttons)
        self.menus[nonce]=Menu(event.chat,event.sender,thread,now,tuple(commands))
        return nonce,keyboard

    def receive(self,event_type,data,now):
        """Return normalized Event, optional callback ID and topic, or None.

        The callback message date is a lower bound for the click, not its
        actual timestamp. Require our own fresh issued menu as well.
        """
        if not isinstance(data,dict):
            return None
        chat,sender=data.get("chat_id"),data.get("user_id")
        if type(chat) is not int or type(sender) is not int or (self.bot,chat,sender) not in self.allowed:
            return None
        if event_type=="telegram_command":
            message=command_text(data.get("command"),data.get("args",[]))
            ident=data.get("id")
            stamp=timestamp(data.get("date"))
            thread=data.get("message_thread_id")
            if message is None or type(ident) is not int or ident<=0 or stamp is None:
                return None
            if thread is not None and (type(thread) is not int or thread<=0):
                return None
            event=Event(self.bot,chat,sender,f"msg:{chat}:{ident}",stamp,message)
            return (event,None,thread) if authorize(event,self.allowed,now) else None
        if event_type!="telegram_callback":
            return None
        raw=data.get("data")
        if not isinstance(raw,str):
            return None
        match=re.fullmatch(r"/htm_m_([A-Za-z0-9_-]{16})_([0-9]{1,2})",raw)
        if not match:
            return None
        nonce,index=match[1],int(match[2])
        menu=self.menus.get(nonce)
        original=data.get("message")
        ident=data.get("id")
        if menu is None or not isinstance(original,dict) or not isinstance(ident,str) or not 1<=len(ident)<=128:
            return None
        author=original.get("from")
        original_chat=original.get("chat")
        thread=original.get("message_thread_id")
        stamp=timestamp(original.get("date"))
        if (menu.chat!=chat or menu.sender!=sender or menu.thread!=thread
                or not isinstance(author,dict) or author.get("id")!=self.bot_id or author.get("is_bot") is not True
                or not isinstance(original_chat,dict) or original_chat.get("id")!=chat
                or stamp is None or not 0<=now-stamp<=MAX_AGE
                or not 0<=now-menu.issued<=MAX_AGE or stamp<menu.issued-2
                or index>=len(menu.commands)):
            return None
        event=Event(self.bot,chat,sender,"menu:"+nonce,min(stamp,menu.issued),menu.commands[index])
        if not authorize(event,self.allowed,now):
            return None
        self.menus.pop(nonce)
        return event,ident,thread
