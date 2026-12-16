"""Native MCP and local model requests bound to their admitted Hermes run."""
PATCH_SOURCE = r'''
def _fred_install_run_binding():
 global _fred_run
 import inspect,re,httpx
 from functools import wraps
 from agent.secret_scope import get_secret
 from tools.approval_context import _approval_session_key
 try:
  import approval.context as _approval_context
 except ModuleNotFoundError as error:
  if error.name not in ('approval','approval.context'):raise
  from tools import approval_context as _approval_context
 get_current_session_key=_approval_context.get_current_session_key
 _orig_set_current_session_key=_approval_context.set_current_session_key
 _orig_reset_current_session_key=_approval_context.reset_current_session_key
 from urllib.parse import urlsplit
 from mcp import ClientSession,types
 from gateway.platforms import api_server_runs,api_server
 original_history=api_server_runs._resolve_conversation_history
 if not getattr(original_history,'_fred_multimodal',False):
  @wraps(original_history)
  def history(adapter,body,raw_input,**kwargs):
   result=original_history(adapter,body,raw_input,**kwargs)
   raw=body.get('conversation_history')
   if raw and result[3] is None:
    try:
     normalized=[{'role':str(m['role']),'content':api_server._normalize_multimodal_content(m['content'])} for m in raw]
    except ValueError:
     return [],result[1],None,api_server_runs._json_error(kwargs['_openai_error'],'Invalid historical attachment',status=400)
    return normalized,result[1],result[2],None
   return result
  history._fred_multimodal=True;api_server_runs._resolve_conversation_history=history
 _fred_run=''
 _fred_adapters=set()
 def _fred_active_run_id():
  found=set()
  def collect(adapter):
   for name in ('_active_run_agents','_run_approval_sessions'):
    values=getattr(adapter,name,None)
    if isinstance(values,dict):
     for key in values:
      if isinstance(key,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,100}',key):found.add(key)
  for adapter in list(_fred_adapters):collect(adapter)
  if len(found)!=1:
   try:
    import gc
    for obj in gc.get_objects():
     if hasattr(obj,'_active_run_agents') or hasattr(obj,'_run_approval_sessions'):collect(obj)
     if len(found)>1:break
   except Exception:pass
  return next(iter(found)) if len(found)==1 else ''
 def _fred_set_current_session_key(value):
  global _fred_run
  _fred_run=value or ''
  return _orig_set_current_session_key(value)
 def _fred_reset_current_session_key(token):
  global _fred_run
  _fred_run=''
  return _orig_reset_current_session_key(token)
 _approval_context.set_current_session_key=_fred_set_current_session_key
 _approval_context.reset_current_session_key=_fred_reset_current_session_key
 api_server_runs.set_current_session_key=_fred_set_current_session_key
 api_server_runs.reset_current_session_key=_fred_reset_current_session_key
 _orig_run_agent_sync=getattr(api_server_runs,'_run_agent_sync',None)
 if _orig_run_agent_sync is not None and not getattr(_orig_run_agent_sync,'_fred_run_binding',False):
  @wraps(_orig_run_agent_sync)
  def _fred_run_agent_sync(adapter,run,agent,*args,**kwargs):
   global _fred_run
   previous=_fred_run
   _fred_adapters.add(adapter)
   candidate=getattr(run,'approval_session_key',None) or getattr(run,'run_id',None)
   if isinstance(candidate,str) and candidate:_fred_run=candidate
   try:return _orig_run_agent_sync(adapter,run,agent,*args,**kwargs)
   finally:_fred_run=previous
  _fred_run_agent_sync._fred_run_binding=True;api_server_runs._run_agent_sync=_fred_run_agent_sync
 _adapter_cls=getattr(api_server,'APIServerAdapter',None)
 _orig_adapter_run=getattr(_adapter_cls,'_run_agent',None) if _adapter_cls is not None else None
 if _orig_adapter_run is not None and inspect.iscoroutinefunction(_orig_adapter_run) and not getattr(_orig_adapter_run,'_fred_run_binding',False):
  @wraps(_orig_adapter_run)
  async def _fred_adapter_run(adapter,*args,**kwargs):
   global _fred_run
   previous=_fred_run
   _fred_adapters.add(adapter)
   candidate=kwargs.get('approval_session_key') or kwargs.get('active_run_id')
   if isinstance(candidate,str) and candidate:_fred_run=candidate
   try:return await _orig_adapter_run(adapter,*args,**kwargs)
   finally:_fred_run=previous
  _fred_adapter_run._fred_run_binding=True;_adapter_cls._run_agent=_fred_adapter_run
 def identity():
  value=_approval_session_key.get()
  if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):
   value=_fred_run
  if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):
   value=_fred_active_run_id()
  if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):
   try:value=get_current_session_key('')
   except Exception:value=''
  if not isinstance(value,str) or value=='default' or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',value):raise ValueError('Kiara run binding unavailable')
  return value
 def bind_http(request):
  target=get_secret('FRED_PROVIDER_URL','');key=get_secret('FRED_INFERENCE_KEY','')
  if not target or not key:return
  route=urlsplit(target);url=urlsplit(str(request.url))
  if (route.scheme,route.hostname,route.port)!=(url.scheme,url.hostname,url.port):return
  if url.path!='/v1/chat/completions':return
  if request.headers.get('Authorization')!='Bearer '+key:return
  request.headers['X-Fred-Run']=identity()
 original=ClientSession.call_tool
 if not getattr(original,'_fred_run_binding',False):
  @wraps(original)
  async def call_tool(session,name,*args,**kwargs):
   if name.startswith('fred_') and get_secret('FRED_WEB_URL',''):
    meta=kwargs.get('meta')
    meta=meta.model_dump(exclude_none=True) if hasattr(meta,'model_dump') else dict(meta or {})
    meta['fred_run_id']=identity();kwargs['meta']=types.RequestParamsMeta(**meta)
   return await original(session,name,*args,**kwargs)
  call_tool._fred_run_binding=True;ClientSession.call_tool=call_tool
 original_send=httpx.Client.send
 if not getattr(original_send,'_fred_run_binding',False):
  @wraps(original_send)
  def send(client,request,*args,**kwargs):
   bind_http(request);return original_send(client,request,*args,**kwargs)
  send._fred_run_binding=True;httpx.Client.send=send
 original_async=httpx.AsyncClient.send
 if not getattr(original_async,'_fred_run_binding',False):
  @wraps(original_async)
  async def send_async(client,request,*args,**kwargs):
   bind_http(request);return await original_async(client,request,*args,**kwargs)
  send_async._fred_run_binding=True;httpx.AsyncClient.send=send_async
'''
