import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from test_maintenance import Main
from test_round8_visual import Event
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Plain
from astrbot.core.agent.message import Message, TextPart
from astrbot.core.provider.entities import LLMResponse
from data.plugins.astrbot_plugin_proactive_agent.conversation_review import ReplyReviewer, bind_request
from data.plugins.astrbot_plugin_proactive_agent.failure_policy import (
    CASUAL_LINES, GENTLE_LINES, STOP_LINES, failure_reply, native_error_notice)
from data.plugins.astrbot_plugin_proactive_agent.review_input import bind_current, search_evidence
from data.plugins.astrbot_plugin_proactive_agent.review_contract import reply_urls
from data.plugins.astrbot_plugin_proactive_agent.visual_intent import generation_kind


DRAGON = {'persona_status': 'selected', 'persona_prompt': '你叫大肥龙，是成年白毛龙娘'}
PASS = {'pass': True, 'natural': True, 'chat_fit': True, 'problems': []}


def search_turn(url, call_id='search'):
    return [
        Message(role='user', content='查一下这条资料'),
        Message(role='assistant', tool_calls=[{'id': call_id, 'function': {
            'name': 'web_search_deepseek', 'arguments': '{}'}}]),
        Message(role='tool', tool_call_id=call_id, content=[TextPart(text=json.dumps(
            {'results': [{'title': '资料', 'url': url, 'snippet': '一段摘要'}]}))]),
    ]


class Recovery(unittest.TestCase):
    def test_line_bags_and_cached_event(self):
        plugin = SimpleNamespace()
        for mood, lines in [('neutral', CASUAL_LINES), ('serious', GENTLE_LINES), ('stop', STOP_LINES)]:
            last = None
            for _ in range(3):
                cycle = []
                for _ in lines:
                    event = Event()
                    state = {**DRAGON, 'mood': mood}
                    line = failure_reply(plugin, event, state)
                    self.assertEqual(failure_reply(plugin, event, state), line)
                    self.assertNotEqual(line, last)
                    last = line
                    cycle.append(line)
                self.assertCountEqual(cycle, lines)

    def test_native_failure_before_character_hook_and_after_receipt(self):
        event = Event()
        event.set_extra('qqbot_native_persona', {'binding': DRAGON})
        trace = SimpleNamespace(event=event, target=True, delivered=False)
        response = SimpleNamespace(data={'chain': 'internal transport error'})
        plugin = SimpleNamespace(review_policy_version=lambda: 1, _audit=lambda *_: None)
        self.assertTrue(native_error_notice(plugin, trace, response))
        self.assertIn(response.data['chain'].chain[0].text, CASUAL_LINES)
        self.assertIn(failure_reply(plugin, Event('很难过'), {}), GENTLE_LINES)
        self.assertIn(failure_reply(plugin, Event('别拿我开涮'), {}), STOP_LINES)
        trace.delivered = True
        self.assertFalse(native_error_notice(plugin, trace, response))
        optional = Event()
        optional.set_extra('qqbot_character', {**DRAGON, 'proactive': True})
        self.assertFalse(native_error_notice(plugin, SimpleNamespace(event=optional, target=True, delivered=False), response))
        self.assertEqual(failure_reply(plugin, Event(), {'persona_status':'selected',
            'persona_prompt':'另一人格','persona_fallbacks':{'reply_failure':'自定义台词'}}), '自定义台词')

    def test_admission_scope(self):
        for text in ('你能不能把这个鸟变成漫画形象？', '来个三人同框'):
            self.assertEqual(generation_kind(text), 'scene', text)
        for text in ('怎么把这只鸟变成漫画', '不要把这只鸟变成漫画', '他说来个三人同框',
                     '来个三人同框的教程', '把这只鸟变成漫画形象是什么意思'):
            self.assertEqual(generation_kind(text), 'none', text)

    def test_search_binding_and_markdown(self):
        rows = search_turn('https://example.org/old') + search_turn('https://example.org/new')
        rows.append(Message(role='tool', tool_call_id='different', content=rows[-1].content))
        expected = [{'url':'https://example.org/new', 'title':'资料', 'snippet':'一段摘要'}]
        self.assertEqual(search_evidence(rows), expected)
        self.assertEqual(search_evidence([row.model_dump() for row in rows]), expected)
        self.assertFalse(search_evidence(rows[4:]))
        self.assertFalse(search_evidence(rows+[Message(role='user',content='新的问题')]))
        urls = ['https://example.org/a_(b)', 'https://example.org/c']
        self.assertEqual(reply_urls(f'[甲]({urls[0]})、[乙]({urls[1]})。'), urls)
        self.assertEqual(reply_urls(' '.join(urls)), urls)


