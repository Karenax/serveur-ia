"""Exercise standard third-party call framing and local chat contracts."""
import json
from pathlib import Path
import threading
import unittest
import urllib.request
from unittest.mock import patch

import test_remote
from test_remote import FakeModel, client
from external_api import response_body
from remote import chat_request, normalize_external_chat


class ExternalAPITests(unittest.TestCase):
    setUp=test_remote.RemoteTests.setUp
    tearDown=test_remote.RemoteTests.tearDown
    request=test_remote.RemoteTests.request

    def test_empty_external_turn_is_refused_before_any_model(self):
        system = {'role':'system','content':'Contexte privé'}
        history = [system, {'role':'user','content':'Ancienne demande'}, {'role':'assistant','content':'A'}]
        before = len(FakeModel.captured)
        for messages in [[system], history] + [history + [{'role':'user','content':v}]
                for v in ('', ' \t\n', None, [], [{'type':'text','text':'  '}])]:
            with self.subTest(messages=messages):
                with self.assertRaisesRegex(ValueError,'Message vide'):
                    normalize_external_chat({'messages':messages})
        self.assertEqual(len(FakeModel.captured),before)

    def test_replay_normalizes_only_assistant_reasoning(self):
        base=[{'role':'system','content':'Contexte fourni par le client'},
              {'role':'user','content':'Q'},
              {'role':'assistant','content':'A','reasoning':'abc'},
              {'role':'user','content':'Suite'}]
        for extra in ({}, {'reasoning_content':'abc'}):
            value={'messages':[dict(base[0]),dict(base[1]),{**base[2],**extra},dict(base[3])]}
            normalize_external_chat(value)
            self.assertEqual(value['messages'][2],{'role':'assistant','content':'A','reasoning_content':'abc'})
            chat_request(value,'test-model')
        value={'messages':[dict(base[0]),dict(base[1]),{**base[2],'reasoning':'different'},dict(base[3])]}
        normalize_external_chat(value)
        self.assertEqual(value['messages'][2],{'role':'assistant','content':'A','reasoning_content':'different'})
        chat_request(value,'test-model')
        for change in ({'reasoning':{}},
                       {'reasoning':'abc','reasoning_content':'other'}, {'unknown':True},
                       {'role':'user','reasoning':'abc'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                value={'messages':[dict(base[0]),dict(base[1]),{**base[2],**change},dict(base[3])]}
                normalize_external_chat(value); chat_request(value,'test-model')

    def test_standard_chat_with_client_tools_and_tool_results_uses_local_model(self):
        tools=[{'type':'function','function':{'name':'read_client_file','parameters':{'type':'object','properties':{}}}}]
        base=f'http://127.0.0.1:{self.gateway.server_port}'
        remote=client.Remote(self.profile,opener=urllib.request.build_opener(urllib.request.ProxyHandler({})))
        remote.url=base;remote.session=self.session
        with patch.object(client,'settings_path',return_value=Path(self.temporary.name)/'local.dpapi'):
            local=client.serve_local(remote,'fixture-local-key',0)
        threading.Thread(target=local.serve_forever,daemon=True).start()
        try:
            for streaming in (False,True):
                body={'model':'fred-qwen','messages':[{'role':'user','content':'Read'},
                    {'role':'assistant','content':None,'tool_calls':[{'id':'call_test','type':'function','function':{'name':'read_client_file','arguments':'{}'}}]},
                    {'role':'tool','tool_call_id':'call_test','content':'client result'}],
                    'tools':tools,'stream':streaming,'max_tokens':64,'store':False}
                req=urllib.request.Request(f'http://127.0.0.1:{local.server_port}/v1/chat/completions',json.dumps(body).encode(),
                    {'Content-Type':'application/json','Authorization':'Bearer fixture-local-key'})
                with urllib.request.urlopen(req,timeout=10) as response:
                    output=response.read();self.assertIn(b'Bonjour',output)
                    if streaming:self.assertIn(b'[DONE]',output)
                sent=FakeModel.captured[-1][1]
                self.assertEqual(sent['model'],'test-model');self.assertEqual(sent['tools'],tools)
                self.assertEqual(sent['messages'],[{'role':'system','content':'Tu es Kiara, une assistante IA.'}]+body['messages'])
                self.assertEqual(sent['max_tokens'],-1,'The local Kiara turn generates until EOS')
                self.assertFalse(sent['strata_mcp'])
                self.assertNotIn('store',sent)
        finally:local.shutdown();local.server_close()

    def test_cloud_sse_tool_calls_have_indices_and_finish_reason(self):
        result={'id':'test','model':'cloud','object':'chat.completion','choices':[{'index':0,
            'message':{'role':'assistant','content':None,'tool_calls':[{'id':'c1','type':'function',
                'function':{'name':'client_tool','arguments':'{}'}}]},'finish_reason':'tool_calls'}]}
        output=response_body(result,True)
        events=[json.loads(line[6:]) for line in output.splitlines() if line.startswith(b'data: ') and line!=b'data: [DONE]']
        self.assertEqual(events[0]['choices'][0]['delta']['tool_calls'][0]['index'],0)
        self.assertEqual(events[1]['choices'][0]['finish_reason'],'tool_calls')
        self.assertTrue(output.endswith(b'data: [DONE]\n\n'))


if __name__=='__main__':unittest.main()
