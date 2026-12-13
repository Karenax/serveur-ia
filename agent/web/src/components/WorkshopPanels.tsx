import { agentPath } from '../lib/agentRoutes';
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api, type Purchases, type Tracking, type Bom } from "../lib/api";
import { Badge, EmptyState, ErrorState, LoadingState } from "./Ui";
import { erpSourceLabel } from "../lib/erpSource";
const bomStatuses = {todo:"À faire", in_progress:"En cours", done:"Terminée", cancelled:"Annulée"};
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
  if (data.source_health && !data.rows.length && data.source_health.status !== "empty") {
    return <EmptyState title="Achats non renseignés" detail={erpSourceLabel(data.source_health, sourceDay)}/>;
  }
  if (xproji && !data.source_date && !data.source_health) return <EmptyState title="Achats XProji en attente" detail="La première récupération datée de ce projet n’est pas encore disponible."/>;
  if (!data.rows.length) {
    if (xproji) return <EmptyState title="Aucun achat pour ce projet" detail={day ? `Aucune ligne dans la récupération du ${day}.` : "Aucune ligne dans la dernière récupération."}/>;
    return <EmptyState title="Aucun achat enregistré" detail="Les achats du projet proviennent de la récupération XProji." action={<a className="button secondary" href={agentPath("/app/imports?connection=xproji")}>Ouvrir l’import XProji</a>}/>;
  }
  return (
    <div>
      {data.source_health ? <p className="muted">{erpSourceLabel(data.source_health, sourceDay)}</p> :
        xproji && <p className="muted">Source XProji — récupération du {day}.</p>}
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
      {data.source_health ? <p className="muted">{erpSourceLabel(data.source_health, sourceDay)}</p> : xproji && (
        <p className="muted">
          {data.source_date
            ? `Pointages XProji — données du ${day}. Les saisies manuelles sont incluses.`
            : "Pointages XProji en attente du premier import nocturne. Les saisies manuelles restent disponibles."}
        </p>
      )}
      <table className="data-table compact">
        <tbody>
          <tr><td>Total pointé</td><td><b>{data.total_hours == null ? "Non renseigné" : `${data.total_hours} h`}</b></td></tr>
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
              <td>{e.label || "—"}</td><td>{e.hours == null ? "Non renseigné" : `${e.hours} h`}</td>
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
type BomLine = Bom["lines"][number];
type BomChange = Pick<BomLine, "quantity"> | Pick<BomLine, "status">;

function BomRow({line, onSave}: {line:BomLine; onSave:(change:BomChange)=>Promise<void>}) {
  const [quantity, setQuantity] = useState<string|null>(null);
  const [quantityError, setQuantityError] = useState("");
  const [statusError, setStatusError] = useState("");
  const [savingQuantity, setSavingQuantity] = useState(false);
  const [savingStatus, setSavingStatus] = useState(false);
  const errorId = useId();
  const quantityInput = useRef<HTMLInputElement>(null);
  const name = line.designation || line.reference || "la ligne";

  async function saveQuantity(retry?:HTMLButtonElement) {
    if (quantity === null || savingQuantity) return;
    const value = Number(quantity);
    if (!quantity.trim() || !Number.isFinite(value) || value < 0) {
      setQuantityError("Saisissez une quantité supérieure ou égale à zéro.");
      return;
    }
    if (value === line.quantity) { setQuantity(null); setQuantityError(""); return; }
    setSavingQuantity(true);
    try {
      await onSave({quantity:value});
      if (retry && retry === document.activeElement) quantityInput.current?.focus();
      setQuantity(null); setQuantityError("");
    }
    catch { setQuantityError("Quantité non enregistrée."); }
    finally { setSavingQuantity(false); }
  }
  async function saveStatus(status:string) {
    setSavingStatus(true);
    try { await onSave({status}); setStatusError(""); }
    catch { setStatusError("État non enregistré. Sélectionnez-le à nouveau."); }
    finally { setSavingStatus(false); }
  }
  return <tr data-workspace-dirty={quantity !== null || savingStatus || undefined}>
    <td>{line.reference || "—"}</td><td>{line.designation}</td>
    <td><input ref={quantityInput} className="input" type="number" step="any" min={0} style={{width:80}}
      aria-label={`Quantité de ${name}`} aria-describedby={quantityError ? errorId : undefined}
      value={quantity ?? line.quantity} readOnly={savingQuantity}
      onChange={event=>{setQuantity(event.target.value); setQuantityError("");}}
      onBlur={event=>{if (!(event.relatedTarget instanceof HTMLElement && event.relatedTarget.hasAttribute("data-quantity-retry"))) void saveQuantity();}}/>
      {quantityError && <div><span id={errorId} role="alert">{quantityError}</span>{" "}
        <button type="button" className="button secondary sm" data-quantity-retry aria-disabled={savingQuantity}
          aria-label={`Réessayer d’enregistrer la quantité de ${name}`} onClick={event=>void saveQuantity(event.currentTarget)}>Réessayer</button></div>}
    </td>
    <td><select className="input" aria-label={`État de ${name}`} value={line.status} disabled={savingStatus}
      onChange={event=>void saveStatus(event.target.value)}>
      {!Object.keys(bomStatuses).includes(line.status) && <option value={line.status}>État à vérifier</option>}
      {Object.entries(bomStatuses).map(([value,label])=><option key={value} value={value}>{label}</option>)}
    </select>{statusError && <p role="alert">{statusError}</p>}</td>
  </tr>;
}

export function BomPanel({ projectId }: { projectId: string }) {
  const [data, setData] = useState<Bom | null>(null);
  const [loadError, setLoadError] = useState(false);
  const generation = useRef(0);
  const [ref, setRef] = useState("");
  const [des, setDes] = useState("");
  const [qty, setQty] = useState(1);
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);
  const [importing, setImporting] = useState(false);
  const [importFeedback, setImportFeedback] = useState<{message: string; error?: boolean} | null>(null);
  const load = useCallback(async () => {
    const request = ++generation.current;
    try {
      const current = await api.bom(projectId);
      if (request === generation.current) { setData(current); setLoadError(false); }
    } catch { if (request === generation.current) setLoadError(true); }
  }, [projectId]);
  useEffect(() => {
    void load();
    return () => { generation.current++; };
  }, [load]);
  if (!data && loadError) return <ErrorState message="Nomenclature inaccessible" retry={load}/>;
  if (!data) return <LoadingState label="Chargement de la nomenclature" />;
  return (
    <div>
      {loadError && <p role="alert">La nomenclature n’a pas pu être actualisée.{" "}
        <button type="button" className="button secondary sm" onClick={()=>void load()}>Réessayer</button></p>}
      <table className="data-table compact">
        <tbody>
          <tr><td>Lignes</td><td><b>{data.count}</b></td></tr>
        </tbody>
      </table>
      <div className="inline-form" data-workspace-dirty={Boolean(ref || des || qty !== 1) || undefined}>
        <label className="ux-field">Référence<input className="input" readOnly={adding} value={ref} onChange={(e) => setRef(e.target.value)} style={{ width: 100 }} /></label>
        <label className="ux-field">Désignation<input className="input" readOnly={adding} value={des} onChange={(e) => setDes(e.target.value)} style={{ width: 260 }} /></label>
        <label className="ux-field">Quantité<input className="input" readOnly={adding} type="number" min={0} step="any" value={qty} onChange={(e) => setQty(parseFloat(e.target.value || "0"))} style={{ width: 80 }} /></label>
        <button
          className="button primary" disabled={adding || !des.trim() || qty < 0}
          onClick={async () => {
            setAdding(true); setAddError("");
            try {
              await api.addBomLine(projectId, { reference: ref.trim(), designation: des.trim(), quantity: qty });
              setRef(""); setDes(""); setQty(1);
              await load();
            } catch { setAddError("La ligne n’a pas été ajoutée. Vous pouvez réessayer."); }
            finally { setAdding(false); }
          }}
        >
          {adding ? "Ajout en cours…" : "Ajouter la ligne"}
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
      {addError && <p role="alert">{addError}</p>}
      {importFeedback && <p role={importFeedback.error ? "alert" : "status"}>{importFeedback.message}</p>}
      {!data.lines.length && <p>Aucune ligne de nomenclature. Ajoutez une ligne ou importez un CSV.</p>}
      <table className="data-table compact" hidden={!data.lines.length}>
        <thead><tr><th>Référence</th><th>Désignation</th><th>Quantité</th><th>État</th></tr></thead>
        <tbody>
          {data.lines.map(line=><BomRow key={line.id} line={line} onSave={async change=>{
            await api.patchBomLine(projectId, line.id, change);
            setData(current=>current && {...current, lines:current.lines.map(item=>item.id===line.id ? {...item,...change} : item)});
            void load();
          }}/>)}
        </tbody>
      </table>
    </div>
  );
}

