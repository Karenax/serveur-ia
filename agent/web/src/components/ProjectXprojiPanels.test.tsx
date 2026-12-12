import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { request } from "../lib/http";
import { HttpError } from "../lib/httpError";
import {
  XprojiDataTable,
  XprojiFinancePanel,
  XprojiSalesPanel,
  type XprojiDataRow,
} from "./ProjectXprojiPanels";

vi.mock("../lib/http", () => ({ request: vi.fn() }));

const views = {
  source_dates: {
    ventes: "2026-12-04",
    affaire: "2026-12-05",
    budget: "2026-12-05",
    offre: "2026-12-03",
  },
  sales: {
    sales_price: "120000.00",
    ordered_amount: "50000.00",
    delivered_amount: "35000.00",
    invoiced_amount: "30000.00",
    credited_amount: "500.00",
    net_invoiced_amount: "29500.00",
    remaining_to_deliver: "15000.00",
    delivery_rate: "70.0",
    invoicing_rate: "59.0",
    status_totals: [
      {
        status: "Facturée",
        line_count: 2,
        ordered_amount: "50000.00",
        delivered_amount: "35000.00",
        invoiced_amount: "30000.00",
      },
    ],
    sales_lines: [
      {
        customer: "Client A",
        status: "Facturée",
        order_number: "C-1",
        designation: "Prestation",
        ordered_amount: "30000.00",
        delivered_amount: "30000.00",
        invoiced_amount: "30000.00",
        credited_amount: "0",
        payload: { "Date commande": "2026-01-05", Devise: "EUR" },
      },
      {
        customer: "Client B",
        status: "Livrée",
        order_number: "C-2",
        designation: "Étude",
        ordered_amount: "20000.00",
        delivered_amount: "5000.00",
        invoiced_amount: "0",
        credited_amount: "500",
        payload: { "Date commande": "2026-02-01", Devise: "EUR" },
      },
    ],
  },
  financial: {
    sales_price: "120000.00",
    purchase_budget: "40000.00",
    purchase_actual: "25000.00",
    purchase_remaining: "10000.00",
    purchase_cost: "35000.00",
    purchase_result: "5000.00",
    hours_budget: "500.0",
    hours_booked: "300.0",
    hours_remaining: "150.0",
    hours_result: "50.0",
    hours_cost: "45000.00",
    projected_total_cost: "80000.00",
    final_margin: "40000.00",
    final_margin_rate: "33.3",
  },
  details: {
    affaire: [{ "Intitulé affaire": "Projet test", "Bilan affaire": "12000.00" }],
    affaire_detail: [{ "Numéro pièce": "FA-001", Montant: "1200.50" }],
    affaire_a_terminaison: [],
    budget: [{ "Code lot": "L1", "Montant revient": "1000.00" }],
    offre: [{ "Numéro offre": "OFF-9" }],
  },
};

function mockViews(value: unknown = views) {
  vi.mocked(request).mockImplementation((async () => value) as unknown as typeof request);
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.mocked(request).mockReset();
});

