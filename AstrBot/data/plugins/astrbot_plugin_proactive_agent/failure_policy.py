"""A failed optional interjection should not become another interruption."""
import random
from collections import OrderedDict

CASUAL_LINES = (
    '人家现在不想理你，哼', '这句本龙先欠着', '这回就许我装没看见嘛',
    '有点累，这条先已读不回啦', '本龙想歇会儿', '今天的嘴皮子申请放假',
    '已阅，龙爪拒绝打字', '这回我就安静地冒个泡', '这句我先藏尾巴底下',
)
GENTLE_LINES = ('别一个人硬扛，先找个信得过的人搭把手', '这事要紧，先让身边能帮上忙的人陪你一下')
STOP_LINES = ('好，我先安静会儿', '嗯，我收声啦')
UNBOUND_LINES = ('这句我先欠着', '这回我就安静地冒个泡', '我想歇会儿')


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
    if not mood:
        from .dragon_character import _SERIOUS, _STOP
        incoming = event.get_message_str() or ''
        if _SERIOUS.search(incoming):
            mood = 'serious'
        elif _STOP.search(incoming):
            mood = 'stop'
    if mood == 'serious':
        lines = GENTLE_LINES
    elif mood == 'stop':
        lines = STOP_LINES
    else:
        lines = CASUAL_LINES if dragon else UNBOUND_LINES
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
    event.set_extra('qqbot_failure_line', line)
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
