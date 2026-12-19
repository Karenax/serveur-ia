/* Serveur fixture pour l'audit complet de l'interface Kiara (données 100 % fictives).
 * Sert le build dist/ du portail et simule les API /api/v1 et /v1 avec des formes conformes aux types du client.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const http = require('http');
const {execFileSync} = require('node:child_process');

const REPO = path.resolve(__dirname, '../../..');
const DIST = process.env.KIARA_AUDIT_DIST || path.join(REPO, 'agent/web/dist');
const STATE = process.env.KIARA_AUDIT_STATE || __dirname;
fs.mkdirSync(STATE, {recursive:true});
const UNKNOWN_LOG = path.join(STATE, 'requests-unknown.log');
const python = process.env.PYTHON_EXE || 'python';
function renderConversation(panel, notifications = false) {
  return execFileSync(python, ['-B', '-c', 'import sys; from web_conversations import render; sys.stdout.buffer.write(render("audit-fixture", "", "qa", settings_panel=sys.argv[1]=="true", notifications=sys.argv[2]=="true"))', String(panel), String(notifications)], {
    cwd: REPO,
    env: {...process.env, PYTHONPATH:[path.join(REPO, 'shared'), path.join(REPO, 'lanceur'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)},
    maxBuffer: 8 * 1024 * 1024
  });
}
const conversation = renderConversation(false);
const appearance = renderConversation(true);
const notifications = renderConversation(true, true);
fs.writeFileSync(UNKNOWN_LOG, '');

const now = new Date().toISOString();
const d = (day) => '2026-12-' + String(day).padStart(2, '0');

const projectRow = (i, over = {}) => ({
  id: 'erp-' + i, code: 'PRJ-' + i, title: 'Projet fictif ' + i, status: 'active',
  client_name: 'Client fictif ' + i, jalon_en_cours: 'Revue de conception',
  jalon_echeance: '2026-12-15', avancement: 35 + i * 10, raf: 40 - i * 5, taches: '4/12',
  en_retard: i === 2 ? 2 : 0, corrections: 0, correction_label: '', initial_hours: 100,
  consumed_hours: 25, remaining_mode: 'budget_balance', overrun_hours: 0, unconfirmed: i === 3 ? 3 : 0,
  open_points: 0, brain_project_id: null, brain_code: null, ...over,
});
const portfolio = [
  projectRow(1),
  projectRow(2, { status: 'archived', avancement: 100, taches: '12/12', jalon_en_cours: 'Clôturé' }),
  projectRow(3, { en_retard: 2, jalon_en_cours: 'Livraison en retard', avancement: 60 }),
  projectRow(4, { unconfirmed: 3, jalon_en_cours: 'Exigences à valider' }),
];

const brainProjects = [
  { id: 'brain-1', code: 'KNO-1', name: 'Base de connaissance fictive 1' },
  { id: 'brain-2', code: 'KNO-2', name: 'Base de connaissance fictive 2' },
];

const page = (items, extra = {}) => ({ items, total: items.length, offset: 0, limit: 50, ...extra });

/* ---- Notes ---- */
const noteSummary = (id, title, over = {}) => ({
  id, project_id: 'personal', title, revision: 2, version_id: 'v-' + id, updated_at: now,
  actor_id: null, excerpt: 'Extrait fictif de la note « ' + title + ' »…', background: null, ...over,
});
const noteContent = { version: 1, blocks: [
  { type: 'heading', level: 1, runs: [{ text: 'Note fictive', marks: [], href: null, color: null }] },
  { type: 'paragraph', runs: [{ text: 'Ceci est un texte fictif utilisé pour l’audit visuel. Il permet de vérifier la lisibilité, les interlignes et le rendu de l’éditeur de notes.', marks: [], href: null, color: null }], align: 'left' },
  { type: 'list', kind: 'bullet', items: [{ runs: [{ text: 'Premier point fictif', marks: [], href: null, color: null }], checked: false, indent: 0 }] },
] };
const noteDetail = (id, title, over = {}) => ({
  id, project_id: 'personal', title, revision: 2, version_id: 'v-' + id, updated_at: now, actor_id: null,
  content: noteContent, plain_text: 'Note fictive', attachment_ids: [], read_only: false, source_kind: null, ...over,
});
const notesPersonal = page([noteSummary('n1', 'Note personnelle fictive'), noteSummary('n3', 'Procédure fictive')], { limit: 30, available: true, can_edit: true });

