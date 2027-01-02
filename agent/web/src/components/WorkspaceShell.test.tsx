import { useLayoutEffect,useRef,useState,type ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { api, type CdcItem, type PortfolioRow } from "../lib/api";
import { getActivitySnapshot } from "../lib/asyncActivity";
import { identityApi } from "../lib/projectIdentity";
import { deliverableApi } from "../lib/projectDeliverables";
import { documentApi, type DocumentPreferences } from "../lib/projectDocuments";
import { blankNote, notesApi } from "../lib/projectNotes";
import * as searchApi from "../lib/searchApi";
import {workspaceApi} from "../lib/workspaceApi";
import {fusionSources} from '../lib/fusionSources';
import {fusionInsights} from '../lib/fusionInsights';
import {meetingWorkspaceHref,requestMeetingWorkspace} from '../lib/meetingWorkspace';
import { WorkspaceShell, type ProjectWorkspaceProps, type ProjectCreateProps } from "./WorkspaceShell";
import { CdcReviewPanel } from "./CdcReviewPanel";

vi.mock("./SettingsForms", () => ({
  AiSettingsForm: () => <input aria-label="Brouillon général de test" />,
  MailSettingsForm: () => <input aria-label="Brouillon mails de test" />,
  MemorySettingsForm: () => <input aria-label="Brouillon recherche de test" />,
}));
vi.mock("./OperationsPanel", () => ({OperationsPanel: () => <p>Maintenance de test</p>}));
vi.mock("./SourceInspector", () => ({SourceInspector: () => null}));
vi.mock("./ThunderbirdPanel", () => ({ThunderbirdPanel: ({active}:{active?:boolean}) => <span data-testid="thunderbird-activity" data-active={String(active)} />}));
vi.mock("./ActionDashboard", () => ({ActionDashboard: () => <p>Actions de test</p>}));
vi.mock("./XprojiPanel", () => ({XprojiPanel: () => <section aria-label="Import XProji de test">Formulaire XProji</section>}));
vi.mock("./SagePanel", () => ({SagePanel: () => <section aria-label="Import Sage de test">Formulaire Sage</section>}));
vi.mock("./PersonalFilesWorkspace", () => ({
  PersonalFilesWorkspace: ({active}:{active?:boolean}) => <section aria-label="Mes fichiers de test" data-active={String(!!active)}>Dossier personnel</section>,
}));
vi.mock("./WorkspaceViews", () => ({
  GlobalMeetingsView: ({initialProjectId,creationRequest,studioNavigation,onStudioOpenChange}:{initialProjectId?:string;creationRequest?:{key:number;projectId?:string}|null;studioNavigation?:ReactNode;onStudioOpenChange?:(open:boolean)=>void}) => {
    const [open,setOpen]=useState(false);
    return <section aria-label="Réunions globales de test">Périmètre tous les projets
      <p>Projet du Studio : {initialProjectId||'tous'}</p>
      <button type="button" onClick={()=>{setOpen(true);onStudioOpenChange?.(true);}}>Ouvrir le Studio de test</button>
      {open&&<div className="meeting-studio"><details className="meeting-preparation" open><summary>Préparation</summary>{studioNavigation}<button type="button" onClick={()=>{setOpen(false);onStudioOpenChange?.(false);}}>Fermer le Studio de test</button></details></div>}
      {creationRequest&&<form aria-label="Préparation demandée depuis Sources"><output aria-label="Projet proposé">{creationRequest.projectId||'À rattacher'}</output></form>}
    </section>;
  },
  GlobalKnowledgeView: () => <section aria-label="Connaissance globale de test">Périmètre tous les projets</section>,
  GlobalJobsView: ({active}: {active: boolean}) => <section aria-label="Traitements de test" data-active={String(active)}>État serveur</section>,
  SourceInspector: () => null,
}));

// Les dialogues du Bureau utilisent showModal/close, absents de jsdom.
Object.defineProperty(HTMLDialogElement.prototype,'showModal',{configurable:true,writable:true,value:function(this:HTMLDialogElement){this.setAttribute('open','');}});
Object.defineProperty(HTMLDialogElement.prototype,'close',{configurable:true,writable:true,value:function(this:HTMLDialogElement){this.removeAttribute('open');}});

beforeEach(() => {localStorage.clear(); window.history.replaceState(null, "", "/app/");});
afterEach(() => {cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals();});
const row = (id: string, code: string): PortfolioRow => ({id, code, title: `Projet ${code}`, status: "active", client_name: "Client test",
  jalon_en_cours: "Revue", jalon_echeance: "2026-10-09", avancement: 25, raf: 40, taches: "", en_retard: 0, corrections: 0, correction_label: "",
  initial_hours: 100, consumed_hours: 25, remaining_mode: "budget_balance", overrun_hours: 0, unconfirmed: 0, open_points: 0,
  brain_project_id: `brain-${id}`, brain_code: code});
const rows = [row("erp-a", "A-100"), row("erp-b", "B-200")];
it("présente la fraîcheur importée sans échéance de jalon et sans faire d’une absence un zéro", () => {
  window.history.replaceState(null,"","/app/projets");
  const dashboard:NonNullable<PortfolioRow["dashboard"]>={
    as_of_date:"2026-10-10",planning_revision:7,current_milestone:{id:"m1",title:"Essais atelier",contractual_date:"",forecast_date:"",actual_date:""},
    next_deadline:{id:"m2",title:"Visa du plan",due_date:"2026-10-11",date_kind:"contractual",contractual_date:"2026-10-11",forecast_date:"",actual_date:""},
    tasks:{total:0,done:0,blocked:0,overdue:0},progress:null,hours:{budget:null,budget_origin:null,consumed:null,remaining:null,
      validated:null,provisional:null,balance:null,overrun:null,source_health:{status:"missing",source:"xproji",source_date:null},balance_reason:"missing_budget"}
  };
  render(<WorkspaceShell rows={[{...rows[0],jalon_en_cours:"Ancienne étape",dashboard}]} reload={async()=>{}}
    ProjectPanel={ProjectDraft} MailPanel={()=>null} CreatePanel={()=>null}/>);
  expect(screen.getByText("Aucune tâche à compter")).toBeTruthy();
  expect(screen.getByText("Consommation inconnue")).toBeTruthy();
  expect(screen.getByText("XProji · sans export")).toBeTruthy();
  expect(screen.queryByText("Essais atelier")).toBeNull();
  expect(screen.queryByText(/Visa du plan/)).toBeNull();
  expect(screen.queryByText("Ancienne étape")).toBeNull();
});

it("ouvre le formulaire depuis une fiche en lecture seule", () => {
  window.history.replaceState(null, "", "/app/projects/erp-a");
  const props = {rows, reload: async()=>{}, ProjectPanel: ProjectDraft, MailPanel:()=>null,
    CreatePanel:({canImport}:ProjectCreateProps)=> <p>{canImport ? "Import disponible" : "Création manuelle uniquement"}</p>};
  render(<WorkspaceShell {...props} readOnly canImportProject={false}/>);
  fireEvent.click(screen.getByRole("button", {name:/Nouveau projet/}));
  expect(screen.getByRole("heading", {name:"Nouveau projet"})).toBeTruthy();
  expect(screen.getByText("Création manuelle uniquement")).toBeTruthy();
});

it("permet de relancer la vérification des droits depuis le parcours de création", () => {
  window.history.replaceState(null, "", "/app/projets");
  const retry = vi.fn();
  const props = {rows:[], reload:async()=>{}, ProjectPanel:ProjectDraft, MailPanel:()=>null, CreatePanel:()=> <p>Formulaire de création</p>};
  const view = render(<WorkspaceShell {...props} projectCreationStatus="checking" retryProjectCreationAccess={retry}/>);
  fireEvent.click(screen.getByRole("button", {name:"Nouveau projet"}));
  expect(screen.getByText(/Vérification de votre connexion/)).toBeTruthy();
  view.rerender(<WorkspaceShell {...props} projectCreationStatus="unavailable" retryProjectCreationAccess={retry}/>);
  fireEvent.click(screen.getByRole("button", {name:"Réessayer"}));
  expect(retry).toHaveBeenCalledOnce();
  expect(screen.queryByText("Formulaire de création")).toBeNull();
  view.rerender(<WorkspaceShell {...props} projectCreationStatus="allowed" retryProjectCreationAccess={retry}/>);
  expect(screen.getByText("Formulaire de création")).toBeTruthy();
});
it("ouvre le nouveau projet et retrouve les filtres du portefeuille au retour", async () => {
  window.history.replaceState(null,"","/app/projects");
  function Creator({onCreated}:ProjectCreateProps) {return <button onClick={()=>void onCreated?.("erp-new")}>Terminer la création</button>;}
  function Harness() {
    const [portfolio,setPortfolio]=useState(rows);
    return <WorkspaceShell rows={portfolio} reload={async()=>{setPortfolio([...rows,row("erp-new","NEW-0807")]);}}
      ProjectPanel={ProjectDraft} MailPanel={()=>null} CreatePanel={Creator}/>;
  }
  render(<Harness/>);
  fireEvent.change(within(portfolioView()).getByRole("searchbox",{name:"Rechercher un projet"}),{target:{value:"A-100"}});
  fireEvent.change(within(portfolioView()).getByLabelText("État des projets"),{target:{value:"closed"}});
  fireEvent.click(screen.getByRole("button",{name:/Nouveau projet/}));
  fireEvent.click(screen.getByRole("button",{name:"Terminer la création"}));
  await screen.findByRole("heading",{name:"Projet NEW-0807"});
  expect(window.location.pathname).toBe("/app/projets/erp-new/synthese");
  fireEvent.click(screen.getByRole("button",{name:"Tous les projets"}));
  expect(window.location.pathname).toBe("/app/projets");
  expect((within(portfolioView()).getByRole("searchbox",{name:"Rechercher un projet"}) as HTMLInputElement).value).toBe("A-100");
  expect((within(portfolioView()).getByLabelText("État des projets") as HTMLSelectElement).value).toBe("closed");
});
function ProjectDraft({projectId, initialTab, onTabChange, projectActions, projectSearch, onOpenNotes, back, row}: ProjectWorkspaceProps) {
  const [draft, setDraft] = useState("");
  return <section aria-label={`Projet ${projectId}`}><h1>{row?.title??projectId}</h1>
    <button type="button" onClick={back}>Tous les projets</button>{projectActions}{projectSearch}<p>Rubrique projet : {initialTab}</p>
    <label>Brouillon {projectId}<input value={draft} onChange={event => setDraft(event.target.value)} /></label>
    <button type="button" onClick={() => onTabChange?.("cdc")}>Exigences du projet</button>
    <button type="button" onClick={() => onTabChange?.("documents")}>Documents du projet</button>
    <button type="button" onClick={() => onOpenNotes?.()}>Ouvrir dans Notes</button>
  </section>;
}
function ReleasableProject({projectId,registerCache}:ProjectWorkspaceProps) {
  const retained=useRef(false),[draft,setDraft]=useState('');
  useLayoutEffect(()=>registerCache?.(projectId,()=>!retained.current),[projectId,registerCache]);
  return <section aria-label={`Fiche ${projectId}`}><label>Saisie {projectId}<input value={draft} onChange={event=>{retained.current=true;setDraft(event.target.value);}}/></label></section>;
}
function UncertainProject({projectId,registerCache}:ProjectWorkspaceProps) {
  const [draft,setDraft]=useState('');
  useLayoutEffect(()=>registerCache?.(projectId,()=>{if(projectId==='p1')throw new Error('état inconnu');return true;}),[projectId,registerCache]);
  return <label>Saisie {projectId}<input value={draft} onChange={event=>setDraft(event.target.value)}/></label>;
}

const dock = () => screen.getByRole("navigation", {name: "Barre d’applications"});
function openApp(name: string) {
  fireEvent.click(screen.getByRole("button", {name: "Ouvrir le lanceur d’applications"}));
  const launcher = screen.getByRole("dialog", {name: "Applications Kiara"});
  fireEvent.click(within(launcher).getByRole("button", {name}));
}
function openProjectList() {
  const frame = screen.queryByRole("region", {name: "Fenêtre Projet"});
  if (frame) fireEvent.click(within(frame).getByRole("button", {name: "Fermer Projet"}));
  fireEvent.click(within(dock()).getByRole("button", {name: "Projet"}));
}
function openMail() {fireEvent.click(within(dock()).getByRole("button", {name: "Mails"}));}
function openSettings() {fireEvent.click(within(dock()).getByRole("button", {name: "Réglages"}));}
const portfolioView = () => document.querySelector<HTMLElement>('[data-workspace-view="projects"]')!;

it('limite les fiches libérables sans évincer les brouillons après de nombreux projets',()=>{
  const many=Array.from({length:12},(_,index)=>row(`p${index+1}`,`C-${String(index+1).padStart(2,'0')}`));
  window.history.replaceState(null,'','/app/projets');
  const {container}=render(<WorkspaceShell rows={many} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ReleasableProject}
    MailPanel={()=>null} CreatePanel={()=>null}/>);
  const open=(index:number)=>fireEvent.click(screen.getByRole('button',{name:`C-${String(index).padStart(2,'0')} · Projet C-${String(index).padStart(2,'0')}`}));
  open(1);fireEvent.change(screen.getByRole('textbox',{name:'Saisie p1'}),{target:{value:'Brouillon à conserver'}});openProjectList();
  for(let index=2;index<=12;index++){open(index);openProjectList();}
  expect(container.querySelectorAll('[data-workspace-view^="project:"]').length).toBeLessThanOrEqual(6);
  expect(container.querySelector('[data-workspace-view="project:p1"]')).toBeTruthy();
  expect(container.querySelector('[data-workspace-view="project:p2"]')).toBeNull();
  open(1);expect((screen.getByRole('textbox',{name:'Saisie p1'}) as HTMLInputElement).value).toBe('Brouillon à conserver');
});

