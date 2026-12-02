"""Shared intent for provider generation and the existing-image plugin."""
import re


def media_candidate(text):
    """Cheap admission only; the model decides creation vs discussion and format."""
    text=str(text or '').strip().lower()
    if re.search(r'代码|脚本|函数|语音|音频|录音|音乐|文案|报告|文章|提示词',text) and not re.search(r'图片|照片|视频|短片|动图|gif|自拍|动画',text):return False
    if re.search(r'拍一拍|拍拍我|拍桌子|拍马屁|拍卖|拍脑袋',text):return False
    # Existing videos/search, analysis, and instructions are not new capture.
    if re.search(r'(?:找|搜|转发|分享|播放|下载|剪辑).{0,15}(?:视频|短片)|(?:视频|短片).{0,12}(?:链接|教程|怎么做)|视频通话|监控|摄像头.{0,5}(?:打开|开启)|打开.{0,5}摄像头',text):return False
    if re.search(r'^(?:什么是|怎么|如何|为什么)|(?:会|能)(?:拍|录)(?:视频|短片)吗[？?]?$',text):return False
    positive=re.sub(r'(?:不要|别|不用|不需要)[^，,。；;]*','',text)
    return bool(re.search(r'(?:拍|录|摄|来|给|发|做|生成|整).{0,22}(?:视频|短片|小片段|一段|几秒|动态|动图|gif)|(?:让|把).{0,30}(?:图|照片|自拍|你).{0,20}(?:动起来|动一动|动一下)|(?:动起来|活动一下|眨眨眼|挥挥手).{0,8}(?:看看|给我看)|(?:拍|录)(?:段|个|一下)|来[张幅].{0,12}(?:照片|自拍|合照|漫画)|(?:video|clip|animation).{0,16}(?:of you|selfie)|(?:record|film|animate).{0,40}',positive,re.I))


