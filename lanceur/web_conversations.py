"""Assemble the private-browser variant of the shared Kiara Conversations UI."""

import hashlib
import json
import re
from pathlib import Path


from kiara_shared.conversation_shell import modern_chat, notification_settings
from history_pages import ROUTE as HISTORY_PAGES


SOURCE = Path(__file__).resolve().parent.parent / 'client-qwen'
SCRIPTS = ('ui.js', 'attachments.js', 'corrector.js', 'selection.js', 'thinking.js',
           'voice.js', 'conversation.js', 'project-reply.js', 'project-followup.js')
ROUTES = {
    'GET': frozenset(('/v1/models', '/v1/status', '/v1/history', '/v1/workspace',
                      '/v1/notifications', '/v1/agent/state', '/v1/voice/status')),
    'POST': frozenset(('/v1/chat/completions', '/v1/context', '/v1/cancel', '/v1/history', HISTORY_PAGES,
                       '/v1/workspace/action', '/v1/notifications/action', '/v1/agent/action',
                       '/v1/voice/speech', '/v1/voice/cancel', '/v1/conversation-images', '/v1/conversation-diagrams')),
}


def render(owner, prefix, nonce, *, settings_panel=False, notifications=False):
    """Render the content hosted inside the Bureau or a device-settings panel.

    There is deliberately no standalone Conversations document: the official
    Bureau owns the page, its navigation and its address. These bytes are only
    the embedded conversation surface (or the requested settings panel).
    """
    def read(name):
        path = SOURCE / name
        if name == 'project-reply.js' and not path.is_file():
            path = SOURCE.parent / 'shared/web/project-reply.js'
        return path.read_text(encoding='utf-8')

    if notifications:
        return notification_settings(read, nonce, prefix=prefix, web=True)

    def script(name):
        code = read(name).replace('</script', r'<\/script')
        return f'<script nonce="__NONCE__">{code}</script>'

    def slot(markup, name, replacement, *, html=False):
        opening, closing = ('<!--', '-->') if html else ('/\u002a', '\u002a/')
        pattern = (re.escape(opening) + ' kiara-slot:' + name + ' ' + re.escape(closing)
                   + '.*?' + re.escape(opening) + ' /kiara-slot:' + name + ' ' + re.escape(closing))
        result, count = re.subn(pattern, lambda _: replacement, markup, flags=re.S)
        if count != 1:
            raise ValueError(f'Marqueur Conversations absent ou dupliqué : {name}')
        return result

    config = json.dumps({'key': '', 'storage': hashlib.sha256(owner.encode()).hexdigest()[:20],
                         'web_prefix': prefix, 'platform': 'web'})
    heading = script('web_conversations.js') + script('vendor/markdown-it.min.js') + script('markdown.js')
    presentation = read('workspace.html') + ''.join(map(script, SCRIPTS))
    chat = slot(read('chat.html'), 'android-state-13', """async function clientState(){
      try{
        const state=await api('/client/state');loggedIn=true;
        // The local response can arrive between two inline scripts.
        if(document.readyState==='loading'){
          await new Promise(resolve=>document.addEventListener('DOMContentLoaded',resolve,{once:true}));
        }
        if(typeof uiApplyPreferences==='function')uiApplyPreferences(state.preferences);
      }
      catch(e){error(e);}
    }""")
    for name in ('desktop-endpoint-update-events-14', 'desktop-updater-timer-16'):
        chat = slot(chat, name, '')
    chat = slot(chat, 'access-pane-5', f"""
      <section class="settings-view" data-view="access" hidden><h2>Mon accès personnel</h2>
        <div class="settings-card">
          <form method="post" action="{prefix}/deconnexion"><button class="secondary">Se déconnecter</button></form>
        </div><div class="settings-card"><h3>Vos conversations</h3>
          <p>L’historique personnel est enregistré sur le serveur. Les brouillons enregistrés restent dans ce navigateur.</p>
          <!-- shell:access-tools -->
        </div>
      </section>""", html=True)
    chat = chat.replace('Historique sur le serveur · copie locale chiffrée', 'Historique du serveur')
    if settings_panel:
        chat = chat.replace('<form method="post" action=', '<form target="_top" method="post" action=', 1)
    shell = read('kiara-shell.html')
    # The Bureau already shows Kiara and owns the main navigation. Keep the
    # <nav> hook the workspace scripts address, but drop its redundant links.
    shell = re.sub(r'<div class="brand">.*?</div></div>\s*', '', shell, count=1, flags=re.S)
    shell = re.sub(r'(<nav id="client-navigation"[^>]*>).*?(</nav>)', r'\1\2', shell, count=1, flags=re.S)
    chat = modern_chat(chat, shell, settings_panel=settings_panel, web=True)
    if not settings_panel:
        chat = chat.replace('<body data-kiara-unified-navigation="true"',
                            '<body data-kiara-unified-navigation="true" data-kiara-conversation-window', 1)
    return (chat.replace('</head>', heading + '</head>')
            .replace('</body>', presentation + '</body>')
            .replace('__UI_CSS__', read('ui.css') + '\n' + read('project-reply.css'))
            .replace('__CONFIG__', config).replace('__NONCE__', nonce)).encode('utf-8')


def render_companion(owner, nonce, prefix=''):
    """Serve the standalone companion host used inside the Bureau."""
    from kiara_shared.companion_host import render as companion_host

    def read(name):
        return (SOURCE / name).read_text(encoding='utf-8')

    storage = hashlib.sha256(owner.encode()).hexdigest()[:20]
    return companion_host(read, nonce, platform='web', storage=storage,
                          prefix=prefix).encode('utf-8')
