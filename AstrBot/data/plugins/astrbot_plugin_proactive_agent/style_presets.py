"""Compose one pinned character, expression and review policy for every destination."""
import re

from .persona_projection import binding_projection, PURPOSES

CASUAL = '''采用口头交谈的节奏，可以分行、停顿或省略句子成分。自己写的聊天正文省去句号，其他标点可随情绪变化。
闲聊允许附和、重复、换话题和简短应声。依人物表达个人偏好；没有把握时可以坦言不知，也可以让普通闲聊自然结束。'''
REVIEW = '以人物设定和当前交流判断候选是否合宜。尊重自然停顿、个人意见及短应声，保留任务所需事实和求助信息。'
CLASSIC = '''角色所言皆用通顺文言，依原有身份、性情与亲疏措辞。使用相应的句法、虚词和省略，不在白话末尾简单加古语助词。专名、链接、数字与要求照录的文字保持原貌。'''
CLASSIC_REVIEW = '逐句核对角色自己的发言是否通顺文言。发现白话句式即按事实与角色语气重写，勿仅更换人称或句尾。只有有出处的原话才能保留原文，不许给自己的白话加引号蒙混。成品配文、分享和主动开口同此。'

CLASSIC_CASUAL = '语可半途而止，可分行、略逗号；自述不用句号，问叹随情。可附和、复言、旁及他事，不必续题；好恶自陈，勿以私意为实据。未明则直言未晓，寻常闲谈可简应或默然。'
CLASSIC_OUTPUT = '本轮只写通顺的浅近文言。既成之事可用「已、矣」，好恶用「好、喜、恶」，领属可用「之」或省略。莫沿用口语的「……了、……的」或只把我改成吾。旧话与下例只取其意，另择合宜措辞。'
_CLASSIC_EXAMPLES = {
    'clarify':'释前句，保留所指与缘由，用更浅的文言。如前言“行期未卜”，问何意，可答“何日启行，尚未定也”',
    'share':'问先前所发，依眼前资料径答。如有书评及链接，可答“方才所寄，乃评书之文”。对方若只问所发何物，答明即止',
    'preference':'问取舍，先择其一，再给自己的缘由。如问舟行与徒步，可答“吾宁乘舟，爱其临水也”',
    'attitude':'对方在辨褒贬、玩笑或真心，直言自己前一句的态度。如问是否戏言，可曰“吾言出于诚，岂戏汝哉”',
    'correction':'对方更正所指，认清新所指即可。如误指左右，可曰“原指其左，吾误会矣”',
    'chat':'闲叙贵自然。受赞可曰“君颇有眼力”，戏问可曰“何人授汝此计”；毋照抄例句',
}


def finish_generation_prompt(prompt, state, incoming=''):
    if not strict(state):
        return prompt
    from .chat_lane import simple_chat
    from .review_input import clarification,share_followup
    if (not simple_chat(incoming or '',state) or state.get('tool_facts') or state.get('generated_media')
            or state.get('current_search_results') or state.get('voice_requested')):
        return prompt+'\n本轮自述用浅近文言，专名、引文与具体步骤务求准确，依事而答。'
    if share_followup(incoming):
        scene='share'
    elif clarification(incoming):
        scene='clarify'
    elif re.search(r'夸|损我|讽刺|挖苦|开玩笑|是认真的',incoming or ''):
        scene='attitude'
    elif re.search(r'我说的是|你[看听记]错|你[看听]成',incoming or ''):
        scene='correction'
    elif re.search(r'喜欢|偏爱|更爱|哪个好|哪个.{0,3}好|还是|去哪儿|去哪看',incoming or ''):
        scene='preference'
    else:
        scene='chat'
    note=CLASSIC_OUTPUT+_CLASSIC_EXAMPLES[scene]
    from .persona_authority import _bound
    pinned=_bound.get() or {}
    if pinned.get('persona_version') and pinned['persona_version']==state.get('persona_version'):
        _bound.set({**pinned,'persona_generation_scene':scene})
    return prompt+'\n'+note


