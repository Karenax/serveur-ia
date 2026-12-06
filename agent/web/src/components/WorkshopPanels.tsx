import { agentPath } from '../lib/agentRoutes';
import { useEffect, useRef, useState } from "react";
import { api, type Purchases, type Tracking, type Bom } from "../lib/api";
import { Badge, EmptyState, ErrorState, LoadingState } from "./Ui";
const TASK_STATUSES = ["todo", "in_progress", "done"];
const SOURCE_LABELS: Record<string, string> = { sage: "Sage", xproji: "XProji", manuel: "Manuel" };

function sourceDay(value: string | null | undefined) {
  if (!value) return "";
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString("fr-FR");
}

export function PurchasesPanel({ projectId, active = true }: { projectId: string; active?: boolean }) {
  const [data, setData] = useState<Purchases | {error: true} | null>(null);
  useEffect(() => {
    if (!active) return;
    let current = true;
    api.purchases(projectId).then(value => { if (current) setData(value); })
      .catch(() => { if (current) setData({ error: true }); });
    return () => { current = false; };
  }, [active, projectId]);
  if (!data) return <LoadingState label="Chargement des achats" />;
  if ("error" in data) return <ErrorState message="Achats inaccessibles" retry={() => api.purchases(projectId).then(setData)} />;
  const xproji = data.source === "xproji";
  const day = sourceDay(data.source_date);
  if (xproji && !data.source_date) return <EmptyState title="Achats XProji en attente" detail="La première récupération datée de ce projet n’est pas encore disponible."/>;
  if (!data.rows.length) {
    if (xproji) return <EmptyState title="Aucun achat pour ce projet" detail={day ? `Aucune ligne dans la récupération du ${day}.` : "Aucune ligne dans la dernière récupération."}/>;
    return <EmptyState title="Aucun achat enregistré" detail="Les achats du projet proviennent de la récupération XProji." action={<a className="button secondary" href={agentPath("/app/imports?connection=xproji")}>Ouvrir l’import XProji</a>}/>;
  }
  return (
    <div>
      {xproji && <p className="muted">Source XProji — récupération du {day}.</p>}
      <table className="data-table compact">
        <tbody>
          <tr><td>Lignes</td><td><b>{data.count}</b></td></tr>
        </tbody>
      </table>
      <table className="data-table compact">
        <thead><tr><th>Fournisseur</th><th>Désignation</th><th>Statut</th><th>Date</th></tr></thead>
        <tbody>
          {data.rows.map((r, i: number) => (
            <tr key={i}>
              <td>{r.supplier || "—"}</td><td>{r.label || "—"}</td>
              <td>{r.status ? <Badge value={r.status} /> : "—"}</td>
              <td>{r.date || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* Pointage : lignes Sage historiques et XProji + saisie manuelle + totaux */
export function TrackingPanel({ projectId, active = true }: { projectId: string; active?: boolean }) {
  const [data, setData] = useState<Tracking | {error: true} | null>(null);
  const load = () => api.tracking(projectId).then(setData).catch(() => setData({ error: true }));
  useEffect(() => {
    if (!active) return;
    let current = true;
    api.tracking(projectId).then(value => { if (current) setData(value); })
      .catch(() => { if (current) setData({ error: true }); });
    return () => { current = false; };
  }, [active, projectId]);
  if (!data) return <LoadingState label="Chargement du pointage" />;
  if ("error" in data) return <ErrorState message="Pointage inaccessible" retry={load} />;
  const xproji = data.source === "xproji";
  const day = sourceDay(data.source_date);
  return (
    <div>
      {xproji && (
        <p className="muted">
          {data.source_date
            ? `Pointages XProji — données du ${day}. Les saisies manuelles sont incluses.`
            : "Pointages XProji en attente du premier import nocturne. Les saisies manuelles restent disponibles."}
        </p>
      )}
      <table className="data-table compact">
        <tbody>
          <tr><td>Total pointé</td><td><b>{data.total_hours} h</b></td></tr>
          {data.by_person.map((p) => (
            <tr key={p.person}><td>{p.person}</td><td><b>{p.hours} h</b></td></tr>
          ))}
        </tbody>
      </table>
      <ManualTimeEntry projectId={projectId} onSaved={() => void load()}/>
      {!data.entries.length && <p>{xproji ? "Aucun pointage pour l’instant. Ajoutez une saisie manuelle." : "Aucun pointage enregistré. Ajoutez une saisie manuelle."}</p>}
      <table className="data-table compact" hidden={!data.entries.length}>
        <thead><tr><th>Source</th><th>Personne</th><th>Date</th><th>Motif</th><th>Heures</th></tr></thead>
        <tbody>
          {data.entries.map((e, i: number) => (
            <tr key={i}>
              <td><Badge value={SOURCE_LABELS[e.source] || e.source} tone="neutral" /></td>
              <td>{e.person || "—"}</td><td>{e.date || "—"}</td>
              <td>{e.label || "—"}</td><td>{e.hours} h</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ManualTimeEntry({ projectId, onSaved }: { projectId: string; onSaved: () => void }) {
  const [person, setPerson] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [hours, setHours] = useState(0);
  const [label, setLabel] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function save() {
    if (!person.trim() || !hours || saving) return;
    setSaving(true); setError("");
    try {
      await api.addTimeEntry(projectId, { person: person.trim(), date, hours, label: label.trim() });
      setPerson(""); setLabel(""); setHours(0);
      onSaved();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "La saisie manuelle n’a pas été enregistrée.");
    } finally { setSaving(false); }
  }

  return <form data-workspace-dirty={Boolean(person || label || hours) || undefined} onSubmit={event => {
    event.preventDefault(); void save();
  }}>
    {error && <p className="form-error" role="alert">{error}</p>}
    <div className="inline-form">
      <label className="ux-field">Personne<input className="input" value={person} onChange={event => setPerson(event.target.value)} required style={{ width: 140 }}/></label>
      <label className="ux-field">Date<input className="input" type="date" value={date} onChange={event => setDate(event.target.value)} required/></label>
      <label className="ux-field">Heures<input className="input" type="number" min={0} step="any" value={hours} onChange={event => setHours(Number(event.target.value))} style={{ width: 90 }}/></label>
      <label className="ux-field">Motif<input className="input" value={label} onChange={event => setLabel(event.target.value)} style={{ width: 200 }}/></label>
      <button type="submit" className="button primary" disabled={!person.trim() || !hours || saving}>Ajouter la saisie</button>
    </div>
  </form>;
}

/* BOM manuelle + import CSV */
export function BomPanel({ projectId }: { projectId: string }) {
  const [data, setData] = useState<Bom | {error: true} | null>(null);
  const [ref, setRef] = useState("");
  const [des, setDes] = useState("");
  const [qty, setQty] = useState(1);
  const fileInput = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [importFeedback, setImportFeedback] = useState<{message: string; error?: boolean} | null>(null);
  const load = () => api.bom(projectId).then(setData).catch(() => setData({ error: true }));
  useEffect(() => {
    load();
  }, [projectId]);
  if (!data) return <LoadingState label="Chargement de la nomenclature" />;
  if ("error" in data) return <ErrorState message="Nomenclature inaccessible" retry={load} />;
  return (
    <div>
      <table className="data-table compact">
        <tbody>
          <tr><td>Lignes</td><td><b>{data.count}</b></td></tr>
        </tbody>
      </table>
      <div className="inline-form">
        <label className="ux-field">Référence<input className="input" placeholder="Réf" value={ref} onChange={(e) => setRef(e.target.value)} style={{ width: 100 }} /></label>
        <label className="ux-field">Désignation<input className="input" placeholder="Désignation" value={des} onChange={(e) => setDes(e.target.value)} style={{ width: 260 }} /></label>
        <input className="input" type="number" min={0} aria-label="Quantité" value={qty} onChange={(e) => setQty(parseFloat(e.target.value || "0"))} style={{ width: 80 }} />
        <button
          className="button primary"
          onClick={async () => {
            if (!des.trim()) return;
            await api.addBomLine(projectId, { reference: ref.trim(), designation: des.trim(), quantity: qty });
            setRef("");
            setDes("");
            load();
          }}
        >
          + Ligne
        </button>
        <button type="button" className="button secondary" disabled={importing}
          onClick={() => fileInput.current?.click()}>
          {importing ? "Import en cours…" : "Importer un CSV"}
        </button>
        <input ref={fileInput} type="file" accept=".csv,text/csv" hidden aria-label="Fichier de nomenclature CSV"
          onChange={async event => {
            const input = event.currentTarget;
            const file = input.files?.[0];
            if (!file || importing) return;
            setImporting(true);
            setImportFeedback(null);
            try {
              const { created } = await api.importBomCsv(projectId, file);
              setImportFeedback({message: created === 1 ? "1 ligne importée." : `${created} lignes importées.`});
              await load();
            } catch (error) {
              setImportFeedback({message: error instanceof Error ? error.message : "Import du CSV impossible.", error: true});
            } finally {
              input.value = "";
              setImporting(false);
            }
          }}
        />
      </div>
      {importFeedback && <p role={importFeedback.error ? "alert" : "status"}>{importFeedback.message}</p>}
      {!data.lines.length && <p>Aucune ligne de nomenclature. Ajoutez une ligne ou importez un CSV.</p>}
      <table className="data-table compact" hidden={!data.lines.length}>
        <thead><tr><th>Réf</th><th>Désignation</th><th>Qté</th><th>Statut</th></tr></thead>
        <tbody>
          {data.lines.map((l) => (
            <tr key={l.id}>
              <td>{l.reference || "—"}</td><td>{l.designation}</td>
              <td>
                <input
                  className="input" type="number" aria-label={`Quantité de ${l.designation || l.reference || 'la ligne'}`} min={0} defaultValue={l.quantity} style={{ width: 80 }}
                  onBlur={async (e) => {
                    const v = parseFloat(e.target.value || "0");
                    if (v !== l.quantity) {
                      await api.patchBomLine(projectId, l.id, { quantity: v });
                      load();
                    }
                  }}
                />
              </td>
              <td>
                <button
                  className="button secondary"
                  onClick={async () => {
                    const next = TASK_STATUSES[(TASK_STATUSES.indexOf(l.status) + 1) % TASK_STATUSES.length] || "todo";
                    await api.patchBomLine(projectId, l.id, { status: next });
                    load();
                  }}
                >
                  {l.status} →
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