/* ---- Gantt ---- */
const calendrier = { semaine: { lundi: true, mardi: true, mercredi: true, jeudi: true, vendredi: true, samedi: false, dimanche: false }, feries: ['2026-12-25'] };
const tacheGantt = (cle, nom, over = {}) => ({
  cle, nom, type: 'tache', duree: 5, parent: null, contrainte: null, avancement: 20, priorite: 'normale',
  responsable: null, debut: d(1), debut_observe: null, fin_observee: null, cout_manuel: null, ordre: 1, ...over,
});
const tachesGantt = [
  tacheGantt('g1', 'Phase de conception fictive', { type: 'groupe', duree: 20, ordre: 0 }),
  tacheGantt('t1', 'Analyse des besoins fictive', { parent: 'g1', debut: d(1), duree: 5, ordre: 1 }),
  tacheGantt('t2', 'Rédaction du cahier des charges fictif', { parent: 'g1', debut: d(8), duree: 5, ordre: 2 }),
  tacheGantt('t3', 'Revue de conception fictive', { parent: 'g1', debut: d(15), duree: 2, ordre: 3 }),
  tacheGantt('j1', 'Jalon fictif de validation', { type: 'jalon', parent: null, debut: d(17), duree: 0, ordre: 4 }),
];
const liensGantt = [
  { predecesseur: 't1', successeur: 't2', type: 1, decalage: 0, fermete: 'forte' },
  { predecesseur: 't2', successeur: 't3', type: 1, decalage: 0, fermete: 'forte' },
];
const instantane = {
  format: 'kiara-gantt', version_moteur: '1.0', revision: 7,
  projet: { cle: 'erp-1', nom: 'Projet fictif 1', devise: 'EUR', debut_reference: d(1) },
  calendrier, taches: tachesGantt, liens: liensGantt,
  ressources: [{ cle: 'r1', nom: 'A. Fictif', role: 'Chef de projet', courriel: 'a@fictif.fr', telephone: null, taux: { EUR: 90 } }],
  affectations: [{ tache: 't1', ressource: 'r1', unite: 0.5 }], absences: [],
};
const projection = {
  format: 'kiara-gantt', origine: 'erp', calendrier,
  taches: tachesGantt.map(t => ({ cle: t.cle, nom: t.nom, debut: t.debut, duree: t.duree, avancement: t.avancement, jalon: t.type === 'jalon', fin_affichee: t.debut, contrainte: t.contrainte, cout_manuel: t.cout_manuel })),
  liens: liensGantt, ressources: instantane.ressources, affectations: instantane.affectations, absences: [],
  avertissements: [], source: { fichier: 'planning-fictif.gan', octets: 12345, sha256: 'abc123' },
};
const ganttState = { revision: 7, engine_version: '1.0', instantane, projection, diagnostics: [], chemin_critique: { critiques: ['t1', 't2', 't3'] }, annulation_disponible: false };
const ganttFlags = { can_read: true, can_simulate: true, can_edit: true, can_view_costs: true, can_export: true, can_share: true };

/* ---- Handlers ---- */
const handlers = [];
const on = (method, re, fn) => handlers.push({ method, re, fn });

