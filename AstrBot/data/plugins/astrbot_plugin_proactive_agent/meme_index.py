"""Local inverted retrieval. Similarity supplies evidence, never permission to joke."""
import copy,math,re,unicodedata
from collections import defaultdict

def fold(value):return unicodedata.normalize('NFKC',str(value or '')).casefold()

def contains(text,phrase):
    text,phrase=fold(text),fold(phrase)
    if not phrase:return False
    if re.search(r'[a-z0-9_]',phrase) and phrase.isascii():
        return bool(re.search(r'(?<![a-z0-9_])'+re.escape(phrase)+r'(?![a-z0-9_])',text))
    return phrase in text

_STOP={'什么','怎么','这个','那个','就是','一个','没有','可以','自己','时候','表示','网友','使用','形容','用来','意思','感觉','不是','还是','一下','然后','因为','所以','现在','已经','今天','真的','一种','别人','这些','大家','的话','的是','的人'}
_CONCEPTS={
    '花钱':('工资','奶茶','消费','花钱','买买买','月光','钱包','剁手','账单','付款'),
    '工作疲惫':('加班','打工','上班','老板','打卡','下班','996','社畜'),
    '游戏失误':('坑队友','团灭','送人头','掉分','零杠','操作失误','打输了'),
    '反复失败':('又失败','怎么又','再次失败','白忙','重来','又输了','努力白费'),
    '拖延':('明天再','下次一定','拖延','鸽了','下回再','改天','迟迟没做'),
    '震惊':('离谱','震惊','惊讶','没想到','竟然','居然','不可思议'),
    '讽刺敷衍':('敷衍','反讽','懒得争','不想争','随你说','反话'),
    '等待':('等了','等半天','加载','排队','还没来','迟到','转圈'),
    '自嘲':('小丑','自嘲','丢脸','尴尬','社死','出丑'),
    '起床过晚':('睡过头','起晚了','晒屁股','睡懒觉','错过闹钟'),
    '临时赶工':('临交卷','赶死线','明早交','赶ddl','临时抱佛脚','通宵赶稿'),
    '提前庆祝':('半场开香槟','提前庆祝','立完flag','话说早了','刚夸完就'),
}

def tokens(text):
    text=fold(text);result=set(re.findall(r'[a-z0-9_]{2,}',text))
    for chunk in re.findall(r'[\u4e00-\u9fff]+',text):
        result.update(chunk[i:i+2] for i in range(len(chunk)-1) if chunk[i:i+2] not in _STOP)
    for concept,cues in _CONCEPTS.items():
        if any(contains(text,cue) for cue in cues):result.add('@'+concept)
    return result

SERIOUS=re.compile(r'救命|急救|去世|自杀|自残|验证码|密码|(?:别|不要|停止).{0,3}(?:开玩笑|玩梗|损我)|认真(?:点|回答|说)|受伤|悲伤|很难过')
PRACTICAL=re.compile(r'帮我(?:排查|排障|报修|报警)|怎么(?:修复|挂号|止血|报案)|(?:请|给我)(?:列出|解释).{0,8}(?:步骤|错误原因)|(?:别闹|不开玩笑|说正事)')
PREFERENCE=re.compile(r'(?:喜欢|偏爱|爱吃|想选|觉得|选哪).{0,24}(?:还是|哪个好|哪款)|(?:哪种|哪个|哪款).{0,10}(?:喜欢|好吃|好看|推荐)')
FACT_QUERY=re.compile(r'(?:今天|明天|后天|这周|周末).{0,12}(?:天气|下雨|降温|下雪|气温|多少度)|(?:天气|气温|票价|路况|汇率|班次).{0,8}(?:怎么样|多少|如何|怎么查)|(?:现在几点|几点发车|怎么找回账号|怎么重置密码)')
CONTINUATION=re.compile(r'^(?:又来了|还在转|还是这样|果然又来了|又是这样|这下好了|又来一次)[呀啊呢啦了吧!！?？。…\s]*$')
_PLAIN_PHRASES=('我觉得','你觉得','不知道','这个时候','是不是','什么意思','的时候','那是什么','原来如此','喜欢这个','你说的是','怎么办','为什么','怎么说','是这样的','原来是','可以用','有点意思','这一点','我也是')

