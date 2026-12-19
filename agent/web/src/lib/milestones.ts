import { request } from "./http";

export type DateField = "contractual_date" | "forecast_date" | "actual_date";
export type MilestoneEvidence = {kind:string;label:string;quote?:string;path?:string;source_id?:string;candidate_id?:string;
  artifact_id?:string;locator?:Record<string,unknown>;proofs?:MilestoneProof[];};
export type MilestoneProof = {quote:string;evidence:MilestoneEvidence};
export type Milestone = {id: string; title: string; due_date: string; contractual_date?: string; forecast_date?: string;
  actual_date?: string; variance_days?: number | null; state?: string; date_sources?: Partial<Record<DateField, MilestoneEvidence>>};
export type MilestoneCandidate = {id: string; title: string; date_type: DateField; date: string; quote: string;
  evidence:MilestoneEvidence;confidence:number|null;current_value:string;conflict:boolean;milestone_id:string|null;
  origin?:'progress';group_revision?:string;proof_count?:number;evidences?:MilestoneProof[];competing_dates?:string[];};
export type MilestoneJob = {id: string; status: string; processed: number; total: number; proposed: number;
  warnings: string[]; error: string | null; updated_at: string};
export type MilestoneApproval = {id: string; project_id: string; project_code: string; project_title: string;
  label: string; passage: number | null; revision: string; can_approve: boolean};
export type MilestoneReview = {candidates: MilestoneCandidate[]; pending_total: number; job: MilestoneJob | null;
  approvals?: MilestoneApproval[]; planning_revision?: number};
export type MilestoneChange = {id: string; field: string; previous: string; value: string; evidence:MilestoneEvidence;created_at:string;can_undo?:boolean};
export type WorkstationFolder = {folder: string | null; choosing: boolean; error: string | null; startup_error?: boolean};
const root = (id: string) => `/api/v1/projects/${encodeURIComponent(id)}/milestones`;
export const milestoneApi = {
  review: (id: string, signal?: AbortSignal,quiet=false) => request<MilestoneReview>(`${root(id)}/review`, {signal,activity:quiet?false:undefined}, 10000),
  scan: (id: string) => request<MilestoneJob>(`${root(id)}/scan`, {method: "POST"}),
  workstation: (project: string, action: 'status' | 'choose' | 'forget', signal?: AbortSignal) =>
    request<WorkstationFolder>('/client/project-workstation', {
      method:'POST', body:JSON.stringify({project,action}), signal, activity:false,
    }, 10000),
  alerts: (signal: AbortSignal) => request<{items: MilestoneApproval[]}>("/api/v1/workspace/milestone-alerts",
    {signal, activity: false}, 10000),
  decideLonger: (passage: MilestoneApproval, approve: boolean) => request(
    `${root(passage.project_id)}/passages/${encodeURIComponent(passage.id)}/longer-response`,
    {method: "POST", body: JSON.stringify({revision: passage.revision, approve})}),
  decide: (id: string, candidateId: string, body: {decision: "accept" | "reject"; expected_value: string; milestone_id?:string|null;expected_revision?:number;expected_group?:string}) =>
    request(`${root(id)}/candidates/${encodeURIComponent(candidateId)}/decision`, {method: "POST", body: JSON.stringify(body)}),
  history: (id: string, milestoneId: string, signal?: AbortSignal) => request<MilestoneChange[]>(`${root(id)}/${encodeURIComponent(milestoneId)}/history`, {signal}),
  undo: (id:string,milestoneId:string,changeId:string,expected_revision:number)=>
    request(`${root(id)}/${encodeURIComponent(milestoneId)}/history/${encodeURIComponent(changeId)}/undo`,
      {method:"POST",body:JSON.stringify({expected_revision})}),
};
