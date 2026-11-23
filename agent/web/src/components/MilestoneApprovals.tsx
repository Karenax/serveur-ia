import {useId, useState} from "react";
import {milestoneApi, type MilestoneApproval} from "../lib/milestones";

export const MILESTONE_APPROVAL_CHANGED = "kiara:milestone-approval-changed";

export function MilestoneApprovals({items, showProject = false, canEdit = true, onDecided}: {
  items: MilestoneApproval[]; showProject?: boolean; canEdit?: boolean; onDecided: (id: string) => void;
}) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const titlePrefix = useId();
  const decide = async (item: MilestoneApproval, approve: boolean) => {
    setBusy(item.id); setError(""); setNotice("");
    try {
      await milestoneApi.decideLonger(item, approve);
      setNotice(approve ? "Un essai plus long est autorisé pour ce passage." : "L’essai plus long a été refusé.");
      onDecided(item.id);
      window.dispatchEvent(new Event(MILESTONE_APPROVAL_CHANGED));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy("");
    }
  };
  if (!items.length && !notice) return null;
  const Heading = showProject ? "h2" : "h4";
  return <section className="workspace-section" aria-label="Recherche de jalons à autoriser">
    {notice && <p role="status">{notice}</p>}
    {items.length > 0 && <>
    <div className="workspace-section-heading"><Heading>Recherche de jalons à autoriser</Heading></div>
    <p>La réponse a été coupée deux fois. Un accord permet un seul essai plus long sur le passage concerné.</p>
    {error && <p className="workspace-view-error" role="alert">{error}</p>}
    <ul className="workspace-jobs-list">{items.map(item => <li key={item.id} className="workspace-job-card">
      <div className="workspace-job-heading"><div>
        {showProject && <div className="workspace-meta">{item.project_code} · {item.project_title}</div>}
        <strong id={titlePrefix + item.id}>{item.label}{item.passage ? ` · Passage ${item.passage}` : ""}</strong>
      </div></div>
      {canEdit && item.can_approve && <div className="workspace-job-actions">
        <button type="button" className="button primary" disabled={!!busy}
          aria-describedby={titlePrefix + item.id}
          onClick={() => void decide(item, true)}>Autoriser un essai plus long</button>
        <button type="button" className="button secondary" disabled={!!busy} aria-describedby={titlePrefix + item.id}
          onClick={() => void decide(item, false)}>Refuser</button>
      </div>}
    </li>)}</ul></>}
  </section>;
}
