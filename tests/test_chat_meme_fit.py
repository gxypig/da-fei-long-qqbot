import unittest
from types import SimpleNamespace
from test_maintenance import ROOT
from test_meme_usage import Event
from data.plugins.astrbot_plugin_proactive_agent.meme_usage import MemeUsage
from data.plugins.astrbot_plugin_proactive_agent.meme_index import MemeIndex,speaker_context
from data.plugins.astrbot_plugin_proactive_agent.review_contract import goals,retain_goals,JUDGE,FIRST_DRAFT
from data.plugins.astrbot_plugin_proactive_agent.reply_pipeline import fast_path_issues


class ConversationFit(unittest.TestCase):
    def test_anchored_scene_and_neutral_preferences(self):
        index=MemeIndex([{'phrase':'半场开香槟','meaning':'优势尚未变成胜利就庆祝','usage':'被翻盘时拿来打趣'},
                         {'phrase':'初音梗','meaning':'某个角色','usage':'提前庆祝结果被翻盘的某张图'}])
        def selected(text):
            rows=index.search(text)
            service=object.__new__(MemeUsage);service.rng=lambda:.75
            service.store=SimpleNamespace(rows={},put=lambda *args:None)
            return service.choose(Event(),rows,text)
        self.assertEqual([r['phrase'] for r in selected('我们提前庆祝，结果被对面翻盘')],['半场开香槟'])
        self.assertFalse(selected('认真回答，为什么被翻盘'))
        self.assertFalse(selected('你更喜欢雪天还是晴天'))
        self.assertFalse(selected('给我解释这个错误原因'))
        original='这台服务器怕不是拿土豆供电的吧'
        callback=selected(original)[0]
        self.assertEqual(callback['provenance'],'current_turn')
        self.assertIn(callback['phrase'],original)
        self.assertFalse(selected('他怕不是忘了报告吧'))
        service=object.__new__(MemeUsage);service.rng=lambda:0
        service.store=SimpleNamespace(rows={},put=lambda *args:None)
        weak_fit=[{'phrase':'无关词条','retrieval_kind':'context','retrieval_confidence':'medium'}]
        self.assertFalse(service.choose(Event(),weak_fit,'明天会下雨吗？我没有告诉你我在哪'))

    def test_continuation_requires_same_person_and_fresh_evidence(self):
        event=SimpleNamespace(get_sender_id=lambda:'A',message_obj=SimpleNamespace(message_id='3'))
        row=lambda sender,mid,ts,text:dict(role='user',sender=sender,message_id=mid,time=ts,text=text)
        prior=row('A','1',95,'我们提前庆祝结果被翻盘了')
        current=row('A','3',100,'又来了')
        self.assertEqual(speaker_context(event,[prior,current],100),[prior['text']])
        self.assertFalse(speaker_context(event,[prior,row('B','2',98,'换个话题'),current],100))
        self.assertFalse(speaker_context(event,[prior,current],300))
        index=MemeIndex([{'phrase':'半场开香槟','usage':'提前庆祝','meaning':'被翻盘'}])
        self.assertEqual(index.search('又来了',[prior['text']])[0]['retrieval_kind'],'context')
        self.assertFalse(index.search('好呀',[prior['text']]))

    def test_style_evidence_and_carry_forward(self):
        def correction(category,text):
            return goals({'problems':[dict(category=category,quote=text,reason='与原问题无关',goal='回答用户的偏好')]},text)
        first=correction('formulaic_prose','生活真正的意义')
        second=correction('defensive_framing','我无意冒犯，仅供参考')
        self.assertIn('具体',first[0]['goal']);self.assertIn('选择',second[0]['goal'])
        carried=retain_goals(first,second)
        self.assertEqual([g['category'] for g in carried],['defensive_framing','formulaic_prose'])
        self.assertIn('换一个起笔角度',retain_goals(first,first)[0]['goal'])
        self.assertFalse(goals({'problems':[dict(category='forced_meme',quote='不存在',reason='跳题',goal='直接回答')]},'无此句'))
        self.assertIn('鱼八股',JUDGE);self.assertIn('防御龙',JUDGE);self.assertIn('更正',FIRST_DRAFT)
        def issues(text):
            return fast_path_issues(text,'你喜欢哪个',prediction={'risk':'low'},state={'persona_status':'selected'})
        self.assertIn('expression_review',issues('不是颜色，不是天气，而是生活的意义'))
        self.assertIn('expression_review',issues('我无意冒犯，以下仅供参考'))
        self.assertNotIn('expression_review',issues('还不知道你在哪个城市呀'))
        self.assertNotIn('expression_review',issues('蓝色那件，不是红色那件'))


class BlindRewrite(unittest.IsolatedAsyncioTestCase):
    async def test_second_writer_keeps_the_first_correction_without_seeing_old_drafts(self):
        import json
        from unittest.mock import AsyncMock
        from data.plugins.astrbot_plugin_proactive_agent.conversation_review import bind_request,ReplyReviewer
        def reject(category,quote,goal):
            return {'pass':False,'natural':False,'chat_fit':False,'problems':[{
                'category':category,'quote':quote,'reason':'对方只在问喜欢哪种做法','goal':goal}]}
        first='这道菜承载生活的意义'
        second='我无意冒犯，仅供参考'
        replies=[reject('formulaic_prose',first,'说清选哪种做法'),{'reply':second},
                 reject('defensive_framing',second,''),{'reply':'红烧呀，酱汁拌饭香'},
                 {'pass':True,'natural':True,'chat_fit':True,'problems':[]}]
        model=AsyncMock(side_effect=[json.dumps(v,ensure_ascii=False) for v in replies])
        bind_request('review-fit',['清蒸还是红烧'],False,{}, {'enabled':True,'mode':'all'})
        reviewer=ReplyReviewer(model,lambda *_:None)
        self.assertEqual(await reviewer.review(first,origin='review-fit'),'红烧呀，酱汁拌饭香')
        payload=model.await_args_list[3].args[1]
        self.assertEqual({r['category'] for r in payload['修正目标']},{'defensive_framing','formulaic_prose'})
        for old in (first,second):self.assertNotIn(old,json.dumps(payload,ensure_ascii=False))
        self.assertEqual(model.await_count,5)
