import { Fragment, useEffect, useMemo, useState } from "react";
import { request } from "../lib/http";
import { HttpError } from "../lib/httpError";
import type { ErpSourceHealth } from "../lib/api";
import { erpSourceLabel } from "../lib/erpSource";
import { Badge, EmptyState, ErrorState, LoadingState } from "./Ui";

type XprojiDecimal = string | number | null;
export type XprojiDataRow = Record<string, string | number | null>;

type SalesLine = {
  customer?: string | null;
  status?: string | null;
  order_number?: string | null;
  designation?: string | null;
  ordered_amount?: XprojiDecimal;
  delivered_amount?: XprojiDecimal;
  invoiced_amount?: XprojiDecimal;
  credited_amount?: XprojiDecimal;
  payload?: Record<string, unknown> | null;
};

type SalesStatusTotal = {
  status?: string | null;
  line_count?: number | null;
  ordered_amount?: XprojiDecimal;
  delivered_amount?: XprojiDecimal;
  invoiced_amount?: XprojiDecimal;
};

type ProjectSales = {
  sales_price?: XprojiDecimal;
  ordered_amount?: XprojiDecimal;
  delivered_amount?: XprojiDecimal;
  invoiced_amount?: XprojiDecimal;
  credited_amount?: XprojiDecimal;
  net_invoiced_amount?: XprojiDecimal;
  remaining_to_deliver?: XprojiDecimal;
  delivery_rate?: XprojiDecimal;
  invoicing_rate?: XprojiDecimal;
  status_totals?: SalesStatusTotal[] | null;
  sales_lines?: SalesLine[] | null;
};

type ProjectFinancial = {
  sales_price?: XprojiDecimal;
  purchase_budget?: XprojiDecimal;
  purchase_actual?: XprojiDecimal;
  purchase_remaining?: XprojiDecimal;
  purchase_cost?: XprojiDecimal;
  purchase_result?: XprojiDecimal;
  hours_budget?: XprojiDecimal;
  hours_booked?: XprojiDecimal;
  hours_remaining?: XprojiDecimal;
  hours_result?: XprojiDecimal;
  hours_cost?: XprojiDecimal;
  projected_total_cost?: XprojiDecimal;
  final_margin?: XprojiDecimal;
  final_margin_rate?: XprojiDecimal;
};

type XprojiViews = {
  source_dates?: Record<string, string> | null;
  source_health?: Record<string, ErpSourceHealth>;
  sales?: ProjectSales | null;
  financial?: ProjectFinancial | null;
  details?: Record<string, unknown> | null;
  can_view_costs?: boolean;
};

const BASE_STREAMS: { key: string; label: string }[] = [
  { key: "achats", label: "Achats" },
  { key: "pointages", label: "Pointages" },
  { key: "affaire", label: "Affaire" },
  { key: "affaire_detail", label: "Pièces" },
  { key: "affaire_a_terminaison", label: "Terminaison" },
  { key: "budget", label: "Budget" },
  { key: "offre", label: "Offres" },
  { key: "ventes", label: "Ventes" },
];

const FINANCE_STREAMS = ["affaire", "budget", "offre"];
const SALES_COLUMNS = ["Client", "État", "Commande", "Désignation", "Commandé", "Livré", "Facturé", "Avoir"];
const SALES_DEFAULT_COLUMNS = ["Client", "État", "Commande", "Désignation", "Commandé", "Livré", "Facturé"];

const moneyFormat = new Intl.NumberFormat("fr-FR", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});
const amountFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
const hoursFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const percentFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });

