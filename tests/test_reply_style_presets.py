import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from test_maintenance import Main
from test_persona_registry import Manager
from test_round8_visual import Event
from data.plugins.astrbot_plugin_proactive_agent import style_presets as styles
from data.plugins.astrbot_plugin_proactive_agent.persona_registry import PersonaRegistry, PersonaConflict, PURPOSES
from data.plugins.astrbot_plugin_proactive_agent.conversation_review import ReplyReviewer, bind_request
from data.plugins.astrbot_plugin_proactive_agent.exchange_state import Exchanges
from data.plugins.astrbot_plugin_proactive_agent.failure_policy import failure_reply
from data.plugins.astrbot_plugin_proactive_agent.image_notice import image_text, notice_in_history, REFERENCES
from data.plugins.astrbot_plugin_proactive_agent.reply_pipeline import fast_path_issues
from data.plugins.astrbot_plugin_proactive_agent.send_checks import normalize, issues


class StylePresets(unittest.IsolatedAsyncioTestCase):
    async def test_writer_uses_selected_review_and_one_relevant_language_example(self):
        daily=self.binding()
        await self.switch('classical')
        classical=self.binding()
        self.assertIn(styles.REVIEW,classical['persona_runtime_views']['chat'])
        self.assertIn(styles.CLASSIC_CASUAL,classical['persona_runtime_views']['chat'])
        self.assertNotIn(styles.CASUAL,classical['persona_runtime_views']['chat'])
        preset={**styles.defaults()['items']['classical'],'expression':'用户写的表达要求','review':'用户写的成文要求'}
        edited=styles.bind({'persona_prompt':'自设','persona_version':'v','persona_variants':dict.fromkeys(PURPOSES,'自设')},'mine',preset)
        self.assertIn('用户写的表达要求',edited['persona_runtime_views']['chat'])
        self.assertIn('用户写的成文要求',edited['persona_runtime_views']['chat'])
        for text,scene in [('你这句话什么意思呀','clarify'),('你刚才发的是什么','share'),('你喜欢冬天还是春天','preference'),('晚安','chat')]:
            prompt=styles.finish_generation_prompt('原提示',classical,text)
            self.assertTrue(prompt.endswith(styles._CLASSIC_EXAMPLES[scene]))
            self.assertEqual(sum(example in prompt for example in styles._CLASSIC_EXAMPLES.values()),1)
            self.assertEqual(styles.finish_generation_prompt('原提示',daily,text),'原提示')
            self.assertEqual(styles.finish_generation_prompt('原提示',{**classical,'verbatim_text':text},text),'原提示')
        serious=styles.finish_generation_prompt('原提示',{**classical,'mood':'serious'},'能帮帮我吗')
        self.assertFalse(any(example in serious for example in styles._CLASSIC_EXAMPLES.values()))

    def test_clarification_uses_only_adjacent_plain_reply_or_explicit_quote(self):
        from data.plugins.astrbot_plugin_proactive_agent.review_input import clarification,previous_answer,current_message
        from astrbot.api.message_components import Reply
        self.assertTrue(clarification('刚才那句话是啥意思'))
        self.assertTrue(clarification('刚才那句是说我猜对了？'))
        self.assertTrue(clarification('什么意思呀？能不能说得简单一点'))
        self.assertFalse(clarification('“时雨”这个词是什么意思'))
        context=[{'role':'assistant','content':[{'type':'text','text':'旧话'}]}]
        self.assertEqual(previous_answer(context),'旧话')
        for later in ({'role':'user','content':'别人的话'},{'role':'tool','content':'结果'},
                      {'role':'assistant','content':'工具前缀','tool_calls':[{}]},
                      {'role':'assistant','content':[{'type':'image_url','image_url':{}}]}):
            self.assertEqual(previous_answer(context+[later]),'')
        event=Event('没听懂')
        event.message_obj.message=[Reply(id='123',message_str='被引用的是这一句')]
        self.assertEqual(current_message(event)['quote'],{'message_id':'123','text':'被引用的是这一句'})

    def test_off_topic_provider_trailer_cannot_take_direct_path(self):
        from data.plugins.astrbot_plugin_proactive_agent.send_checks import TRAILER_ISSUE,check_chat_trailers
        question='明天再做也行吗'
        state={'check_chat_trailers':check_chat_trailers(question,[])}
        text='明日亦可高清毛片'
        self.assertIn(TRAILER_ISSUE,fast_path_issues(text,question,state=state,prediction={'risk':'low'}))
        self.assertNotIn(TRAILER_ISSUE,issues('其言曰“'+text+'”',state=state))
        self.assertNotIn(TRAILER_ISSUE,issues(text,state={**state,'verbatim_text':text}))
        self.assertNotIn(TRAILER_ISSUE,issues('这条广告写的是高清毛片',state=state))
        self.assertFalse(check_chat_trailers('这句广告是什么意思',[]))

    def test_plain_chat_projection_preserves_edits_and_keeps_full_view_for_other_scenes(self):
        from data.plugins.astrbot_plugin_proactive_agent.persona_projection import binding_projection
        from data.plugins.astrbot_plugin_proactive_agent.persona_authority import review_persona
        master='【角色】\n听雨\n【B站评论回复场景】\n只在站内\n【管理回执与发送前编辑场景】\n校验事实\n【自设】\n保留此段'
        base={**binding_projection(master,{'review':'管理员审阅补充'}),'persona_prompt':master,
              'persona_version':'v','persona_variants':dict.fromkeys(PURPOSES,master)}
        state=styles.bind(base,'classical',styles.defaults()['items']['classical'])
        compact=review_persona(state,plain_chat=True)
        for preserved in ('听雨','校验事实','保留此段','管理员审阅补充',styles.CLASSIC_REVIEW):
            self.assertIn(preserved,compact)
        self.assertNotIn('只在站内',compact)
        self.assertIn('只在站内',review_persona(state))

    def test_share_question_uses_scoped_confirmed_record_and_respects_quote(self):
        from data.plugins.astrbot_plugin_proactive_agent.review_input import share_followup,share_receipts
        from unittest.mock import Mock
        self.assertTrue(share_followup('肥龙，你发的什么东西啊？'))
        self.assertTrue(share_followup('你刚才发我的是什么呀'))
        self.assertFalse(share_followup('今天发生了什么'))
        self.assertFalse(share_followup('你发现了什么规律'))
        ledger=Mock();ledger.recent.return_value=[{'message_id':'1','text':'甲 https://example.invalid/1'},
            {'message_id':'2','text':'乙 https://example.invalid/2'}]
        self.assertEqual(share_receipts(ledger,'group','cid','1'),['甲 https://example.invalid/1'])
        ledger.recent.assert_called_once_with('group','cid',include_history=True)
        self.assertEqual(share_receipts(ledger,'group','cid','unknown'),[])

    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.manager = Manager()
        self.registry = PersonaRegistry(Path(folder.name) / 'personas.json', self.manager, AsyncMock(), owner_id='dragon')
        self.registry.use_style_presets = True
        await self.registry.start()
        self.addAsyncCleanup(self.registry.close)

    def binding(self):
        return self.registry.binding('dragon', '你叫大肥龙，是成年白毛龙娘')

    async def switch(self, key):
        catalog = self.registry.preset_catalog()
        return await self.registry.change_preset('dragon', 'preset_select', key, None, catalog['revision'])

    async def test_switch_pins_one_version_across_scenes_and_restart(self):
        daily = self.binding()
        await self.switch('classical')
        classic = self.binding()
        self.assertNotEqual(classic['persona_version'], daily['persona_version'])
        self.assertEqual(daily['persona_prompt'], classic['persona_prompt'])
        for scene in PURPOSES:
            self.assertIn(styles.CASUAL, daily['persona_runtime_views'][scene])
            self.assertNotIn(styles.CLASSIC, daily['persona_runtime_views'][scene])
            self.assertIn(styles.CLASSIC, classic['persona_runtime_views'][scene])
        self.assertIn(styles.CLASSIC_REVIEW, classic['persona_runtime_views']['review'])
        with self.assertRaises(PersonaConflict):
            await self.registry.change_preset('dragon', 'preset_select', 'daily', None, 0)
        again = PersonaRegistry(self.registry.path, Manager(), AsyncMock(), owner_id='dragon')
        again.use_style_presets = True
        await again.start()
        try:
            self.assertEqual(again.binding('dragon', daily['persona_prompt']), classic)
        finally:
            await again.close()

    async def test_add_edit_isolation_and_invalid_fields(self):
        draft = {**styles.defaults()['items']['daily'], 'name':'独立人格', 'character':'山居药师', 'scenes':{'image':'只画草木'}}
        created = await self.registry.change_preset('dragon', 'preset_add', None, draft, 0)
        self.assertEqual(created['active'], 'daily')
        await self.switch(created['key'])
        state = self.binding()
        self.assertEqual(state['persona_prompt'], '山居药师')
        self.assertIn('只画草木', state['persona_runtime_views']['image'])
        self.assertNotIn('只画草木', state['persona_runtime_views']['chat'])
        self.assertNotIn('persona_preset', self.registry.binding('second', '另一人'))
        self.assertNotIn('persona_preset', self.registry.binding('dragon', '', 'disabled'))
        with self.assertRaises(ValueError):
            await self.registry.change_preset('dragon','preset_edit',created['key'],{**draft,'scenes':{'admin':'x'}},2)
        await self.registry.change_preset('dragon','preset_edit',created['key'],{**draft,'expression':'惜字如金'},2)
        self.assertIn('惜字如金',self.binding()['persona_runtime_views']['chat'])
        self.assertNotEqual(state['persona_version'],self.binding()['persona_version'])

    async def test_failed_save_and_pending_write_do_not_expose_selection(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def fail():
            started.set()
            await release.wait()
            raise OSError('disk unavailable')
        original = self.registry._save
        self.registry._save = fail
        try:
            pending = asyncio.create_task(self.switch('classical'))
            await started.wait()
            self.assertEqual(self.binding()['persona_preset'], 'daily')
            release.set()
            with self.assertRaises(OSError):
                await pending
            self.assertEqual(self.registry.preset_catalog()['revision'], 0)
        finally:
            self.registry._save = original

    async def test_strict_judge_rewrites_despite_global_review_off(self):
        await self.switch('classical')
        state = self.binding()
        systems = []
        async def gen(system, payload, origin, **kwargs):
            systems.append(system)
            if '修正目标' in payload:
                return json.dumps({'reply':'吾独爱雨，宜高卧听檐声'})
            return json.dumps({'pass':True,'natural':True,'chat_fit':True,'problems':[]})
        origin = 'synthetic:FriendMessage:style'
        bind_request(origin, [], False, state)
        reviewer = ReplyReviewer(gen, lambda *args:None, enabled=lambda:False)
        result = await reviewer.review('我觉得下雨天不错哦',origin=origin,character=state)
        self.assertEqual(result, '吾独爱雨，宜高卧听檐声')
        self.assertEqual(len(systems), 2)
        self.assertIn(styles.CLASSIC_REVIEW, systems[-1])
        self.assertIn(styles.CLASSIC, systems[0])
        self.assertIn('重新回答原始对话',systems[0])
        self.assertEqual(reviewer.stats['guard_rejections'],1)
        self.assertIn('classical_language_review', fast_path_issues(result,'雨好',state=state,prediction={'risk':'low'}))

    async def test_second_wording_requires_its_own_exact_independent_verdict(self):
        from data.plugins.astrbot_plugin_proactive_agent.conversation_review import ReviewUnavailable
        await self.switch('classical')
        state=self.binding()
        for alternate,identity,approval,expected in (
                ('吾独爱雨','B',True,'吾独爱雨'),
                ('吾独爱雨','A',True,None),
                ('吾独爱雨','B','true',None),
                ('我觉得下雨很棒','B',True,None),
                ('吾独爱雨 https://example.invalid/added','B',True,None)):
            with self.subTest(alternate=alternate,identity=identity,approval=approval):
                calls=[]
                async def generate(system,payload,origin,**kwargs):
                    calls.append(payload)
                    if len(calls)==1:
                        self.assertIn('修正目标',payload)
                        return json.dumps({'reply':'吾爱雪','alternate':alternate})
                    if len(calls)>2:raise ValueError('no additional candidate')
                    return json.dumps({'pass':False,'natural':True,'chat_fit':False,'problems':[],
                        'alternative':{'id':identity,'pass':approval,'natural':True,'chat_fit':True,'problems':[]}})
                reviewer=ReplyReviewer(generate,lambda *args:None)
                if expected:
                    self.assertEqual(await reviewer.review('我觉得下雨天不错哦',origin='test',character=state),expected)
                    self.assertEqual(len(calls),2)
                    self.assertEqual(calls[1]['备选文字B'],expected)
                else:
                    with self.assertRaises(ReviewUnavailable):
                        await reviewer.review('我觉得下雨天不错哦',origin='test',character=state)
                    if alternate.startswith('我觉得') or 'https:' in alternate:
                        self.assertNotIn('备选文字B',calls[1])

    async def test_quotes_punctuation_and_optional_first_turn(self):
        state = self.binding()
        self.assertEqual(normalize('咦。真有？？！！',state),'咦\n真有？？！！')
        self.assertEqual(normalize('。',state),'')
        self.assertNotIn('.',normalize('Sure. Why?',state))
        self.assertEqual(normalize('值 2.5，见 https://example.org/a.png',state),'值 2.5，见 https://example.org/a.png')
        e = Event('今晚好闲');ex = Exchanges()
        self.assertIn('第一轮',ex.prepare(e,state))
        body, decision = ex.parse(e,'[[K]]')
        self.assertEqual((body,decision['action']),('','skip'))
        await self.switch('classical')
        state = self.binding()
        self.assertFalse(issues('其言曰“我觉得这个不错。”',state=state))
        self.assertFalse(issues('这个。',state={**state,'verbatim_text':'这个。'}))
        self.assertTrue(issues('我觉得这个不错',state=state))

    async def test_classical_templates_respect_context_and_early_native_binding(self):
        await self.switch('classical')
        state=self.binding()
        plugin=SimpleNamespace()
        for text,group in [('晚安','night'),('谢谢','thanks'),('我是故意逗你的','teasing')]:
            e=Event(text);e.set_extra('qqbot_native_persona',{'binding':state})
            self.assertIn(failure_reply(plugin,e,{}),styles.CLASSIC_REPLIES[group])
        e=Event('给我画一幅');e.set_extra('qqbot_native_persona',{'binding':state})
        line=image_text('image_reference_missing',plugin=plugin,event=e)
        self.assertTrue(notice_in_history(line,REFERENCES))
        self.assertIn(line,styles.CLASSIC_NOTICES['REFERENCES'])