def generation_kind(text):
    text = str(text or "").strip().lower()
    text = re.sub(r'^(?:\[图片\]|@\d+\s*|(?:大肥龙|肥龙)[，,：:\s]+)+', '', text).strip()
    if re.search(r'拍一拍|拍拍我|拍桌子|拍马屁|拍卖|拍脑袋',text) and not re.search(r'照片|自拍|视频|图片|动图',text):return 'none'
    if media_candidate(text):
        from .image_spec import self_subject
        return 'selfie' if self_subject(text) or re.search(r'你|yourself|your selfie',text) else 'scene'
    if (re.search(r'(?:生成|制作|写).{0,12}(?:代码|脚本|函数|语音|音频|音乐|视频|文案|报告|文章|提示词)',text)
        and not re.search(r'图片|动图|gif|海报|壁纸|头像|插画|漫画|照片|截图',text)):
        return 'none'
    text = re.sub(r"(?:不要|别|不用|不需要)(?:再|给我|帮我)?(?:生成|画|绘制|创作|制作|拍|给我看)[^，,。；;]*", "", text)
    # Narrating a completed picture is not asking for another. Remove only that
    # clause, so a later explicit request ("画过猫，再画张狗") still works.
    def drop_past(clause):
        if re.search(r"^(?:@\d+\s*)*(?:请|帮我|帮忙|麻烦|替我|给我|你(?:再|也|先))|(?:现在|这次|重新|接着|再).{0,8}(?:画|绘制|生成|拍)",clause):return clause
        past=re.search(r"(?:以前|之前|上次|刚才|曾经|已经|早就|刚刚|刚|我|你|他|她|本.{1,6}|^给.{1,8}).{0,18}(?:画|绘制|生成|拍)(?:过(?!年|节|期)|了|完|好)",clause)
        return "" if past else clause
    text=''.join(drop_past(part) for part in re.split(r"([，,。；;！!？?\n])",text))
    # Questions about tools and requests to inspect supplied material aren't creation.
    if re.search(r"为什么.{0,10}(?:生成|画|拍)|(?:怎么|如何).{0,8}(?:生成|画图|拍照)|(?:解释|分析|识别|描述|评价|看看|看下|看一下).{0,10}(?:这张|这个|这幅|我发的|附件|代码|报错|日志|配置|链接|文章|题目|作业|答案)", text):
        return "none"
    # These are direct editing/composition requests even without the word 图片.
    visual_request = re.search(
        r'^(?:请|麻烦|帮我|给我|你能不能|能不能|可以|你可以|你|再|那|就|[，, ])*'
        r'(?:把[^，,。！？!?]{1,30}(?:画成|变成|改成|转成)(?:一[幅张个])?(?:漫画|卡通|插画|素描|油画|水彩)'
        r'|把(?:这|那|他们|她们)[^，,！？!?。]{0,14}(?:画在一起|画到一起|画成合照|合成一张)'
        r'|(?:来|做|画|合成|生成|整)(?:一?[个张幅])?(?:这|那)?(?:[二两三四五六七八九十0-9]+人|他们|她们|我们)(?:的)?(?:同框|合影|合照))', text)
    if visual_request and re.match(r'(?:形象|风格)?(?:的?(?:方法|教程|意思|做法)|是什么意思|怎么)', text[visual_request.end():]):
        visual_request = None
    search_then_draw = re.search(r'^(?:请|帮我|你|先|去)*(?:搜|查|上网找).{1,60}(?:再|然后|照着|照图|按图)(?:给我|帮我)?画',text)
    portrait_request = re.match(r'^(?:给我|麻烦|请)?发(?:一?张)?你(?:和|跟).{1,24}的.{0,6}(?:合影|合照|照)',text)
    if re.search(r'刚才|之前|以前|旧|上次|现成|重发|转发',text):portrait_request=None
    create = bool(visual_request or search_then_draw or portrait_request or re.search(r"(?:生成|绘制|创作|重绘|画一|画个|画只|画张|画幅|画出|画点|画一下|帮.{0,3}画|给.{0,3}画|拍一|拍个|拍张|拍幅|拍下|拍照|自拍)", text)
        or re.search(r"(?:设计|制作|修改|编辑|合成).{0,20}(?:图片|表情|头像|壁纸|海报|图标|logo)", text)
        or re.search(r"(?:p图|修图|抠图|扩图|图生图|文生图|换.{0,3}背景|去掉.{0,6}背景|改成.{0,12}风格|(?:做|整|p)[一张个幅].{0,12}(?:图|头像|表情))", text)
        or re.search(r"(?:generate|draw|paint|create|render).{0,40}(?:image|picture|meme|sticker|cat|portrait|art|photo)", text)
        or re.match(r"^[ /]*画(?!面|风|质|家|中|里|图功能|图能力).+", text))
    show = re.search(r"(?:看看|看下|看一看|看一下|想看|瞅瞅|瞅一眼|瞧瞧)(.{1,60})", text)
    if not create and show:
        subject = show.group(1)
        # Show a subject, not '看看你怎么解释/有没有空/是不是懂了'.
        if not re.search(r"怎么|如何|什么|为什么|是不是|能不能|有没有|会不会|是否|说的|说啥|什么意思|解释|分析|意见|想法|办法|水平|本事|实力|厉害|战绩|成绩|操作|段位|分数|在不在|有空|聊|做题|代码|报错|日志|配置|链接|文章|题目|作业|答案|表情包|梗图|图库|现成|视频|b站|哔哩|bilibili|bv[0-9a-z]{10}", subject):
            create = True
    if not create:
        from .image_generation import animated_request
        if not animated_request(text):return "none"
    from .image_spec import self_subject
    if self_subject(text) or re.search(r"自拍|你(?:自己|本人|的(?:样子|模样|样貌|脸|角|龙角|尾巴|龙尾|翅膀|照片|自拍))|(?:看看|看下|瞅瞅|瞧瞧)你(?:[呀啊呗嘛呢！!？?~～，,。 ]|$)|(?:画|拍).{0,5}(?:大肥龙|肥龙|你)", text):
        return "selfie"
    return "scene"


def generation_note(kind,state=None):
    if kind == "none":
        return ""
    if state is not None and 'persona_status' in state:
        from .persona_authority import role_text
        subject='依据当前人格的外观生成虚拟自拍；人格未给外观时保持未指定，不能自行套用其他人物。' if kind=='selfie' else '按请求的主体和构图创作。'
        return ('\n仅当本轮确实要求创作新图片或动图时，才进入生图；讲过去、引用、取消或询问能力不代表要创作。'+subject+'实际创作使用可用生图能力并返回图片附件，不能用旧图代替。'
            '附图成功后的台词依照本轮图片人格；没有成功就如实说明，不能无图声称已拍好。\n'+role_text('image',state))
    subject = "主体固定为大肥龙本人：成年二次元白色长发龙娘，明显龙角和龙尾，可爱的傲娇表情，虚拟自拍构图。" if kind == "selfie" else "按这次请求的主体和构图创作。"
    return ("\n仅当本轮确实要求创作新图片或动图时才进入生图；讲过去、引用、取消或询问能力按正常文字问答处理。" + subject +
            "默认二次元插画画风，禁止把龙娘画成真人照片。使用可用生图能力生成并返回图片附件；不要调用表情包检索替代、只复述提示词或只承诺稍后生成。"
            "成功附图后配一句本龙拍的/自拍的角色台词，不写工具说明；失败如实说明，不能无图声称拍好了。")