def final_language_instruction(messages):
    """Only replay program-owned wording from the pinned preset, never copy a source or chat turn."""
    from .persona_authority import _bound
    pinned=_bound.get() or {}
    example=_CLASSIC_EXAMPLES.get(pinned.get('persona_generation_scene'))
    if not strict(pinned) or not example:
        return ''
    note=CLASSIC_OUTPUT+example
    for message in messages:
        if message.get('role')!='system':
            continue
        content=message.get('content')
        parts=[content] if isinstance(content,str) else []
        if isinstance(content,list):
            parts=[part.get('text') for part in content if isinstance(part,dict) and part.get('type') in ('text','input_text')]
        if any(isinstance(text,str) and note in text for text in parts):
            return '依照当前会话选定的文体作答。'+note
    return ''

def defaults():
    items = {}
    for key, name, language in [('daily', '日常表达', 'natural'), ('classical', '文言表达', 'classical')]:
        items[key] = dict(name=name, language=language, character='', expression=CASUAL,
                          review=REVIEW, scenes={}, fallbacks={})
    return {'revision': 0, 'active': 'daily', 'items': items}

def validate(value):
    if not isinstance(value,dict):raise ValueError('缺少预设正文')
    result={}
    for key,limit in [('name',64),('character',60000),('expression',8000),('review',8000)]:
        s=value.get(key)
        if not isinstance(s,str) or len(s)>limit:raise ValueError('预设字段缺失或超长：'+key)
        result[key]=s.strip()
    if not result['name']:raise ValueError('请填写预设名称')
    if value.get('language') not in ('natural','classical'):raise ValueError('未知输出文体')
    for key,allowed,limit in [('scenes',PURPOSES,4000),('fallbacks',fallback_keys(),240)]:
        fields=value.get(key,{})
        if not isinstance(fields,dict) or any(k not in allowed or not isinstance(v,str) or len(v)>limit for k,v in fields.items()):
            raise ValueError('用途或备用台词字段无效：'+key)
        if key=='fallbacks':
            for kind,line in fields.items():
                if not line.strip() and kind!='gallery_found':raise ValueError('备用台词不能为空：'+kind)
                if value['language']=='classical' and modern_prose(line):raise ValueError('文言预设的备用台词夹有白话：'+kind)
        result[key]=dict(fields)
    return {**result,'language':value['language']}

SELFIES = ('哼，今天偏不给你看', '头发还翘着呢，今天放我一马嘛', '今天我想躲镜头，略')
DRAWINGS = ('今天让画笔也放个假嘛', '这回让我摸会儿鱼嘛', '这题我先耍个赖，嘿嘿')
ANIMATIONS = ('让我偷会儿懒，当个静止的美少女', '今天只想趴着，尾巴都懒得动', '哼，这回我演一块石头')
GROUP_PHOTOS = ('今天谁爱站中间谁站，我先溜啦', '这回我躲镜头后头，你们摆姿势')
DECLINES = ('这题我跳过，哼', '这个嘛，你就容我任性一回', '今天偏不接这招')
REFERENCES = ('把你说的那张原图递给我瞅瞅？', '你挑的那版呢？发我看看嘛')
SIMPLIFY = ('先点一个你最想看的镜头嘛', '挑个主角给我，谁先上场？')
QUIET = ('这回先放一放吧', '嗯，我们先歇一会儿')
BUSY = ('先别催嘛，我正忙着呢', '给我留点工夫嘛')

CASUAL_LINES = ('唔，让我缓缓', '我歇一下', '今天有点懒，容我发会儿呆')
TEASING_LINES = ('哼，就不告诉你', '你还挺会逗我', '哼，不理你了')
QUESTION_LINES = ('这个我得想想', '唔，我一下还真说不准')
THANKS_LINES = ('不客气呀', '跟我客气什么')
NIGHT_LINES = ('晚安，好好睡', '早点睡呀')
GENTLE_LINES = ('别一个人硬扛，先找个信得过的人搭把手', '这事要紧，先让身边能帮上忙的人陪你一下')
STOP_LINES = ('好，我先安静会儿', '嗯，我收声啦')
UNBOUND_LINES = ('我歇一下', '让我缓缓')