it('conserve les fiches qui ne déclarent pas explicitement leur état libérable',()=>{
  const many=Array.from({length:8},(_,index)=>row(`p${index+1}`,`C-${String(index+1).padStart(2,'0')}`));
  window.history.replaceState(null,'','/app/projets');
  const {container}=render(<WorkspaceShell rows={many} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ProjectDraft}
    MailPanel={()=>null} CreatePanel={()=>null}/>);
  for(let index=1;index<=8;index++){
    fireEvent.click(screen.getByRole('button',{name:`C-${String(index).padStart(2,'0')} · Projet C-${String(index).padStart(2,'0')}`}));
    openProjectList();
  }
  expect(container.querySelectorAll('[data-workspace-view^="project:"]')).toHaveLength(8);
});

it('conserve la fiche lorsque son contrôle de libération échoue',()=>{
  const many=Array.from({length:8},(_,index)=>row(`p${index+1}`,`C-${String(index+1).padStart(2,'0')}`));
  window.history.replaceState(null,'','/app/projets');
  const {container}=render(<WorkspaceShell rows={many} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={UncertainProject}
    MailPanel={()=>null} CreatePanel={()=>null}/>);
  for(let index=1;index<=8;index++){
    fireEvent.click(screen.getByRole('button',{name:`C-${String(index).padStart(2,'0')} · Projet C-${String(index).padStart(2,'0')}`}));
    if(index===1)fireEvent.change(screen.getByRole('textbox',{name:'Saisie p1'}),{target:{value:'À préserver'}});
    openProjectList();
  }
  expect(container.querySelector<HTMLInputElement>('[data-workspace-view="project:p1"] input')?.value).toBe('À préserver');
  expect(container.querySelectorAll('[data-workspace-view^="project:"]').length).toBeLessThanOrEqual(6);
});

it('dépasse la limite plutôt que de supprimer plusieurs brouillons protégés',()=>{
  const many=Array.from({length:8},(_,index)=>row(`p${index+1}`,`C-${String(index+1).padStart(2,'0')}`));
  window.history.replaceState(null,'','/app/projets');
  const {container}=render(<WorkspaceShell rows={many} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ReleasableProject}
    MailPanel={()=>null} CreatePanel={()=>null}/>);
  for(let index=1;index<=8;index++){
    fireEvent.click(screen.getByRole('button',{name:`C-${String(index).padStart(2,'0')} · Projet C-${String(index).padStart(2,'0')}`}));
    fireEvent.change(screen.getByRole('textbox',{name:`Saisie p${index}`}),{target:{value:`Brouillon ${index}`}});
    openProjectList();
  }
  expect(container.querySelectorAll('[data-workspace-view^="project:"]')).toHaveLength(8);
  for(let index=1;index<=8;index++){
    const input=container.querySelector<HTMLInputElement>(`[data-workspace-view="project:p${index}"] input`);
    expect(input?.value).toBe(`Brouillon ${index}`);
  }
});

it('évince la fiche libérable la moins récemment consultée',()=>{
  const many=Array.from({length:7},(_,index)=>row(`p${index+1}`,`C-${String(index+1).padStart(2,'0')}`));
  window.history.replaceState(null,'','/app/projets');
  const {container}=render(<WorkspaceShell rows={many} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ReleasableProject}
    MailPanel={()=>null} CreatePanel={()=>null}/>);
  const open=(index:number)=>fireEvent.click(screen.getByRole('button',{name:`C-${String(index).padStart(2,'0')} · Projet C-${String(index).padStart(2,'0')}`}));
  for(let index=1;index<=6;index++){open(index);openProjectList();}
  open(1);openProjectList();open(7);openProjectList();
  expect(container.querySelector('[data-workspace-view="project:p1"]')).toBeTruthy();
  expect(container.querySelector('[data-workspace-view="project:p2"]')).toBeNull();
  expect(container.querySelectorAll('[data-workspace-view^="project:"]')).toHaveLength(6);
});
function setup(ProjectPanel = ProjectDraft) {
  return render(<WorkspaceShell rows={rows} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ProjectPanel}
    MailPanel={() => <section aria-label="Mails de test">Liste des mails</section>} CreatePanel={() => null} />);
}

it("place le focus sur le titre chargé et le rend à la ligne du portefeuille", async () => {
  window.history.replaceState(null,"","/app/projets");
  let showTitle:()=>void=()=>{};
  function LoadingProject({back}:ProjectWorkspaceProps) {
    const [ready,setReady]=useState(false);
    showTitle=()=>setReady(true);
    return <><button type="button" onClick={back}>Tous les projets</button>
      {ready?<h1>Fiche du convoyeur</h1>:<p role="status">Chargement…</p>}</>;
  }
  setup(LoadingProject);
  const row=screen.getByRole("button",{name:"B-200 · Projet B-200"});
  row.focus();fireEvent.click(row);
  expect(document.activeElement).toBe(screen.getByRole("main"));
  await act(async()=>showTitle());
  expect(document.activeElement).toBe(screen.getByRole("heading",{name:"Fiche du convoyeur"}));
  fireEvent.click(screen.getByRole("button",{name:"Tous les projets"}));
  expect(document.activeElement).toBe(row);
});

it('renvoie l’ancienne rubrique Thunderbird vers les réglages de la liaison',async()=>{
  window.history.replaceState(null,'','/app/imports?connection=thunderbird');setup();
  expect(screen.queryByTestId('thunderbird-activity')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Ouvrir les réglages Thunderbird'}));
  expect(window.location.pathname+window.location.search).toBe('/app/settings?settings=mail');
  expect(await screen.findByRole('heading',{name:'Mails et Thunderbird'})).toBeTruthy();
  expect(screen.getByText('Installer ou mettre à jour la liaison Thunderbird')).toBeTruthy();
});

it('ouvre l’import XProji par défaut pour un administrateur, y compris via un ancien lien Sage',async()=>{
  window.history.replaceState(null,'','/app/imports');setup();
  expect(screen.getByRole('button',{name:'Import XProji'}).getAttribute('aria-pressed')).toBe('true');
  expect(await screen.findByRole('region',{name:'Import XProji de test'})).toBeTruthy();
  cleanup();
  window.history.replaceState(null,'','/app/imports?connection=sage');setup();
  expect(screen.getByRole('button',{name:'Import XProji'}).getAttribute('aria-pressed')).toBe('true');
  expect(await screen.findByRole('region',{name:'Import XProji de test'})).toBeTruthy();
});

it('ouvre Thunderbird par défaut pour un rôle sans accès XProji',()=>{
  window.history.replaceState(null,'','/app/imports?connection=xproji');
  render(<WorkspaceShell rows={rows} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ProjectDraft}
    MailPanel={()=>null} CreatePanel={()=>null} canManageSharedSettings={false}/>);
  expect(screen.queryByRole('button',{name:'Import XProji'})).toBeNull();
  expect(screen.getByRole('button',{name:'Thunderbird'}).getAttribute('aria-pressed')).toBe('true');
  expect(screen.getByRole('button',{name:'Ouvrir les réglages Thunderbird'})).toBeTruthy();
});

