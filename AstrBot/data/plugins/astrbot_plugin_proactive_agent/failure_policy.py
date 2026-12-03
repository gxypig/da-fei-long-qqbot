"""A failed optional interjection should not become another interruption."""
import random
import re
from collections import OrderedDict

from .style_presets import (CASUAL_LINES,TEASING_LINES,QUESTION_LINES,THANKS_LINES,NIGHT_LINES,GENTLE_LINES,STOP_LINES,UNBOUND_LINES,
    CLASSIC_REPLIES,REPLY_GROUPS,lines_for,strict)

_REPLY_GROUPS = {lines: name for name, lines in REPLY_GROUPS.items()}


def failure_reply(plugin, event, state):
    from .identity_expression import enabled
    from .persona_authority import fallback_text
    cached = event.get_extra('qqbot_failure_line')
    if cached:
        return cached
    if 'persona_status' not in state:
        captured = event.get_extra('qqbot_native_persona')
        if isinstance(captured, dict):
            state = {**captured.get('binding', {}), **state}
    dragon = enabled(state)
    if not dragon and not strict(state) and (state.get('persona_status') == 'selected' or state.get('persona_prompt')):
        return fallback_text('reply_failure', state)
    mood = state.get('mood')
    incoming = event.get_message_str() or ''
    if not mood:
        from .dragon_character import _SERIOUS, _STOP
        if _SERIOUS.search(incoming):
            mood = 'serious'
        elif _STOP.search(incoming):
            mood = 'stop'
    if mood == 'serious':
        lines = GENTLE_LINES
    elif mood == 'stop':
        lines = STOP_LINES
    elif re.fullmatch(r'(?:谢谢(?:你|啦|呀|啊)?|多谢(?:啦|了)?)[～~！!。\s]*',incoming.strip()):
        lines = THANKS_LINES
    elif re.fullmatch(r'(?:(?:大肥龙|本龙)[，, ]*)?晚安(?:啦|呀|啊)?[～~！!。\s]*',incoming.strip()):
        lines = NIGHT_LINES
    elif dragon and re.search(r'逗你|逗你的|故意逗|逗你玩|害羞了吧|被我说中了吧|略略略', incoming):
        lines = TEASING_LINES
    elif dragon and re.search(r'怎么|为什么|哪[里个种]|什么意思|是什么|[吗么呢？?][呀啊嘛吧～~！!。\s]*$', incoming):
        lines = QUESTION_LINES
    else:
        lines = CASUAL_LINES if dragon else UNBOUND_LINES
    category=_REPLY_GROUPS[lines]
    lines=lines_for(state,'reply_'+category,lines,CLASSIC_REPLIES[category])
    return rotating_line(plugin,event,lines,'qqbot_failure_line')


def rotating_line(plugin,event,lines,cache_key):
    cached=event.get_extra(cache_key)
    if isinstance(cached,str) and cached in lines:
        return cached
    bags = getattr(plugin, '_failure_line_bags', None)
    if bags is None:
        bags = plugin._failure_line_bags = OrderedDict()
    key = (event.unified_msg_origin, lines)
    previous, bag = bags.pop(key, (None, []))
    if not bag:
        bag = list(lines)
        random.shuffle(bag)
        if bag[-1] == previous:
            bag[-1], bag[0] = bag[0], bag[-1]
    line = bag.pop()
    bags[key] = (line, bag)
    if len(bags) > 256:
        bags.popitem(last=False)
    event.set_extra(cache_key, line)
    return line


def quiet_failure(job=None,state=None):
    state=state or {}
    if state.get('proactive') and not state.get('required'):return True
    if not job or not getattr(job,'passive',False) or getattr(job,'manually_adjusted',False):return False
    from .exchange_state import protected
    return not protected(job.text) and ':GroupMessage:' in str(job.origin)


def native_error_notice(plugin, trace, response):
    """Replace only the runner's structured model error on the associated QQ turn."""
    from .conversation_review import approve_once
    from .reply_jobs import current_job
    event = trace.event
    if not trace.target or not isinstance(response.data, dict) or 'chain' not in response.data:
        return True
    job = current_job.get()
    state = event.get_extra('qqbot_character') or {}
    if trace.delivered or quiet_failure(job, state):
        return False
    text = (failure_reply(plugin, event, state) or '').strip() or UNBOUND_LINES[0]
    from astrbot.core.message.message_event_result import MessageChain
    response.data['chain'] = MessageChain().message(text)
    event.set_extra('qqbot_send_path', 'template_receipt')
    if job:
        job.execution_result = 'failed'
        job.reply_purpose = 'error_notification'
    approve_once(event.unified_msg_origin, text, policy_version=plugin.review_policy_version())
    plugin._audit('model_failure_receipt', {'status': 'prepared'})
    return True
