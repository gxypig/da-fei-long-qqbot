import json
import unittest

import httpx
from openai import PermissionDeniedError

import test_maintenance  # Set up the local AstrBot test environment.
from data.plugins.astrbot_plugin_proactive_agent.conversation_review import (
    ReplyReviewer, bind_request, chat_delivery, request_scope,
)
from data.plugins.astrbot_plugin_proactive_agent.reading_runtime import temporary_model_error


class ReadingAndShareRecovery(unittest.IsolatedAsyncioTestCase):
    def test_gateway_html_can_retry_but_an_api_permission_denial_stays_terminal(self):
        response = httpx.Response(403, request=httpx.Request('POST', 'https://example.org'))
        def denied(message):
            return PermissionDeniedError(message, response=response, body=None)

        self.assertTrue(temporary_model_error(denied('Codex: a web page, not an API reply')))
        self.assertFalse(temporary_model_error(denied('Model access denied')))

    async def test_bare_link_cannot_pass_and_writer_receives_video_source(self):
        origin = 'test:FriendMessage:example'
        url = 'https://www.bilibili.com/video/BVexample'
        source = {'title': '游戏里的隐藏路线', 'url': url, 'mode': 'normal', 'bait': False}
        improved = '这条隐藏路线藏得够深，值得看看' + chr(10) + url
        replies = iter([{'pass': True, 'natural': True, 'chat_fit': True},
                        {'reply': improved},
                        {'pass': True, 'natural': True, 'chat_fit': True}])
        async def generate(system, payload, origin, **kwargs):
            self.assertEqual(payload['本次分享的视频资料'], source)
            return json.dumps(next(replies), ensure_ascii=False)

        bind_request(origin, [], False)
        with chat_delivery(origin, source):
            reviewer = ReplyReviewer(generate, lambda *args: None)
            self.assertEqual(await reviewer.review(url, origin=origin), improved)
        self.assertNotIn('bili_share_source', request_scope(origin)['character'])
