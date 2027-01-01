"""Shared completion framing for Kiara's native external API clients.

Only the response formats used by Kiara's native OpenRouter connector live
here. Transport and provider calls belong to the connector itself; no Hermes
runtime, installation or personal key is read.
"""
import json


def response_body(result, streaming):
    if not streaming:return json.dumps(result,ensure_ascii=False).encode()
    chunk=dict(result,object='chat.completion.chunk')
    chunk['choices']=[]
    for choice in result['choices']:
        delta=dict(choice['message'])
        if delta.get('tool_calls'):
            delta['tool_calls']=[dict(call,index=index) for index,call in enumerate(delta['tool_calls'])]
        chunk['choices'].append({'index':choice['index'],'delta':delta,'finish_reason':None})
    ending=dict(result,object='chat.completion.chunk',choices=[{'index':c['index'],'delta':{},'finish_reason':c['finish_reason']} for c in result['choices']])
    return ('data: '+json.dumps(chunk,ensure_ascii=False)+'\n\ndata: '+json.dumps(ending,ensure_ascii=False)+'\n\ndata: [DONE]\n\n').encode()
