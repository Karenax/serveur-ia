import { request } from './http';
import type { DashboardMilestone, Deadline, TimeSourceHealth } from './projectCockpit';
import type { WorkspaceCitation } from './workspaceApi';

export type ProactivityLevel = 'silent'|'discreet'|'balanced'|'sustained';
export type AutonomyMode = 'off'|'observe'|'propose';
export type AutonomyProof = WorkspaceCitation & {artifact_id?:string};
export type AutonomyTarget = 'jalons'|'pilotage'|'temps'|'documents';
export type AutonomyNote = {
  revision:number;created_at:string;observation_at:string;
  coverage:{processed:number;total:number;limited:boolean;failed:number};
  metrics:{
    task_total:number;task_done:number;blocked:number;overdue:number;
    consumed_hours:number|null;budget_hours:number|null;remaining_hours:number|null;
    current_milestone:DashboardMilestone|null;next_deadline:Deadline|null;source_health?:TimeSourceHealth|null;
  };
  sections:{kind:'facts'|'decisions'|'actions'|'risks';items:{id:string;text:string;proofs:AutonomyProof[]}[]}[];
  questions:{id:string;text:string;target:AutonomyTarget}[];
};
export type ProjectAutonomy = {
  status:string;enabled:boolean;mode:AutonomyMode;paused:boolean;available:boolean;stale:boolean;
  reason:string|null;observation_at:string|null;revision:number;note:AutonomyNote|null;
  review:{date_candidates:number|null};can_control:boolean;
  proactivity?:{level:ProactivityLevel;revision:number};
};
type Change = {action:'policy';mode:AutonomyMode;revision:number}|{action:'pause'|'resume'|'refresh';revision:number};
const root=(projectId:string)=>`/api/v1/projects/${encodeURIComponent(projectId)}/autonomy`;
export const projectAutonomyApi = {
  read:(projectId:string,signal:AbortSignal)=>request<ProjectAutonomy>(root(projectId),{signal,activity:false}),
  history:(projectId:string,signal:AbortSignal)=>request<{items:AutonomyNote[]}>(root(projectId)+'/history?limit=10',{signal}),
  setLevel:(projectId:string,value:{level:ProactivityLevel;revision:number},signal:AbortSignal)=>
    request<{level:ProactivityLevel;revision:number}>(root(projectId)+'/proactivity',
      {method:'PUT',body:JSON.stringify(value),signal}),
  change:(projectId:string, {action,...body}:Change,signal:AbortSignal)=>request<ProjectAutonomy>(
    root(projectId)+'/'+action, {method:'POST',body:JSON.stringify(body),signal}),
};
