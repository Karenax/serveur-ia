"""Oral search uses native web tools while keeping direct, cancellable Qwen output."""
import http.client
import json
import secrets
import threading
import time
import types
import unittest
from unittest.mock import patch

import test_text_transform as fixtures
import test_voice_conversation as oral_fixtures
import voice_web_plan
from voice_web_plan import (DECISION_OUTPUT_TOKENS, DEADLINE_SECONDS, ERROR, MAX_DIALOGUE_CHARS,
                            MAX_RESPONSE_BYTES, decision, plan, recent_dialogue)


class DecisionTests(unittest.TestCase):
    def test_only_supported_semantic_decisions_and_bounded_queries_are_accepted(self):
        for action,query in (('answer',''),('clarify',''),('search','actualité IA')):
            self.assertEqual(decision({'action':action,'query':query}),{'action':action,'query':query})
        for value in ({'action':'terminal','query':'cmd'}, {'action':'search','query':''},
                      {'action':'answer','query':'unused'}, {'action':'search','query':'x'*501},
                      {'action':'search','query':'q','owner':'other'}, {'action':'search','query':7}):
            with self.subTest(value=str(value)[:80]),self.assertRaises(ValueError):decision(value)

    def test_private_instructions_never_enter_the_local_routing_dialogue(self):
        messages=[{'role':'system','content':'PRIVATE-DOCUMENT'},
                  {'role':'user','content':'Une ancienne question.'},
                  {'role':'assistant','content':'Une ancienne réponse.'},
                  {'role':'user','content':'Et les nouvelles du jour ?'}]
        result=recent_dialogue(messages)
        self.assertNotIn('PRIVATE-DOCUMENT',json.dumps(result))
        self.assertEqual(result[-1],messages[-1])

    def test_followup_on_an_older_exchange_stays_visible_within_the_transport_budget(self):
        messages=[{'role':'system','content':'PRIVATE-DOCUMENT'}]
        for i in range(5):
            messages += [{'role':'user','content':'Question %d sur le budget du projet Alpha.' % i},
                         {'role':'assistant','content':'Réponse %d sur le budget du projet Alpha.' % i}]
        messages.append({'role':'user','content':'Et ce projet dont on parlait tout à l’heure ?'})
        result=recent_dialogue(messages)
        blob=json.dumps(result,ensure_ascii=False)
        # The previous three-message window only kept the last exchange.
        self.assertIn('Question 2',blob)
        self.assertIn('Réponse 2',blob)
        self.assertNotIn('PRIVATE-DOCUMENT',blob)
        self.assertEqual(result[-1],messages[-1])
        self.assertLessEqual(sum(len(message['content']) for message in result),MAX_DIALOGUE_CHARS)

    def test_routing_dialogue_only_carries_plain_spoken_text(self):
        messages=[{'role':'system','content':'PRIVATE-DOCUMENT'},
                  {'role':'assistant','content':'Réponse publique.','reasoning_content':'PRIVATE-REASONING'},
                  {'role':'user','content':[{'type':'text','text':'Photo publique.'},
                                            {'type':'image_url','image_url':{'url':'data:image/png;base64,fixture'}}]},
                  {'role':'assistant','content':'Sources publiques.','workspace_sources':[{'url':'http://private.test/source'}]},
                  {'role':'user','content':'Et les nouvelles ?','workspace_sources':[{'url':'http://private.test/other'}]}]
        result=recent_dialogue(messages)
        blob=json.dumps(result,ensure_ascii=False)
        for secret in ('PRIVATE','reasoning_content','workspace_sources','image_url','http://private.test'):
            self.assertNotIn(secret,blob)
        self.assertEqual(result[-1],{'role':'user','content':'Et les nouvelles ?'})
        self.assertTrue(all(set(message)=={'role','content'} for message in result))

    def test_oversized_old_turns_are_shortened_before_leaving_the_server(self):
        messages=[{'role':'user','content':'Ancienne question '+('a'*9000)},
                  {'role':'assistant','content':'Ancienne réponse '+('b'*9000)},
                  {'role':'user','content':'Dernière question complète '+('c'*1500)}]
        result=recent_dialogue(messages)
        self.assertLessEqual(sum(len(message['content']) for message in result),MAX_DIALOGUE_CHARS)
        self.assertEqual(result[-1],messages[-1])


