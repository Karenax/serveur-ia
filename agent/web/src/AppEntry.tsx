import {Suspense, useCallback, useEffect, useRef, useState} from 'react';
import {agentLocation} from './lib/agentRoutes';
import {api, type PortfolioRow} from './lib/api';
import {bindMeetingAccount} from './lib/meetingStorageAccount';
import {retryableLazy} from './lib/retryableLazy';
import {WorkspaceShell, type ProjectWorkspaceProps, type ProjectCreateProps, type MailPanelProps, type ProjectCreationStatus} from './components/WorkspaceShell';
import {LoadingState} from './components/Ui';
import './styles.css';
import './project-workspace.css';
import './project-cdc-analysis.css';
import './cdc-review.css';
import './minipilot.css';
import './workspace-shell.css';

// All four destinations use the same module. Once its alternate address has
// recovered, new views must reuse it instead of the browser-cached failed URL.
let recoveredMain = false;
const loadMain = ():Promise<typeof import('./App')> => recoveredMain
  ? import('./App?kiara-retry=1') as unknown as Promise<typeof import('./App')>
  : import('./App');
const retryMain = async ():Promise<typeof import('./App')> => {
  const module = await import('./App?kiara-retry=1') as unknown as typeof import('./App');
  recoveredMain = true;
  return module;
};
const ProjectView = retryableLazy(
  () => loadMain().then(module => ({default:module.ProjectWindow})),
  () => retryMain().then(module => ({default:module.ProjectWindow})));
const MailView = retryableLazy(
  () => loadMain().then(module => ({default:module.MailApp})),
  () => retryMain().then(module => ({default:module.MailApp})));
const CreateView = retryableLazy(
  () => import('./ProjectCreation').then(module => ({default:module.ScanImport})),
  () => import('./ProjectCreation?kiara-retry=1').then(module => ({default:(module as unknown as typeof import('./ProjectCreation')).ScanImport})));

function ProjectPanel(props: ProjectWorkspaceProps) {return <Suspense fallback={<LoadingState label="Chargement du projet"/>}><ProjectView {...props}/></Suspense>;}
function MailPanel(props: MailPanelProps) {return <Suspense fallback={<LoadingState label="Chargement des mails"/>}><MailView {...props}/></Suspense>;}
function CreatePanel(props: ProjectCreateProps) {return <Suspense fallback={<LoadingState label="Chargement de la création"/>}><CreateView {...props}/></Suspense>;}

function validPortfolio(value: unknown): value is PortfolioRow[] {
  if (!Array.isArray(value)) return false;
  const ids = new Set<string>();
  const textFields = ['status','client_name','jalon_en_cours','jalon_echeance','taches','correction_label','remaining_mode','brain_project_id','brain_code'];
  const numberFields = ['avancement','raf','en_retard','corrections','initial_hours','consumed_hours','overrun_hours','unconfirmed','open_points'];
  return value.every(row => {
    if (!row || typeof row !== 'object' || Array.isArray(row) ||
        typeof row.id !== 'string' || !row.id || ids.has(row.id) ||
        typeof row.code !== 'string' || typeof row.title !== 'string') return false;
    ids.add(row.id);
    return textFields.every(key => row[key] == null || typeof row[key] === 'string') &&
      numberFields.every(key => row[key] == null || (typeof row[key] === 'number' && Number.isFinite(row[key])));
  });
}

