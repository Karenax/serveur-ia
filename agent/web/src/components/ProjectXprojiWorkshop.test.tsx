import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { request } from "../lib/http";
import { XprojiPurchases, XprojiTime, type XprojiView } from "./ProjectXprojiWorkshop";

vi.mock("../lib/http", () => ({ request: vi.fn() }));

function view(overrides: Partial<XprojiView> = {}): XprojiView {
  return {
    revision: 3,
    can_view_costs: true,
    can_edit_hours: true,
    source_dates: { achats: "2026-12-04", pointages: "2026-12-04" },
    purchases: {
      purchase_budget: 1000,
      purchase_actual: 400,
      purchase_remaining: 100,
      purchase_cost: 500,
      purchase_result: 500,
      supplier_totals: [{ supplier: "Atelier", actual_amount: 400 }],
      purchase_lines: [
        { supplier: "Atelier", status: "Commandé", amount: 400, payload: { Désignation: "Tôle" } },
      ],
      remaining_lines: [
        { id: "r1", supplier: "Atelier", label: "Peinture", remaining_amount: 100, note: "" },
      ],
    },
    financial: { sales_price: 2000, final_margin: 800, final_margin_rate: 40 },
    time: {
      lots: [
        { code: "3d", label: "3D", budget_hours: 10, booked_hours: 4, remaining_hours: 2, result_hours: 4, booked_value: 200 },
      ],
      collaborators: [{ person: "Alice", hours: 4, booked_value: 200 }],
      entries: [
        { person: "Alice", label: "Étude", date: "2026-12-01", hours: 1.5, lot_code: "3d", value: 75, source: "xproji" },
        { person: "Alice", label: "Étude", date: "2026-12-02", hours: 2.5, lot_code: "3d", value: 125, source: "sage" },
        { person: "Bob", label: "Saisie", date: "2026-12-10", hours: 1, lot_code: "3d", value: 50, source: "manuel" },
      ],
      total: { budget_hours: 10, booked_hours: 4, remaining_hours: 2, result_hours: 4, booked_value: 200 },
    },
    ...overrides,
  };
}

function mockView(value: XprojiView) {
  vi.mocked(request).mockImplementation((async (url: string) =>
    url.includes("/xproji-views") && !url.includes("-remaining")
      ? value
      : value) as unknown as typeof request);
}

afterEach(() => {
  cleanup();
  vi.mocked(request).mockReset();
});

it("masque le bloc achats sans droit sur les coûts", async () => {
  mockView(view({ can_view_costs: false }));
  const { container } = render(<XprojiPurchases projectId="p1" />);
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(container.querySelector(".project-xproji-workshop")).toBeNull();
});

it("affiche la situation, les fournisseurs et le détail des achats", async () => {
  mockView(view());
  render(<XprojiPurchases projectId="p1" />);
  expect(await screen.findByText("Situation des achats")).toBeTruthy();
  expect(screen.getByText("Achats par fournisseur")).toBeTruthy();
  expect(screen.getByRole("table", { name: "Détail des achats" })).toBeTruthy();
  expect(within(screen.getByRole("region", { name: "Achats par fournisseur" })).getByText("Atelier")).toBeTruthy();
  expect(screen.getByText("Source XProji — achats du 04/12/2026")).toBeTruthy();
});

it("distingue deux lignes d’achat de même fournisseur, montant et commande", async () => {
  const base = view();
  mockView(view({
    purchases: {
      ...base.purchases!,
      purchase_lines: [
        {
          supplier: "Atelier",
          status: "Commandé",
          amount: 400,
          payload: { "Numéro commande": "CMD-42", "Ligne commande": "2000", Désignation: "Tôle" },
        },
        {
          supplier: "Atelier",
          status: "Livré",
          amount: 400,
          payload: { "Numéro commande": "CMD-42", "Ligne commande": "3000", Désignation: "Tôle" },
        },
      ],
    },
  }));
  render(<XprojiPurchases projectId="p1" />);
  const detail = await screen.findByRole("table", { name: "Détail des achats" });
  const headers = within(detail).getAllByRole("columnheader").map(header => header.textContent);
  expect(headers.slice(0, 5)).toEqual(["Fournisseur", "Numéro commande", "Ligne commande", "État", "Montant"]);
  expect(within(detail).getAllByRole("row")).toHaveLength(3);
  expect(within(detail).getByText("2000")).toBeTruthy();
  expect(within(detail).getByText("3000")).toBeTruthy();
  expect(within(detail).getByText("Commandé")).toBeTruthy();
  expect(within(detail).getByText("Livré")).toBeTruthy();
});

it("conserve le brouillon RAF en erreur et envoie la révision", async () => {
  mockView(view());
  const put = vi.mocked(request).mockImplementation((async (url: string, init?: RequestInit) => {
    if (url.endsWith("/purchase-remaining")) throw new Error("La vue a changé");
    expect(init?.method ?? "GET").toBe("GET");
    return view();
  }) as unknown as typeof request);
  render(<XprojiPurchases projectId="p1" />);
  const input = await screen.findByLabelText("RAF de la ligne 1 en euros");
  fireEvent.change(input, { target: { value: "250" } });
  expect(screen.getByText("Modifications non enregistrées")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  expect((await screen.findByRole("alert")).textContent).toContain("La vue a changé");
  expect((screen.getByLabelText("RAF de la ligne 1 en euros") as HTMLInputElement).value).toBe("250");
  const call = put.mock.calls.find(([url]) => url.endsWith("/purchase-remaining"));
  expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
    revision: 3,
    lines: [{ id: "r1", supplier: "Atelier", remaining_amount: 250 }],
  });
});

it("regroupe le détail par personne et lot, puis affiche le brut sur une période", async () => {
  mockView(view());
  render(<XprojiTime projectId="p1" />);
  expect(await screen.findByText("Heures par lot")).toBeTruthy();
  const detail = screen.getByRole("region", { name: "Détail des pointages" });
  expect(detail.textContent).toContain("Alice");
  expect(detail.textContent).toContain("4 h");
  expect(detail.textContent).not.toContain("2026-12-01");
  fireEvent.change(screen.getByLabelText("Pointages du"), { target: { value: "2026-12-01" } });
  fireEvent.change(screen.getByLabelText("Pointages au"), { target: { value: "2026-12-02" } });
  expect(detail.textContent).toContain("2026-12-01");
  expect(detail.textContent).toContain("2026-12-02");
  expect(detail.textContent).not.toContain("Bob");
});

it("enregistre les RAF horaires avec la révision", async () => {
  mockView(view());
  const put = vi.mocked(request).mockImplementation((async (url: string) => {
    if (url.endsWith("/time-remaining")) return view();
    return view();
  }) as unknown as typeof request);
  render(<XprojiTime projectId="p1" />);
  fireEvent.change(await screen.findByLabelText("RAF 3D"), { target: { value: "3.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
  await screen.findByText("Reste à faire enregistré.");
  const call = put.mock.calls.find(([url]) => url.endsWith("/time-remaining"));
  expect(JSON.parse(String(call?.[1]?.body))).toEqual({ revision: 3, lots: { "3d": 3.5 } });
});