it('sélectionne l’import XProji dès que les droits administrateur sont chargés', async()=>{
  window.history.replaceState(null,'','/app/imports');
  const shell = (canManageSharedSettings:boolean) => <WorkspaceShell rows={rows} reload={vi.fn().mockResolvedValue(undefined)}
    ProjectPanel={ProjectDraft} MailPanel={()=>null} CreatePanel={()=>null} canManageSharedSettings={canManageSharedSettings}/>;
  const {rerender} = render(shell(false));
  expect(screen.getByRole('button',{name:'Thunderbird'}).getAttribute('aria-pressed')).toBe('true');
  rerender(shell(true));
  expect(screen.getByRole('button',{name:'Import XProji'}).getAttribute('aria-pressed')).toBe('true');
  expect(await screen.findByRole('region',{name:'Import XProji de test'})).toBeTruthy();
});

it('ne propose plus d’onglet Sage séparé dans le Bureau Windows', async()=>{
  document.body.dataset.kiaraWindows='true';
  try {
    window.history.replaceState(null,'','/app/imports?connection=sage');setup();
    expect(screen.queryByRole('button',{name:'Import Sage'})).toBeNull();
    expect(screen.getByRole('button',{name:'Import XProji'}).getAttribute('aria-pressed')).toBe('true');
    expect(await screen.findByRole('region',{name:'Import XProji de test'})).toBeTruthy();
  } finally {
    delete document.body.dataset.kiaraWindows;
  }
});

it('ne propose aucun import à un compte en lecture seule', ()=>{
  document.body.dataset.kiaraWindows='true';
  try {
    window.history.replaceState(null,'','/app/imports?connection=sage');
    render(<WorkspaceShell rows={rows} reload={vi.fn().mockResolvedValue(undefined)} ProjectPanel={ProjectDraft}
      MailPanel={()=>null} CreatePanel={()=>null} readOnly canManageSharedSettings={false}/>);
    expect(screen.queryByRole('button',{name:'Import Sage'})).toBeNull();
    expect(screen.queryByRole('button',{name:'Import XProji'})).toBeNull();
    expect(screen.getByRole('button',{name:'Thunderbird'}).getAttribute('aria-pressed')).toBe('true');
  } finally {
    delete document.body.dataset.kiaraWindows;
  }
});

it("propose le retour aux conversations uniquement dans le client Kiara", () => {
  const first = setup();
  expect(screen.queryByRole("link", {name: "Conversations"})).toBeNull();
  first.unmount();
  document.body.dataset.kiaraDesktop = "true";
  try {
    setup();
    fireEvent.click(screen.getByRole("button",{name:"Ouvrir le lanceur d’applications"}));
    const launcher=screen.getByRole("dialog",{name:"Applications Kiara"});
    expect(within(launcher).getByRole("link", {name: "Conversations"}).getAttribute("href")).toBe("/chat");
  } finally {
    delete document.body.dataset.kiaraDesktop;
  }
});

it("reprend le thème des Conversations et renvoie vers son réglage sous Windows", () => {
  localStorage.setItem("fred-theme","dark");
  localStorage.setItem("agent-ui-theme","light");
  window.history.replaceState(null,"","/app/settings?settings=appearance");
  document.body.dataset.kiaraDesktop="true";
  document.body.dataset.kiaraWindows="true";
  try {
    const {container}=setup();
    expect(container.querySelector(".workspace-shell")?.getAttribute("data-workspace-theme")).toBe("dark");
    expect(screen.getByRole('link',{name:'Ouvrir les réglages d’apparence'}).getAttribute('href')).toBe('/chat#reglages-apparence');
    const settings = within(screen.getByRole("navigation",{name:"Réglages"}));
    fireEvent.click(settings.getByRole("button",{name:"Mon accès"}));
    expect(screen.getByRole("link",{name:"Ouvrir mon accès"}).getAttribute("href")).toBe("/chat#reglages");
    fireEvent.click(settings.getByRole("button",{name:"Mises à jour"}));
    expect(screen.getByRole("link",{name:"Ouvrir mises à jour"}).getAttribute("href")).toBe("/chat#reglages");
    expect(localStorage.getItem("agent-ui-theme")).toBe("light");
  } finally {
    delete document.body.dataset.kiaraDesktop;
    delete document.body.dataset.kiaraWindows;
  }
});

it('garde le même menu pour chaque réglage Windows et réutilise le panneau du relais',()=>{
  window.history.replaceState(null,'','/app/settings');
  Object.assign(document.body.dataset,{kiaraDesktop:'true',kiaraWindows:'true',kiaraDeviceSettings:'true',kiaraInlineSettings:'true'});
  try {
    setup();
    const menu=screen.getByRole('navigation',{name:'Réglages'});
    fireEvent.click(within(menu).getByRole('button',{name:'Apparence'}));
    expect(screen.getByTitle('Palette et thème').getAttribute('src')).toBe('/device-settings');
    expect(screen.queryByRole('combobox',{name:'Thème'})).toBeNull();
    const panels=['Notifications','Mon accès','Conversation vocale','Dictée','Mises à jour','Connexion au serveur','API locale et intégrations'];
    let embedded: HTMLElement|undefined;
    for(const button of within(menu).getAllByRole('button')){
      const title=button.textContent!;
      fireEvent.click(button);
      expect(screen.getByRole('navigation',{name:'Réglages'})).toBe(menu);
      expect(button.getAttribute('aria-pressed')).toBe('true');
      if(panels.includes(title)){
        const frame=within(screen.getByRole('main')).getByTitle(title);
        expect(frame.getAttribute('src')).toBe('/device-settings');
        embedded??=frame;
        expect(frame).toBe(embedded);
      }
    }
  } finally {
    for(const name of ['kiaraDesktop','kiaraWindows','kiaraDeviceSettings','kiaraInlineSettings'])delete document.body.dataset[name];
  }
});

it('garde le même menu Réglages Linux pour un lecteur et un propriétaire, Apparence comprise',()=>{
  window.history.replaceState(null,'','/app/settings?settings=appearance');
  const flags={kiaraManagedDesktop:'true',kiaraDeviceSettings:'true',kiaraInlineSettings:'true'};
  Object.assign(document.body.dataset,flags);
  const shell=(readOnly:boolean)=><WorkspaceShell rows={rows} reload={vi.fn().mockResolvedValue(undefined)}
    ProjectPanel={ProjectDraft} MailPanel={()=>null} CreatePanel={()=>null}
    readOnly={readOnly} canManageSharedSettings={!readOnly}/>;
  const labels=()=>{
    const menu=screen.getByRole('navigation',{name:'Réglages'});
    return within(menu).getAllByRole('group').map(group=>({
      label:group.getAttribute('aria-label'),
      items:within(group).getAllByRole('button').map(item=>item.textContent),
    }));
  };
  try {
    const reader=render(shell(true));
    const readerMenu=screen.getByRole('navigation',{name:'Réglages'});
    const readerLabels=labels();
    for(const label of ['Mises à jour','Connexion au serveur','API locale et intégrations','Conversation vocale','Dictée'])
      expect(within(readerMenu).getByRole('button',{name:label})).toBeTruthy();
    expect(screen.getByTitle('Palette et thème').getAttribute('src')).toBe('/device-settings');
    expect((screen.getByLabelText('Densité de l’espace de travail') as HTMLSelectElement).disabled).toBe(false);
    fireEvent.click(within(readerMenu).getByRole('button',{name:'Assistant IA'}));
    expect(reader.container.querySelector<HTMLFieldSetElement>('fieldset.settings-fields')?.disabled).toBe(true);
    reader.unmount();
    window.history.replaceState(null,'','/app/settings?settings=appearance');
    const owner=render(shell(false));
    expect(labels()).toEqual(readerLabels);
    expect(owner.container.querySelector<HTMLFieldSetElement>('fieldset.settings-fields')?.disabled).toBe(false);
  } finally {
    for(const name of Object.keys(flags))delete document.body.dataset[name];
  }
});

it('ouvre chaque réglage appareil à droite du même menu, à une URL dédiée',()=>{
  window.history.replaceState(null,'','/app/settings');
  const flags={kiaraDesktop:'true',kiaraWindows:'true',kiaraDeviceSettings:'true',kiaraInlineSettings:'true',kiaraNativeSettings:'true'};
  Object.assign(document.body.dataset,flags);
  try {
    setup();
    const menu=screen.getByRole('navigation',{name:'Réglages'});
    const entries=[
      ['Conversation vocale','vocal'], ['Dictée','dictee'], ['Connexion au serveur','connexion'],
      ['Mises à jour','mises-a-jour'], ['API locale et intégrations','api-locale'],
    ];
    for(const [title,section] of entries){
      const link=within(menu).getByRole('button',{name:title});
      fireEvent.click(link);
      const frame=screen.getByTitle(title);
      expect(screen.getByRole('navigation',{name:'Réglages'})).toBe(menu);
      expect(link.getAttribute('aria-pressed')).toBe('true');
      expect(frame.getAttribute('src')).toBe('/device-settings?section='+section);
      expect(frame.closest('[hidden]')).toBeNull();
      expect(window.location.search).toBe('?settings='+section);
    }
    expect(screen.getByTitle('Conversation vocale').closest('[hidden]')).toBeTruthy();
  } finally {
    for(const name of Object.keys(flags))delete document.body.dataset[name];
  }
});

it("place les notifications dans l’en-tête Windows et protège les corrections ouvertes", () => {
  window.history.replaceState(null,"","/app/activite");
  document.body.dataset.kiaraDesktop="true";
  document.body.dataset.kiaraWindows="true";
  try {
    setup();
    const notification=screen.getByRole("link",{name:"Notifications"});
    expect(notification.closest("header")).toBeTruthy();
    expect(notification.getAttribute("href")).toBe("/chat#notifications");
    const correction=screen.getByRole("main");
    correction.dataset.workspaceDirty="true";
    expect(fireEvent.click(notification)).toBe(false);
    expect(screen.getByText("Enregistrez ou fermez la modification en cours avant de revenir à Conversations.")).toBeTruthy();
  } finally {
    delete document.body.dataset.kiaraDesktop;
    delete document.body.dataset.kiaraWindows;
  }
});

it("ouvre Mes fichiers et le portefeuille Projet depuis le lanceur du Bureau", async () => {
  setup();
  openApp("Mes fichiers");
  expect(window.location.pathname).toBe("/app/fichiers");
  expect(await screen.findByRole("region", {name: "Mes fichiers de test"})).toBeTruthy();
  openApp("Projet");
  expect(window.location.pathname).toBe("/app/projets");
  expect(within(portfolioView()).getByRole("searchbox", {name: "Rechercher un projet"})).toBeTruthy();
});