function numberValue(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string") return null;
  const cleaned = value.trim().replace(/[\s\u00a0\u202f]/g, "").replace(",", ".");
  if (!cleaned || !/^[-+]?\d+(?:\.\d+)?$/.test(cleaned)) return null;
  const parsed = Number(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

function money(value: unknown) {
  const parsed = numberValue(value);
  return parsed === null ? "—" : moneyFormat.format(parsed);
}

function hours(value: unknown) {
  const parsed = numberValue(value);
  return parsed === null ? "—" : `${hoursFormat.format(parsed)} h`;
}

function percent(value: unknown) {
  const parsed = numberValue(value);
  return parsed === null ? "—" : `${percentFormat.format(parsed)} %`;
}

function salesRate(value: unknown) {
  const parsed = numberValue(value);
  return parsed === null ? "Taux non calculable" : `${percent(parsed)} du commandé`;
}

function scalarCell(value: unknown): string | number | null {
  if (value === null || value === undefined || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string") return value.trim() || null;
  if (typeof value === "boolean") return value ? "Oui" : "Non";
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function normalizeRecord(record: Record<string, unknown>): XprojiDataRow {
  return Object.fromEntries(
    Object.entries(record).map(([key, value]) => [key, scalarCell(value)]),
  );
}

function detailRows(value: unknown): XprojiDataRow[] {
  if (Array.isArray(value)) {
    return value.map((item) =>
      item && typeof item === "object" && !Array.isArray(item)
        ? normalizeRecord(item as Record<string, unknown>)
        : { Valeur: scalarCell(item) },
    );
  }
  if (value && typeof value === "object") {
    return [normalizeRecord(value as Record<string, unknown>)];
  }
  return [];
}

function sourceDay(value: string | null | undefined) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "");
  return match ? `${match[3]}/${match[2]}/${match[1]}` : null;
}

function streamDate(dates: Record<string, string> | null | undefined, key: string) {
  return sourceDay(dates?.[key]);
}

function loadMessage(cause: unknown) {
  if (cause instanceof HttpError) {
    if (cause.status === 401) return "Session expirée : reconnectez-vous pour consulter les données XProji.";
    if (cause.status === 403) return "Accès refusé à ce projet.";
    if (cause.status === 404) return "Projet introuvable.";
  }
  return cause instanceof Error ? cause.message : String(cause);
}

function useXprojiViews(projectId: string, active: boolean) {
  const [state, setState] = useState<{ projectId: string; views: XprojiViews } | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    request<XprojiViews>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/xproji-views`,
      { signal: controller.signal },
    )
      .then((views) => {
        if (!controller.signal.aborted) setState({ projectId, views });
      })
      .catch((cause) => {
        if (!controller.signal.aborted) setError(loadMessage(cause));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [active, projectId, tick]);

  return {
    views: state?.projectId === projectId ? state.views : null,
    error,
    loading,
    reload: () => setTick((value) => value + 1),
  };
}

function readStoredColumns(key: string, allowed: string[]): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(key) ?? "null");
    if (Array.isArray(stored)) {
      return stored.filter(
        (item): item is string => typeof item === "string" && allowed.includes(item),
      );
    }
  } catch {
    /* Préférence de session indisponible. */
  }
  return [];
}

function normalizeText(value: string) {
  return value
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLocaleLowerCase("fr");
}

function cellText(value: string | number | null | undefined) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return amountFormat.format(value);
  return value.trim() || "—";
}

function numericSort(value: string | number | null): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value !== "string") return null;
  const cleaned = value.trim().replace(/[\s\u00a0\u202f]/g, "").replace(",", ".");
  if (!/^[-+]?\d+(?:\.\d+)?$/.test(cleaned)) return null;
  return Number(cleaned);
}

export function XprojiDataTable({
  label,
  rows,
  columns,
  defaultColumns,
}: {
  label: string;
  rows: XprojiDataRow[];
  columns?: string[];
  defaultColumns?: string[];
}) {
  const derived = useMemo(() => {
    const seen: string[] = [];
    rows.forEach((row) => {
      Object.keys(row).forEach((key) => {
        if (!seen.includes(key)) seen.push(key);
      });
    });
    return seen;
  }, [rows]);
  const available = columns?.length ? columns : derived;
  const defaults = useMemo(() => {
    const wanted = defaultColumns?.length ? defaultColumns : available;
    const filtered = wanted.filter((key) => available.includes(key));
    return filtered.length ? filtered : available;
  }, [available, defaultColumns]);
  const signature = `${label}\u0000${available.join("\u0000")}`;
  const storageKey = `kiara.xproji.columns.${label}`;
  const [selected, setSelected] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<{ key: string; descending: boolean } | null>(null);
  const [page, setPage] = useState(0);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [tableSignature, setTableSignature] = useState(signature);

  // signature résume le libellé et les colonnes réellement disponibles.
  // La remise à zéro est faite pendant le rendu : une remise à zéro différée
  // pouvait effacer une recherche saisie juste après l'affichage du tableau.
  if (tableSignature !== signature) {
    setTableSignature(signature);
    setQuery("");
    setSort(null);
    setPage(0);
    setExpanded(null);
  }

  useEffect(() => {
    setSelected(readStoredColumns(storageKey, available));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  useEffect(() => {
    if (!selected.length) return;
    try {
      localStorage.setItem(storageKey, JSON.stringify(selected));
    } catch {
      /* Préférence de session indisponible. */
    }
  }, [selected, storageKey]);

  const chosen = selected.filter((key) => available.includes(key));
  const displayedKeys = chosen.length ? chosen : defaults;
  const shown = available.filter((key) => displayedKeys.includes(key));

  const filtered = useMemo(() => {
    const search = normalizeText(query.trim());
    const result = rows.filter(
      (row) =>
        !search ||
        available.some((key) => normalizeText(String(row[key] ?? "")).includes(search)),
    );
    if (sort) {
      const key = sort.key;
      result.sort((left, right) => {
        const a = left[key];
        const b = right[key];
        const leftNumber = numericSort(a);
        const rightNumber = numericSort(b);
        const delta =
          leftNumber !== null && rightNumber !== null
            ? leftNumber - rightNumber
            : String(a ?? "").localeCompare(String(b ?? ""), "fr", { numeric: true });
        return delta * (sort.descending ? -1 : 1);
      });
    }
    return result;
  }, [available, query, rows, sort]);

  const lastPage = Math.max(0, Math.ceil(filtered.length / 50) - 1);
  const currentPage = Math.min(page, lastPage);
  const offset = currentPage * 50;

  function toggleColumn(key: string, checked: boolean) {
    setSelected((current) => {
      const base = current.length ? current : defaults;
      const next = checked ? [...base, key] : base.filter((item) => item !== key);
      return next.length ? next : base;
    });
  }

  return (
    <div>
      <div className="inline-form" style={{ marginBottom: 10 }}>
        <input
          className="input"
          type="search"
          aria-label={`Rechercher dans ${label}`}
          placeholder="Rechercher une ligne…"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setPage(0);
          }}
        />
        <span className="workspace-muted" role="status">
          {filtered.length} / {rows.length} lignes
        </span>
        <details
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary")?.focus();
            }
          }}
        >
          <summary className="button secondary sm">Colonnes</summary>
          <div style={{ display: "grid", gap: 6, marginTop: 8 }}>
            {available.map((key) => (
              <label key={key} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <input
                  type="checkbox"
                  checked={shown.includes(key)}
                  disabled={shown.length === 1 && shown[0] === key}
                  onChange={(event) => toggleColumn(key, event.target.checked)}
                />
                {key}
              </label>
            ))}
            <button
              type="button"
              className="button secondary sm"
              onClick={() => setSelected(defaults)}
            >
              Réinitialiser
            </button>
          </div>
        </details>
      </div>
      {!filtered.length ? (
        <p className="workspace-muted">
          {rows.length ? "Aucune ligne pour cette recherche." : "Aucune ligne à afficher."}
        </p>
      ) : (
        <div className="data-table-wrap" role="region" aria-label={label} tabIndex={0}>
          <table
            className="data-table compact"
            style={{ minWidth: Math.max(520, shown.length * 110) }}
          >
            <caption className="workspace-sr-only">{label}</caption>
            <thead>
              <tr>
                {shown.map((key) => (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={
                      sort?.key === key
                        ? sort.descending
                          ? "descending"
                          : "ascending"
                        : "none"
                    }
                  >
                    <button
                      type="button"
                      className="button secondary sm"
                      onClick={() =>
                        setSort({
                          key,
                          descending: sort?.key === key && !sort.descending,
                        })
                      }
                    >
                      {key}
                      {sort?.key === key ? (sort.descending ? " ↓" : " ↑") : ""}
                    </button>
                  </th>
                ))}
                <th scope="col">Détail</th>
              </tr>
            </thead>
            <tbody>
              {filtered.slice(offset, offset + 50).map((row, index) => {
                const rowIndex = offset + index;
                return (
                  <Fragment key={rowIndex}>
                    <tr>
                      {shown.map((key) => (
                        <td key={key}>{cellText(row[key])}</td>
                      ))}
                      <td>
                        <button
                          type="button"
                          className="button secondary sm"
                          aria-expanded={expanded === rowIndex}
                          aria-label={`Détail de la ligne ${rowIndex + 1}`}
                          onClick={() => setExpanded(expanded === rowIndex ? null : rowIndex)}
                        >
                          {expanded === rowIndex ? "Fermer" : "Voir"}
                        </button>
                      </td>
                    </tr>
                    {expanded === rowIndex && (
                      <tr>
                        <td colSpan={shown.length + 1}>
                          <dl style={{ display: "grid", gap: 4, margin: 0 }}>
                            {available.map((key) => (
                              <div key={key} style={{ display: "flex", gap: 10 }}>
                                <dt style={{ fontWeight: 600, minWidth: 140 }}>{key}</dt>
                                <dd style={{ margin: 0 }}>{cellText(row[key])}</dd>
                              </div>
                            ))}
                          </dl>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {filtered.length > 50 && (
        <nav className="workspace-pagination" aria-label={`Pages ${label}`}>
          <span>
            {offset + 1}–{Math.min(offset + 50, filtered.length)} sur {filtered.length}
          </span>
          <button
            type="button"
            className="button secondary sm"
            disabled={currentPage === 0}
            onClick={() => setPage(currentPage - 1)}
          >
            Précédent
          </button>
          <button
            type="button"
            className="button secondary sm"
            disabled={currentPage === lastPage}
            onClick={() => setPage(currentPage + 1)}
          >
            Suivant
          </button>
        </nav>
      )}
    </div>
  );
}

function Measure({
  label,
  value,
  detail,
  tone,
}: {
  label: string;
  value: string;
  detail?: string;
  tone?: "coral" | "green" | "amber" | "violet";
}) {
  return (
    <article className={`kpi-card${tone ? ` ${tone}` : ""}`} aria-label={label}>
      <div>
        <span>{label}</span>
        <strong>{value}</strong>
        {detail && <small>{detail}</small>}
      </div>
    </article>
  );
}

function salesRows(sales: ProjectSales): XprojiDataRow[] {
  return (sales.sales_lines ?? []).map((line) => {
    const row: XprojiDataRow = {};
    if (line.payload && typeof line.payload === "object") {
      Object.entries(line.payload).forEach(([key, value]) => {
        row[key] = scalarCell(value);
      });
    }
    row.Client = scalarCell(line.customer);
    row["État"] = scalarCell(line.status);
    row.Commande = scalarCell(line.order_number);
    row["Désignation"] = scalarCell(line.designation);
    row["Commandé"] = numberValue(line.ordered_amount);
    row["Livré"] = numberValue(line.delivered_amount);
    row["Facturé"] = numberValue(line.invoiced_amount);
    row.Avoir = numberValue(line.credited_amount);
    return row;
  });
}

function salesColumns(sales: ProjectSales): string[] {
  const payloadKeys = (sales.sales_lines ?? []).flatMap((line) =>
    line.payload && typeof line.payload === "object" ? Object.keys(line.payload) : [],
  );
  const uniquePayloadKeys = [...new Set(payloadKeys)];
  return [...SALES_COLUMNS, ...uniquePayloadKeys.filter((key) => !SALES_COLUMNS.includes(key))];
}

export function XprojiSalesPanel({
  projectId,
  active = true,
}: {
  projectId: string;
  active?: boolean;
}) {
  const { views, error, loading, reload } = useXprojiViews(projectId, active);
  if (!active) return null;
  if (loading && !views) return <LoadingState label="Chargement des ventes XProji" />;
  if (error && !views) return <ErrorState message={error} retry={reload} />;
  const sales = views?.sales;
  if (views?.can_view_costs === false) {
    return (
      <EmptyState
        title="Ventes XProji réservées"
        detail="Votre profil ne donne pas accès aux montants de ce projet."
      />
    );
  }
  if (!sales) {
    return (
      <EmptyState
        title="Ventes XProji indisponibles"
        detail="Aucun export de ventes n’a encore été récupéré pour ce projet."
      />
    );
  }
  const day = streamDate(views?.source_dates, "ventes");
  const rows = salesRows(sales);
  const columns = salesColumns(sales);
  const statusTotals = sales.status_totals ?? [];

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <section className="panel" aria-label="Situation des ventes">
        <div className="panel-head">
          <div>
            <h2>Situation des ventes</h2>
          </div>
          <span className="workspace-muted">
            {views?.source_health?.ventes ? erpSourceLabel(views.source_health.ventes, sourceDay) :
              day ? `Source XProji · ${day}` : "Source XProji"}
          </span>
        </div>
        <div className="kpi-grid">
          <Measure label="Prix de vente TDAO" value={money(sales.sales_price)} />
          <Measure
            label="Commandé"
            value={money(sales.ordered_amount)}
            detail={`${rows.length} ligne${rows.length > 1 ? "s" : ""} de vente`}
          />
          <Measure
            label="Livré"
            value={money(sales.delivered_amount)}
            detail={salesRate(sales.delivery_rate)}
          />
          <Measure
            label="Facturé net"
            value={money(sales.net_invoiced_amount)}
            detail={salesRate(sales.invoicing_rate)}
          />
          <Measure
            label="Avoirs"
            value={money(sales.credited_amount)}
            detail="Déduits du montant facturé"
          />
          <Measure
            label="Reste à livrer"
            value={money(sales.remaining_to_deliver)}
            detail="Commandé − livré"
          />
        </div>
      </section>

      <section className="panel" aria-label="Répartition des lignes de vente">
        <div className="panel-head">
          <div>
            <span className="eyebrow">SYNTHÈSE PAR ÉTAT</span>
            <h2>Répartition des lignes de vente</h2>
          </div>
        </div>
        {!statusTotals.length ? (
          <p className="workspace-muted">Aucun état de vente disponible pour ce projet.</p>
        ) : (
          <div className="data-table-wrap">
            <table className="data-table project-summary">
              <thead>
                <tr>
                  <th scope="col">État</th>
                  <th scope="col">Lignes</th>
                  <th scope="col">Commandé</th>
                  <th scope="col">Livré</th>
                  <th scope="col">Facturé</th>
                </tr>
              </thead>
              <tbody>
                {statusTotals.map((item, index) => (
                  <tr key={`${item.status ?? "sans-etat"}-${index}`}>
                    <td>
                      {item.status ? <Badge value={item.status} /> : "—"}
                    </td>
                    <td>{item.line_count ?? "—"}</td>
                    <td>{money(item.ordered_amount)}</td>
                    <td>{money(item.delivered_amount)}</td>
                    <td>{money(item.invoiced_amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel" aria-label="Détail des lignes de vente">
        <div className="panel-head">
          <div>
            <h2>Détail des lignes de vente</h2>
          </div>
          <span className="workspace-muted">
            {rows.length} {rows.length > 1 ? "lignes" : "ligne"}
          </span>
        </div>
        <XprojiDataTable
          label="Détail des ventes XProji"
          rows={rows}
          columns={columns}
          defaultColumns={SALES_DEFAULT_COLUMNS}
        />
      </section>
    </div>
  );
}

function MeasureTable({
  label,
  rows,
}: {
  label: string;
  rows: { label: string; value: string }[];
}) {
  return (
    <table className="data-table project-summary">
      <caption className="workspace-sr-only">{label}</caption>
      <tbody>
        {rows.map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td>{row.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function financeDetailSections(details: Record<string, unknown> | null | undefined) {
  return [
    { key: "affaire", label: "Affaire" },
    { key: "affaire_detail", label: "Pièces" },
    { key: "affaire_a_terminaison", label: "Terminaison" },
    { key: "budget", label: "Budget" },
    { key: "offre", label: "Offres" },
  ].map((section) => ({ ...section, rows: detailRows(details?.[section.key]) }));
}

export function XprojiFinancePanel({
  projectId,
  active = true,
}: {
  projectId: string;
  active?: boolean;
}) {
  const { views, error, loading, reload } = useXprojiViews(projectId, active);
  if (!active) return null;
  if (loading && !views) return <LoadingState label="Chargement de la situation financière XProji" />;
  if (error && !views) return <ErrorState message={error} retry={reload} />;
  const financial = views?.financial;
  if (views?.can_view_costs === false) {
    return (
      <EmptyState
        title="Situation financière réservée"
        detail="Votre profil ne donne pas accès aux coûts de ce projet."
      />
    );
  }
  if (!financial) {
    return (
      <EmptyState
        title="Situation financière XProji indisponible"
        detail="Aucun export financier n’a encore été récupéré pour ce projet."
      />
    );
  }
  const dates = views?.source_dates;
  const margin = numberValue(financial.final_margin);
  const marginRate = numberValue(financial.final_margin_rate);
  const financeDates = FINANCE_STREAMS.map((key) => {
    const stream = BASE_STREAMS.find((item) => item.key === key);
    const value = dates?.[key];
    const health = views?.source_health?.[key];
    if (stream && health && (key === "achats" || key === "pointages" || value)) {
      return `${stream.label} : ${erpSourceLabel(health, sourceDay)}`;
    }
    return stream && value ? `${stream.label} : ${sourceDay(value)}` : null;
  }).filter((item): item is string => Boolean(item));
  const sections = financeDetailSections(views?.details);

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <section className="panel" aria-label="Résultat financier XProji">
        <div className="panel-head">
          <div>
            <h2>Résultat à terminaison</h2>
          </div>
          <span className="workspace-muted">
            {views?.source_health ? financeDates.join(" · ") :
              financeDates.length ? `Source XProji · ${financeDates.join(" · ")}` : "Source XProji"}
          </span>
        </div>
        <div className="kpi-grid" style={{ marginBottom: 0 }}>
          <Measure label="Prix de vente" value={money(financial.sales_price)} />
          <Measure
            label="Coût final prévisionnel"
            value={money(financial.projected_total_cost)}
            detail="Achats et heures à terminaison"
          />
          <Measure
            label="Marge finale prévisionnelle"
            value={money(financial.final_margin)}
            detail={marginRate === null ? "Marge non calculable avec les données disponibles" : `${percent(marginRate)} du prix de vente`}
            tone={margin === null ? undefined : margin < 0 ? "coral" : "green"}
          />
        </div>
      </section>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 16 }}>
        <section className="panel" aria-label="Situation des achats">
          <div className="panel-head">
            <div>
              <span className="eyebrow">SITUATION</span>
              <h2>Achats</h2>
            </div>
          </div>
          <MeasureTable
            label="Situation des achats"
            rows={[
              { label: "Budget achats", value: money(financial.purchase_budget) },
              { label: "Achats réalisés", value: money(financial.purchase_actual) },
              { label: "Reste à faire", value: money(financial.purchase_remaining) },
              { label: "Coût achats à terminaison", value: money(financial.purchase_cost) },
              { label: "Résultat achats", value: money(financial.purchase_result) },
            ]}
          />
        </section>
        <section className="panel" aria-label="Situation des heures">
          <div className="panel-head">
            <div>
              <span className="eyebrow">SITUATION</span>
              <h2>Heures</h2>
            </div>
          </div>
          <MeasureTable
            label="Situation des heures"
            rows={[
              { label: "Budget heures", value: hours(financial.hours_budget) },
              { label: "Heures pointées", value: hours(financial.hours_booked) },
              { label: "Reste à faire", value: hours(financial.hours_remaining) },
              { label: "Résultat heures", value: hours(financial.hours_result) },
              { label: "Coût des heures", value: money(financial.hours_cost) },
            ]}
          />
        </section>
      </div>

      {sections.map((section) => (
        <section className="panel" key={section.key} aria-label={`Détail ${section.label}`}>
          <div className="panel-head">
            <div>
              <h2>{section.label}</h2>
            </div>
            <span className="workspace-muted">
              {section.rows.length} {section.rows.length > 1 ? "lignes" : "ligne"}
            </span>
          </div>
          <XprojiDataTable
            label={`${section.label} XProji`}
            rows={section.rows}
          />
        </section>
      ))}
    </div>
  );
}
