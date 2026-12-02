"""Structured tool outcomes, separate from ordinary chat wording."""
import time,traceback
from .image_notice import image_text
STATES={'not_started','processing','success','failed','unknown'}
def record(event,kind,status,reason='',**facts):
    if status not in STATES:raise ValueError('Unknown tool outcome')
    row={'tool':kind,'state':status,'reason':reason,'at':time.time(),**facts}
    state=event.get_extra('qqbot_character') or {}
    state['tool_facts']=[r for r in state.get('tool_facts',[]) if r.get('tool')!=kind]+[row]
    event.set_extra('qqbot_character',state);return row

def failure_details(exc):
    from .review_history import sanitize
    return {'error':type(exc).__name__,'details':sanitize(str(exc))[:4000],
            'trace':sanitize(''.join(traceback.format_exception(exc)))[-8000:]}
