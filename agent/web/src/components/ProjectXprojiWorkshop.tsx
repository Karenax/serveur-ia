import { useEffect, useRef, useState, type ReactNode } from "react";
import { request } from "../lib/http";
import { HttpError } from "../lib/httpError";
import type { ErpSourceHealth } from "../lib/api";
import { erpSourceLabel } from "../lib/erpSource";
import { Badge, EmptyState, ErrorState, LoadingState } from "./Ui";
import { XprojiDataTable } from "./ProjectXprojiPanels";
import { ManualTimeEntry } from "./WorkshopPanels";

/** Montants et durées renvoyés par l’API : nombre, texte déjà formaté ou absent. */
export type XprojiAmount = number | string | null;

export type XprojiRemainingLine = {
  id?: string | null;
  supplier: XprojiAmount;
  label?: XprojiAmount;
  remaining_amount: XprojiAmount;
  note?: XprojiAmount;
};

export type XprojiView = {
  revision: number;
  can_view_costs: boolean;
  can_edit_hours: boolean;
  source_dates: Record<string, string>;
  source_health?: Record<string, ErpSourceHealth>;
  purchases: {
    purchase_budget: XprojiAmount;
    purchase_actual: XprojiAmount;
    purchase_remaining: XprojiAmount;
    purchase_cost: XprojiAmount;
    purchase_result: XprojiAmount;
    supplier_totals: { supplier: string; actual_amount: XprojiAmount }[];
    purchase_lines: {
      supplier: string;
      status?: string | null;
      amount: XprojiAmount;
      payload: Record<string, unknown>;
    }[];
    remaining_lines: XprojiRemainingLine[];
  } | null;
  financial: {
    sales_price: XprojiAmount;
    final_margin: XprojiAmount;
    final_margin_rate: XprojiAmount;
  } | null;
  time: {
    lots: {
      code: string;
      label: string;
      budget_hours: XprojiAmount;
      booked_hours: XprojiAmount;
      remaining_hours: XprojiAmount;
      result_hours: XprojiAmount;
      booked_value: XprojiAmount;
    }[];
    collaborators: { person: string; hours: XprojiAmount; booked_value?: XprojiAmount }[];
    entries: {
      person: string;
      label: XprojiAmount;
      date: XprojiAmount;
      hours: XprojiAmount;
      lot_code?: string | null;
      value?: XprojiAmount;
      source?: string | null;
      validated?: boolean | null;
    }[];
    total: {
      budget_hours: XprojiAmount;
      booked_hours: XprojiAmount;
      remaining_hours: XprojiAmount;
      result_hours: XprojiAmount;
      booked_value: XprojiAmount;
    };
  } | null;
};

export type XprojiWorkshopProps = { projectId: string; active?: boolean; fallback?: ReactNode; onSaved?: () => void };

const moneyFormatter = new Intl.NumberFormat("fr-FR", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 2,
});
const hoursFormatter = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
const rateFormatter = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

const sourceLabels: Record<string, string> = {
  sage: "Sage",
  xproji: "XProji",
  manuel: "Saisie manuelle",
  manual: "Saisie manuelle",
};

function message(cause: unknown) {
  return cause instanceof Error ? cause.message : String(cause);
}

function endpoint(projectId: string) {
  return `/api/v1/projects/${encodeURIComponent(projectId)}/xproji-views`;
}

function toNumber(value: XprojiAmount): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value.replace(/\u00a0|\u202f|\s/g, "").replace(",", "."));
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function hoursNumber(value: XprojiAmount): number {
  return toNumber(value) ?? 0;
}

function formatMoney(value: XprojiAmount) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  return moneyFormatter.format(value);
}

function formatHours(value: XprojiAmount) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return `${value} h`;
  return `${hoursFormatter.format(value)} h`;
}

function formatRate(value: XprojiAmount) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "string") return value;
  return `${rateFormatter.format(value)} %`;
}

function formatSource(value: string | null | undefined) {
  if (!value) return "—";
  return sourceLabels[value] ?? value;
}