it("ouvre une application depuis le Bureau puis la masque au retour par l’historique", async () => {
  setup();
  const home=screen.getByRole('main');
  fireEvent.click(within(home).getByRole('button',{name:'Mes fichiers'}));
  expect(await screen.findByRole('region',{name:'Mes fichiers de test'})).toBeTruthy();
  act(()=>{
    window.history.replaceState(null,'','/app/');
    window.dispatchEvent(new PopStateEvent('popstate'));
  });
  expect(within(screen.getByRole('main')).getByRole('heading',{name:'Bureau Kiara'})).toBeTruthy();
  expect(screen.queryByRole('region',{name:'Fenêtre Mes fichiers'})).toBeNull();
  fireEvent.click(within(dock()).getByRole('button',{name:'Mes fichiers'}));
  expect(screen.getByRole('region',{name:'Fenêtre Mes fichiers'})).toBeTruthy();
});

it("ferme la position de la barre avec Échap et rend le focus à la commande", () => {
  setup();
  const menu=dock().querySelector('details')!;
  const trigger=menu.querySelector('summary')!;
  menu.open=true;
  const choice=within(menu).getByRole('button',{name:'En bas'});
  choice.focus();
  fireEvent.keyDown(choice,{key:'Escape'});
  expect(menu.open).toBe(false);
  expect(document.activeElement).toBe(trigger);
});

it("affiche le nom de toutes les applications dans la barre", () => {
  setup();
  for (const label of ["Projet","Notes","Mes fichiers","Mails","Réunions","Réglages"]) {
    expect(within(dock()).getByText(label)).toBeTruthy();
  }
});

it("masque une application au clic droit et la rétablit", () => {
  setup();
  const files = within(dock()).getByRole('button',{name:'Mes fichiers'});
  fireEvent.contextMenu(files);
  const menu = screen.getByRole('menu',{name:'Actions pour Mes fichiers'});
  fireEvent.click(within(menu).getByRole('menuitem',{name:'Masquer Mes fichiers'}));
  expect(within(dock()).queryByRole('button',{name:'Mes fichiers'})).toBeNull();
  expect(JSON.parse(localStorage.getItem('kiara-desktop-hidden-apps')||'[]')).toContain('files');
  const options = dock().querySelector('details')!;
  options.open = true;
  fireEvent.click(within(options).getByRole('button',{name:/Rétablir les applications masquées/}));
  expect(within(dock()).getByRole('button',{name:'Mes fichiers'})).toBeTruthy();
});

it("ouvre les actions d’une application au clavier et les referme avec Échap", () => {
  setup();
  const notes = within(dock()).getByRole('button',{name:'Notes'});
  notes.focus();
  fireEvent.keyDown(notes,{key:'F10',shiftKey:true});
  expect(screen.getByRole('menu',{name:'Actions pour Notes'})).toBeTruthy();
  fireEvent.keyDown(document,{key:'Escape'});
  expect(screen.queryByRole('menu',{name:'Actions pour Notes'})).toBeNull();
  expect(document.activeElement).toBe(notes);
});

it("revient à l’interface précédente en sautant les rubriques du projet et des réglages", () => {
  setup();
  const back=within(dock()).getByRole<HTMLButtonElement>('button',{name:'Retour'});
  expect(back.disabled).toBe(true);
  openApp("Projet");
  fireEvent.click(screen.getByRole('button',{name:"B-200 · Projet B-200"}));
  fireEvent.click(screen.getByRole('button',{name:"Documents du projet"}));
  const projectUrl=window.location.href;
  openSettings();
  fireEvent.click(within(screen.getByRole('navigation',{name:'Réglages'})).getByRole('button',{name:'Apparence'}));
  fireEvent.click(back);
  expect(window.location.href).toBe(projectUrl);
  expect(screen.getByText('Rubrique projet : documents')).toBeTruthy();
  fireEvent.click(back);
  expect(screen.getByRole('heading',{name:'Bureau Kiara'})).toBeTruthy();
  expect(back.disabled).toBe(true);
});

it("revient du correcteur à la conversation dans la fenêtre Windows", () => {
  window.history.replaceState(null,'','/app/conversations');
  Object.assign(document.body.dataset,{kiaraDesktop:'true',kiaraWindows:'true'});
  try {
    setup();
    const frame=screen.getByTitle<HTMLIFrameElement>('Conversations Kiara');
    const child=frame.contentWindow!;
    const sendView=(active:boolean)=>fireEvent(window,new MessageEvent('message',{
      origin:window.location.origin,source:child,data:{type:'kiara:corrector-view',active}
    }));
    const back=within(dock()).getByRole<HTMLButtonElement>('button',{name:'Retour'});
    expect(back.disabled).toBe(true);
    sendView(true);
    expect(back.disabled).toBe(false);
    const post=vi.spyOn(child,'postMessage').mockImplementation(()=>{});
    fireEvent.click(back);
    expect(post).toHaveBeenCalledWith({type:'kiara:corrector-back'},window.location.origin);
    expect(window.location.pathname).toBe('/app/conversations');
    sendView(false);
    expect(back.disabled).toBe(true);
  } finally {
    delete document.body.dataset.kiaraDesktop;
    delete document.body.dataset.kiaraWindows;
  }
});

it("garde les raccourcis du Bureau pour le lanceur, les fenêtres et la recherche", async () => {
  setup();
  fireEvent.keyDown(window,{code:'Space',key:' ',ctrlKey:true});
  const launcher = await screen.findByRole('dialog',{name:'Applications Kiara'});
  expect(launcher.hasAttribute('open')).toBe(true);
  fireEvent.keyDown(window,{code:'Space',key:' ',ctrlKey:true});
  expect(launcher.hasAttribute('open')).toBe(false);
  fireEvent.keyDown(window,{key:'F3'});
  const windows = await screen.findByRole('dialog',{name:'Fenêtres ouvertes'});
  expect(windows.hasAttribute('open')).toBe(true);
  fireEvent.keyDown(window,{key:'F3'});
  expect(windows.hasAttribute('open')).toBe(false);
  fireEvent.keyDown(window,{key:'k',ctrlKey:true});
  expect(window.location.pathname).toBe('/app/search');
});

it("ouvre Conversations dans le Bureau Windows depuis la fiche", () => {
  document.body.dataset.kiaraDesktop="true";
  document.body.dataset.kiaraWindows="true";
  document.body.dataset.kiaraProjectConversation="true";
  try {
    setup();
    openProjectList();
    fireEvent.click(screen.getByRole("button",{name:"A-100 · Projet A-100"}));
    const link=screen.getByRole("link",{name:"Conversation du projet"});
    expect(link.getAttribute("href")).toBe("/app/conversations?project=erp-a");
    expect(screen.queryByRole("complementary",{name:"Assistant de projet"})).toBeNull();
    fireEvent.click(link);
    const frame=screen.getByTitle("Conversations Kiara") as HTMLIFrameElement;
    expect(frame.getAttribute("src")).toBe("/chat?window=desktop");
    expect(window.location.search).toBe("?project=erp-a");
    const post=vi.spyOn(frame.contentWindow!,"postMessage");
    fireEvent.load(frame);
    expect(post).toHaveBeenCalledWith({type:"kiara:project-conversation",projectId:"erp-a"},window.location.origin);
  } finally {
    delete document.body.dataset.kiaraDesktop;
    delete document.body.dataset.kiaraWindows;
    delete document.body.dataset.kiaraProjectConversation;
  }
});

it('ouvre le Studio commun filtré depuis le projet puis permet le retour à toutes les réunions',async()=>{
  window.history.replaceState(null,'','/app/projects/erp-a/reviews');
  function ProjectStudio(){return <a href={meetingWorkspaceHref('erp-a')} onClick={event=>{if(requestMeetingWorkspace('erp-a'))event.preventDefault();}}>Studio du projet</a>;}
  setup(ProjectStudio);
  fireEvent.click(await screen.findByRole('link',{name:'Studio du projet'}));
  await screen.findByText('Projet du Studio : erp-a');
  expect(window.location.pathname).toBe('/app/meetings');
  expect(window.location.search).toBe('?project=erp-a');
  expect(screen.queryByRole('form',{name:'Préparation demandée depuis Sources'})).toBeNull();
  const frame=screen.getByRole('region',{name:'Fenêtre Réunions'});
  fireEvent.click(within(frame).getByRole('button',{name:'Fermer Réunions'}));
  fireEvent.click(within(dock()).getByRole('button',{name:'Réunions'}));
  await screen.findByText('Projet du Studio : tous');
});