on('GET', /^\/api\/v1\/session$/, () => ({ token: 'fixture', operator: { role: 'owner', project_ids: null, name: 'Opératrice fictive' } }));
on('GET', /^\/api\/v1\/portfolio$/, () => {
  try {
    if (fs.readFileSync(path.join(STATE, 'mode.txt'), 'utf8').trim() === 'error')
      throw Object.assign(new Error('Service Projets indisponible — simulation audit'), { status: 503 });
  } catch (e) { if (e.status) throw e; }
  return portfolio;
});
on('GET', /^\/api\/v1\/connections\/status$/, () => ({ refreshing: false, services: {
  llm: { state: 'ok', detail: 'Moteur fictif disponible' },
  embedding: { state: 'ok', detail: 'Index fictif disponible' },
  memory: { state: 'ok', detail: 'Mémoire fictive disponible' },
  projects: { state: 'ok', detail: 'Service Projets fictif' },
} }));
on('GET', /^\/api\/v1\/(workspace\/)?mail-activity$/, () => ({ source: 'fixture', transfer: { state: 'idle', detail: 'À jour', processed: 0, total: 0 }, analysis: { state: 'idle', detail: 'À jour', processed: 0, total: 0 }, indexing: { state: 'idle', detail: 'À jour', processed: 0, total: 0 }, events: [{ at: now, kind: 'mail', detail: '3 mails fictifs classés' }], checked_at: now }));
on('GET', /^\/api\/v1\/(workspace\/)?native-capture$/, () => ({ installed: false, ready: false, loopback_ready: false, real_test_passed: false, microphone_test_passed: false, devices: [], active: [] }));
on('GET', /^\/api\/v1\/ai\/status$/, () => ({ reachable: true, detail: 'Moteur fictif en ligne', model: 'modele-fictif-7b', models: ['modele-fictif-7b', 'modele-fictif-3b'] }));
on('GET', /^\/api\/v1\/brain\/status$/, () => ({ linked: true, brain_projects: brainProjects }));
on('GET', /^\/api\/v1\/brain\/overview$/, () => ({ projects: brainProjects.map(b => ({ ...b, linked_projects: 1, knowledge_count: 12 })), stats: { total: 12, pending: 3 } }));
on('GET', /^\/api\/v1\/brain\/projects$/, () => brainProjects);
on('GET', /^\/api\/v1\/brain\/proposals$/, () => []);
on('GET', /^\/api\/v1\/brain\/ai-settings$/, () => ({ provider: 'local', model: 'modele-fictif-7b', temperature: 0.2, max_tokens: 2048, fallback_model: 'modele-fictif-3b', offline_decision: 'ask' }));
on('GET', /^\/api\/v1\/brain\/mail-settings$/, () => ({ folders: ['INBOX', 'Archives'], auto_classify: true, threshold: 75, mark_read: false }));
on('GET', /^\/api\/v1\/brain\/memory-settings$/, () => ({ mode: 'balanced', retention_days: 30, auto_forget: false }));
on('GET', /^\/v1\/settings$/, () => ({ ai: { provider: 'local', model: 'modele-fictif-7b' }, memory: { mode: 'balanced' } }));
on('GET', /^\/v1\/settings\/ai$/, () => ({ provider: 'local', model: 'modele-fictif-7b', temperature: 0.2 }));
on('GET', /^\/api\/v1\/offer$/, () => ({ current: 'kiara-4', channels: [] }));
on('GET', /^\/api\/v1\/document-settings(\/personal)?$/, () => ({ can_edit: true, available: true, revision: 1, version_id: 'doc-v1', items: [{ document_id: 'i1', label: 'Dossier fictif', relative_paths: ['Dossier fictif'], filename_patterns: [], excluded_tokens: [], active: true }] }));
on('GET', /^\/api\/v1\/deliverable-types\/standard-definition$/, () => ({ format: 'kiara', version: 1, source: {}, types: [{ code: 'CDC', label: 'Cahier des charges', order: 1, definition: {} }] }));
on('GET', /^\/api\/v1\/deliverable-types\/condition-typologies$/, () => page([]));
on('GET', /^\/api\/v1\/deliverable-types$/, () => ({ ...page([{ id: 'dt1', code: 'CDC', label: 'Cahier des charges fictif', active: true, revision: 3 }]), can_manage: true }));
on('GET', /^\/api\/v1\/planning-templates$/, () => page([{ id: 'tpl1', code: 'TPL-1', label: 'Modèle fictif standard', active: true, revision: 2 }]));
on('GET', /^\/api\/v1\/meeting-audio\/status$/, () => ({ available: false, detail: 'Capture fictive non installée' }));
on('GET', /^\/api\/v1\/meeting-sessions$/, () => page([]));
on('GET', /^\/api\/v1\/kiara\/linux-system-audio$/, () => ({ available: false }));
on('GET', /^\/api\/v1\/kiara\/thunderbird-extension$/, () => ({ version: '1.4.2', managed: true, restart_required: false }));
on('GET', /^\/v1\/thunderbird\/status$/, () => ({ linked: true, folders: ['INBOX', 'Projets'], last_sync: now }));
on('GET', /^\/v1\/thunderbird\/drafts$/, () => []);
on('GET', /^\/v1\/thunderbird$/, () => ({ folders: ['INBOX'] }));
on('GET', /^\/v1\/ingest\/default-folder$/, () => ({ folder: 'D:/Fictif/Imports' }));
on('GET', /^\/v1\/mail\/project-usage$/, () => ({ projects: [{ project_id: 'erp-1', score: 82, count: 12, last_used: now }] }));
on('GET', /^\/v1\/mail\/page/, (m, url) => {
  const scope = new URL('http://x' + url).searchParams.get('scope') || 'pending';
  const rows = scope === 'pending' ? [
    { proposal_id: 'p1', source_id: 'mail-1', sender: 'client@fictif.fr', subject: 'Mail fictif — proposition commerciale', received_at: now, excerpt: 'Bonjour, voici notre proposition…', target_project_id: 'erp-1', target_code: 'PRJ-1', target_name: 'Projet fictif 1', confidence: 0.82, reason: 'Correspond au périmètre du projet' },
    { proposal_id: 'p2', source_id: 'mail-2', sender: 'fournisseur@fictif.fr', subject: 'Mail fictif — relance facture', received_at: now, excerpt: 'Relance concernant la facture…', target_project_id: null, target_code: null, target_name: null, confidence: 0.4, reason: 'Aucun projet correspondant' },
  ] : [];
  return { rows, total: rows.length, offset: 0, limit: 200, has_next: false };
});
on('GET', /^\/v1\/search/, () => ({ items: [
  { type: 'document', label: 'Cahier des charges fictif v3', project_id: 'erp-1', project_code: 'PRJ-1', source_id: 'src-1', score: 0.91, excerpt: '…' },
  { type: 'note', label: 'Note personnelle fictive', project_id: null, project_code: null, source_id: 'n1', score: 0.77, excerpt: '…' },
], total: 2, offset: 0, limit: 25, has_next: false }));
on('GET', /^\/v1\/status$/, () => ({ version: '4.0.33-fixture', uptime: 3600 }));

