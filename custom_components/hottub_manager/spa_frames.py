"""Read a supported upstream packet snapshot without altering Spa Client."""
from math import isfinite
from .spa_transport import Frame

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
        return Frame(seq,received,target,minimum,maximum,connected,scale,range_name,*pumps)
    except (KeyError,TypeError,ValueError):
        return None

def provider(resolve, *, follow_replacements=False):
    """Read the currently loaded client while preserving source continuity.

    Control callers keep the default pinned identity: a replacement must never
    acknowledge a command sent by the previous client. Read-only observation
    may follow a replacement after returning one unavailable sample to break
    partially collected learning and validation windows.
    """
    identity=None
    last_sequence=None
    async def frames():
        nonlocal identity,last_sequence
        client=resolve()
        if client is None:
            return None
        if identity is None:
            identity=client
        if client is not identity:
            if follow_replacements:
                identity=client
                last_sequence=None
            # Even read-only callers must observe the break before accepting
            # the replacement client, whose sequence starts a new epoch.
            return None
        getter=getattr(client,"get_control_status_snapshot",None)
        if not callable(getter):
            return None
        frame=decode_frame(getter())
        if frame is None or (last_sequence is not None and frame.sequence<last_sequence):
            return None
        last_sequence=frame.sequence
        return frame
    return frames
