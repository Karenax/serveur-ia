import { useEffect, useState } from "react";
import { request } from "../lib/http";
import { ErrorState } from "./Ui";

const lots = [
  ["chiffrage", "Chiffrage / AVP"], ["management", "Management"], ["qualite", "Qualité"],
  ["suivi_etudes_meca", "Suivi d’études"], ["3d", "3D"], ["2d", "2D"], ["vr", "VR"],
  ["calcul", "Calcul"], ["supply_meca", "Supply"], ["suivi_etudes_autom", "Suivi automatismes"],
  ["elec_prog", "Élec / prog"], ["supply_autom", "Supply Autom"], ["chantier", "Chantier"],
  ["montage_meca", "Montage méca"], ["cablage", "Câblage"], ["essais", "Essais MAP"],
] as const;

type Reference = {
  purchase_budget?: string | number | null;
  sales_price?: string | number | null;
  hours_by_lot: Record<string, string | number>;
  has_tdao?: boolean;
  filename?: string;
};
type ReferenceView = { revision: number; can_view_costs: boolean; reference: Reference };
type Draft = { sales_price: string; purchase_budget: string; hours_by_lot: Record<string, string> };

function fromReference(value: Reference): Draft {
  return {
    sales_price: String(value.sales_price ?? ""),
    purchase_budget: String(value.purchase_budget ?? ""),
    hours_by_lot: Object.fromEntries(lots.map(([key]) => [key, String(value.hours_by_lot[key] ?? "")])),
  };
}

export function ProjectXprojiReference({ projectId, active, onSaved }: {
  projectId: string; active: boolean; onSaved: () => void;
}) {
  const [view, setView] = useState<ReferenceView | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const path = `/api/v1/projects/${encodeURIComponent(projectId)}/xproji-views`;

  useEffect(() => {
    if (!active || draft) return;
    let current = true;
    request<ReferenceView>(path).then(value => {
      if (current) { setView(value); setDraft(fromReference(value.reference)); }
    }).catch(() => { /* The adjacent financial panel shows the loading error. */ });
    return () => { current = false; };
  }, [active, draft, path]);

  if (!view?.can_view_costs || !draft) return null;
  const current = fromReference(view.reference);
  const dirty = JSON.stringify(draft) !== JSON.stringify(current);

  async function loadTdao() {
    setBusy(true); setError(""); setNotice("");
    try {
      const value = await request<Reference>(`${path}/reference/tdao`);
      setDraft(fromReference(value));
      setNotice(`Valeurs lues dans ${value.filename}. Vérifiez les écarts avant d’enregistrer.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Lecture du TDAO impossible.");
    } finally { setBusy(false); }
  }

  async function save(values: Draft, revision: number) {
    setBusy(true); setError(""); setNotice("");
    try {
      const body = { ...values, revision, sales_price: values.sales_price || null,
        purchase_budget: values.purchase_budget || null,
        hours_by_lot: Object.fromEntries(Object.entries(values.hours_by_lot).filter(([, value]) => value !== "")) };
      const next = await request<ReferenceView>(`${path}/reference`, { method: "PUT", body: JSON.stringify(body) });
      setView(next); setDraft(fromReference(next.reference));
      setNotice("Référence du projet enregistrée.");
      onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Enregistrement de la référence impossible.");
    } finally { setBusy(false); }
  }

  return <details className="card" data-workspace-dirty={dirty || undefined}>
    <summary>Import TDAO et budgets du projet</summary>
    <form onSubmit={event => { event.preventDefault(); void save(draft, view.revision); }} aria-busy={busy}>
      <div className="inline-form">
        <button type="button" className="button secondary" onClick={() => void loadTdao()} disabled={busy || !view.reference.has_tdao}>
          Lire le dernier TDAO
        </button>
        {!view.reference.has_tdao && <span className="muted">Associez le fichier TDAO au projet dans Documents.</span>}
      </div>
      {error && <><ErrorState message={error}/>
        <button type="button" className="button secondary" onClick={() => { setError(""); setDraft(null); }}>
          Recharger la référence et abandonner le brouillon
        </button></>}
      {notice && <p role="status">{notice}</p>}
      <table className="data-table compact" aria-label="Référence TDAO">
        <thead><tr><th scope="col">Référence</th><th scope="col">Enregistré</th><th scope="col">À enregistrer</th></tr></thead>
        <tbody>
          {([["sales_price", "Prix de vente (€)"], ["purchase_budget", "Budget achats (€)"]] as const).map(([field, label]) =>
            <tr key={field}><th scope="row">{label}</th><td>{current[field] || "—"}</td>
              <td><input className="input" aria-label={label} type="number" min="0" step="0.01" disabled={busy}
                value={draft[field]} onChange={event => setDraft({ ...draft, [field]: event.target.value })}/></td></tr>)}
          {lots.map(([key, label]) => <tr key={key}><th scope="row">{label} (h)</th><td>{current.hours_by_lot[key] || "—"}</td>
            <td><input className="input" aria-label={`Budget ${label} en heures`} type="number" min="0" step="0.01" disabled={busy}
              value={draft.hours_by_lot[key]} onChange={event => setDraft({ ...draft, hours_by_lot: { ...draft.hours_by_lot, [key]: event.target.value } })}/></td></tr>)}
        </tbody>
        <tfoot><tr><th scope="row">Total heures prévues</th>
          <td>{sumHours(current.hours_by_lot)} h</td><td>{sumHours(draft.hours_by_lot)} h</td></tr></tfoot>
      </table>
      <button type="submit" className="button primary" disabled={!dirty || busy}>Enregistrer la référence</button>
    </form>
  </details>;
}

function sumHours(lots: Record<string, string>) {
  return Object.values(lots).reduce((sum, hours) => sum + Number(hours || 0), 0).toLocaleString("fr-FR", { maximumFractionDigits: 2 });
}
