"""A failed optional interjection should not become another interruption."""
import random
import re
from collections import OrderedDict

CASUAL_LINES = ('唔，让我缓缓', '我歇一下', '今天有点懒，容我发会儿呆')
TEASING_LINES = ('哼，就不告诉你', '你还挺会逗我', '哼，不理你了')
QUESTION_LINES = ('这个我得想想', '唔，我一下还真说不准')
THANKS_LINES = ('不客气呀', '跟我客气什么')
NIGHT_LINES = ('晚安，好好睡', '早点睡呀')
GENTLE_LINES = ('别一个人硬扛，先找个信得过的人搭把手', '这事要紧，先让身边能帮上忙的人陪你一下')
STOP_LINES = ('好，我先安静会儿', '嗯，我收声啦')
UNBOUND_LINES = ('我歇一下', '让我缓缓')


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
    if not dragon and (state.get('persona_status') == 'selected' or state.get('persona_prompt')):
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