def scene_phrases(text):
    phrases=set()
    for chunk in re.findall(r'[\u3400-\u9fff]{4,}',text[:240]):
        for i in range(len(chunk)-3):
            part=chunk[i:i+4]
            if not any(word in part or part in word for word in _PLAIN_PHRASES):phrases.add(part)
    return sorted(phrases)
# Each row needs both a situation and a turn of events. Only an existing entry
# can supply the meaning. These are retrieval cues, never lines to send.
SCENES=[
    ('半场开香槟',r'提前庆祝|以为稳了|开香槟|庆祝早了',r'翻盘|翻车|结果输|还没结束|被追平|反超'),
    ('临时抱佛脚',r'明[早天]交|今晚截止|明天考试|快交卷|赶ddl',r'没写|没动|没复习|才开始|还没看|空白'),
    ('打工人',r'老板|领导|上班|打卡',r'加班|开会|开个会|下班|周末还|又催'),
    ('谁还有多余资金',r'工资|零花钱|余额|钱包',r'花光|见底|空了|花完|只剩|又没钱'),
    ('电子榨菜',r'吃饭|吃面|午饭|晚饭|干饭',r'追剧|找个视频|看剧|综艺|下饭视频'),
    ('下次一定',r'又鸽|改天|下次|明天再',r'答应|保证|说了几次|又说|鸽了|上次'),
    ('考试周破防',r'考试周|期末|连考',r'崩溃|心态炸|复习不完|科连考|破防'),
    ('寄',r'队友|这局|排位|团战|排到',r'团灭|全倒|又输了|基地没了|被一波'),
]
SCENES=[(name,re.compile(a,re.I),re.compile(b,re.I)) for name,a,b in SCENES]

def speaker_context(event,rows,now):
    sender=str(getattr(event,'get_sender_id',lambda:'')() or '')
    mid=str(getattr(getattr(event,'message_obj',None),'message_id','') or '')
    if not sender:return []
    history=[]
    for row in reversed(rows):
        if mid and str(row.get('message_id') or '')==mid:continue
        if not mid and not history and row is rows[-1] and row.get('text')==event.get_message_str():continue
        if now-float(row.get('time') or 0)>120:break
        if row.get('role')=='assistant':continue
        if str(row.get('sender') or '')!=sender or row.get('management'):break
        if row.get('text'):history.append(str(row['text'])[:300])
        if len(history)==2:break
    return history[::-1]

def strings(value):
    if isinstance(value,str):return [value]
    if isinstance(value,(list,tuple)):return [str(x) for x in value if isinstance(x,str)]
    return []

