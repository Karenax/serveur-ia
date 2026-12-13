import { request } from './http';
import type { ItemPage, PlanningMilestone, PlanningTask } from './projectPlanning';
import type { DocumentStatus } from './projectDeliverables';

export type CockpitMilestone = PlanningMilestone & {past:boolean;task_count:number;deliverable_count:number};
export type CockpitDocument = {id:string;title:string;status:string;document_status:DocumentStatus;milestone_ids:string[]};
export type CockpitAlert = {kind:string;entity_kind:'task'|'milestone'|'deliverable'|'candidate'|'cdc';id:string;title:string;severity:string;due_date:string};
export type DashboardMilestone = {
  id:string;title:string;contractual_date:string;forecast_date:string;actual_date:string;
};
export type Deadline = DashboardMilestone & {due_date:string;date_kind:"forecast"|"contractual"|"unspecified"};
export type TimeSourceHealth = {
  source:string|null;status:string;source_date:string|null;observed_at?:string|null;
  rows?:number|null;generation?:string|number|null;reason?:string|null;
};
export type DashboardHours = {
  budget:number|null;budget_origin:"cdc"|"tdao"|null;consumed:number|null;validated:number|null;provisional:number|null;
  remaining:number|null;balance:number|null;overrun:number|null;source_health:TimeSourceHealth;
  balance_reason:"missing_budget"|"missing_hours"|"incomplete_hours"|null;
};
export type ProjectDashboard = {
  as_of_date:string;planning_revision:number;current_milestone:DashboardMilestone|null;next_deadline:Deadline|null;
  tasks:{total:number;done:number;blocked:number;overdue:number};progress:number|null;hours:DashboardHours;
};
export const deadlineKindLabels:Record<Deadline["date_kind"],string> = {
  forecast:"Prévisionnelle", contractual:"Contractuelle", unspecified:"Date du planning",
};
const pointageSources:Record<string,string> = {sage:"Sage",xproji:"XProji",manual:"Saisies Kiara"};
const pointageStates:Record<string,string> = {
  current:"à jour",empty:"aucune ligne",missing:"sans export",partial:"données partielles",
  stale:"données anciennes",ambiguous:"rattachement incertain",invalid:"export invalide",unverified:"fraîcheur inconnue",
};
export function pointageCaption(value:TimeSourceHealth, formatDate:(value:string)=>string) {
  const source = pointageSources[value.source?.toLowerCase() ?? ""] ?? "Pointages";
  const state = pointageStates[value.status] ?? "fraîcheur inconnue";
  return `${source} · ${value.source_date ? `au ${formatDate(value.source_date)} · ` : ""}${state}`;
}
const hourFormat = new Intl.NumberFormat("fr-FR", {maximumFractionDigits:2});
export function displayHours(value:number) { return `${hourFormat.format(value)} h`; }

export type CockpitStructure = ItemPage<CockpitMilestone> & {
  dashboard?:ProjectDashboard;
  project:{id:string;code:string;title:string;status:string;client_name:string;start_date:string;planned_end_date:string};can_edit:boolean;
  current_milestone:PlanningMilestone|null;tasks:{total:number;done:number;active:number;open:number;blocked:number;overdue:number};progress:number;
  hours:{initial_hours:number;consumed_hours:number;raf:number;remaining_mode:string;overrun_hours:number};
  deliverables_total:number;milestones_total:number;unassigned_tasks:number;unassigned_deliverables:number;
};
export type CockpitOptions={search?:string;show_past?:boolean;milestone_id?:string|null;unassigned?:boolean;offset?:number;limit?:number;signal?:AbortSignal};
const root=(pid:string)=>`/api/v1/projects/${encodeURIComponent(pid)}/cockpit`;
function query(options:CockpitOptions) {
  const params=new URLSearchParams();
  for(const [key,value] of Object.entries(options))if(key!=='signal'&&value!=null&&value!=='')params.set(key,String(value));
  return params.size?`?${params}`:'';
}
export const cockpitApi={
  structure:(pid:string,options:CockpitOptions={})=>request<CockpitStructure>(root(pid)+query(options),{signal:options.signal}),
  tasks:(pid:string,options:CockpitOptions={})=>request<ItemPage<PlanningTask>>(root(pid)+'/items/tasks'+query(options),{signal:options.signal}),
  documents:(pid:string,options:CockpitOptions={})=>request<ItemPage<CockpitDocument>>(root(pid)+'/items/deliverables'+query(options),{signal:options.signal}),
  alerts:(pid:string,options:CockpitOptions={})=>request<ItemPage<CockpitAlert>>(root(pid)+'/alerts'+query(options),{signal:options.signal}),
};
