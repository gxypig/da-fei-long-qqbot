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
        self.assertEqual(len(systems), 3)
        self.assertIn(styles.CLASSIC_REVIEW, systems[-1])
        self.assertIn(styles.CLASSIC, systems[1])
        self.assertIn('classical_language_review', fast_path_issues(result,'雨好',state=state,prediction={'risk':'low'}))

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