class MemeIndex:
    def __init__(self,rows):
        self.rows={};self.aliases={};self.postings=defaultdict(set);self.features={};alias_owners=defaultdict(set)
        for row in rows:
            name=fold(row.get('phrase'))
            if not name:continue
            self.rows[name]=copy.deepcopy(row)
            aliases=list(dict.fromkeys([row['phrase']]+strings(row.get('aliases'))))
            self.aliases[name]=aliases
            for alias in aliases:alias_owners[fold(alias)].add(name)
            fields={k:tokens(' '.join(strings(row.get(k)))) for k in ('meaning','usage','intent','tags','keywords','triggers','adaptations','examples')}
            fields['title']=tokens(' '.join(aliases));self.features[name]=fields
            for word in set().union(*fields.values()):self.postings[word].add(name)
        self.idf={word:1+math.log(1+len(self.rows)/(1+len(ids))) for word,ids in self.postings.items()}
        for name,aliases in self.aliases.items():
            self.aliases[name]=[a for a in aliases if fold(a)==name or len(alias_owners[fold(a)])==1]

    def search(self,text,recent=(),*,limit=3,direct_only=False,exclude=()):
        if not direct_only and (SERIOUS.search(str(text)) or PRACTICAL.search(str(text))):return []
        anchor=str(text)[:1000]
        if not direct_only and recent and CONTINUATION.fullmatch(anchor.strip()):
            anchor=str(recent[-1])[:300]
            if SERIOUS.search(anchor) or PRACTICAL.search(anchor):return []
        query=tokens(anchor);context=tokens(' '.join(str(s) for s in recent[-2:])[:600]);excluded=set(exclude)
        phrases=scene_phrases(anchor) if not direct_only else ()
        grounded={name for name,a,b in SCENES if a.search(anchor) and b.search(anchor)} if not direct_only else set()
        candidates=set().union(*(self.postings.get(t,set()) for t in query)) if query else set()
        candidates.update(grounded & self.rows.keys())
        # Single-character titles need a complete query, not substring matches.
        exact=fold(text).strip()
        if exact in self.rows:candidates.add(exact)
        ranked=[]
        for name in candidates-excluded:
            row=self.rows[name];aliases=self.aliases[name];fields=self.features[name]
            direct=any(contains(text,alias) and (len(fold(alias))>=2 or exact==fold(alias)) for alias in aliases)
            if direct_only and not direct:continue
            triggers=[t for t in strings(row.get('triggers')) if len(fold(t))>=2 and contains(anchor,t)]
            aligned=name in grounded
            allwords=set().union(*fields.values());overlap=query&allwords;literal={t for t in overlap if not t.startswith('@')};concepts={t for t in overlap if t.startswith('@')}
            concrete_scene='@起床过晚' in concepts
            # A category synonym alone does not make an unrelated joke relevant.
            if not direct and not triggers and not aligned and not (len(literal)>=2 or concepts and literal or concrete_scene):continue
            scene=query&(fields['usage']|fields['intent']|fields['triggers']|fields['tags']|fields['keywords']|fields['examples'])
            if not direct and not triggers and not aligned and not scene:continue
            score=sum(self.idf.get(t,0)*(2 if t in scene else 1) for t in overlap)+.2*len(context&allwords)
            if not direct and not triggers and not aligned and not concrete_scene and (score<3 or len(literal)/max(1,len(query))<.15):continue
            cues=sorted((w for w in scene if not w.startswith('@')),key=lambda w:(-self.idf.get(w,0),w))
            rare=[w for w in cues if len(self.postings[w])<=max(2,len(self.rows)*.025)]
            keywords=[k for k in strings(row.get('keywords')) if len(k)>=3 and contains(anchor,k)]
            identity_fields=fields['title']|fields['intent']|fields['keywords']
            specific=[w for w in rare if w in identity_fields and w not in {'你觉','觉得','我喜','喜欢','还有','我说','怎么'}]
            # Contiguous wording in usage is stronger evidence than two
            # unrelated bigrams drawn from a long history or origin story.
            usage=str(row.get('intent') or '')+' '+str(row.get('usage') or '')
            shared=next((s for s in phrases if s in usage and any(w in s for w in rare)),None) if rare else None
            confidence=('strong' if direct or triggers or aligned or (keywords and specific)
                        else 'medium' if shared or (specific and concepts) or len(specific)>=2 else 'weak')
            reason='原词或别名直接出现' if direct else ('事件和转折均符合该梗的用法' if aligned else '适用情境触发：'+'、'.join(triggers[:3]) if triggers else '语境线索：'+'、'.join((keywords+cues+sorted(concepts))[:6]))
            if shared:score+=8;reason+='，用法与原话相合：'+shared
            if aligned:score+=100
            if exact==name:score+=150
            out={**row,'retrieval_kind':'direct' if direct else 'context','retrieval_reason':reason,
                'retrieval_confidence':confidence,'retrieval_anchor':anchor[:180],
                'retrieval_score':round(score,3),'applicable':row.get('intent') or row.get('usage') or '',
                'avoid':row.get('avoid') or '语境不明确、严肃求助或对方要求停下时不用'}
            ranked.append(((int(direct),int(bool(triggers)),{'strong':2,'medium':1,'weak':0}[confidence],score),out))
        ranked.sort(key=lambda pair:(pair[0],pair[1]['phrase']),reverse=True)
        return [copy.deepcopy(row) for _,row in ranked[:limit]]