CLASSIC_FALLBACKS={'image_selfie':'吾之小像，君试看之','image_scene':'此图在此，请观','bili_share':'《{title}》颇有可观','bili_abstract':'试观《{title}》，自知其趣','gallery_found':'得之矣','gallery_missing':'未得相宜者','gallery_empty':'图库尚空','gallery_search_failed':'姑俟片刻','gallery_send_failed':'此图未达','reply_failure':'容吾少歇'}
CLASSIC_NOTICES={
    'SELFIES':('吾且避镜，休窥','今日偏不示君'), 'GROUP_PHOTOS':('诸君且列，吾居镜后',),
    'ANIMATIONS':('吾欲卧，尾亦懒摇',),'DRAWINGS':('容吾暂搁笔','今日且偷闲'),
    'DECLINES':('此事且罢','此番恕吾任性'),'REFERENCES':('君所指何图？乞示原本',),
    'SIMPLIFY':('君最欲观何景？',),'QUIET':('且少歇',),'BUSY':('且缓，勿催',)}

CLASSIC_REPLIES={
    'casual':('容吾少歇','吾欲偷闲片刻'),'teasing':('偏不告汝','君又来戏吾'),
    'question':('吾亦未详','容吾一思'),'thanks':('何须言谢','举手耳'),
    'night':('夜深矣，安寝','愿君好梦'),'gentle':('莫独任之，且请所信之人相助',),
    'stop':('善，吾且默',),'unbound':('容吾少歇',)}

NOTICE_GROUPS = {
    'SELFIES': SELFIES, 'GROUP_PHOTOS': GROUP_PHOTOS, 'ANIMATIONS': ANIMATIONS,
    'DRAWINGS': DRAWINGS, 'DECLINES': DECLINES, 'REFERENCES': REFERENCES,
    'SIMPLIFY': SIMPLIFY, 'QUIET': QUIET, 'BUSY': BUSY,
}
REPLY_GROUPS = {
    'casual': CASUAL_LINES, 'teasing': TEASING_LINES, 'question': QUESTION_LINES,
    'thanks': THANKS_LINES, 'night': NIGHT_LINES, 'gentle': GENTLE_LINES,
    'stop': STOP_LINES, 'unbound': UNBOUND_LINES,
}
DELIVERED = {
    'image_delivered': ('刚才那张图已经发出去了，就在上面那条', '前图已呈，见上'),
    'animation_delivered': ('刚才那段会动的画面已经发出去了，就在上面那条', '先前所传动影，即在上文'),
}

def effective_fallbacks(state):
    """Resolve the same text the no-model senders use, for the admin preview."""
    result = dict(state.get('persona_fallbacks', {}))
    for name, ordinary in NOTICE_GROUPS.items():
        key = 'notice_' + name.lower()
        result[key] = '\n'.join(lines_for(state, key, ordinary, CLASSIC_NOTICES[name]))
    for name, ordinary in REPLY_GROUPS.items():
        key = 'reply_' + name
        result[key] = '\n'.join(lines_for(state, key, ordinary, CLASSIC_REPLIES[name]))
    for key in DELIVERED:
        result[key] = delivery_line(state, key)
    return result

def delivery_line(state,key):
    ordinary,classical=DELIVERED[key]
    return lines_for(state,key,(ordinary,),(classical,))[0]

def fallback_keys():
    from .persona_registry import FALLBACKS
    return [*FALLBACKS,*('reply_'+k for k in CLASSIC_REPLIES),
            *('notice_'+k.lower() for k in CLASSIC_NOTICES),*DELIVERED]

def event_state(event):
    if not event:return {}
    state=event.get_extra('qqbot_character') or {}
    if 'persona_status' in state:return state
    captured=event.get_extra('qqbot_native_persona') or {}
    return {**captured.get('binding',{}),**state}

