"""Read a supported upstream packet snapshot without altering Spa Client."""
from math import isfinite
from .spa_transport import Frame
from .connection_health import read_connection_health, unavailable

NATIVE_MODES=frozenset(('ready','rest','ready_in_rest','hold','standby','priming','unknown'))

def decode_frame(raw):
    if not isinstance(raw,dict):
        return None
    try:
        seq=raw["sequence"]
        received=raw["received"]
        target=raw["target"]
        minimum=raw["minimum"]
        maximum=raw["maximum"]
        connected=raw["connected"]
        scale=raw["scale"]
        range_name=raw["range_name"]
        if type(seq) is not int or seq<1 or type(connected) is not bool:
            return None
        if not all(type(x) in (int,float) and isfinite(x) for x in (received,target,minimum,maximum)):
            return None
        if not minimum<=target<=maximum or not 10<=minimum<=maximum<=40:
            return None
        if scale!="Celsius" or range_name not in ("High","Low"):
            return None
        # Optional for older Spa Client releases; absent/invalid is unknown.
        pumps=tuple(raw.get(key) if raw.get(key) in ("Off","Low","High") else None
                    for key in ("pump1","pump2"))
        supported="water" in raw or "heating" in raw
        water=raw.get("water")
        water=water if type(water) in (int,float) and 20<=water<=42 and isfinite(water) else None
        heating=raw.get("heating")
        heating=heating if type(heating) is bool else None
        mode=raw.get("native_mode")
        mode=mode if isinstance(mode,str) and mode in NATIVE_MODES else ("unknown" if "native_mode" in raw else None)
        return Frame(seq,received,target,minimum,maximum,connected,scale,range_name,*pumps,
                     water,heating,supported,mode,
                     *(raw[k] if type(raw.get(k)) is bool else None for k in ("circulation","light1","light2")))
    except (KeyError,TypeError,ValueError):
        return None

def provider(resolve, *, follow_replacements=False):
    """Read the currently loaded client while preserving source continuity.

    Control callers keep the default pinned identity: a replacement must never
    acknowledge a command sent by the previous client. Read-only observation
    may follow a replacement after returning one unavailable sample to break
    partially collected learning and validation windows.
    """
    return FrameProvider(resolve,follow_replacements=follow_replacements)


class FrameProvider:
    """Callable physical reader with optional, independent connection health."""

    def __init__(self,resolve,*,follow_replacements=False):
        self.resolve=resolve
        self.follow_replacements=follow_replacements
        self.identity=None
        self.last_sequence=None

    async def __call__(self):
        client=self.resolve()
        if client is None:
            return None
        if self.identity is None:
            self.identity=client
        if client is not self.identity:
            if self.follow_replacements:
                self.identity=client
                self.last_sequence=None
            # Even read-only callers must observe the break before accepting
            # the replacement client, whose sequence starts a new epoch.
            return None
        getter=getattr(client,"get_control_status_snapshot",None)
        if not callable(getter):
            return None
        frame=decode_frame(getter())
        if frame is None or (self.last_sequence is not None and frame.sequence<self.last_sequence):
            return None
        self.last_sequence=frame.sequence
        return frame

    def source_replaced(self):
        """Only explicit owner reinitialization may retire a pinned client."""
        client=self.resolve()
        return self.identity is not None and client is not None and client is not self.identity

    def connection_diagnostics(self):
        client=self.resolve()
        if self.identity is not None and client is not self.identity:
            return unavailable()
        return read_connection_health(client)
