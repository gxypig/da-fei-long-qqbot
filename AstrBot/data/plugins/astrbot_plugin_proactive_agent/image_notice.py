"""Chat wording for image receipts. Transport outcomes remain in tool_facts."""
import re

from .style_presets import (SELFIES,DRAWINGS,ANIMATIONS,GROUP_PHOTOS,DECLINES,REFERENCES,SIMPLIFY,QUIET,BUSY,
    CLASSIC_NOTICES,NOTICE_GROUPS,event_state,lines_for)

_NOTICE_GROUPS = {lines: name for name, lines in NOTICE_GROUPS.items()}


def image_text(reason,status='failed',animated=False,*,plugin=None,event=None,subject=''):
    state=event_state(event)
    text=(event.get_message_str() or '') if event else ''
    if reason=='in_progress':
        lines=BUSY
    elif reason in ('image_reference_missing','image_reference_expired','image_web_reference_missing'):
        lines=REFERENCES
    elif state.get('mood') in ('serious','stop'):
        lines=QUIET
    elif reason in ('content_rejected','request_rejected'):
        lines=DECLINES
    elif reason in ('image_request_too_long','image_prompt_too_long'):
        lines=SIMPLIFY
    elif animated:
        lines=ANIMATIONS
    elif re.search(r'合照|合影|同框|你(?:和|跟).{1,24}照',text) or subject=='合照':
        lines=GROUP_PHOTOS
    elif subject=='自拍' or state.get('visual_intent')=='selfie' or re.search(r'自拍|看(?:看)?你|(?:你|本龙)的.{0,8}(?:照|样子)',text):
        lines=SELFIES
    else:
        lines=DRAWINGS
    key=_NOTICE_GROUPS[lines]
    lines=lines_for(state,'notice_'+key.lower(),lines,CLASSIC_NOTICES[key])
    if plugin is None or event is None:return lines[0]
    from .failure_policy import rotating_line
    return rotating_line(plugin,event,lines,'qqbot_image_notice')


def notice_in_history(value,lines,event=None):
    state=event_state(event)
    candidates=set(lines)
    for group,key in _NOTICE_GROUPS.items():
        if all(v in lines for v in group):
            candidates.update(CLASSIC_NOTICES[key])
            candidates.update(lines_for(state,'notice_'+key.lower(),group,CLASSIC_NOTICES[key]))
    return value.strip().rstrip('。！!？?～~') in {s.rstrip('。！!？?～~') for s in candidates}


def stops_repeat(value,event=None):
    return notice_in_history(value,SELFIES+DRAWINGS+ANIMATIONS+GROUP_PHOTOS+DECLINES+QUIET+SIMPLIFY+REFERENCES,event)


_VISUAL=re.compile(r'自拍|合照|泳装照|照片|图片|动图|视频|拍|生图|画像|画一|画张|图呢|图哪|看看.{0,10}(?:腿|脚|你)')
_REPORT=re.compile(r'(?:没|未)(?:能|有)?(?:成功)?(?:生成|画出|拍成|拍出|拍好|录好|做出|拿到(?:图|结果))|'
                   r'(?:没法|暂时不能|无法)(?:生成|出图|把.{0,10}(?:图|照).{0,6}发)|'
                   r'(?:生成|出图|绘制)失败|(?:没|未)(?:有)?收到(?:图片|生成)?结果|'
                   r'(?:图|照|画|视频|动图).{0,14}(?:现在还没有|还没好|发不了|没出来)|不确定.{0,5}(?:生成|拍好)')

def chat_notice(plugin,event,response,text,mode):
    """Catch an ordinary text-only model report, including a judge's rewrite."""
    if mode!='chat' or not text or len(text)>220 or not _REPORT.search(text):
        return None
    state=event.get_extra('qqbot_character') or {}
    incoming=event.get_message_str() or ''
    if (state.get('verbatim_text') is not None or
            re.search(r'报错原因|错误码|日志|接口|排查|排障|翻译|复述|原样|什么意思|怎么修|为什么.{0,8}(?:失败|生成不了)',incoming)):
        return None
    own_report=re.search(r'本龙|我这次|我这边|^我.{0,10}(?:没|暂时|无法)|^(?:这次|这张|这段|还没|暂时|未能|没有|没能|没拍|没拿到|图片生成失败|生成失败)',text)
    if not own_report and state.get('visual_intent') not in ('selfie','scene') and not re.match(r'^(?:图片|图|照片|合照|视频).{0,8}(?:没|生成失败)',text):
        return None
    if not _VISUAL.search(incoming) and not (state.get('visual_intent') in ('selfie','scene') or
            re.search(r'本龙|我这次|我这边',text) and _VISUAL.search(text)):
        return None
    chain=getattr(response,'result_chain',None)
    if any(type(part).__name__ not in ('Plain','At','Reply') for part in getattr(chain,'chain',())):
        return None
    from .reply_jobs import current_job
    job=current_job.get()
    if job:job.reply_purpose='error_notification'
    plugin._audit('image_chat_notice',{'status':'text_only'})
    subject=re.search(r'合照|自拍',text)
    return image_text('chat_report',animated=bool(re.search(r'动图|视频|短片|gif',incoming+text,re.I)),
                      plugin=plugin,event=event,subject=subject[0] if subject else '')
