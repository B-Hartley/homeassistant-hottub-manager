"""Internal planning commands; never infer human attribution from cached state."""
from .gestures import gesture
from .session_state import effective

def manual_command(state,recurring,now,previous,current,*,origin,pending=None,
                   preparing_id=None,normal_target=38.5,new_id=None,blocked=False,finish_threshold=35.5):
    action=gesture(previous,current,now,origin=origin,pending=pending,finish_threshold=finish_threshold)
    bookings=effective(state,recurring,now)
    active=next((b for b in bookings if b.start<=now<b.end),None)
    upcoming=next((b for b in bookings if b.start>now),None)
    if action=="finish":
        b=active or upcoming
        if b is None or (active is None and b.id!=preparing_id):
            return None
        return ("gesture_finish",{"id":b.id,"verified":True,"preparing":active is None})
    if action=="use_now" and blocked is False and not state.paused and active is None and new_id:
        # Do not silently cancel or overlap an existing booking.
        minutes=min(30,(upcoming.start-now)/60) if upcoming else 30
        if minutes<5: return None
        return ("use_now",{"id":new_id,"target":normal_target,"minutes":minutes})
    return None

def pre_session_pulse(state,recurring,now,*,occupied,blocked):
    if state.paused or occupied is not False or blocked is not False:
        return None
    upcoming=next((b for b in effective(state,recurring,now) if b.start>now),None)
    if upcoming and state.pulse_id==upcoming.id and state.pulse_until is not None and upcoming.start-120<=now<upcoming.start and now<state.pulse_until:
        return upcoming.target
    return None
