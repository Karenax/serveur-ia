import {afterEach, describe, expect, it} from 'vitest';
import {conversationsContentHref, conversationsHref, isManagedDesktop, projectConversationHref} from './agentRoutes';
import {cockpitConversationHref} from './projectCockpit';

function flags(values:Record<string,string|undefined>) {
  for(const [name, value] of Object.entries(values)) {
    if(value === undefined) delete document.body.dataset[name];
    else document.body.dataset[name] = value;
  }
}

afterEach(()=>{
  for(const name of ['kiaraManagedDesktop','kiaraWindows','kiaraDesktop','kiaraWebConversations','kiaraProjectConversation'])
    delete document.body.dataset[name];
  window.history.replaceState(null, '', '/');
});

describe('Bureau natif partagé', () => {
  it('reconnaît le drapeau commun Linux sans simuler Windows', () => {
    flags({kiaraManagedDesktop:'true', kiaraDesktop:'true'});
    expect(isManagedDesktop()).toBe(true);
    expect(conversationsHref()).toBe('/chat');
    expect(conversationsContentHref()).toBe('/chat?window=desktop');
    expect(projectConversationHref('p-1')).toBe('/app/conversations?project=p-1');
  });

  it('conserve les anciens drapeaux Windows', () => {
    flags({kiaraWindows:'true', kiaraDesktop:'true'});
    expect(isManagedDesktop()).toBe(true);
    expect(conversationsContentHref()).toBe('/chat?window=desktop');
    expect(projectConversationHref('p-1')).toBe('/app/conversations?project=p-1');
  });

  it('ne confond pas un relais Linux non géré avec le Bureau', () => {
    flags({kiaraDesktop:'true'});
    expect(isManagedDesktop()).toBe(false);
    expect(conversationsContentHref()).toBeNull();
  });

  it('préfixe le portail sans changer la conversation native', () => {
    flags({kiaraManagedDesktop:'true', kiaraDesktop:'true'});
    window.history.replaceState(null, '', '/kiara/app/projects');
    expect(projectConversationHref('p-1')).toBe('/kiara/app/conversations?project=p-1');
  });

  it('ouvre la conversation du jalon depuis le Bureau Linux', () => {
    flags({kiaraManagedDesktop:'true', kiaraDesktop:'true'});
    const href = cockpitConversationHref('/app/conversations?project=p-1', 'tache-1', 'Tâche 1');
    expect(href?.startsWith('/chat#')).toBe(true);
    expect(href).toContain('projet=');
    expect(href).toContain('kiaraGanttTask=tache-1');
  });
});