/* Notes */
on('GET', /^\/api\/v1\/notes\/all/, () => ({ ...page([
  noteSummary('n1', 'Note personnelle fictive', { project_id: 'personal' }),
  noteSummary('n2', 'Compte rendu de réunion fictif', { project_id: 'erp-1' }),
  noteSummary('n3', 'Procédure fictive', { project_id: 'personal' }),
], { limit: 30 }), available: true, can_edit: true }));
on('GET', /^\/api\/v1\/notes\/projects$/, () => ({ projects: [{ id: 'erp-1', code: 'PRJ-1', title: 'Projet fictif 1', has_notes: true }], can_edit: true }));
on('GET', /^\/api\/v1\/notes\/personal$/, () => notesPersonal);
on('GET', /^\/api\/v1\/notes\/personal\/n[13]$/, (m) => noteDetail(m[0].split('/').pop(), m[0].endsWith('n1') ? 'Note personnelle fictive' : 'Procédure fictive'));
on('GET', /^\/api\/v1\/projects\/[^/]+\/notes$/, () => ({ ...page([noteSummary('n2', 'Compte rendu de réunion fictif', { project_id: 'erp-1' })], { limit: 30 }), available: true, can_edit: true }));

/* Workspace générique */
const meeting = (id, title, over = {}) => ({
  id, meeting_id: 'm-' + id, recording_id: null, session_id: null, project_id: 'erp-1',
  brain_project_id: null, project_code: 'PRJ-1', project_title: 'Projet fictif 1', title,
  date: '2026-11-27', participants: 'A. Fictif, B. Exemple', decisions: 'Décision fictive',
  actions: [{ id: 'a1', title: 'Action fictive', owner: 'A. Fictif', due_date: '2026-12-10', task_id: null }],
  stage: 'published', status: 'done', created_at: now, recording: null, ...over,
});
const knowledgeItem = (id, subject, over = {}) => ({
  id, project_id: 'erp-1', brain_project_id: 'brain-1', project_code: 'PRJ-1', project_name: 'Projet fictif 1',
  erp_projects: [{ id: 'erp-1', code: 'PRJ-1', title: 'Projet fictif 1' }],
  kind: 'fact', subject, value: 'Valeur fictive pour ' + subject, status: 'pending',
  citations: [], validated_at: null, version: 1, confidence: 0.8, validation_mode: 'default',
  context: { source_state: 'indexed', needs_review: true, review_reasons: ['Confiance moyenne'], review_messages: [], can_confirm: true },
  reason: null, source_id: 'src-1', operation: 'insert', ...over,
});
const sourceItem = (id, title, over = {}) => ({
  id, type: 'document', status: 'indexed', project_id: 'erp-1', author: 'auteur@fictif.fr',
  received_at: now, metadata: { subject: title, filename: title + '.pdf', origin_kind: 'upload', erp_project_id: 'erp-1' },
  artifacts: [{ id: 'art-1', kind: 'text', text: 'Texte fictif extrait de la source.' }], ...over,
});
const jobItem = (id, kind, over = {}) => ({
  id, engine: kind, kind, title: 'Traitement fictif ' + id, project_id: 'erp-1', brain_project_id: null,
  project_code: 'PRJ-1', project_title: 'Projet fictif 1', source_id: null, status: 'running', stage: 'analyse',
  progress: 45, processed: 9, total: 20, unit: 'batches', can_cancel: true, can_retry: false,
  cancel_url: '/api/v1/workspace/triage-jobs/' + id + '/cancel', retry_url: null, error: null,
  created_at: now, updated_at: now, ...over,
});
on('GET', /^\/api\/v1\/workspace\/meetings/, () => page([meeting('mt1', 'Réunion fictive de lancement'), meeting('mt2', 'Revue fictive de conception', { stage: 'transcribing', status: 'running' })]));
on('GET', /^\/api\/v1\/workspace\/jobs/, () => page([jobItem('j1', 'triage'), jobItem('j2', 'cdc', { status: 'failed', error: 'Échec fictif de l’analyse', can_retry: true, retry_url: '/api/v1/workspace/jobs/j2/retry' })]));
on('GET', /^\/api\/v1\/workspace\/knowledge/, () => page([knowledgeItem('k1', 'Délai contractuel'), knowledgeItem('k2', 'Budget validé', { status: 'validated', validated_at: now, context: { source_state: 'indexed', needs_review: false, review_reasons: [], review_messages: [], can_confirm: false } })]));
on('GET', /^\/api\/v1\/workspace\/proposals/, () => page([knowledgeItem('p1', 'Proposition fictive de l’assistant')]));
on('GET', /^\/api\/v1\/workspace\/sources/, () => ({ items: [
  { id: 'src-1', source_id: 'src-1', kind: 'document', title: 'Cahier des charges fictif v3', project_id: 'erp-1', project_code: 'PRJ-1', erp_project_id: 'erp-1', note_id: null, labels: ['projet'], status: 'indexed', current: true, date: now, mime_type: 'application/pdf', file_format: 'pdf' },
  { id: 'src-2', source_id: 'src-2', kind: 'email', title: 'Mail fictif archivé', project_id: 'erp-1', project_code: 'PRJ-1', erp_project_id: 'erp-1', note_id: null, labels: [], status: 'indexed', current: true, date: now, mime_type: 'message/rfc822', file_format: 'eml' },
], total: 2, offset: 0, limit: 25, has_next: false, labels: ['projet'], can_import_audio: true }));
on('GET', /^\/api\/v1\/workspace\/source-graph/, () => ({ nodes: [], edges: [] }));
on('GET', /^\/api\/v1\/workspace\/fusion-stats/, () => ({ sources: { total: 12, by_type: { document: 8, email: 4 }, extracted: 12, indexed: 12, current: 12 }, sessions: { total: 5, by_state: { published: 4, transcribing: 1 }, duration_seconds: 5400, audio_bytes: 120_000_000 }, assistant: { answers: 34, stale: 2, enhancements: 5, p50_seconds: 4, p95_seconds: 12, tokens: 120000 }, engines: { speech: {}, generation: { placement: 'local', configured: true, model: 'modele-fictif-7b' } }, index: { text_passages: 230, profiles: 2, size_bytes: 50_000_000 }, formulas: {} }));
on('GET', /^\/api\/v1\/workspace\/fusion-settings\/readiness/, () => ({ mode: 'local', capture: { durable: true, installed: false, ready: false, physical_test_passed: null, requires_explicit_start: true }, transcription: { batch: {}, direct: {} }, embeddings: { network: { model: 'eg2-fictif', detail: 'OK' } }, generation: { placement: 'local', configured: true, model: 'modele-fictif-7b' }, resources: { available_ram_bytes: 40 * 2 ** 30, total_ram_bytes: 64 * 2 ** 30, free_disk_bytes: 500 * 2 ** 30 }, offline: { qualified: false, detail: '' } }));
on('GET', /^\/api\/v1\/workspace\/fusion-settings\/personal$/, () => ({ live_transcription_enabled: true, proactive_enabled: true, auto_enhancement_enabled: true, mode: 'local' }));
on('GET', /^\/api\/v1\/workspace\/fusion-settings$/, () => ({ can_edit: true, enabled: true, live_transcription_enabled: true, proactive_enabled: true, auto_enhancement_enabled: true, mode: 'local', onboarding_complete: true, capabilities: { enabled: true, capture: { durable: true, max_upload_mb: 500, max_duration_minutes: 180, tracks: [], browser_permission_required: true } } }));
on('GET', /^\/api\/v1\/workspace\/indexing/, () => ({ jobs: [] }));
on('GET', /^\/api\/v1\/workspace\/assistant-threads/, () => page([]));
on('GET', /^\/api\/v1\/workspace\/fusion-settings(\/personal|\/readiness)?$/, () => ({ enabled: true }));
on('GET', /^\/api\/v1\/workspace\/milestone-alerts/, () => []);
on('GET', /^\/api\/v1\/workspace\/triage-jobs\/latest$/, () => ({ job: null }));
on('GET', /^\/api\/v1\/workspace\/triage-jobs/, () => page([]));