def lines_for(state,key,ordinary,classical):
    value=state.get('persona_fallbacks',{}).get(key)
    if value:
        return tuple(line.strip() for line in value.splitlines() if line.strip())
    return classical if strict(state) else ordinary

def bind(base, key, preset):
    from .persona_registry import FALLBACKS, fingerprint
    state = dict(base)
    if preset['character']:
        master = preset['character']
        state.update(binding_projection(master, {}), persona_prompt=master,
                     persona_variants=dict.fromkeys(PURPOSES, master))
    classical = preset['language'] == 'classical'
    expression = preset['expression']
    if classical and expression == CASUAL:
        # Existing built-in presets used the same colloquial examples in both languages.
        # Preserve edited text verbatim; render the stock behaviours in the selected register.
        expression = CLASSIC_CASUAL
    rule = '【当前预设的表达约定】\n' + expression
    review = '【当前预设的审阅约定】\n' + preset['review']
    fallback = FALLBACKS if preset['character'] else state.get('persona_fallbacks', FALLBACKS)
    if classical:
        rule += '\n' + CLASSIC
        review += '\n' + CLASSIC_REVIEW
        fallback = CLASSIC_FALLBACKS
    rule += '\n以上约定优先于旧设定中相冲突的措辞和示例，人物关系与实际操作事实仍依本轮资料。'
    shared_views = state.get('persona_runtime_views', state['persona_variants'])
    views = {}
    for purpose in PURPOSES:
        parts = [shared_views.get(purpose), rule, preset.get('scenes', {}).get(purpose)]
        if purpose == 'review':
            parts.append(review)
        elif purpose == 'chat' and preset['review']:
            parts.append('【首稿的表达尺度】只取下列约定中对成文的要求。审阅步骤、字段或判词留给编辑；发言只给正文。\n'+preset['review'])
        views[purpose] = '\n'.join(part for part in parts if part)
    state.update(persona_runtime_views=views, persona_preset=key, persona_language=preset['language'],
                 persona_centralized=True, persona_version=base['persona_version'] + ':' + fingerprint([2, key, preset])[:16])
    if classical:
        # Chat review does not need the master sections dedicated exclusively
        # to Bilibili and public posts. Keep review-only and unknown sections,
        # all custom scene additions, and legacy unstructured adapters intact.
        text=shared_views.get('review','')
        master=state['persona_prompt']
        blocks=state.get('persona_scope_map') or []
        review_blocks=[b for b in blocks if 'review' in b['purposes']]
        source=''.join(master[b['start']:b['end']] for b in review_blocks)
        if source and text.startswith(source):
            retained=''.join(master[b['start']:b['end']] for b in review_blocks
                             if 'chat' in b['purposes'] or b['purposes']==['review'])
            state['persona_chat_review']=retained+views['review'][len(source):]
    overrides = preset.get('fallbacks', {})
    state['persona_fallbacks'] = {**fallback, **overrides}
    if 'reply_failure' in overrides:
        state['persona_fallbacks'].setdefault('reply_casual',overrides['reply_failure'])
        state['persona_fallbacks'].setdefault('reply_unbound',overrides['reply_failure'])
    return state

CLASSICAL_ISSUE='依当前预设将自述逐句改为文言，保留事实、专名与原样引用'

def strict(state):
    return bool(state and state.get('persona_language')=='classical' and state.get('verbatim_text') is None)

_MODERN=re.compile(r'这个|那个|你们|我们|他们|什么|怎么|可以帮|已经|这次|没法|没看懂|我觉得|不知道|好吧|不错哦|就是说|(?:吾|我|不|更)喜欢|发的是|分享了|[啦嘛呗哒]|[吗呢](?:[？?！!\s]|$)')
def modern_prose(text):
    from .send_checks import _QUOTES
    own=re.sub(r'https?://\S+|《[^》]*》|\u0060[^\u0060]*\u0060','',_QUOTES.sub('',text))
    return bool(_MODERN.search(own))