class FakeHTTPResponse:
    def __init__(self,status,body):self.status=status;self.body=body;self.read_sizes=[]
    def read(self,size):
        self.read_sizes.append(size)
        return self.body[:size]


class FakeHTTPConnection:
    instances=[]
    response_status=200
    response_body=json.dumps({'choices':[{'message':{'content':json.dumps({'action':'answer','query':''})},
                                          'finish_reason':'stop'}]}).encode()
    def __init__(self,host,port,timeout=10):
        self.host=host;self.port=port;self.timeout=timeout;self.body=None;self.closed=False
        type(self).instances.append(self)
    def request(self,method,path,body=None,headers=None):self.body=json.loads(body)
    def getresponse(self):return FakeHTTPResponse(type(self).response_status,type(self).response_body)
    def close(self):self.closed=True


def fake_http(connection=FakeHTTPConnection):
    return types.SimpleNamespace(client=types.SimpleNamespace(
        HTTPConnection=connection,HTTPException=http.client.HTTPException))


class RouterPlanTests(unittest.TestCase):
    def setUp(self):
        FakeHTTPConnection.instances=[]
        FakeHTTPConnection.response_status=200
        FakeHTTPConnection.response_body=json.dumps({'choices':[
            {'message':{'content':json.dumps({'action':'answer','query':''})},'finish_reason':'stop'}]}).encode()

    def run_plan(self,value,connection=FakeHTTPConnection,**kwargs):
        with patch.object(voice_web_plan,'http',fake_http(connection)):
            return plan(1,'actual-local','',value,kwargs.pop('valid',lambda:True),
                        kwargs.pop('heartbeat',lambda:None),**kwargs)

    def test_cancelled_or_expired_decision_never_opens_a_transport(self):
        with self.assertRaisesRegex(ValueError,'annulée'):
            self.run_plan([{'role':'user','content':'Bonjour.'}],valid=lambda:False)
        ticks=iter([0.0,DEADLINE_SECONDS+1])
        with self.assertRaisesRegex(ValueError,'annulée'):
            self.run_plan([{'role':'user','content':'Bonjour.'}],clock=lambda:next(ticks))
        self.assertEqual(FakeHTTPConnection.instances,[])

    def test_router_call_has_a_bounded_decision_budget(self):
        messages=[{'role':'system','content':'PRIVATE-DOCUMENT'}]
        for i in range(6):
            messages += [{'role':'user','content':('Q%d ' % i)+('x'*900)},
                         {'role':'assistant','content':('R%d ' % i)+('y'*900)}]
        messages.append({'role':'user','content':'Et les nouvelles du jour ?'})
        self.assertEqual(self.run_plan(messages),{'action':'answer','query':''})
        connection=FakeHTTPConnection.instances[-1]
        self.assertTrue(connection.closed)
        self.assertGreater(connection.body['max_tokens'],0)
        self.assertLessEqual(connection.body['max_tokens'],512)
        self.assertEqual(connection.body['max_tokens'],DECISION_OUTPUT_TOKENS)
        dialogue=json.loads(connection.body['messages'][1]['content'])['dialogue']
        self.assertLessEqual(sum(len(message['content']) for message in dialogue),MAX_DIALOGUE_CHARS)
        self.assertNotIn('PRIVATE-DOCUMENT',connection.body['messages'][1]['content'])

    def test_oversized_or_truncated_router_answers_fail_without_leaking_details(self):
        FakeHTTPConnection.response_body=b'SECRET-DIAGNOSTIC'*(MAX_RESPONSE_BYTES//16+1)
        with self.assertRaises(ValueError) as caught:
            self.run_plan([{'role':'user','content':'Cherche les nouvelles.'}])
        self.assertEqual(str(caught.exception),ERROR)
        FakeHTTPConnection.response_body=json.dumps({'choices':[
            {'message':{'content':json.dumps({'action':'search','query':'nouvelles'})},'finish_reason':'length'}]}).encode()
        with self.assertRaises(ValueError) as caught:
            self.run_plan([{'role':'user','content':'Cherche les nouvelles.'}])
        self.assertEqual(str(caught.exception),ERROR)
        self.assertNotIn('nouvelles',str(caught.exception))

    def test_router_cancelled_while_reading_returns_the_cancellation_message(self):
        state={'valid':True}
        class Cancelling(FakeHTTPConnection):
            def request(self,method,path,body=None,headers=None):
                super().request(method,path,body,headers);state['valid']=False
        with self.assertRaisesRegex(ValueError,'annulée'):
            self.run_plan([{'role':'user','content':'Cherche les nouvelles.'}],
                          connection=Cancelling,valid=lambda:state['valid'])
        self.assertEqual(len(Cancelling.instances),1)
        self.assertTrue(Cancelling.instances[0].closed)


class WebFixture:
    def __init__(self):
        self.calls = []
        self.error = None
        self.empty = False
        self.block = False
        self.ready = threading.Event()
        self.stopped = threading.Event()

    def call(self, name, arguments, valid):
        self.calls.append((name, arguments))
        self.ready.set()
        if self.block:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if not valid():
                    self.stopped.set()
                    raise ValueError('private diagnostic')
                time.sleep(.02)
            raise TimeoutError('Fixture was not cancelled')
        if self.error:
            raise ValueError(self.error)
        if name == 'web_search':
            return {'success': True, 'data': {'web': [] if self.empty else [
                {'url': 'https://example.org/actualite', 'title': 'Source publique', 'description': 'Extrait public.'},
                {'url': 'http://127.0.0.1/private', 'description': 'PRIVATE-RESULT'}]}}
        return {'results': [
            {'url': 'https://example.org/actualite', 'title': 'Page publique', 'content': 'FAIT-PUBLIC-4200'},
            {'url': 'https://example.net/redirection', 'title': 'Redirection publique', 'content': 'AUTRE-FAIT-PUBLIC'},
            {'url': 'http://192.168.1.41/private', 'content': 'PRIVATE-PAGE'}]}


class VoiceWebHTTPTests(unittest.TestCase):
    tearDown = fixtures.TextTransformHTTPTests.tearDown
    post = fixtures.TextTransformHTTPTests.post
    worker = fixtures.TextTransformHTTPTests.worker
    settle = fixtures.TextTransformHTTPTests.settle
    body = staticmethod(oral_fixtures.VoiceConversationHTTPTests.body)

    def setUp(self):
        fixtures.TextTransformHTTPTests.setUp(self)
        self.web = WebFixture()
        self.store.voice_web.web = self.web
        self.voice_plan={'action':'search','query':'information publique vérifiable'}
        self.permission(self.a['id'], True)

    def permission(self, owner, enabled):
        with self.store.workspace.db() as db:
            db.execute('INSERT OR REPLACE INTO policies(owner,settings) VALUES(?,?)',
                       (owner, json.dumps({'web': enabled})))

    def search_body(self, request):
        value = self.body(request)
        value['messages'][-1]['content'] = 'Cherche sur Internet une information publique.'
        return value

    def test_search_and_extract_feed_one_direct_qwen_with_visible_sources(self):
        request = secrets.token_hex(16)
        value = self.search_body(request)
        value['messages'].insert(0, {'role': 'assistant', 'content': 'HISTORIQUE-PRIVE'})
        status, raw = self.post(value, request)
        self.assertEqual(status, 200)
        self.assertIn(b'[DONE]', raw)
        self.assertIn(b'workspace_sources', raw)
        self.assertIn('Lecture des sources', raw.decode())
        self.assertEqual([name for name, _ in self.web.calls], ['web_search', 'web_extract'])
        self.assertNotIn('HISTORIQUE-PRIVE', json.dumps(self.web.calls))
        self.assertEqual(len(self.captured), 1)
        data = self.captured[0][1]
        self.assertEqual(data['model'], 'actual-local')
        self.assertEqual(data['reasoning_effort'], 'none')
        self.assertEqual(data['max_tokens'], 100000)
        self.assertFalse(data['strata_mcp'])
        self.assertNotIn('tools', data)
        prompt = json.dumps(data, ensure_ascii=False)
        self.assertIn('FAIT-PUBLIC-4200', prompt)
        self.assertIn('retrieved', prompt)
        self.assertNotIn('PRIVATE-', prompt + raw.decode())
        self.assertLessEqual(sum(len(json.dumps(m)) for m in data['messages']) // 4 + 20, 162144)
        self.settle()

    def test_ordinary_oral_turn_does_not_call_any_web_provider(self):
        self.voice_plan={'action':'answer','query':''}
        request = secrets.token_hex(16)
        self.assertEqual(self.post(self.body(request), request)[0], 200)
        self.assertEqual(self.web.calls, [])
        self.assertEqual(len(self.captured), 1)
        self.settle()

    def test_semantic_selection_does_not_require_any_web_keyword(self):
        request=secrets.token_hex(16);value=self.body(request)
        value['messages'][-1]['content']='Quoi de neuf aujourd’hui dans l’IA ?'
        self.assertIn(b'[DONE]',self.post(value,request)[1])
        self.assertEqual(self.web.calls[0][1]['query'],self.voice_plan['query'])
        self.assertEqual(len(self.plan_captured),1)
        self.assertEqual(self.plan_captured[0]['reasoning_effort'],'none')
        self.assertGreater(self.plan_captured[0]['max_tokens'],0)
        self.assertLessEqual(self.plan_captured[0]['max_tokens'],512)
        self.settle()

    def test_routing_decision_carries_the_older_exchange_but_not_private_context(self):
        request=secrets.token_hex(16);value=self.body(request)
        value['messages'][0:0]=[{'role':'user','content':'Contexte utile : le projet Alpha.'},
                                {'role':'assistant','content':'Noté pour le projet Alpha.'},
                                {'role':'system','content':'PRIVATE-DOCUMENT'},
                                {'role':'user','content':'Ancienne question sur la météo.'},
                                {'role':'assistant','content':'Ancienne réponse sur la météo.'}]
        value['messages'][-1]['content']='Et ce projet Alpha dont on parlait tout à l’heure ?'
        self.assertIn(b'[DONE]',self.post(value,request)[1])
        sent=json.dumps(self.plan_captured[0],ensure_ascii=False)
        self.assertIn('projet Alpha',sent)
        self.assertNotIn('PRIVATE-DOCUMENT',sent)
        self.assertEqual(self.web.calls[0][1]['query'],self.voice_plan['query'])
        self.settle()

    def test_missing_subject_requests_clarification_without_search(self):
        self.voice_plan={'action':'clarify','query':''}
        request=secrets.token_hex(16)
        self.post(self.body(request),request)
        self.assertEqual(self.web.calls,[])
        self.assertIn('sujet manque',json.dumps(self.captured[-1][1],ensure_ascii=False))
        self.settle()

    def test_cancel_during_semantic_decision_stops_before_search_and_answer(self):
        self.block_planner=True
        request=secrets.token_hex(16)
        thread,results,errors=self.worker(self.search_body(request),request)
        try:
            self.assertTrue(self.model_ready.wait(3))
            self.post({'voice_conversation':True},request,path='/v1/cancel')
            thread.join(3);self.assertFalse(thread.is_alive());self.assertEqual(errors,[])
            self.assertEqual(self.web.calls,[]);self.assertEqual(self.captured,[])
        finally:self.model_release.set();thread.join(6)
        self.settle()

    def test_invalid_decision_does_not_fall_back_to_keywords_or_leak_details(self):
        self.voice_plan='not JSON SECRET-DIAGNOSTIC'
        request=secrets.token_hex(16)
        status,raw=self.post(self.search_body(request),request)
        self.assertEqual(status,200);self.assertIn(b'error',raw)
        self.assertNotIn(b'SECRET-DIAGNOSTIC',raw)
        self.assertEqual(self.web.calls,[]);self.assertEqual(self.captured,[])
        self.settle()

    def test_account_without_web_permission_cannot_search(self):
        request = secrets.token_hex(16)
        self.permission(self.a['id'], False)
        status, raw = self.post(self.search_body(request), request)
        self.assertEqual(status, 200)  # The SSE connection already started.
        self.assertIn(b'error', raw)
        self.assertEqual(self.web.calls, [])
        self.assertEqual(self.captured, [])
        self.settle()

    def test_failure_or_empty_results_are_honest_and_do_not_leak_diagnostics(self):
        for empty in (False, True):
            self.web.empty = empty
            self.web.error = None if empty else 'SECRET-KEY /private/path'
            request = secrets.token_hex(16)
            status, raw = self.post(self.search_body(request), request)
            self.assertEqual(status, 200)
            prompt = json.dumps(self.captured[-1][1], ensure_ascii=False)
            self.assertIn('aucun résultat' if empty else 'indisponible', prompt)
            self.assertNotIn('SECRET-KEY', prompt + raw.decode())
            self.assertNotIn(b'workspace_sources', raw)
            self.settle()

    def test_cancel_revocation_and_permission_change_stop_search_before_qwen(self):
        for action in ('cancel', 'permission', 'revocation'):
            with self.subTest(action=action):
                self.web.ready.clear(); self.web.stopped.clear(); self.web.block = True
                self.permission(self.a['id'], True)
                request = secrets.token_hex(16)
                thread, results, errors = self.worker(self.search_body(request), request)
                try:
                    self.assertTrue(self.web.ready.wait(3))
                    if action == 'cancel':
                        self.assertEqual(self.post({'voice_conversation': True}, request, path='/v1/cancel')[0], 200)
                    elif action == 'permission':
                        self.permission(self.a['id'], False)
                    else:
                        self.store.revoke(self.a['id'])
                    self.assertTrue(self.web.stopped.wait(3))
                    thread.join(3)
                    self.assertFalse(thread.is_alive())
                    self.assertEqual(errors, [])
                    self.assertNotIn(b'workspace_sources', results[0][1])
                    self.assertNotIn(b'private diagnostic', results[0][1])
                    self.assertEqual(self.captured, [])
                    self.settle()
                finally:
                    self.store.text_transforms.cancel(self.a['id'], request)
                    thread.join(6)

    def test_other_owner_cancellation_cannot_stop_this_search(self):
        request = secrets.token_hex(16)
        self.post({'voice_conversation': True}, request, self.b, path='/v1/cancel')
        self.assertIn(b'[DONE]', self.post(self.search_body(request), request)[1])
        self.assertEqual(len(self.captured), 1)
        self.settle()

    def test_web_permission_revoked_during_model_output_stops_delivery(self):
        self.block_after_headers = True
        request = secrets.token_hex(16)
        thread, results, errors = self.worker(self.search_body(request), request)
        try:
            self.assertTrue(self.model_ready.wait(5))
            self.permission(self.a['id'], False)
            thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            self.assertNotIn(b'Texte corrige', results[0][1])
        finally:
            self.model_release.set(); thread.join(6)
        self.settle()


if __name__ == '__main__':
    unittest.main(verbosity=2)
