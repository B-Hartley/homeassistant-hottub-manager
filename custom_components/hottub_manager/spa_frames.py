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
        return Frame(seq,received,target,minimum,maximum,connected,scale,range_name)
    except (KeyError,TypeError,ValueError):
        return None

def provider(resolve):
    """resolve returns the currently loaded upstream client, never a stale instance."""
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
            # A reload invalidates the transport; reconstruct after review.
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