function sourceDay(value: string | undefined) {
  if (!value) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

function dateKey(value: XprojiAmount) {
  if (typeof value !== "string") return "";
  const match = /^(\d{4}-\d{2}-\d{2})/.exec(value);
  return match ? match[1] : "";
}

function scalarCell(value: unknown): string | number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string") return value.trim() || null;
  if (value === null || value === undefined) return null;
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function useXprojiView(projectId: string, active: boolean) {
  const [view, setView] = useState<XprojiView | null>(null);
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const [loading, setLoading] = useState(active);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!active) {
      setLoading(false);
      return;
    }
    let current = true;
    setLoading(true);
    setError("");
    request<XprojiView>(endpoint(projectId))
      .then(value => {
        if (!current) return;
        setUnavailable(false);
        setView(value);
        setLoadedFor(projectId);
      })
      .catch(cause => {
        if (current) {
          setUnavailable(cause instanceof HttpError && cause.status === 404);
          setError(message(cause));
        }
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [active, projectId, tick]);

  return {
    view: loadedFor === projectId ? view : null,
    setView,
    loading,
    error,
    unavailable,
    reload: () => setTick(value => value + 1),
  };
}

type RemainingDraft = {
  key: string;
  id: string | null;
  supplier: string;
  label: string;
  remaining_amount: number;
  note: string;
};

function remainingToDraft(line: XprojiRemainingLine, key: string): RemainingDraft {
  return {
    key: line.id || key,
    id: line.id ?? null,
    supplier: line.supplier == null ? "" : String(line.supplier),
    label: line.label == null ? "" : String(line.label),
    remaining_amount: hoursNumber(line.remaining_amount),
    note: line.note == null ? "" : String(line.note),
  };
}

export function XprojiPurchases({ projectId, active = true, fallback }: XprojiWorkshopProps) {
  const { view, setView, loading, error, unavailable, reload } = useXprojiView(projectId, active);
  const purchases = view?.purchases ?? null;
  const [draft, setDraft] = useState<RemainingDraft[]>([]);
  const [saved, setSaved] = useState("[]");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [notice, setNotice] = useState("");
  const nextKey = useRef(0);
  const savedRevision = useRef(0);
  const resetDraft = useRef(true);
  const dirty = JSON.stringify(draft) !== saved;

  useEffect(() => {
    if (!purchases || !view || (dirty && !resetDraft.current)) return;
    const next = purchases.remaining_lines.map((line, index) =>
      remainingToDraft(line, `ligne-${index + 1}`),
    );
    resetDraft.current = false;
    savedRevision.current = view.revision;
    setDraft(next);
    setSaved(JSON.stringify(next));
  }, [view, purchases, dirty]);

  function changeDraft(index: number, patch: Partial<RemainingDraft>) {
    setNotice("");
    setDraft(lines =>
      lines.map((line, lineIndex) => (lineIndex === index ? { ...line, ...patch } : line)),
    );
  }

  function addLine() {
    nextKey.current += 1;
    setNotice("");
    setDraft(lines => [
      ...lines,
      {
        key: `nouvelle-${nextKey.current}`,
        id: null,
        supplier: "",
        label: "",
        remaining_amount: 0,
        note: "",
      },
    ]);
  }

  function removeLine(index: number) {
    setNotice("");
    setDraft(lines => lines.filter((_, lineIndex) => lineIndex !== index));
  }

  async function save() {
    if (!view || !purchases || !dirty || saving) return;
    setSaving(true);
    setSaveError("");
    setNotice("");
    try {
      const updated = await request<XprojiView>(`${endpoint(projectId)}/purchase-remaining`, {
        method: "PUT",
        body: JSON.stringify({
          revision: savedRevision.current,
          lines: draft.map(line => ({
            id: line.id,
            supplier: line.supplier,
            label: line.label,
            remaining_amount: line.remaining_amount,
            note: line.note,
          })),
        }),
      });
      resetDraft.current = true;
      setView(updated);
      setNotice("Reste à acheter enregistré.");
    } catch (cause) {
      setSaveError(message(cause));
    } finally {
      setSaving(false);
    }
  }

  if (!active && !view) return null;
  if (!view && loading) return <LoadingState label="Chargement des achats XProji" />;
  if (!view && unavailable && fallback) return fallback;
  if (!view && error) return <ErrorState message={error} retry={reload} />;
  // Sans droit sur les coûts, l’onglet Achats existant reste le seul affiché.
  if (!view || !purchases || !view.can_view_costs) return fallback ?? null;

  const purchaseDay = sourceDay(view.source_dates.achats);
  const financial = view.financial;

  const payloadColumns = Array.from(
    new Set(purchases.purchase_lines.flatMap(line => Object.keys(line.payload ?? {}))),
  );
  // Le numéro et la ligne de commande distinguent des lignes réelles à état différent.
  const lineColumns = ["Numéro commande", "Ligne commande"].filter(column =>
    payloadColumns.includes(column),
  );
  const detailColumns = Array.from(
    new Set(["Fournisseur", ...lineColumns, "État", "Montant", ...payloadColumns]),
  );
  const detailRows = purchases.purchase_lines.map(line => {
    const row: Record<string, string | number | null> = {
      Fournisseur: line.supplier || "—",
      État: line.status || "—",
      Montant: scalarCell(line.amount) ?? "—",
    };
    for (const column of payloadColumns) {
      if (!(column in row)) row[column] = scalarCell(line.payload?.[column]);
    }
    return row;
  });

  return (
    <div className="project-xproji-workshop" data-workspace-dirty={dirty ? "true" : undefined}
      style={{ display: "grid", gap: 16 }}>
      <section className="card" aria-label="Situation des achats XProji" style={{ padding: 18 }}>
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
          <h3 style={{ margin: 0 }}>Situation des achats</h3>
          <span className="muted">
            {view.source_health?.achats ? erpSourceLabel(view.source_health.achats, sourceDay) :
              purchaseDay ? `Source XProji — achats du ${purchaseDay}` : "Source XProji"}
          </span>
        </header>
        <table className="data-table compact">
          <tbody>
            <tr><th scope="row">Budget achats</th><td>{formatMoney(purchases.purchase_budget)}</td></tr>
            <tr><th scope="row">Achats réalisés</th><td>{formatMoney(purchases.purchase_actual)}</td></tr>
            <tr><th scope="row">Reste à acheter</th><td>{formatMoney(purchases.purchase_remaining)}</td></tr>
            <tr><th scope="row">Coût achats à terminaison</th><td>{formatMoney(purchases.purchase_cost)}</td></tr>
            <tr><th scope="row">Résultat achats</th><td>{formatMoney(purchases.purchase_result)}</td></tr>
            {financial && <tr><th scope="row">Prix de vente</th><td>{formatMoney(financial.sales_price)}</td></tr>}
            {financial && <tr><th scope="row">Résultat global</th><td>{formatMoney(financial.final_margin)}</td></tr>}
            {financial && <tr><th scope="row">Taux de marge</th><td>{formatRate(financial.final_margin_rate)}</td></tr>}
          </tbody>
        </table>
      </section>

      <section className="card" aria-label="Achats par fournisseur" style={{ padding: 18 }}>
        <h3 style={{ margin: "0 0 8px" }}>Achats par fournisseur</h3>
        {purchases.supplier_totals.length ? (
          <table className="data-table compact">
            <thead><tr><th>Fournisseur</th><th>Montant réalisé</th></tr></thead>
            <tbody>
              {purchases.supplier_totals.map(item => (
                <tr key={item.supplier}>
                  <td>{item.supplier || "—"}</td>
                  <td>{formatMoney(item.actual_amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">Aucun achat réalisé pour ce projet.</p>
        )}
      </section>

      <section className="card" aria-label="Détail des achats" style={{ padding: 18 }}>
        <h3 style={{ margin: "0 0 8px" }}>Détail des achats</h3>
        {detailRows.length ? (
          <XprojiDataTable label="Détail des achats" rows={detailRows}
            columns={detailColumns} defaultColumns={["Fournisseur", ...lineColumns, "État", "Montant"]} />
        ) : (
          <EmptyState title="Aucune ligne d’achat" detail="L’import XProji n’a pas encore fourni de ligne d’achat pour ce projet." />
        )}
      </section>

      <section className="card" aria-label="Reste à acheter" style={{ padding: 18 }}>
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h3 style={{ margin: 0 }}>Reste à acheter</h3>
            <p className="muted" style={{ margin: "4px 0 0" }}>Prévisions privées, conservées après l’import.</p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            {dirty && <span className="muted" role="status">Modifications non enregistrées</span>}
            <button type="button" className="button primary" disabled={!dirty || saving} onClick={() => void save()}>
              {saving ? "Enregistrement…" : "Enregistrer"}
            </button>
          </div>
        </header>
        {saveError && (
          <div className="form-error" role="alert" style={{ marginTop: 8 }}>
            <strong>{saveError}</strong>
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <button type="button" className="button secondary" onClick={() => void save()}>Réessayer</button>
              <button type="button" className="button secondary" onClick={() => { resetDraft.current = true; reload(); }}>Recharger la vue et abandonner le brouillon</button>
            </div>
          </div>
        )}
        {notice && <p className="form-notice" role="status">{notice}</p>}
        {draft.length ? (
          <table className="data-table compact" style={{ marginTop: 8 }}>
            <thead>
              <tr>
                <th>Fournisseur</th>
                <th>Désignation</th>
                <th>RAF (€)</th>
                <th>Note</th>
                <th><span aria-hidden="true">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {draft.map((line, index) => (
                <tr key={line.key}>
                  <td>
                    <input className="input" aria-label={`Fournisseur de la ligne ${index + 1}`}
                      value={line.supplier} disabled={saving}
                      onChange={event => changeDraft(index, { supplier: event.target.value })} />
                  </td>
                  <td>
                    <input className="input" aria-label={`Désignation de la ligne ${index + 1}`}
                      value={line.label} disabled={saving}
                      onChange={event => changeDraft(index, { label: event.target.value })} />
                  </td>
                  <td>
                    <input className="input" type="number" min="0" step="0.01"
                      aria-label={`RAF de la ligne ${index + 1} en euros`}
                      value={line.remaining_amount} disabled={saving}
                      onChange={event => changeDraft(index, { remaining_amount: Number(event.target.value) || 0 })} />
                  </td>
                  <td>
                    <input className="input" aria-label={`Note de la ligne ${index + 1}`}
                      value={line.note} disabled={saving}
                      onChange={event => changeDraft(index, { note: event.target.value })} />
                  </td>
                  <td>
                    <button type="button" className="button secondary sm" disabled={saving}
                      aria-label={`Supprimer la ligne ${index + 1}`}
                      onClick={() => removeLine(index)}>Supprimer</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted" style={{ marginTop: 8 }}>Aucun reste à acheter saisi.</p>
        )}
        <button type="button" className="button secondary" style={{ marginTop: 8 }}
          disabled={saving} onClick={addLine}>Ajouter une ligne</button>
      </section>
    </div>
  );
}

type LotDraft = {
  code: string;
  label: string;
  budget_hours: number;
  booked_hours: number;
  remaining_hours: number;
};

function lotsToDraft(view: XprojiView): LotDraft[] {
  return (view.time?.lots ?? []).map(lot => ({
    code: lot.code,
    label: lot.label || lot.code,
    budget_hours: hoursNumber(lot.budget_hours),
    booked_hours: hoursNumber(lot.booked_hours),
    remaining_hours: hoursNumber(lot.remaining_hours),
  }));
}

type DetailRow = {
  key: string;
  person: string;
  lot: string;
  date: string;
  label: string;
  hours: number;
  value: number | null;
  source: string;
  count: number;
};

export function XprojiTime({ projectId, active = true, fallback, onSaved }: XprojiWorkshopProps) {
  const { view, setView, loading, error, unavailable, reload } = useXprojiView(projectId, active);
  const [lots, setLots] = useState<LotDraft[]>([]);
  const [saved, setSaved] = useState("[]");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [notice, setNotice] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const savedRevision = useRef(0);
  const resetDraft = useRef(true);
  const dirty = JSON.stringify(lots) !== saved;

  useEffect(() => {
    if (!view || (dirty && !resetDraft.current)) return;
    const next = lotsToDraft(view);
    resetDraft.current = false;
    savedRevision.current = view.revision;
    setLots(next);
    setSaved(JSON.stringify(next));
  }, [view, dirty]);

  function changeLot(index: number, value: number) {
    setNotice("");
    setLots(items =>
      items.map((lot, lotIndex) => (lotIndex === index ? { ...lot, remaining_hours: value } : lot)),
    );
  }

  async function save() {
    if (!view || !view.time || !view.can_edit_hours || !dirty || saving) return;
    setSaving(true);
    setSaveError("");
    setNotice("");
    try {
      const updated = await request<XprojiView>(`${endpoint(projectId)}/time-remaining`, {
        method: "PUT",
        body: JSON.stringify({
          revision: savedRevision.current,
          lots: Object.fromEntries(lots.map(lot => [lot.code, lot.remaining_hours])),
        }),
      });
      resetDraft.current = true;
      setView(updated);
      setNotice("Reste à faire enregistré.");
      onSaved?.();
    } catch (cause) {
      setSaveError(message(cause));
    } finally {
      setSaving(false);
    }
  }

  if (!active && !view) return null;
  if (!view && loading) return <LoadingState label="Chargement du pointage XProji" />;
  if (!view && unavailable && fallback) return fallback;
  if (!view && error) return <ErrorState message={error} retry={reload} />;
  if (!view) return null;
  if (!view.time) {
    return <EmptyState title="Pointage XProji indisponible" detail="La vue de pointage n’a pas été fournie pour ce projet." />;
  }

  const time = view.time;
  const showCosts = view.can_view_costs;
  const pointageDay = sourceDay(view.source_dates.pointages);
  const invalidPeriod = !!from && !!to && to < from;
  const bounded = !!from || !!to;
  const lotLabels = new Map(time.lots.map(lot => [lot.code, lot.label || lot.code]));

  const totalBudget = hoursNumber(time.total.budget_hours);
  const totalBooked = hoursNumber(time.total.booked_hours);
  const draftRemaining = lots.reduce((sum, lot) => sum + lot.remaining_hours, 0);
  const draftResult = totalBudget - totalBooked - draftRemaining;

  const rows: DetailRow[] = [];
  if (!invalidPeriod) {
    if (!bounded) {
      const grouped = new Map<string, DetailRow>();
      for (const entry of time.entries) {
        const lot = lotLabels.get(entry.lot_code ?? "") ?? entry.lot_code ?? "Non classé";
        const person = entry.person || "Non renseigné";
        const key = `${person}\u0000${lot}`;
        const hours = hoursNumber(entry.hours);
        const value = toNumber(entry.value ?? null);
        const current = grouped.get(key);
        if (current) {
          current.hours += hours;
          current.value = current.value === null || value === null ? current.value ?? value : current.value + value;
          current.count += 1;
          const source = formatSource(entry.source);
          if (!current.source.split(", ").includes(source)) current.source = `${current.source}, ${source}`;
        } else {
          grouped.set(key, {
            key,
            person,
            lot,
            date: "",
            label: "",
            hours,
            value,
            source: formatSource(entry.source),
            count: 1,
          });
        }
      }
      rows.push(...grouped.values());
    } else {
      time.entries.forEach((entry, index) => {
        const day = dateKey(entry.date);
        if (!day) return;
        if (from && day < from) return;
        if (to && day > to) return;
        rows.push({
          key: `${day}-${entry.person}-${entry.lot_code}-${index}`,
          person: entry.person || "Non renseigné",
          lot: lotLabels.get(entry.lot_code ?? "") ?? entry.lot_code ?? "Non classé",
          date: day,
          label: entry.label == null ? "" : String(entry.label),
          hours: hoursNumber(entry.hours),
          value: toNumber(entry.value ?? null),
          source: entry.validated === false ? `${formatSource(entry.source)} · À valider` : formatSource(entry.source),
          count: 1,
        });
      });
    }
  }

  return (
    <div className="project-xproji-workshop" data-workspace-dirty={dirty ? "true" : undefined}
      style={{ display: "grid", gap: 16 }}>
      <section className="card" aria-label="Heures par lot" style={{ padding: 18 }}>
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h3 style={{ margin: 0 }}>Heures par lot</h3>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              {view.source_health?.pointages ? erpSourceLabel(view.source_health.pointages, sourceDay) :
                pointageDay ? `Source XProji — pointages du ${pointageDay}` : "Source XProji"}
            </p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            {dirty && <span className="muted" role="status">Modifications non enregistrées</span>}
            {view.can_edit_hours && (
              <button type="button" className="button primary" disabled={!dirty || saving} onClick={() => void save()}>
                {saving ? "Enregistrement…" : "Enregistrer"}
              </button>
            )}
          </div>
        </header>
        {saveError && (
          <div className="form-error" role="alert" style={{ marginTop: 8 }}>
            <strong>{saveError}</strong>
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <button type="button" className="button secondary" onClick={() => void save()}>Réessayer</button>
              <button type="button" className="button secondary" onClick={() => { resetDraft.current = true; reload(); }}>Recharger la vue et abandonner le brouillon</button>
            </div>
          </div>
        )}
        {notice && <p className="form-notice" role="status">{notice}</p>}
        {!lots.length && <p className="muted" style={{ marginTop: 8 }}>Aucun lot de pointage pour ce projet.</p>}
        {lots.length > 0 && <table className="data-table compact" style={{ marginTop: 8 }}>
          <thead>
            <tr>
              <th>Lot</th>
              <th>Budget</th>
              <th>Pointé</th>
              <th>RAF</th>
              <th>Écart</th>
            </tr>
          </thead>
          <tbody>
            {lots.map((lot, index) => {
              const result = lot.budget_hours - lot.booked_hours - lot.remaining_hours;
              return (
                <tr key={lot.code}>
                  <td>{lot.label}</td>
                  <td>{formatHours(lot.budget_hours)}</td>
                  <td>{formatHours(lot.booked_hours)}</td>
                  <td>
                    {view.can_edit_hours ? (
                      <input className="input" type="number" min="0" step="0.5"
                        aria-label={`RAF ${lot.label}`} value={lot.remaining_hours} disabled={saving}
                        onChange={event => changeLot(index, Number(event.target.value) || 0)} />
                    ) : formatHours(lot.remaining_hours)}
                  </td>
                  <td className={result < 0 ? "negative" : "positive"}>{formatHours(result)}</td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Total</th>
              <td>{formatHours(totalBudget)}</td>
              <td>{formatHours(totalBooked)}</td>
              <td>{formatHours(draftRemaining)}</td>
              <td className={draftResult < 0 ? "negative" : "positive"}>{formatHours(draftResult)}</td>
            </tr>
          </tfoot>
        </table>}
      </section>

      <section className="card" aria-label="Pointage par collaborateur" style={{ padding: 18 }}>
        <h3 style={{ margin: "0 0 8px" }}>Par collaborateur</h3>
        {time.collaborators.length ? (
          <table className="data-table compact">
            <thead>
              <tr><th>Personne</th><th>Heures</th>{showCosts && <th>Valeur</th>}</tr>
            </thead>
            <tbody>
              {time.collaborators.map(person => (
                <tr key={person.person}>
                  <td>{person.person || "Non renseigné"}</td>
                  <td>{formatHours(person.hours)}</td>
                  {showCosts && <td>{formatMoney(person.booked_value ?? null)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">Aucun collaborateur pointé.</p>
        )}
      </section>

      <section className="card" aria-label="Détail des pointages" style={{ padding: 18 }}>
        <header style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-end", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h3 style={{ margin: 0 }}>Détail des pointages</h3>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              Sans période, le détail est regroupé par personne et lot. Indiquez une période pour afficher les écritures brutes.
            </p>
          </div>
          <div className="inline-form" style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
            <label style={{ display: "grid", gap: 4 }}>
              Du
              <input className="input" type="date" aria-label="Pointages du" value={from}
                onChange={event => setFrom(event.target.value)} />
            </label>
            <label style={{ display: "grid", gap: 4 }}>
              Au
              <input className="input" type="date" aria-label="Pointages au" value={to}
                onChange={event => setTo(event.target.value)} />
            </label>
            {(from || to) && (
              <button type="button" className="button secondary"
                onClick={() => { setFrom(""); setTo(""); }}>Toute la période</button>
            )}
          </div>
        </header>
        {invalidPeriod && <p role="alert" style={{ marginTop: 8 }}>La date de fin doit suivre la date de début.</p>}
        {!invalidPeriod && !rows.length && (
          <p className="muted" style={{ marginTop: 8 }}>
            {bounded ? "Aucun pointage sur cette période." : "Aucun pointage enregistré."}
          </p>
        )}
        {!invalidPeriod && rows.length > 0 && (
          <table className="data-table compact" style={{ marginTop: 8 }}>
            <thead>
              <tr>
                {!bounded && <th>Personne</th>}
                {bounded && <th>Date</th>}
                {bounded && <th>Personne</th>}
                <th>Lot</th>
                {bounded && <th>Motif</th>}
                <th>Heures</th>
                {showCosts && <th>Valeur</th>}
                <th>Source</th>
                {!bounded && <th>Écritures</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.key}>
                  {!bounded && <td>{row.person}</td>}
                  {bounded && <td>{row.date || "—"}</td>}
                  {bounded && <td>{row.person}</td>}
                  <td>{row.lot}</td>
                  {bounded && <td>{row.label || "—"}</td>}
                  <td>{formatHours(row.hours)}</td>
                  {showCosts && <td>{formatMoney(row.value)}</td>}
                  <td>{row.source ? <Badge value={row.source} tone="neutral" /> : "—"}</td>
                  {!bounded && <td>{row.count}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      {view.can_edit_hours && <section className="card" aria-label="Saisie manuelle des heures">
        <h3>Saisie manuelle</h3><ManualTimeEntry projectId={projectId} onSaved={() => { reload(); onSaved?.(); }}/>
      </section>}
    </div>
  );
}