export function App() {
  const [rows, setRows] = useState<PortfolioRow[] | null>(null);
  const [error, setError] = useState("");
  const loadGeneration = useRef(0);
  const portfolioState = useRef<'loading'|'ready'|'failed'>('loading');
  const [projectCreationStatus, setProjectCreationStatus] = useState<ProjectCreationStatus>('checking');
  const [readOnly, setReadOnly] = useState(false);
  const [canManageSharedSettings,setCanManageSharedSettings] = useState(false);
  // Imports stay reserved to accounts with the global scope. Unknown scope keeps them hidden.
  const [canImportProject,setCanImportProject] = useState(false);
  const load = useCallback(async (quiet = false) => {
    const generation=++loadGeneration.current;
    portfolioState.current='loading';
    try {
      const result=await (quiet === true ? api.portfolio(true) : api.portfolio());
      if(generation===loadGeneration.current){
        if(!validPortfolio(result)){
          portfolioState.current='failed';
          setError('Réponse du portefeuille invalide. Les projets déjà affichés sont conservés.');
          return;
        }
        setRows(result);
        setError("");
        portfolioState.current='ready';
      }
    } catch {
      if(generation===loadGeneration.current){
        portfolioState.current='failed';
        setError('Impossible de charger la liste des projets.');
      }
    }
  }, []);
  const operatorId = useRef<string | null>(null);
  const permissionRequest = useRef<AbortController | null>(null);
  const refreshPermissions = useCallback(() => {
    permissionRequest.current?.abort();
    const request = new AbortController();
    permissionRequest.current = request;
    setProjectCreationStatus(status => status === 'unavailable' ? 'checking' : status);
    void api.session(request.signal, 8_000).then(({operator}) => {
      if (request.signal.aborted) return;
      const sessionOperatorId = typeof operator.id === 'string' ? operator.id : '';
      const knownOperator = sessionOperatorId.length > 0 && sessionOperatorId.length <= 128;
      if (knownOperator && operatorId.current !== null && operatorId.current !== sessionOperatorId) {
        // Another account took over: drop rows from the previous scope before reloading.
        setRows(null);
        setCanImportProject(false);
        setError("");
        void load();
      }
      if (knownOperator) {
        if (!bindMeetingAccount(sessionOperatorId)) {
          window.location.reload();
          return;
        }
        operatorId.current = sessionOperatorId;
      }
      setReadOnly(operator.role === 'reader');
      setCanManageSharedSettings(operator.role === 'owner' && operator.project_ids === null);
      setCanImportProject(knownOperator && operator.role !== 'reader' && operator.project_ids === null);
      setProjectCreationStatus('allowed');
    }).catch(() => {
      if (request.signal.aborted) return;
      setProjectCreationStatus(status => status === 'checking' ? 'unavailable' : status);
      setCanManageSharedSettings(false);
      setCanImportProject(false);
    });
  }, []);
  useEffect(() => {
    refreshPermissions();
    window.addEventListener('focus', refreshPermissions);
    return () => {
      permissionRequest.current?.abort();
      window.removeEventListener('focus', refreshPermissions);
    };
  }, [refreshPermissions]);

  useEffect(() => {
    load();
    const refreshVisible = () => {if(!document.hidden)void load(true);};
    const timer = window.setInterval(() => {
      if (portfolioState.current==='failed' || (portfolioState.current==='ready' && /^\/app\/?$|^\/app\/(projects|projets|mail)\/?$/.test(agentLocation(window.location.pathname))))refreshVisible();
    }, 10_000);
    window.addEventListener("focus",refreshVisible);
    window.addEventListener("online",refreshVisible);
    document.addEventListener("visibilitychange",refreshVisible);
    return()=>{loadGeneration.current++;window.clearInterval(timer);window.removeEventListener("focus",refreshVisible);window.removeEventListener("online",refreshVisible);document.removeEventListener("visibilitychange",refreshVisible);};
  }, [load]);

  return <WorkspaceShell projectCreationStatus={projectCreationStatus} retryProjectCreationAccess={refreshPermissions} readOnly={readOnly} canImportProject={canImportProject} canManageSharedSettings={canManageSharedSettings} rows={rows ?? []} portfolioLoading={!rows && !error} portfolioUnavailable={!rows && !!error} reload={load} error={error} ProjectPanel={ProjectPanel}
    MailPanel={MailPanel} CreatePanel={CreatePanel} />;
}
