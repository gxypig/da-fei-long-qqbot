"""A failed optional interjection should not become another interruption."""
def quiet_failure(job=None,state=None):
    state=state or {}
    if state.get('proactive') and not state.get('required'):return True
    if not job or not getattr(job,'passive',False) or getattr(job,'manually_adjusted',False):return False
    from .exchange_state import protected
    return not protected(job.text) and ':GroupMessage:' in str(job.origin)


def native_error_notice(plugin, trace, response):
    """Replace only the runner's structured model error on the associated QQ turn."""
    from .conversation_review import approve_once
    from .persona_authority import fallback_text
    from .persona_registry import FALLBACKS
    from .reply_jobs import current_job
    event = trace.event
    if not trace.target or not isinstance(response.data, dict) or 'chain' not in response.data:
        return True
    job = current_job.get()
    state = event.get_extra('qqbot_character') or {}
    if trace.delivered or quiet_failure(job, state):
        return False
    text = (fallback_text('reply_failure', state) or '').strip() or FALLBACKS['reply_failure']
    from astrbot.core.message.message_event_result import MessageChain
    response.data['chain'] = MessageChain().message(text)
    event.set_extra('qqbot_send_path', 'template_receipt')
    if job:
        job.execution_result = 'failed'
        job.reply_purpose = 'error_notification'
    approve_once(event.unified_msg_origin, text, policy_version=plugin.review_policy_version())
    plugin._audit('model_failure_receipt', {'status': 'prepared'})
    return True
