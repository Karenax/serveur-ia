"""HTTP adapters for transactional commands; identity always comes from ingress."""
from kiara_shared.http import json_body
from kiara_shared.history_store import is_agent_project_id
from workspace_types import Conflict,Denied
import history_pages

ROUTES={
    '/v1/agent/action':8192,
    '/v1/notifications/action':65536,
    '/v1/device':2048,
    '/v1/history':10*1024*1024,
    history_pages.ROUTE:10*1024*1024,
    '/v1/workspace/action':8*1024*1024,
}


def handle(handler,store):
    if not handler.authorized():return
    path=handler.path
    try:
        value=json_body(handler,ROUTES[path])
        prepared=store.workspace.prepare_upload(handler.identity,value) if path=='/v1/workspace/action' else None
        agent_search = (path == '/v1/workspace/action' and isinstance(value, dict)
                        and value.get('action') in ('search', 'knowledge_search')
                        and is_agent_project_id(value.get('project')))
        if agent_search:
            if not handler.access_valid():
                raise Denied('Accès désactivé.')
            result = store.workspace.action(handler.identity, value, prepared)
            if not handler.access_valid():
                raise Denied('Accès désactivé.')
        elif path=='/v1/agent/action':
            if not handler.access_valid():raise Denied('Accès désactivé.')
            if store.hermes:
                result=store.hermes.action(handler.identity,value)
            elif isinstance(value, dict) and value.get('action') == 'reconcile':
                result=store.written_turns.reconcile(handler.identity, value.get('request_id'), value.get('conversation_id'))
                pending = store.portal_approvals.reconcile(handler.identity, value.get('conversation_id'), value.get('request_id'))
                if pending:
                    result = pending
            elif isinstance(value, dict) and value.get('action') == 'approval':
                result = store.portal_approvals.decide(handler.identity, value, handler.headers.get('X-Qwen-Request'))
            else:
                raise ValueError('Cette action nécessite un agent actif.')
            if not handler.access_valid():raise Denied('Accès désactivé.')
        else:
            # Parsing/extraction happens outside this lock. Revalidate under
            # the same lock as suspension/revocation before any mutation.
            with store.lock:
                if not handler.access_valid():raise Denied('Accès désactivé.')
                if path=='/v1/workspace/action':result=store.workspace.action(handler.identity,value,prepared)
                elif path=='/v1/history':result=store.workspace.history_write(handler.identity,value)
                elif path==history_pages.ROUTE:result=history_pages.dispatch(store.workspace,handler.identity,value)
                elif path=='/v1/device':result=store.heartbeat(handler.identity,value)
                else:result=store.notifications.action(handler.identity,value)
        return handler.respond(200,result)
    except Conflict as error:
        detail={'message':str(error)}
        if path in ('/v1/history',history_pages.ROUTE):detail['code']='history_conflict'
        return handler.respond(409,{'error':detail})
    except Denied as error:return handler.respond(403,{'error':{'message':str(error)}})
    except (ValueError,OSError,TypeError,ImportError) as error:
        message='Cette demande agent ne peut pas être traitée.' if path=='/v1/agent/action' else str(error)
        return handler.respond(400,{'error':{'message':message}})
