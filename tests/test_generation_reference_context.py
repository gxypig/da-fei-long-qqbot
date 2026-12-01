import base64
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from test_round8_visual import Event
import test_round13_images as image_tests
from test_round13_images import PLAN, PASS, answer, llm, picture
from PIL import Image as PILImage
from astrbot.api.message_components import Image, Plain, Reply
from data.plugins.astrbot_plugin_proactive_agent import image_web_reference as web
from data.plugins.astrbot_plugin_proactive_agent import failure_policy as failure
from data.plugins.astrbot_plugin_proactive_agent.image_generation import generate
from data.plugins.astrbot_plugin_proactive_agent.image_spec import generation_references
from data.plugins.astrbot_plugin_proactive_agent.incoming_visual import IncomingVisual
from data.plugins.astrbot_plugin_proactive_agent.image_followup import continuation
from data.plugins.astrbot_plugin_proactive_agent.visual_intent import generation_kind


class ReferenceCases(unittest.IsolatedAsyncioTestCase):
    setup_flow = image_tests.Flow.setup_flow

    def setUp(self):
        self.setup_flow([answer(picture())], [PASS])
        self.plan = {**PLAN, 'subject_self': False, 'camera_mode':'scene'}
        self.provider.text_chat.side_effect = [llm(self.plan),llm(PASS)]
        self.service = self.plugin._incoming_visual = IncomingVisual(self.plugin)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.paths = []
        for color in ('red','blue','green'):
            path = Path(folder.name)/(color+'.png')
            with PILImage.new('RGB',(128,128),color) as img:img.save(path)
            self.paths.append(str(path.resolve()))

    async def test_quoted_three_images_are_in_the_edit_and_verification_in_order(self):
        parts = [Image.fromFileSystem(path) for path in self.paths]
        reply = Reply(id='101',chain=[Plain('衣服都按原图'),*parts],sender_id='different')
        event = Event('大肥龙，把这三个画在一起',extra=[reply])
        self.assertEqual(generation_kind(event.text),'scene')
        result = await generate(self.plugin,self.provider,event)
        self.assertTrue(result.qqbot_generated_image)
        files = self.edit.await_args.kwargs['image']
        self.assertEqual(len(files),3)
        colors = [PILImage.open(io.BytesIO(f[1])).getpixel((0,0))[:3] for f in files]
        self.assertEqual(colors,[(255,0,0),(0,0,255),(0,128,0)])
        planner,verifier=self.provider.text_chat.await_args_list
        self.assertIn('衣服都按原图',planner.kwargs['prompt'])
        self.assertEqual(verifier.kwargs['image_urls'][1:],planner.kwargs['image_urls'])

    async def test_id_only_reply_preserves_scope_and_outranks_incidental_images(self):
        source=Event(images=[Image.fromFileSystem(p) for p in self.paths],sender='owner',mid='101')
        self.service.observe(source)
        reply=Reply(id='101')
        event=Event('照着引用画一张',extra=[reply])
        req=SimpleNamespace(image_urls=['irrelevant.png'])
        self.assertEqual(await generation_references(event,req,self.plugin),self.paths)
        other=Event(event.text,origin='bot:GroupMessage:other',extra=[reply])
        other.get_group_id=lambda:'other'
        other.bot=SimpleNamespace(call_action=AsyncMock(return_value={'message_id':101,'group_id':'original',
            'message':[{'type':'image','data':{'url':'https://example.org/ref.png'}}]}))
        self.assertEqual(await generation_references(other,req,self.plugin),[])
        other.bot.call_action.return_value['group_id']='other'
        self.assertEqual(await generation_references(other,req,self.plugin),['https://example.org/ref.png'])

    async def test_four_second_split_uses_speakers_bird_even_with_another_picture(self):
        now=[100.]
        self.service.clock=lambda:now[0]
        self.service.observe(Event(images=[Image.fromFileSystem(self.paths[0])]))
        now[0]+=2
        self.service.observe(Event(images=[Image.fromFileSystem(self.paths[1])],sender='someone_else'))
        now[0]+=2
        event=Event('你能不能把这个鸟变成漫画形象？',mid='caption')
        event.set_extra('qqbot_generation_request',SimpleNamespace(image_urls=[self.paths[1]],contexts=[]))
        await generate(self.plugin,self.provider,event)
        raw=self.edit.await_args.kwargs['image'][0][1]
        self.assertEqual(PILImage.open(io.BytesIO(raw)).getpixel((0,0))[:3],(255,0,0))

    async def test_search_selection_only_sends_chosen_bytes_alongside_users_image(self):
        event=Event('搜一下 Gemini 猫娘，把她和原图角色画在一起',images=[Image.fromFileSystem(self.paths[0])])
        query='Gemini猫娘'
        options=[(query,'错误封面',Path(self.paths[1]).read_bytes()),(query,'角色立绘',Path(self.paths[2]).read_bytes())]
        self.provider.text_chat.side_effect=[llm({**self.plan,'reference_queries':[query]}),
            llm({**self.plan,'selected_indices':[3]}),llm(PASS)]
        with patch.object(web,'candidates',AsyncMock(return_value=options)):
            await generate(self.plugin,self.provider,event)
        files=self.edit.await_args.kwargs['image']
        self.assertEqual(len(files),2)
        self.assertEqual(files[-1][1],options[-1][-1])
        self.assertEqual(self.provider.text_chat.await_args.kwargs['image_urls'][-1].split(',')[1],
                         base64.b64encode(files[-1][1]).decode())

    async def test_unverified_search_never_renders(self):
        event=Event('先搜一下 Gemini 猫娘再画')
        self.assertEqual(generation_kind(event.text),'scene')
        query='Gemini猫娘'
        self.provider.text_chat.side_effect=[llm({**self.plan,'reference_queries':[query]}),
                                            llm({**self.plan,'selected_indices':[]})]
        with patch.object(web,'candidates',AsyncMock(return_value=[(query,'封面',picture())])):
            with self.assertRaisesRegex(ValueError,'image_web_reference_missing'):
                await generate(self.plugin,self.provider,event)
        self.create.assert_not_awaited()
        self.edit.assert_not_awaited()

    def test_contextual_lines(self):
        for text,lines in [('刚才故意逗你的',failure.TEASING_LINES),('怎么选？',failure.QUESTION_LINES),
                           ('谢谢啦',failure.THANKS_LINES),('晚安呀',failure.NIGHT_LINES),
                           ('很难过',failure.GENTLE_LINES),('别拿我开涮',failure.STOP_LINES)]:
            self.assertIn(failure.failure_reply(self.plugin,Event(text),{'persona_prompt':'白毛龙娘'}),lines)

    def test_search_result_reuse_is_scoped_to_this_topic_and_conversation(self):
        from test_reply_failure_recovery import search_turn
        event=Event('去搜一下 Gemini 猫娘的形象')
        messages=search_turn('https://example.org/character')
        messages[-1].content[0].text='{"results":[{"url":"https://example.org/character","title":"Gemini 猫娘角色立绘","snippet":"资料"}]}'
        web.remember(self.plugin,event,messages)
        same=Event('画一张Gemini娘的合照',sender='other')
        self.assertEqual(web.receipts(self.plugin,same)[0]['url'],'https://example.org/character')
        self.assertFalse(web.receipts(self.plugin,Event('画只兔子',sender='other')))
        self.assertFalse(web.receipts(self.plugin,Event(same.text,origin='bot:GroupMessage:other')))

    def test_accepting_proposed_search_resumes_pending_drawing_only(self):
        event=Event('那你去搜吧',origin='bot:FriendMessage:one')
        request=SimpleNamespace(contexts=[{'role':'user','content':'画一张Gemini猫娘'},
            {'role':'assistant','content':'要我先去搜一下角色立绘吗？'}])
        self.assertTrue(continuation(event,request))
        request.contexts[0]['content']='给我介绍一下Gemini猫娘'
        self.assertFalse(continuation(event,request))