/* Projets */
on('GET', /^\/api\/v1\/projects\/[^/]+$/, (m) => {
  const id = m[0].split('/').pop();
  return { id, code: 'PRJ-1', title: 'Projet fictif 1', status: 'active', remaining_hours: 40, planning_revision: 7,
    tasks: [{ id: 't1', title: 'Tâche fictive 1', status: 'open', due_date: '2026-12-10' }, { id: 't2', title: 'Tâche fictive 2', status: 'done', due_date: '2026-11-20' }],
    deliverables: [{ id: 'd1', title: 'Livrable fictif', status: 'draft' }],
    milestones: [{ id: 'm1', title: 'Revue de conception', date: '2026-12-15', status: 'en_cours' }] };
});
on('GET', /^\/api\/v1\/projects\/[^/]+\/cockpit\/items\/(tasks|deliverables)$/, (m) => page(m[2] === 'tasks'
  ? [{ id: 't1', title: 'Tâche fictive 1', status: 'open', due_date: '2026-12-10', milestone_id: 'm1', progress: 20 }]
  : [{ id: 'd1', title: 'Livrable fictif', status: 'draft', document_status: 'draft', milestone_ids: ['m1'] }], { revision: 7 }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/cockpit\/alerts$/, () => page([{ kind: 'retard', entity_kind: 'task', id: 't1', title: 'Tâche fictive en retard', severity: 'warning', due_date: '2026-11-20' }], { revision: 7 }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/cockpit$/, (m) => ({ ...page([
  { id: 'm1', title: 'Revue de conception', date: '2026-12-15', status: 'en_cours', past: false, task_count: 2, deliverable_count: 1 },
], { revision: 7 }),
  project: { id: m[0].split('/')[4], code: 'PRJ-1', title: 'Projet fictif 1', status: 'active', client_name: 'Client fictif 1', start_date: '2026-11-02', planned_end_date: '2026-12-31' },
  can_edit: true, current_milestone: { id: 'm1', title: 'Revue de conception', date: '2026-12-15', status: 'en_cours' },
  tasks: { total: 2, done: 1, active: 1, open: 1, blocked: 0, overdue: 0 }, progress: 35,
  hours: { initial_hours: 100, consumed_hours: 25, raf: 40, remaining_mode: 'budget_balance', overrun_hours: 0 },
  deliverables_total: 1, milestones_total: 1, unassigned_tasks: 0, unassigned_deliverables: 0 }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/identity$/, () => ({ id: 'erp-1', code: 'PRJ-1', title: 'Projet fictif 1', client_name: 'Client fictif 1', status: 'active', start_date: '2026-11-02', planned_end_date: '2026-12-31', revision: 3, members: [{ id: 'mb1', person_id: 'p1', first_name: 'Alice', last_name: 'Fictive', trigram: 'AFC', role: 'owner', start_date: '2026-11-02', end_date: null }] }));
on('GET', /^\/api\/v1\/project-references/, () => page([{ id: 'ref1', kind: 'client', code: 'CLI-1', label: 'Client fictif 1', active: true, revision: 2 }]));
on('GET', /^\/api\/v1\/project-people/, () => page([{ id: 'p1', first_name: 'Alice', last_name: 'Fictive', trigram: 'AFC', email: 'a@fictif.fr', active: true, revision: 1 }]));
on('GET', /^\/api\/v1\/projects\/[^/]+\/planning\/state$/, () => ({ project_id: 'erp-1', revision: 7, can_edit: true, excluded_dates: [], active_template_version_id: null, task_statuses: ['open', 'in_progress', 'done', 'blocked'], workflow: [{ code: 'default', title: 'Par défaut' }] }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/planning\/items\/(tasks|milestones)$/, (m) => page(m[2] === 'tasks'
  ? [{ id: 't1', title: 'Tâche fictive 1', status: 'open', due_date: '2026-12-10', milestone_id: 'm1', progress: 20, assignee_id: 'p1' }]
  : [{ id: 'm1', title: 'Revue de conception', date: '2026-12-15', status: 'en_cours' }], { revision: 7 }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/planning\/(baselines|history|mapping-proposals)$/, () => page([]));
on('GET', /^\/api\/v1\/projects\/[^/]+\/gantt\/flags$/, () => ganttFlags);
on('GET', /^\/api\/v1\/projects\/[^/]+\/gantt\/state$/, () => ganttState);
on('GET', /^\/api\/v1\/projects\/[^/]+\/gantt/, () => page([]));
on('GET', /^\/api\/v1\/projects\/[^/]+\/planning\/ganttproject$/, () => ({ present: true, file: 'planning-fictif.gan', imported_at: now }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/planning$/, () => ({ revision: 7 }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/cdc\/items$/, () => [{ id: 'c1', kind: 'requirement', title: 'Exigence fictive 1', source_quote: 'Critère de réception fictif.', physical_page: 1, modality: 'mandatory', priority: 'high', confidence: 0.9, estimated_hours: 2, knowledge_status: 'candidate', evidence: [] }]);
on('GET', /^\/api\/v1\/projects\/[^/]+\/cdc\/sources$/, () => [{ id: 'src-1', ref: 'CDC-01', filename: 'CDC-fictif.pdf', revision: 'A', pages: 12, size: '120 Ko', status: 'indexed', extracted_pages: 12, analyzable: true }]);
on('GET', /^\/api\/v1\/projects\/[^/]+\/cdc\/(jobs|deliveries|runs|checks)$/, () => []);
on('GET', /^\/api\/v1\/projects\/[^/]+\/cdc\/review$/, () => ({ total: 1, reviewed: 0, remaining: 1, by_status: {candidate:1}, by_kind: {requirement:1} }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/knowledge-analysis$/, () => ({ enabled: true, status: 'completed', stale: false, error: null, cursor: 1, total_batches: 1, next_due: null, retry_after: null, interval_hours: 24, activity: { active_calls: 0, waiting_calls: 0, background_active: false }, report: { completed_at: now, knowledge_count: 8, counts: { satisfied: 1 }, dates: [], highlights: [] }, ...page([{id:'c1',human_id:null,title:'Critère de réception fictif',kind:'requirement',state:'satisfied',reason:'Revue fictive terminée',proofs:[]}]) }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/(network-links|milestones|documents|reviews|meetings|recordings|deliverables|deliverable-plan|purchases|time-tracking|bom)$/, (m) => {
  const last = m[0].split('/').pop();
  if (last === 'deliverable-plan') return page([{ id: 'd1', project_id:'erp-1', title: 'Livrable fictif', legacy_status: 'draft', document_status:'draft', active:true, responsible_id:null, verifier_id:null, type_version_id:null, category:'studies', type:null, latest_version:null, milestone_ids:['m1'], progress:{completed:0,total:1,percentage:0,state:'todo'}, transverse_progress:{completed:0,total:0,percentage:0,state:'todo'} }], {revision:7,can_edit:true});
  if (last === 'milestones') return [{ id: 'm1', title: 'Revue de conception', date: '2026-12-15', status: 'en_cours' }];
  if (last === 'documents') return page([{ id: 'doc1', title: 'Document fictif', status: 'draft', kind: 'livrable' }]);
  if (last === 'network-links') return [{ id: 'l1', code: 'l1', libelle: 'Dossier partagé fictif', chemin: 'D:/Fictif/Partage', ordre: 1, required: true }];
  return [];
});
on('GET', /^\/api\/v1\/projects\/[^/]+\/brain$/, () => ({ linked: true, brain_project_id: 'brain-1', brain_code: 'KNO-1' }));
on('GET', /^\/api\/v1\/projects\/[^/]+\/brain\/(knowledge|actions|risks|timeline)/, () => page([]));
on('GET', /^\/api\/v1\/operations\/status$/, () => ({ backup: { directory: 'D:/Sauvegardes', status: 'ok', created_at: now, verified_at: now }, migration_backups: { count: 2, bytes: 1024 }, disk_warning: false, disk_free_bytes: 50 * 2 ** 30, disk_low: false, databases: { brain_bytes: 2 ** 30, erp_bytes: 3 ** 20 } }));

on('GET', /^\/api\/v1\/actions/, () => ({ actions: [{ project_id: 'erp-1', project_code: 'PRJ-1', kind: 'mail', title: '2 mails fictifs à classer', count: 2, due_date: '2026-12-05', tab: 'pilotage' }], pending_mails: 2, total: 1, horizon_days: 30 }));
on('GET', /^\/api\/v1\/brain\/ingest\/auto-status$/, () => ({ enabled: false, running: false }));
on('GET', /^\/api\/v1\/brain\/triage\/stats$/, () => ({ pending_sources: 2, new_sources: 1, queued: 0, divers_project_id: null, divers_count: 0 }));
on('GET', /^\/api\/v1\/meeting-sessions\/capabilities$/, () => ({ enabled: true, capture: { durable: true, max_upload_mb: 500, max_duration_minutes: 180, tracks: [], browser_permission_required: true } }));
on('GET', /^\/api\/v1\/sage\/config$/, () => ({ root_path: 'D:/Fictif/Sage', enabled: true }));
on('GET', /^\/api\/v1\/sage\/status$/, () => ({ batch: null, sources: [] }));
on('GET', /^\/v1\/settings\/memory\/recovery$/, () => ({ running: false, total: 0, processed: 0, indexed: 0, failed: 0, remaining_failed: 0, error: null }));
on('GET', /^\/v1\/sources\/[^/]+$/, (m) => ({ source_id: m[0].split('/').pop(), author: 'client@fictif.fr', project_id: 'erp-1', received_at: now, classified_at: now, metadata: { subject: 'Mail fictif', attachments: [] }, excerpt: 'Extrait fictif du mail.', artifacts: [{ id: 'a1', kind: 'body_text', text: 'Corps fictif du mail.' }], body_html: '<p>Corps fictif du mail.</p>' }));

on('GET', /^\/v1\/workspace$/, () => ({ projects: [], conversations: [], notifications: [] }));

/* Catch-all */
on('GET', /^\/(api\/v1|v1)\//, (m, url) => {
  fs.appendFileSync(UNKNOWN_LOG, url + '\n');
  if (/\/workspace\/(meetings|jobs|knowledge|proposals|sources)$/.test(url)) return { items: [], total: 0 };
  if (/\/(items|tasks|milestones|baselines|history)$/.test(url)) return { items: [], total: 0, offset: 0, limit: 50, revision: 1 };
  return [];
});
on('POST', /^\/(api\/v1|v1)\//, (m, url) => { fs.appendFileSync(UNKNOWN_LOG, 'POST ' + url + '\n'); return { ok: true }; });
on('PUT', /^\/(api\/v1|v1)\//, () => ({ ok: true }));
on('PATCH', /^\/(api\/v1|v1)\//, () => ({ ok: true }));
on('DELETE', /^\/(api\/v1|v1)\//, () => ({ ok: true }));

const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://localhost');
  if (req.method === 'GET' && ['/app/device-settings', '/app/conversations'].includes(u.pathname)) {
    res.writeHead(200, {'Content-Type':'text/html; charset=utf-8'});
    return res.end(u.pathname === '/app/conversations' ? conversation : u.searchParams.get('section') === 'notifications' ? notifications : appearance);
  }
  const send = (status, obj) => {
    res.writeHead(status, { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*' });
    res.end(JSON.stringify(obj));
  };
  for (const h of handlers) {
    if (h.method !== req.method) continue;
    const m = h.re.exec(u.pathname);
    if (m) { try { return send(200, h.fn(m, u.pathname + u.search)); } catch (e) { return send(e.status || 500, { detail: e.message || String(e) }); } }
  }
  let f = u.pathname.startsWith('/assets/') || u.pathname === '/favicon.ico' ? path.join(DIST, u.pathname) : path.join(DIST, 'index.html');
  if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) f = path.join(DIST, 'index.html');
  const ext = path.extname(f);
  res.writeHead(200, { 'Content-Type': ext === '.js' ? 'text/javascript' : ext === '.css' ? 'text/css' : ext === '.html' ? 'text/html' : ext === '.svg' ? 'image/svg+xml' : 'application/octet-stream' });
  if (ext === '.html') {
    const html = fs.readFileSync(f, 'utf8');
    return res.end(html.replace('<body', '<body data-kiara-web-conversations="true" data-kiara-notification-settings="true"'));
  }
  res.end(fs.readFileSync(f));
});

server.listen(0, '127.0.0.1', () => {
  fs.writeFileSync(path.join(STATE, 'fixture-port.txt'), String(server.address().port));
  console.log('FIXTURE_PORT=' + server.address().port);
});