it("indique l’import d’archive dès la lecture locale et jusqu’à la fin du rechargement", async () => {
  window.history.replaceState(null, "", "/app/imports");
  let finishRead!: (value: string) => void;
  let finishReload!: () => void;
  const reading = new Promise<string>(resolve => { finishRead = resolve; });
  const reloading = new Promise<void>(resolve => { finishReload = resolve; });
  const read = vi.fn(() => reading);
  const file = new File(["archive fictive"], "archive.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: read });
  const importJson = vi.spyOn(api, "importJson").mockResolvedValue({});
  const reload = vi.fn(() => reloading);
  const { container } = render(<WorkspaceShell rows={rows} reload={reload} ProjectPanel={ProjectDraft}
    MailPanel={() => null} CreatePanel={() => null} />);
  fireEvent.click(screen.getByRole("button", { name: "Archives de projet" }));
  const input = container.querySelector('input[type="file"][accept="application/json,.json"]')!;
  fireEvent.change(input, { target: { files: [file] } });
  expect(getActivitySnapshot()?.labels).toContain("Importation d’une archive de projet…");
  expect(importJson).not.toHaveBeenCalled();
  expect((screen.getByRole("button", { name: "Importer une archive JSON" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.change(input, { target: { files: [file] } });
  expect(read).toHaveBeenCalledTimes(1);
  await act(async () => { finishRead('{"project":{"code":"FAKE"}}'); });
  expect(importJson).toHaveBeenCalledWith({ project: { code: "FAKE" } });
  expect(reload).toHaveBeenCalledTimes(1);
  expect(getActivitySnapshot()?.labels).toContain("Importation d’une archive de projet…");
  await act(async () => { finishReload(); });
  await screen.findByText("Archive importée. Les projets existants sont conservés.");
  expect(getActivitySnapshot()?.labels ?? []).not.toContain("Importation d’une archive de projet…");
  expect((screen.getByRole("button", { name: "Importer une archive JSON" }) as HTMLButtonElement).disabled).toBe(false);
});

it("clôture le travail et conserve l’erreur existante quand la lecture de l’archive échoue", async () => {
  window.history.replaceState(null, "", "/app/imports");
  let failRead!: (failure: Error) => void;
  const reading = new Promise<string>((_resolve, reject) => { failRead = reject; });
  const file = new File([], "archive.json", { type: "application/json" });
  Object.defineProperty(file, "text", { value: () => reading });
  const importJson = vi.spyOn(api, "importJson").mockResolvedValue({});
  const reload = vi.fn().mockResolvedValue(undefined);
  const { container } = render(<WorkspaceShell rows={rows} reload={reload} ProjectPanel={ProjectDraft}
    MailPanel={() => null} CreatePanel={() => null} />);
  fireEvent.click(screen.getByRole("button", { name: "Archives de projet" }));
  fireEvent.change(container.querySelector('input[type="file"][accept="application/json,.json"]')!, { target: { files: [file] } });
  expect(getActivitySnapshot()?.labels).toContain("Importation d’une archive de projet…");
  await act(async () => { failRead(new Error("Lecture locale interrompue")); });
  await screen.findByText("Import impossible : Lecture locale interrompue");
  expect(getActivitySnapshot()?.labels ?? []).not.toContain("Importation d’une archive de projet…");
  expect(importJson).not.toHaveBeenCalled(); expect(reload).not.toHaveBeenCalled();
  expect((screen.getByRole("button", { name: "Importer une archive JSON" }) as HTMLButtonElement).disabled).toBe(false);
});

it('protège la navigation Nouvelle séance depuis Sources, puis transmet le projet ERP au parcours existant',async()=>{
  window.history.replaceState(null,'','/app/sources');
  vi.spyOn(fusionSources,'list').mockResolvedValue({items:[],total:0,offset:0,limit:25,has_next:false,labels:[]});
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  setup();
  const library=await screen.findByRole('region',{name:'Bibliothèque des sources'},{timeout:5000});
  const project=within(library).getByLabelText('Projet');
  const newMeeting=within(library).getByRole('button',{name:'Nouvelle séance'});
  fireEvent.change(project,{target:{value:'erp-b'}});
  const draft=document.createElement('div');draft.dataset.workspaceDirty='true';document.body.append(draft);
  try{
    fireEvent.click(newMeeting);
    expect(confirm).toHaveBeenCalled();expect(window.location.pathname).toBe('/app/sources');
    expect(screen.queryByRole('form',{name:'Préparation demandée depuis Sources'})).toBeNull();
    confirm.mockReturnValue(true);fireEvent.click(newMeeting);
    expect(window.location.pathname).toBe('/app/meetings');
    expect((await screen.findByLabelText('Projet proposé')).textContent).toBe('erp-b');
    openApp('Sources');
    fireEvent.change(within(library).getByLabelText('Projet'),{target:{value:''}});
    fireEvent.click(within(library).getByRole('button',{name:'Nouvelle séance'}));
    expect(window.location.pathname).toBe('/app/meetings');
    expect(screen.getByLabelText('Projet proposé').textContent).toBe('À rattacher');
  }finally{draft.remove();}
});

it('ouvre le Studio de préparation et le referme',async()=>{
  window.history.replaceState(null,'','/app/meetings');const {container}=setup();
  fireEvent.click(await screen.findByRole('button',{name:'Ouvrir le Studio de test'}));
  expect(container.querySelector('.workspace-shell')?.getAttribute('data-meeting-studio')).toBe('true');
  fireEvent.click(screen.getByRole('button',{name:'Fermer le Studio de test'}));
  expect(container.querySelector('.workspace-shell')?.hasAttribute('data-meeting-studio')).toBe(false);
});

it('protège le retour du Studio de réunion vers le Bureau',async()=>{
  window.history.replaceState(null,'','/app/meetings');
  const {container}=setup();
  fireEvent.click(await screen.findByRole('button',{name:'Ouvrir le Studio de test'}));
  const shell=()=>container.querySelector('.workspace-shell');
  const studioBreadcrumb=()=>screen.queryByRole('navigation',{name:'Navigation du studio'});
  expect(shell()?.getAttribute('data-meeting-studio')).toBe('true');
  expect(studioBreadcrumb()).toBeTruthy();
  expect(screen.queryByRole('navigation',{name:'Fil d’Ariane'})).toBeNull();
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  const draft=document.createElement('div');draft.dataset.workspaceDirty='true';document.body.append(draft);
  try{
    const desktop=within(dock()).getByRole('button',{name:'Retour au bureau'});
    fireEvent.click(desktop);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(window.location.pathname).toBe('/app/meetings');
    expect(shell()?.getAttribute('data-meeting-studio')).toBe('true');
    expect(screen.getByRole('region',{name:'Réunions globales de test'})).toBeTruthy();
    expect(studioBreadcrumb()).toBeTruthy();
    fireEvent.click(desktop);
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(window.location.pathname).toBe('/app/');
    expect(shell()?.hasAttribute('data-meeting-studio')).toBe(false);
    expect(studioBreadcrumb()).toBeNull();
    expect(screen.queryByRole('navigation',{name:'Fil d’Ariane'})).toBeNull();
    expect(within(dock()).getByRole('button',{name:'Retour au bureau'}).getAttribute('aria-current')).toBe('page');
  }finally{draft.remove();}
});

function chooseSetting(name:string) {
  fireEvent.click(screen.getByRole("button",{name}));
}

it('ne monte les réglages qu’à leur ouverture et conserve leurs brouillons', async () => {
  window.history.replaceState(null, '', '/app/settings');
  setup();
  const general = await screen.findByLabelText('Brouillon général de test') as HTMLInputElement;
  expect(screen.queryByLabelText('Brouillon mails de test')).toBeNull();
  expect(screen.queryByLabelText('Brouillon recherche de test')).toBeNull();
  expect(screen.queryByText('Maintenance de test')).toBeNull();
  fireEvent.change(general, {target:{value:'À conserver'}});
  fireEvent.click(screen.getByRole('button',{name:'Mails et Thunderbird'}));
  const mail = await screen.findByLabelText('Brouillon mails de test') as HTMLInputElement;
  fireEvent.change(mail, {target:{value:'Autre brouillon'}});
  chooseSetting('Sauvegarde du service Projets');
  await screen.findByText('Maintenance de test');
  fireEvent.click(screen.getByRole('button',{name:'Assistant IA'}));
  expect((screen.getByLabelText('Brouillon général de test') as HTMLInputElement).value).toBe('À conserver');
  fireEvent.click(screen.getByRole('button',{name:'Mails et Thunderbird'}));
  expect((screen.getByLabelText('Brouillon mails de test') as HTMLInputElement).value).toBe('Autre brouillon');
  expect(screen.queryByLabelText('Brouillon recherche de test')).toBeNull();
});

it.each(['/app/settings?settings=preparation', '/app/preparation'])('conserve les réglages de réunion non enregistrés depuis %s', async (path) => {
  window.history.replaceState(null, '', path);
  vi.spyOn(fusionInsights,'personal').mockResolvedValue({live_transcription_enabled:false,
    proactive_enabled:false,auto_enhancement_enabled:false,mode:'network'});
  vi.spyOn(window,'confirm').mockReturnValue(true);
  setup();
  const direct=await screen.findByLabelText('Transcrire mes réunions en direct') as HTMLInputElement;
  fireEvent.click(direct);expect(direct.checked).toBe(true);
  openMail();
  openSettings();
  expect((await screen.findByLabelText('Transcrire mes réunions en direct') as HTMLInputElement).checked).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'Apparence'}));
  chooseSetting('Réunions et transcription');
  expect((await screen.findByLabelText('Transcrire mes réunions en direct') as HTMLInputElement).checked).toBe(true);
  openMail();
  openSettings();
  expect((await screen.findByLabelText('Transcrire mes réunions en direct') as HTMLInputElement).checked).toBe(true);
});

it("ouvre les rubriques de la fiche en conservant le brouillon et l’URL",()=>{
  window.history.replaceState(null,"","/app/projects/erp-b/cdc");
  setup(ProjectDraft);
  expect(screen.getByText("Rubrique projet : cdc")).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox",{name:"Brouillon erp-b"}),{target:{value:"À conserver"}});
  fireEvent.click(screen.getByRole("button",{name:"Documents du projet"}));
  expect(window.location.pathname).toBe("/app/projets/erp-b/documents");
  expect((screen.getByRole("textbox",{name:"Brouillon erp-b"}) as HTMLInputElement).value).toBe("À conserver");
  fireEvent.click(screen.getByRole("button",{name:"Recherche documentaire dans Kiara"}));
  expect(window.location.pathname).toBe("/app/search");
});

it("conserve les réglages documentaires entre sous-rubriques et protège une sauvegarde en cours",async()=>{
  window.history.replaceState(null,"","/app/settings");
  const preferences:DocumentPreferences={available:true,revision:2,version_id:'s2',items:[
    'offer_lt_simple','tdao','tdsp','manufacturing_specification','user_manual','ce_request','customer_satisfaction_product','customer_satisfaction_fixed_price'
  ].map((id,index)=>({document_id:id as DocumentPreferences['items'][number]['document_id'],label:`Trame ${index+1}`,format:'DOCX',relative_paths:['.'],filename_patterns:['Trame'],excluded_tokens:[],preferred_version:null,active:true,order:index}))};
  const read=vi.spyOn(documentApi,'preferences').mockResolvedValue(preferences);
  let finish!:(value:DocumentPreferences)=>void;const save=vi.spyOn(documentApi,'savePreferences').mockReturnValue(new Promise(resolve=>{finish=resolve;}));
  const confirm=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
  setup();expect(read).not.toHaveBeenCalled();chooseSetting("Modèles de documents");
  await screen.findByLabelText('Modifier les recherches des trames',{}, {timeout:3000});
  await waitFor(()=>expect(screen.getByRole('button',{name:'Comparer avec les réglages enregistrés'}).matches(':disabled')).toBe(false));
  fireEvent.change(screen.getAllByLabelText('Libellé')[0],{target:{value:'Brouillon commun'}});
  fireEvent.click(screen.getByRole('button',{name:'Apparence'}));expect(screen.getByRole('region',{name:'Réglages documentaires'})).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Apparence'}));expect(screen.queryByRole('region',{name:'Réglages documentaires'})).toBeNull();
  chooseSetting("Modèles de documents");expect((screen.getAllByLabelText('Libellé')[0] as HTMLInputElement).value).toBe('Brouillon commun');
  expect(read).toHaveBeenCalledTimes(1);expect(confirm).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer les réglages'}));
  expect(save).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button',{name:'Apparence'}));
  expect(screen.getByRole('region',{name:'Réglages documentaires'})).toBeTruthy();
  openMail();
  expect(window.location.pathname).toBe('/app/mail');
  finish({...preferences,revision:3,items:preferences.items.map((item,index)=>({...item,label:index?'Trame '+(index+1):'Brouillon commun'}))});
  await screen.findByText('Réglages enregistrés · version 3.');
});

it("charge le catalogue seulement à l’ouverture de Livrables et conserve le brouillon entre rubriques",async()=>{
  window.history.replaceState(null,"","/app/settings");
  const types=vi.spyOn(deliverableApi,"types").mockResolvedValue({items:[],total:0,offset:0,limit:25,can_manage:true});
  setup();expect(types).not.toHaveBeenCalled();chooseSetting("Modèles de livrables");
  fireEvent.click(await screen.findByRole("button",{name:"Créer un type de livrable"},{timeout:3000}));
  fireEvent.change(screen.getByLabelText("Libellé du type de livrable"),{target:{value:"Brouillon conservé"}});
  fireEvent.click(screen.getByRole('button',{name:"Apparence"}));chooseSetting("Modèles de livrables");
  expect((screen.getByLabelText("Libellé du type de livrable") as HTMLInputElement).value).toBe("Brouillon conservé");
});

it("ouvre les référentiels depuis Réglages et charge leur liste à la demande", async () => {
  window.history.replaceState(null,"","/app/settings");
  vi.spyOn(identityApi,"session").mockResolvedValue({operator:{id:"local",role:"owner",can_edit:true,can_administer:true,project_ids:null}});
  const references=vi.spyOn(identityApi,"references").mockResolvedValue({items:[],total:0,offset:0,limit:50});
  setup();expect(references).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button",{name:"Clients et équipe"}));
  expect(await screen.findByRole("region",{name:"Clients, équipe et catégories"},{timeout:5000})).toBeTruthy();
  await waitFor(()=>expect(references).toHaveBeenCalledWith("client",expect.objectContaining({offset:0})));
  fireEvent.click(screen.getByRole("button",{name:"Ajouter un client"}));
  fireEvent.change(screen.getByLabelText("Libellé"),{target:{value:"Brouillon conservé"}});
  fireEvent.click(screen.getByRole("button",{name:"Apparence"}));
  fireEvent.click(screen.getByRole("button",{name:"Clients et équipe"}));
  expect((screen.getByLabelText("Libellé") as HTMLInputElement).value).toBe("Brouillon conservé");
});

it("restaure une URL directe avec le bon projet et sa rubrique", () => {
  window.history.replaceState(null, "", "/app/projects/erp-b/cdc");
  setup();
  expect(screen.getByRole("region", {name: "Projet erp-b"})).toBeTruthy();
  expect(screen.queryByRole("region", {name: "Projet erp-a"})).toBeNull();
  expect(screen.getByText("Rubrique projet : cdc")).toBeTruthy();
  expect(document.title).toBe("B-200 · Kiara");
});

it("respecte le retour du navigateur après avoir quitté une rubrique projet", async () => {
  window.history.replaceState(null, "", "/app/projects/erp-a/reviews");
  setup();
  openMail();
  expect(window.location.pathname).toBe("/app/mail");
  expect(screen.getByRole("region", {name: "Mails de test"})).toBeTruthy();
  window.history.back();
  await waitFor(() => expect(window.location.pathname).toBe("/app/projets/erp-a/echanges/revue-de-lancement"));
  await waitFor(() => expect(screen.getByRole("region", {name: "Projet erp-a"})).toBeTruthy());
  expect(screen.getByText("Rubrique projet : reviews")).toBeTruthy();
});

it("ouvre une vue globale sans choisir ni monter implicitement le premier projet", async () => {
  window.history.replaceState(null, "", "/app/meetings");
  const project = vi.fn(ProjectDraft);
  setup(project);
  expect(await screen.findByRole("region", {name: "Réunions globales de test"})).toBeTruthy();
  expect(project).not.toHaveBeenCalled();
  openProjectList();
  fireEvent.click(screen.getByRole("button",{name:"B-200 · Projet B-200"}));
  expect(window.location.pathname).toBe("/app/projets/erp-b/synthese");
  expect(screen.getByRole("region", {name: "Projet erp-b"})).toBeTruthy();
  expect(screen.queryByRole("region", {name: "Projet erp-a"})).toBeNull();
});

it("conserve un brouillon du projet en allant vers les mails puis en revenant", () => {
  window.history.replaceState(null, "", "/app/projects/erp-a/reviews");
  setup();
  fireEvent.change(screen.getByRole("textbox", {name: "Brouillon erp-a"}), {target: {value: "Décision en cours de relecture"}});
  openMail();
  expect(screen.getByRole("region", {name: "Mails de test"})).toBeTruthy();
  openProjectList();
  fireEvent.click(screen.getByRole("button",{name:"A-100 · Projet A-100"}));
  expect((screen.getByRole("textbox", {name: "Brouillon erp-a"}) as HTMLInputElement).value).toBe("Décision en cours de relecture");
});

it("préserve les états de deux projets distincts et les changements de rubrique", () => {
  window.history.replaceState(null, "", "/app/projects/erp-a/pilotage");
  setup();
  fireEvent.change(screen.getByRole("textbox", {name: "Brouillon erp-a"}), {target: {value: "Brouillon A"}});
  fireEvent.click(screen.getByRole("button", {name: "Exigences du projet"}));
  expect(window.location.pathname).toBe("/app/projets/erp-a/documents/cdc");
  expect((screen.getByRole("textbox", {name: "Brouillon erp-a"}) as HTMLInputElement).value).toBe("Brouillon A");
  openProjectList();
  fireEvent.click(screen.getByRole("button", {name:"B-200 · Projet B-200"}));
  expect((screen.getByRole("textbox", {name: "Brouillon erp-b"}) as HTMLInputElement).value).toBe("");
  fireEvent.change(screen.getByRole("textbox", {name: "Brouillon erp-b"}), {target: {value: "Brouillon B"}});
  openProjectList();
  fireEvent.click(screen.getByRole("button", {name:"A-100 · Projet A-100"}));
  expect((screen.getByRole("textbox", {name: "Brouillon erp-a"}) as HTMLInputElement).value).toBe("Brouillon A");
  openProjectList();
  fireEvent.click(screen.getByRole("button", {name:"B-200 · Projet B-200"}));
  expect((screen.getByRole("textbox", {name: "Brouillon erp-b"}) as HTMLInputElement).value).toBe("Brouillon B");
});

it("conserve deux brouillons distincts pendant vingt changements de destination", () => {
  window.history.replaceState(null, "", "/app/projects/erp-a/pilotage");
  setup();
  fireEvent.change(screen.getByRole("textbox", {name: "Brouillon erp-a"}), {target: {value: "Texte projet A"}});
  openProjectList();
  fireEvent.click(screen.getByRole("button", {name: "B-200 · Projet B-200"}));
  fireEvent.change(screen.getByRole("textbox", {name: "Brouillon erp-b"}), {target: {value: "Texte projet B"}});
  for (let i = 0; i < 20; i++) {
    openMail();
    openProjectList();
    const first = i % 2 === 0;
    fireEvent.click(screen.getByRole("button", {name: first ? "A-100 · Projet A-100" : "B-200 · Projet B-200"}));
    expect((screen.getByRole("textbox", {name: first ? "Brouillon erp-a" : "Brouillon erp-b"}) as HTMLInputElement).value)
      .toBe(first ? "Texte projet A" : "Texte projet B");
  }
},15000);

it("conserve les vraies saisies CDC de deux projets en changeant de rubrique", () => {
  const item: CdcItem = {id:"exigence", title:"Titre initial", human_id:"EXI-001", kind:"requirement",
    source_quote:"Exigence fictive", physical_page:1, modality:"mandatory", priority:"unclassified",
    confidence:1, estimated_hours:0, knowledge_status:"candidate", evidence:[]};
  const items = [item];
  function ProjectReview({projectId}: ProjectWorkspaceProps) {
    return <section aria-label={`Revue CDC ${projectId}`}><CdcReviewPanel projectId={projectId}
      items={items} review={null} reviewKind="all" setReviewKind={()=>{}} reviewStatus="all"
      setReviewStatus={()=>{}} reviewQuery="" setReviewQuery={()=>{}} selected={new Set()}
      setSelected={()=>{}} refresh={()=>{}} reloadReview={()=>{}} /></section>;
  }
  window.history.replaceState(null, "", "/app/projects/erp-a/cdc");
  setup(ProjectReview);
  const title = (project: string) => within(screen.getByRole("region", {name:`Revue CDC ${project}`})).getByLabelText("Titre") as HTMLInputElement;
  fireEvent.change(title("erp-a"), {target:{value:"Exigence modifiée A"}});
  openProjectList();
  fireEvent.click(screen.getByRole("button", {name:"B-200 · Projet B-200"}));
  fireEvent.change(title("erp-b"), {target:{value:"Exigence modifiée B"}});
  for (let i=0; i<4; i++) {
    openMail();
    openProjectList();
    const a = i % 2 === 0;
    fireEvent.click(screen.getByRole("button", {name:a ? "A-100 · Projet A-100" : "B-200 · Projet B-200"}));
    expect(title(a ? "erp-a" : "erp-b").value).toBe(a ? "Exigence modifiée A" : "Exigence modifiée B");
  }
});

it("désactive le polling de la vue des traitements lorsqu'elle est cachée", async () => {
  window.history.replaceState(null, "", "/app/jobs");
  setup();
  const jobs = await screen.findByRole("region", {name: "Traitements de test"});
  expect(jobs.getAttribute("data-active")).toBe("true");
  fireEvent.click(screen.getByRole("button", {name: "Fermer Activité"}));
  expect(jobs.getAttribute("data-active")).toBe("false");
  expect(jobs.closest("[data-workspace-view]")?.hasAttribute("hidden")).toBe(true);
  window.history.pushState(null,"","/app/jobs");fireEvent.popState(window);
  expect(jobs.getAttribute("data-active")).toBe("true");
});

it("ouvre uniquement la conversation du projet courant sur le portail", () => {
  document.body.dataset.kiaraWebConversations = "true";
  window.history.replaceState(null, "", "/kiara/app/projects/erp-a/pilotage");
  try {
    setup();
    const href=()=>screen.getByRole("link",{name:"Conversation du projet"}).getAttribute("href");
    expect(href()).toBe("/kiara/app/conversations#projet=erp-a");
    expect(screen.queryByRole("complementary",{name:"Assistant de projet"})).toBeNull();
    openProjectList();
    fireEvent.click(screen.getByRole("button",{name:"B-200 · Projet B-200"}));
    expect(href()).toBe("/kiara/app/conversations#projet=erp-b");
  } finally { delete document.body.dataset.kiaraWebConversations; }
});

it("intègre le contenu Conversations et le compagnon dans le Bureau du portail", () => {
  document.body.dataset.kiaraWebConversations = "true";
  window.history.replaceState(null, "", "/kiara/app/conversations");
  try {
    setup();
    const frame=screen.getByTitle<HTMLIFrameElement>("Conversations Kiara");
    expect(frame.getAttribute("src")).toBe("/kiara/app/conversations/content");
    const companion=screen.getByTitle<HTMLIFrameElement>("Suivi des projets");
    expect(companion.getAttribute("src")).toBe("/kiara/app/compagnon");
    expect(document.querySelectorAll('iframe[src*="/compagnon"]')).toHaveLength(1);
  } finally { delete document.body.dataset.kiaraWebConversations; }
});

it("garde le compagnon atteignable au clavier, réduit comme ouvert", () => {
  document.body.dataset.kiaraWebConversations = "true";
  window.history.replaceState(null, "", "/kiara/app/conversations");
  try {
    setup();
    const companion=screen.getByTitle<HTMLIFrameElement>("Suivi des projets");
    expect(companion.tabIndex).toBe(0);
    expect(companion.getAttribute("tabindex")).toBe("0");
    const bounds=(data:Record<string,unknown>)=>act(()=>{
      window.dispatchEvent(new MessageEvent("message",{origin:window.location.origin,
        source:companion.contentWindow,data:{type:"kiara:companion-bounds",...data}}));
    });
    // Réduit à l'icône : l'hôte reste le seul accès et conserve sa place dans
    // l'ordre de tabulation. Sa borne basse épouse l'icône compacte.
    bounds({state:"collapsed",open:false,width:66,height:66});
    expect(companion.style.width).toBe("66px");
    expect(companion.style.height).toBe("66px");
    bounds({state:"collapsed",open:false,width:150,height:90});
    expect(companion.style.width).toBe("150px");
    expect(companion.tabIndex).toBe(0);
    expect(document.querySelectorAll('iframe[src*="/compagnon"]')).toHaveLength(1);
    // Réouvert : même hôte unique, dimensionné et toujours tabulable.
    bounds({state:"open",open:true,width:408,height:608});
    expect(companion.style.height).toBe("608px");
    expect(companion.tabIndex).toBe(0);
    expect(screen.getAllByTitle("Suivi des projets")).toHaveLength(1);
  } finally { delete document.body.dataset.kiaraWebConversations; }
});

it("n'affiche qu'un seul hôte du compagnon dans le Bureau Windows", () => {
  Object.assign(document.body.dataset,{kiaraWindows:"true",kiaraDesktop:"true"});
  window.history.replaceState(null, "", "/app/conversations");
  try {
    setup();
    const companions=screen.getAllByTitle<HTMLIFrameElement>("Suivi des projets");
    expect(companions).toHaveLength(1);
    expect(companions[0].getAttribute("src")).toBe("/chat?companion=1");
    expect(companions[0].tabIndex).toBe(0);
    expect(document.querySelectorAll('iframe[src*="companion=1"]')).toHaveLength(1);
  } finally {
    delete document.body.dataset.kiaraWindows;
    delete document.body.dataset.kiaraDesktop;
  }
});

it("ouvre le composeur commun dans le relais de bureau", () => {
  document.body.dataset.kiaraDesktop = "true";
  document.body.dataset.kiaraProjectConversation = "true";
  try {
    setup();
    expect(screen.getByRole("link", {name: "Conversations"}).getAttribute("href")).toBe("/chat");
    expect(screen.queryByRole("button", {name: "Assistant"})).toBeNull();
  } finally {
    delete document.body.dataset.kiaraDesktop;
    delete document.body.dataset.kiaraProjectConversation;
  }
});

it("propose le lien de conversation du projet consulté dans Notes", async () => {
  window.history.replaceState(null, "", "/app/notes");
  vi.spyOn(notesApi,"catalogue").mockResolvedValue({can_edit:true,projects:rows.map(project=>({...project,has_notes:true}))});
  const note={id:"note-recette",project_id:"erp-a",title:"Note du projet A",revision:1,version_id:"v1",
    updated_at:"2026-11-30T12:00:00Z",actor_id:null};
  const empty={available:true,can_edit:true,operator_id:"recette",items:[],total:0,offset:0,limit:30};
  vi.spyOn(notesApi,"list").mockResolvedValue(empty);
  vi.spyOn(notesApi,"all").mockResolvedValue({...empty,items:[{...note,excerpt:"Note de recette"}],total:1});
  vi.spyOn(notesApi,"read").mockResolvedValue({...note,content:blankNote(),read_only:false,source_kind:null,attachment_ids:[]});
  vi.spyOn(notesApi,"attachments").mockResolvedValue({items:[]});
  document.body.dataset.kiaraWebConversations="true";
  try {
    setup();
    await act(async () => { await vi.dynamicImportSettled(); });
    const href=()=>screen.getByRole("link",{name:"Conversation du projet"}).getAttribute("href");
    fireEvent.click(await screen.findByRole("tab",{name:/B-200/}));
    await waitFor(()=>expect(href()).toBe("/app/conversations#projet=erp-b"));
    fireEvent.click(screen.getByRole("tab",{name:"Toutes les notes"}));
    fireEvent.click(await screen.findByRole("button",{name:/Note du projet A/}));
    await waitFor(()=>expect(href()).toBe("/app/conversations#projet=erp-a"));
    expect((await screen.findByLabelText<HTMLInputElement>("Titre de la note")).value).toBe(note.title);
    fireEvent.click(screen.getByRole("button",{name:"Ouvrir cette note dans le projet"}));
    expect(window.location.pathname+window.location.search).toBe("/app/projets/erp-a/echanges/notes?element=note-recette");
  } finally { delete document.body.dataset.kiaraWebConversations; }
});
it('rend visibles les statistiques et les réglages de transcription',async()=>{
  setup();
  expect(screen.queryByRole('link',{name:'Statistiques'})).toBeNull();
  openSettings();
  expect(within(screen.getByRole('group',{name:'Réglages de l’espace'})).getByRole('button',{name:'Réunions et transcription'})).toBeTruthy();
  openApp('Activité');
  expect(screen.getByRole('button',{name:'Statistiques'})).toBeTruthy();
});

it('réserve les réglages aux paramètres et garde les connexions accessibles',()=>{
  vi.spyOn(fusionSources,'list').mockResolvedValue({items:[],total:0,offset:0,limit:25,has_next:false,labels:[]});
  setup();
  fireEvent.click(screen.getByRole('button',{name:'Ouvrir le lanceur d’applications'}));
  const launcher=screen.getByRole('dialog',{name:'Applications Kiara'});
  expect(within(launcher).getByRole('button',{name:'Sources'})).toBeTruthy();
  expect(within(launcher).getByRole('button',{name:'Informations'})).toBeTruthy();
  for(const label of ['Suivi des analyses','Connexions et imports']){
    expect(within(launcher).queryByRole('button',{name:label})).toBeNull();
  }
  openSettings();
  const tabs=screen.getByRole('navigation',{name:'Réglages'});
  for(const label of ['Sources','Informations','Suivi des analyses'])expect(within(tabs).queryByRole('button',{name:label})).toBeNull();
  fireEvent.click(within(tabs).getByRole('button',{name:'Connexions et imports'}));
  expect(window.location.pathname).toBe('/app/imports');
  expect(within(screen.getByRole('navigation',{name:'Réglages'})).getByRole('button',{name:'Connexions et imports'}).getAttribute('aria-pressed')).toBe('true');
  fireEvent.click(within(screen.getByRole('navigation',{name:'Réglages'})).getByRole('button',{name:'Assistant IA'}));
  expect(window.location.pathname).toBe('/app/settings');
  expect(screen.getByRole('button',{name:'Assistant IA'}).getAttribute('aria-pressed')).toBe('true');
});

it.each([['sources','Sources'],['knowledge','Connaissance globale de test'],['jobs','Traitements de test']])('conserve le lien direct vers %s hors des réglages', async(page,label)=>{
  vi.spyOn(fusionSources,'list').mockResolvedValue({items:[],total:0,offset:0,limit:25,has_next:false,labels:[]});
  window.history.replaceState(null,'','/app/'+page);
  setup();
  expect(screen.queryByRole('navigation',{name:'Réglages'})).toBeNull();
  if(page==='sources')expect(await screen.findByRole('heading',{name:label})).toBeTruthy();
  else expect(await screen.findByRole('region',{name:label})).toBeTruthy();
});
it('isole une erreur de rubrique sans masquer la navigation ni les autres brouillons', async()=>{
  vi.spyOn(console,'error').mockImplementation(()=>{});
  let fail=true;
  function ProjectWithFailure(props:ProjectWorkspaceProps){
    if(props.projectId==='erp-b'&&fail)throw new Error('erreur de recette');
    return <ProjectDraft {...props}/>;
  }
  window.history.replaceState(null,'','/app/projets');
  setup(ProjectWithFailure);
  fireEvent.click(screen.getByRole('button',{name:'A-100 · Projet A-100'}));
  fireEvent.change(screen.getByRole('textbox',{name:'Brouillon erp-a'}),{target:{value:'À conserver'}});
  openProjectList();
  fireEvent.click(screen.getByRole('button',{name:'B-200 · Projet B-200'}));
  expect(screen.getByText('Cette rubrique ne peut pas être affichée.')).toBeTruthy();
  expect(screen.getByRole('navigation',{name:'Barre d’applications'})).toBeTruthy();
  fail=false;fireEvent.click(screen.getByRole('button',{name:'Réessayer'}));
  expect(screen.getByRole('textbox',{name:'Brouillon erp-b'})).toBeTruthy();
  openProjectList();
  fireEvent.click(screen.getByRole('button',{name:'A-100 · Projet A-100'}));
  expect((screen.getByRole('textbox',{name:'Brouillon erp-a'}) as HTMLInputElement).value).toBe('À conserver');
});
it('garde les favoris dans Projets sans modifier la barre d’applications',()=>{
  window.history.replaceState(null,'','/app/projets');setup();
  const labels=within(dock()).getAllByRole('button').map(button=>button.getAttribute('aria-label'));
  fireEvent.click(screen.getByRole('button',{name:'Ajouter A-100 aux favoris'}));
  expect(within(dock()).getAllByRole('button').map(button=>button.getAttribute('aria-label'))).toEqual(labels);
  expect(within(dock()).queryByText('Projets favoris')).toBeNull();
  fireEvent.click(screen.getByText('Projets favoris'));
  fireEvent.click(within(screen.getByText('Projets favoris').closest('details')!).getByRole('button',{name:/A-100.*Projet A-100/}));
  expect(window.location.pathname).toContain('/app/projets/erp-a');
});
it('ouvre la recherche depuis les documents sans perdre le brouillon du projet',async()=>{
  window.history.replaceState(null,'','/app/projets');setup();
  vi.spyOn(api,'detail').mockResolvedValue({id:'erp-a',code:'A-100',title:'Projet A',status:'active',remaining_hours:null,
    milestones:[],deliverables:[],tasks:[{id:'task-fixture',title:'Vérifier le convoyeur',status:'todo',due_date:'2026-12-10'}]});
  vi.spyOn(notesApi,'list').mockResolvedValue({available:true,items:[],total:0,offset:0,limit:30});
  vi.spyOn(workspaceApi,'meetings').mockResolvedValue({items:[],total:0});
  vi.spyOn(api,'brainProjects').mockResolvedValue([]);
  const searchEvidence=vi.spyOn(searchApi,'searchEvidence').mockResolvedValue({items:[],total:0,offset:0,limit:25,
    has_next:false,semantic_status:'ok',sources:0,indexed_sources:0,warnings:[]});
  fireEvent.click(screen.getByRole('button',{name:'A-100 · Projet A-100'}));
  fireEvent.change(screen.getByRole('textbox',{name:'Brouillon erp-a'}),{target:{value:'Brouillon préservé'}});
  fireEvent.click(screen.getByRole('button',{name:'Documents du projet'}));
  const search=screen.getByText('Rechercher dans ce projet').closest('details')!;
  search.open=true;fireEvent(search,new Event('toggle'));
  fireEvent.change(screen.getByRole('searchbox',{name:'Rechercher dans A-100'}),{target:{value:'convoyeur'}});
  fireEvent.click(screen.getByRole('button',{name:'Rechercher'}));
  fireEvent.click(await screen.findByRole('button',{name:/Vérifier le convoyeur/}));
  expect(window.location.pathname+window.location.search).toBe('/app/projets/erp-a/planning?element=task-fixture');
  expect(searchEvidence).toHaveBeenCalledWith(expect.objectContaining({project_id:'brain-erp-a',q:'convoyeur'}),expect.any(AbortSignal));
  fireEvent.click(screen.getByRole('button',{name:'Documents du projet'}));
  expect(window.location.pathname).toBe('/app/projets/erp-a/documents');
  search.open=true;fireEvent(search,new Event('toggle'));
  fireEvent.click(screen.getByRole('button',{name:'Tous mes projets'}));
  expect(window.location.pathname).toBe('/app/search');
  await waitFor(()=>expect(searchEvidence).toHaveBeenCalledWith(expect.objectContaining({project_id:'',q:'convoyeur'}),expect.any(AbortSignal)));
  openProjectList();
  fireEvent.click(screen.getByRole('button',{name:'A-100 · Projet A-100'}));
  expect((screen.getByRole('textbox',{name:'Brouillon erp-a'}) as HTMLInputElement).value).toBe('Brouillon préservé');
});
it('ouvre les informations depuis la recherche et les traitements depuis Activité',async()=>{
  setup();
  fireEvent.click(screen.getByRole('button',{name:'Recherche documentaire dans Kiara'}));
  fireEvent.click(screen.getByRole('button',{name:'Toutes les informations'}));
  expect(window.location.pathname).toBe('/app/knowledge');
  expect(await screen.findByRole('region',{name:'Connaissance globale de test'})).toBeTruthy();
  openApp('Activité');
  expect(window.location.pathname).toBe('/app/activite');
  fireEvent.click(screen.getByRole('button',{name:'Analyses'}));
  expect(window.location.search).toBe('?view=analyses');
  expect(await screen.findByRole('region',{name:'Traitements de test'})).toBeTruthy();
});
it('protège aussi les modifications non enregistrées avant de quitter le portail web',()=>{
  document.body.dataset.kiaraWebConversations='true';
  window.history.replaceState(null,'','/kiara/app/settings');
  try {
    setup();
    const settings=within(screen.getByRole('navigation',{name:'Réglages'}));
    expect(settings.queryByRole('button',{name:'Mises à jour'})).toBeNull();
    fireEvent.click(settings.getByRole('button',{name:'Mon accès'}));
    expect(screen.getByTitle('Mon accès').getAttribute('src')).toBe('/kiara/app/device-settings');
    const dirty=document.createElement('div');dirty.dataset.workspaceDirty='true';document.body.append(dirty);
    try {
      const notifications=screen.getByRole('link',{name:'Notifications'});
      expect(notifications.getAttribute('href')).toBe('/kiara/app/conversations#notifications');
      expect(fireEvent.click(notifications)).toBe(false);
      expect(screen.getByText('Enregistrez ou fermez la modification en cours avant de revenir à Conversations.')).toBeTruthy();
    } finally {dirty.remove();}
  } finally {delete document.body.dataset.kiaraWebConversations;}
});
function openSplitDialog() {
  fireEvent.click(within(dock()).getByRole('button',{name:'Côte à côte'}));
  return screen.getByRole('dialog',{name:'Côte à côte'});
}
function chooseSplitOption(dialog:HTMLElement,label:string,name:string) {
  const select=within(dialog).getByLabelText(label) as HTMLSelectElement;
  const option=within(select).getByRole('option',{name}) as HTMLOptionElement;
  fireEvent.change(select,{target:{value:option.value}});
}
it('affiche côte à côte Mes fichiers et Projet, puis rétablit les fenêtres',async()=>{
  const {container}=setup();
  openApp('Mes fichiers');
  await screen.findByRole('region',{name:'Mes fichiers de test'});
  const dockButtons=[...dock().querySelectorAll('button')].map(button=>button.getAttribute('aria-label'));
  expect(dockButtons.indexOf('Côte à côte')).toBe(dockButtons.indexOf('Fenêtres ouvertes')+1);
  const dialog=openSplitDialog();
  const left=within(dialog).getByLabelText('À gauche') as HTMLSelectElement;
  expect(left.selectedOptions[0]?.textContent).toBe('Mes fichiers');
  chooseSplitOption(dialog,'À droite','Projet');
  fireEvent.click(within(dialog).getByRole('button',{name:'Afficher côte à côte'}));
  const files=screen.getByRole('region',{name:'Fenêtre Mes fichiers'});
  const project=screen.getByRole('region',{name:'Fenêtre Projet'});
  expect(files.dataset.splitSide).toBe('left');
  expect(project.dataset.splitSide).toBe('right');
  const reopened=openSplitDialog();
  fireEvent.click(within(reopened).getByRole('button',{name:'Rétablir les fenêtres'}));
  expect(container.querySelector('[data-split-side]')).toBeNull();
  expect(screen.getByRole('region',{name:'Fenêtre Mes fichiers'})).toBeTruthy();
});
it('interrompt le côte à côte lorsque l’une des deux fenêtres est réduite',async()=>{
  const {container}=setup();
  openProjectList();
  const dialog=openSplitDialog();
  chooseSplitOption(dialog,'À gauche','Projet');
  chooseSplitOption(dialog,'À droite','Mes fichiers');
  fireEvent.click(within(dialog).getByRole('button',{name:'Afficher côte à côte'}));
  const files=screen.getByRole('region',{name:'Fenêtre Mes fichiers'});
  expect(files.dataset.splitSide).toBe('right');
  fireEvent.click(within(files).getByRole('button',{name:/Réduire/}));
  expect(container.querySelector('[data-split-side]')).toBeNull();
  expect(screen.queryByRole('region',{name:'Fenêtre Mes fichiers'})).toBeNull();
  expect(screen.getByRole('region',{name:'Fenêtre Projet'})).toBeTruthy();
});
it('réserve le Navigateur au client Windows natif et le place à côté de Conversations',async()=>{
  const browserState={ok:true,running:false,shared:false,url:'',title:'',tabs:[],tab:'',downloads:[]};
  const fetchMock=vi.fn(async (input:RequestInfo|URL)=>{
    if(String(input)==='/client/browser/state')return new Response(JSON.stringify(browserState),{status:200,headers:{'content-type':'application/json'}});
    return new Response('{}',{status:404});
  });
  vi.stubGlobal('fetch',fetchMock);
  try{
    Object.assign(document.body.dataset,{kiaraDesktop:'true',kiaraWindows:'true'});
    window.history.replaceState(null,'','/app/conversations');
    setup();
    const conversations=await screen.findByRole('region',{name:'Fenêtre Conversations'});
    fireEvent.click(await within(conversations).findByRole('button',{name:'Ouvrir Conversations et Navigateur côte à côte'}));
    const browser=await screen.findByRole('region',{name:'Fenêtre Navigateur'});
    expect(browser.dataset.splitSide).toBe('right');
    expect(screen.getByRole('region',{name:'Fenêtre Conversations'}).dataset.splitSide).toBe('left');
    fireEvent.click(screen.getByRole('button',{name:'Ouvrir le lanceur d’applications'}));
    expect(within(screen.getByRole('dialog',{name:'Applications Kiara'})).getByRole('button',{name:'Navigateur'})).toBeTruthy();
  }finally{
    for(const name of ['kiaraDesktop','kiaraWindows'])delete document.body.dataset[name];
  }
});
it('masque le Navigateur hors du client Windows, même si le service répond',async()=>{
  const fetchMock=vi.fn(async (_input:RequestInfo|URL)=>new Response('{}',{status:404}));
  vi.stubGlobal('fetch',fetchMock);
  Object.assign(document.body.dataset,{kiaraWebConversations:'true'});
  try{
    window.history.replaceState(null,'','/app');
    setup();
    expect(fetchMock.mock.calls.every(call=>!String(call[0]).startsWith('/client/browser'))).toBe(true);
    fireEvent.click(screen.getByRole('button',{name:'Ouvrir le lanceur d’applications'}));
    expect(within(screen.getByRole('dialog',{name:'Applications Kiara'})).queryByRole('button',{name:'Navigateur'})).toBeNull();
  }finally{
    delete document.body.dataset.kiaraWebConversations;
  }
});