class ReviewHook(unittest.IsolatedAsyncioTestCase):
    async def test_local_exhaustion_is_not_resubmitted_to_unavailable_model(self):
        plugin = object.__new__(Main)
        plugin.config = {'reply_review_enabled':True, 'review_policy':'all'}
        plugin._audit = lambda *_: None
        plugin._reviewer = SimpleNamespace(review=AsyncMock(side_effect=AssertionError('unexpected call')))
        event = Event('你好', origin='test:FriendMessage:local')
        event.set_extra('qqbot_character', dict(DRAGON))
        event.set_extra('qqbot_local_repair_used', True)
        line = await plugin.repair_local_output(event, 'Error: timeout', ['internal_error'])
        self.assertIn(line, CASUAL_LINES)
        response = LLMResponse(role='assistant',completion_text=line,result_chain=MessageChain([Plain(line)]))
        await plugin.review_agent_reply(event, SimpleNamespace(messages=[]), response)
        self.assertEqual(event.get_extra('qqbot_final_text'), line)
        self.assertEqual(event.get_extra('qqbot_send_path'), 'template_receipt')
        plugin._reviewer.review.assert_not_awaited()

    async def test_search_rewrite_and_independent_recheck(self):
        url = 'https://example.org/a_(b)'
        draft = f'可以读[资料]({url})'
        corrected = f'资料在这 {url}'
        generate = AsyncMock(side_effect=[json.dumps({'pass':False,'natural':False,'chat_fit':True,
            'problems':[{'category':'format','quote':'可以读','reason':'改为直接给出处','goal':'直接给出处'}]}),
            json.dumps({'reply':corrected}), json.dumps(PASS)])
        plugin = object.__new__(Main)
        plugin.config = {'reply_review_enabled': True, 'review_policy': 'all'}
        plugin._audit = lambda *_: None
        plugin._reviewer = ReplyReviewer(generate, plugin._audit)
        plugin.review_context = lambda *_: []
        plugin.review_mode = lambda *_: 'chat'
        event = Event('查一下这条资料', origin='test:FriendMessage:hook')
        event.get_group_id = lambda: ''
        event.get_platform_id = lambda: 'test'
        event.set_extra('qqbot_character', dict(DRAGON))
        bind_request(event.unified_msg_origin, [], False, dict(DRAGON))
        bind_current(event)
        response = LLMResponse(role='assistant',completion_text=draft,result_chain=MessageChain([Plain(draft)]))
        messages = search_turn(url)+[Message(role='assistant',content=[TextPart(text=draft)])]
        await plugin.review_agent_reply(event, SimpleNamespace(messages=messages), response)
        self.assertEqual(response.completion_text, corrected)
        self.assertEqual(messages[-1].content[-1].text, corrected)
        self.assertEqual(generate.await_count, 3)
        for call in generate.await_args_list:
            data = call.args[1]
            sources = next(v for k,v in data.items() if k.startswith('本轮搜索返回'))
            self.assertEqual(sources[0]['url'], url)
            self.assertEqual(data['不可改变的事实']['网址'], [url])
