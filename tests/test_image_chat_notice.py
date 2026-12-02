import unittest
from types import SimpleNamespace

from test_reply_pipeline import plugin,event
from astrbot.core.agent.message import Message,TextPart
from astrbot.core.provider.entities import LLMResponse
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Image,Plain
from test_round8_visual import Event
from data.plugins.astrbot_plugin_proactive_agent import image_notice as notices
from data.plugins.astrbot_plugin_proactive_agent.image_followup import continuation
from data.plugins.astrbot_plugin_proactive_agent.image_spec import followup_request
from data.plugins.astrbot_plugin_proactive_agent.visual_intent import generation_kind


class ImageNotices(unittest.IsolatedAsyncioTestCase):
    def test_category_rotation_and_idempotence(self):
        p=plugin()
        for reason,request,animated,pool in [
            ('render_connection_lost','来张自拍',False,notices.SELFIES),
            ('image_quality_rejected','画只鸟',False,notices.DRAWINGS),
            ('request_rejected','来张自拍',False,notices.DECLINES),
            ('rate_limited','录一段视频',True,notices.ANIMATIONS),
            ('render_timeout','来张合照',False,notices.GROUP_PHOTOS),
            ('image_reference_missing','照着原图画',False,notices.REFERENCES)]:
            cycle=[]
            for _ in pool:
                e=event(request)
                line=notices.image_text(reason,animated=animated,event=e,plugin=p)
                self.assertEqual(line,notices.image_text(reason,animated=animated,event=e,plugin=p))
                cycle.append(line)
            self.assertCountEqual(cycle,pool)

    async def test_plain_chat_failure_is_replaced_before_delivery_and_history(self):
        for request,draft in [('发你和大肥鱼的泳装照','本龙和大肥鱼的泳装合照现在还没有，发不了啦'),
                              ('那现在去拍','本龙和大肥鱼的泳装合照这次还没生成出来，暂时发不了啦')]:
            p=plugin();e=event(request)
            r=LLMResponse(role='assistant',completion_text=draft,result_chain=MessageChain([Plain(draft)]))
            history=SimpleNamespace(messages=[Message(role='assistant',content=[TextPart(text=draft)])])
            await p.prepare_chat_punctuation(e,history,r)
            await p.review_agent_reply(e,history,r)
            self.assertIn(r.completion_text,notices.GROUP_PHOTOS)
            self.assertEqual(r.completion_text,r.result_chain.chain[0].text)
            self.assertEqual(r.completion_text,history.messages[-1].content[-1].text)
            p._reviewer.review.assert_not_awaited()

    def test_normal_delivery_quotes_diagnostics_and_unrelated_failures(self):
        p=plugin();e=event('给我拍张照')
        r=LLMResponse(role='assistant',completion_text='这次没拍好',result_chain=MessageChain([Image(file='test.png')]))
        self.assertIsNone(notices.chat_notice(p,e,r,r.completion_text,'chat'))
        for request,draft in [('为什么图片生成失败了','图片生成失败，因为设置有误'),
                              ('昨天那部电影拍得如何','导演没能拍出想要的画面'),
                              ('搜一下这个梗','这次没拿到结果')]:
            self.assertIsNone(notices.chat_notice(p,event(request),None,draft,'chat'))
        e.set_extra('qqbot_character',{'verbatim_text':'这次没拍成'})
        self.assertIsNone(notices.chat_notice(p,e,None,'这次没拍成','chat'))

    async def test_reviewer_cannot_restore_the_report_in_history_or_style_learning(self):
        p=plugin();p.config['review_policy']='all'
        p._reviewer.review.return_value='这次没拿到图，暂时发不了啦'
        e=event('来张自拍')
        draft='你这要求倒挺会挑时候'
        r=LLMResponse(role='assistant',completion_text=draft,result_chain=MessageChain([Plain(draft)]))
        history=SimpleNamespace(messages=[Message(role='assistant',content=[TextPart(text=draft)])])
        await p.review_agent_reply(e,history,r)
        self.assertIn(r.completion_text,notices.SELFIES)
        self.assertEqual(history.messages[-1].content[-1].text,r.completion_text)
        p._learning.enqueue_review.assert_not_called()

    def test_reference_can_resume_but_other_jokes_never_resubmit(self):
        origin='test:FriendMessage:one'
        for line in notices.REFERENCES+notices.DECLINES+notices.SELFIES:
            req=SimpleNamespace(contexts=[{'role':'user','content':'画张红鸟图'},
                {'role':'assistant','content':line}],image_urls=['fresh.png'])
            self.assertEqual(bool(followup_request(Event(origin=origin),req)),line in notices.REFERENCES)
            self.assertFalse(continuation(Event('快画吧',origin=origin),req))
        self.assertNotEqual(generation_kind('发你和大肥鱼的泳装照'),'none')
        self.assertEqual(generation_kind('转发你和朋友之前的合照'),'none')