describe("XprojiSalesPanel", () => {
  it("charge la vue du projet et présente les totaux, les états et les lignes", async () => {
    mockViews();
    render(<XprojiSalesPanel projectId="projet 1" />);

    expect(await screen.findByText("Situation des ventes")).toBeTruthy();
    expect(vi.mocked(request)).toHaveBeenCalledWith(
      "/api/v1/projects/projet%201/xproji-views",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(screen.getByText(/Source XProji · 04\/12\/2026/)).toBeTruthy();

    const ordered = screen.getByRole("article", { name: "Commandé" });
    expect(within(ordered).getByText(/50\s*000/)).toBeTruthy();
    expect(within(ordered).getByText("2 lignes de vente")).toBeTruthy();
    const delivered = screen.getByRole("article", { name: "Livré" });
    expect(within(delivered).getByText(/70\s*%\s*du commandé/)).toBeTruthy();

    const statuses = screen.getByRole("region", { name: "Répartition des lignes de vente" });
    expect(within(statuses).getByText("Facturée")).toBeTruthy();
    expect(within(statuses).getByText("2")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Rechercher dans Détail des ventes XProji"), {
      target: { value: "Client B" },
    });
    expect(screen.getByText("Étude")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Prestation")).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: "Détail de la ligne 1" }));
    expect(screen.getAllByText("Date commande").length).toBeGreaterThan(0);
    expect(screen.getByText("2026-02-01")).toBeTruthy();
  });

  it("affiche un état vide quand les ventes ne sont pas disponibles", async () => {
    mockViews({ ...views, sales: null });
    render(<XprojiSalesPanel projectId="p1" />);
    expect(await screen.findByText("Ventes XProji indisponibles")).toBeTruthy();
  });
});

describe("XprojiFinancePanel", () => {
  it("présente le résultat, les situations achats et heures puis les tables de détail", async () => {
    mockViews();
    render(<XprojiFinancePanel projectId="p1" />);

    expect(await screen.findByText("Résultat à terminaison")).toBeTruthy();
    expect(screen.getByText(/Affaire : 05\/12\/2026/)).toBeTruthy();
    expect(screen.getByText(/Budget : 05\/12\/2026/)).toBeTruthy();
    expect(screen.getByText(/Offres : 03\/12\/2026/)).toBeTruthy();

    expect(screen.getByRole("article", { name: "Marge finale prévisionnelle" })).toBeTruthy();
    expect(screen.getByText(/33,3\s*%\s*du prix de vente/)).toBeTruthy();

    expect(screen.getByText("Budget achats")).toBeTruthy();
    expect(screen.getByText("Achats réalisés")).toBeTruthy();
    expect(screen.getByText("Budget heures")).toBeTruthy();
    expect(screen.getByText("Heures pointées")).toBeTruthy();

    const pieces = screen.getByRole("region", { name: "Pièces XProji" });
    expect(within(pieces).getByText("FA-001")).toBeTruthy();
    expect(screen.getByText("OFF-9")).toBeTruthy();
    expect(screen.getByText("L1")).toBeTruthy();
  });

  it("signale l’absence de situation financière sans bloquer les détails", async () => {
    mockViews({ ...views, financial: null });
    render(<XprojiFinancePanel projectId="p1" />);
    expect(await screen.findByText("Situation financière XProji indisponible")).toBeTruthy();
  });

  it("respecte un accès restreint aux coûts du projet", async () => {
    mockViews({
      ...views,
      can_view_costs: false,
      sales: null,
      financial: null,
      details: {},
    });
    render(<XprojiFinancePanel projectId="p1" />);
    expect(await screen.findByText("Situation financière réservée")).toBeTruthy();
  });

  it("traduit un refus d’accès et propose de réessayer", async () => {
    vi.mocked(request).mockImplementation((async () => {
      throw new HttpError(403, "Forbidden");
    }) as unknown as typeof request);
    render(<XprojiFinancePanel projectId="p1" />);
    expect(await screen.findByText("Accès refusé à ce projet.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Réessayer" })).toBeTruthy();
  });
});

describe("XprojiDataTable", () => {
  it("recherche, trie, choisit les colonnes, détaille et pagine par 50", () => {
    const rows: XprojiDataRow[] = Array.from({ length: 51 }, (_, index) => ({
      Client: `Client ${index + 1}`,
      Montant: index + 1,
    }));
    render(<XprojiDataTable label="Achats test" rows={rows} defaultColumns={["Client"]} />);

    expect(screen.getByText("51 / 51 lignes")).toBeTruthy();
    expect(screen.queryByText("Client 51")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Suivant" }));
    expect(screen.getByText("Client 51")).toBeTruthy();
    expect(screen.getByText("51–51 sur 51")).toBeTruthy();

    fireEvent.click(screen.getByLabelText("Montant"));
    fireEvent.click(screen.getByRole("button", { name: /^Montant/ }));
    expect(screen.getAllByText("Montant").length).toBeGreaterThan(0);

    fireEvent.change(screen.getByLabelText("Rechercher dans Achats test"), {
      target: { value: "Client 51" },
    });
    expect(screen.getByText("1 / 51 lignes")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Détail de la ligne 1" }));
    expect(screen.getAllByText("Client").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Client 51").length).toBeGreaterThan(1);
  });

  it("ne charge rien tant que la vue n’est pas active", () => {
    render(<XprojiSalesPanel projectId="p1" active={false} />);
    expect(vi.mocked(request)).not.toHaveBeenCalled();
  });
});
