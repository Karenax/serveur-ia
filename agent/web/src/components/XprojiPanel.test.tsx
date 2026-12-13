import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { request } from "../lib/http";
import { HttpError } from "../lib/httpError";
import { XprojiPanel, type XprojiState } from "./XprojiPanel";

vi.mock("../lib/http", () => ({ request: vi.fn() }));

const initial: XprojiState = {
  enabled: true,
  automatic: true,
  schedule: "03:15",
  revision: 4,
  root_path: "H:\\XPL\\XPL",
  default_root: "H:\\XPL\\XPL",
  excluded_project_ids: [],
  automatic_candidates: [{ project_id: "p1", affair_code: "AFF-1" }],
  automatic_selections: [],
  projects: [
    { id: "p1", code: "PRJ-1", title: "Projet Un", status: "actif" },
    { id: "p2", code: "PRJ-2", title: "Projet Deux" },
  ],
  selections: [],
  last_run: {
    status: "success",
    finished_at: "2026-12-05T02:15:00Z",
    source_date: "2026-12-04",
    purchases: 12,
    entries: 7,
    message: "Import terminé sans erreur.",
  },
};

function mockGet(value: XprojiState) {
  vi.mocked(request).mockImplementation((async (url: string) => {
    if (url === "/api/v1/xproji") return value;
    throw new Error(`Route inattendue : ${url}`);
  }) as unknown as typeof request);
}

afterEach(() => {
  cleanup();
  vi.mocked(request).mockReset();
});

it("propose une relance quand le serveur renvoie une configuration incomplète", async () => {
  vi.mocked(request).mockResolvedValueOnce([]).mockResolvedValueOnce(initial);
  render(<XprojiPanel />);
  expect(await screen.findByText(/Impossible de lire la configuration/)).toBeTruthy();
  expect(screen.queryByText("Import désactivé")).toBeNull();
  fireEvent.click(screen.getByRole("button", {name: "Réessayer"}));
  expect(await screen.findByLabelText("Dossier des exports XProji")).toBeTruthy();
});

it("affiche le secours Sage quand l'import XProji est désactivé", async () => {
  mockGet({ ...initial, enabled: false });
  render(<XprojiPanel fallback={<section aria-label="Formulaire Sage de secours">Secours</section>} />);
  expect(await screen.findByText("L’import XProji est désactivé sur le serveur.")).toBeTruthy();
  expect(screen.getByRole("region", {name: "Formulaire Sage de secours"})).toBeTruthy();
  expect(screen.getByText(/Utilisez l’import Sage de secours/)).toBeTruthy();
});

it("ne montre pas le secours Sage quand l'import XProji est actif", async () => {
  mockGet(initial);
  render(<XprojiPanel fallback={<section aria-label="Formulaire Sage de secours">Secours</section>} />);
  expect(await screen.findByText(/Import chaque nuit/)).toBeTruthy();
  expect(screen.queryByRole("region", {name: "Formulaire Sage de secours"})).toBeNull();
});

it("édite le dossier des exports, le rétablit par défaut et vérifie les projets reconnus", async () => {
  mockGet(initial);
  vi.mocked(request).mockImplementation((async (url: string, init?: RequestInit) => {
    if (url === "/api/v1/xproji/preview" && init?.method === "POST") {
      return { source_date: "2026-12-05", automatic_selections: [{ project_id: "p1", affair_code: "AFF-1" }] };
    }
    return initial;
  }) as unknown as typeof request);

  render(<XprojiPanel />);
  const folder = await screen.findByLabelText("Dossier des exports XProji") as HTMLInputElement;
  expect(folder.value).toBe("H:\\XPL\\XPL");
  expect((screen.getByRole("button", { name: "Rétablir H:\\XPL\\XPL" }) as HTMLButtonElement).disabled).toBe(true);

  fireEvent.change(folder, { target: { value: "\\\\serveur\\XPL" } });
  expect(folder.value).toBe("\\\\serveur\\XPL");
  fireEvent.click(screen.getByRole("button", { name: "Rétablir H:\\XPL\\XPL" }));
  expect(folder.value).toBe("H:\\XPL\\XPL");

  fireEvent.change(folder, { target: { value: "D:\\Exports XPL" } });
  fireEvent.click(screen.getByRole("button", { name: "Vérifier le dossier" }));

  expect(await screen.findByText("Exports du 2026-12-05.")).toBeTruthy();
  expect(screen.getByText("Projets reconnus automatiquement : Projet Un (AFF-1).")).toBeTruthy();
  const preview = vi.mocked(request).mock.calls.find(([url]) => url === "/api/v1/xproji/preview");
  expect(preview?.[1]?.method).toBe("POST");
  expect(JSON.parse(String(preview?.[1]?.body))).toEqual({ root_path: "D:\\Exports XPL" });
});

it("présente les modes automatique, manuel et exclu et n’enregistre que les sélections manuelles", async () => {
  mockGet(initial);
  const updated: XprojiState = {
    ...initial,
    revision: 5,
    excluded_project_ids: ["p1"],
    selections: [{ project_id: "p2", affair_code: "AFF-2" }],
    automatic_eligible: [{ project_id: "p1", affair_code: "AFF-1" }],
    automatic_candidates: [],
    automatic_selections: [],
  };
  vi.mocked(request).mockImplementation((async (url: string, init?: RequestInit) => {
    if (url === "/api/v1/xproji" && init?.method === "PUT") return updated;
    return initial;
  }) as unknown as typeof request);

  render(<XprojiPanel />);
  expect(await screen.findByText(/Le projet actif dont le code d’affaire est reconnu/)).toBeTruthy();
  expect((screen.getByLabelText("Mode automatique du projet Projet Un") as HTMLInputElement).checked).toBe(true);
  expect(screen.getByText("Correspondance vérifiée à chaque import.")).toBeTruthy();
  expect((screen.getByLabelText("Mode automatique du projet Projet Deux") as HTMLInputElement).disabled).toBe(true);

  fireEvent.click(screen.getByLabelText("Mode manuel du projet Projet Deux"));
  const code = screen.getByLabelText("Code d’affaire du projet Projet Deux") as HTMLInputElement;
  expect(code.value).toBe("PRJ-2");
  fireEvent.change(code, { target: { value: "AFF-2" } });

  fireEvent.click(screen.getByLabelText("Exclure le projet Projet Un"));
  expect(screen.getByText("Exclu des imports automatiques et manuels.")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Enregistrer les réglages" }));
  await screen.findByText("Réglages enregistrés.");

  const put = vi.mocked(request).mock.calls.find(([, init]) => init?.method === "PUT");
  expect(put?.[0]).toBe("/api/v1/xproji");
  expect(JSON.parse(String(put?.[1]?.body))).toEqual({
    revision: 4,
    selections: [{ project_id: "p2", affair_code: "AFF-2" }],
    root_path: "H:\\XPL\\XPL",
    excluded_project_ids: ["p1"],
  });
  expect((screen.getByLabelText("Exclure le projet Projet Un") as HTMLInputElement).checked).toBe(true);
  const automatic = screen.getByLabelText("Mode automatique du projet Projet Un") as HTMLInputElement;
  expect(automatic.disabled).toBe(false);
  fireEvent.click(automatic);
  expect(automatic.checked).toBe(true);
});

it("permet de lancer l’import sans choix manuel quand un projet est reconnu", async () => {
  const finished: XprojiState = {
    ...initial,
    automatic_selections: [{ project_id: "p1", affair_code: "AFF-1" }],
    last_run: { ...initial.last_run!, status: "success", message: "Import terminé." },
  };
  let reads = 0;
  vi.mocked(request).mockImplementation((async (url: string, init?: RequestInit) => {
    if (url === "/api/v1/xproji/run" && init?.method === "POST") return { status: "success", message: "" };
    if (url === "/api/v1/xproji") return reads++ === 0 ? initial : finished;
    throw new Error(`Route inattendue : ${url}`);
  }) as unknown as typeof request);

  render(<XprojiPanel />);
  await screen.findByText("Correspondance vérifiée à chaque import.");
  const runButton = screen.getByRole("button", { name: "Lancer l’import maintenant" }) as HTMLButtonElement;
  expect(runButton.disabled).toBe(false);
  fireEvent.click(runButton);

  expect((await screen.findAllByText("Import terminé.")).length).toBeGreaterThan(0);
  expect(screen.getByText("Code d’affaire reconnu dans les exports.")).toBeTruthy();
  expect(vi.mocked(request).mock.calls.find(([url]) => url === "/api/v1/xproji/run")?.[1]?.method).toBe("POST");
});

it("présente les dates et volumes par flux, y compris zéro ligne", async () => {
  const detailed: XprojiState = {
    ...initial,
    last_run: {
      ...initial.last_run!,
      source_date: "2026-12-04",
      source_dates: {
        achats: "2026-12-04",
        pointages: "2026-12-05",
        affaire: "2026-12-05",
        affaire_detail: "2026-12-05",
        affaire_a_terminaison: "2026-12-09",
        budget: "2026-12-05",
        offre: "2026-12-05",
        ventes: "2026-12-06",
      },
      source_counts: {
        achats: 12, pointages: 7, affaire: 3, affaire_detail: 4,
        affaire_a_terminaison: 0, budget: 2, offre: 1, ventes: 5,
      },
    },
  };
  mockGet(detailed);

  render(<XprojiPanel />);
  const summary = await screen.findByText("Détail de l’import");
  fireEvent.click(summary);

  expect(screen.getByText("Achats : 04/12/2026 · 12 lignes")).toBeTruthy();
  expect(screen.getByText("Ventes : 06/12/2026 · 5 lignes")).toBeTruthy();
  expect(screen.getByText("Affaire à terminaison : 09/12/2026 · 0 ligne")).toBeTruthy();
  expect(screen.queryByText(/Date des données/)).toBeNull();
});

it("signale un refus de permission sans perdre le brouillon", async () => {
  mockGet(initial);
  vi.mocked(request).mockImplementation((async (url: string, init?: RequestInit) => {
    if (url === "/api/v1/xproji" && init?.method === "PUT") throw new HttpError(403, "Forbidden");
    return initial;
  }) as unknown as typeof request);

  render(<XprojiPanel />);
  fireEvent.click(await screen.findByLabelText("Mode manuel du projet Projet Deux"));
  fireEvent.change(screen.getByLabelText("Code d’affaire du projet Projet Deux"), { target: { value: "AFF-2" } });
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer les réglages" }));

  expect(await screen.findByText(/réservée à un administrateur/)).toBeTruthy();
  expect((screen.getByLabelText("Code d’affaire du projet Projet Deux") as HTMLInputElement).value).toBe("AFF-2");
});

it("affiche un état vide quand aucun projet n’est disponible", async () => {
  mockGet({ ...initial, projects: [], selections: [], automatic_candidates: [], last_run: null });
  render(<XprojiPanel />);
  expect(await screen.findByText("Aucun projet à sélectionner")).toBeTruthy();
  expect(screen.getByText("Aucun import exécuté pour le moment.")).toBeTruthy();
  const save = screen.getByRole("button", { name: "Enregistrer les réglages" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Dossier des exports XProji"), { target: { value: "D:\\Exports" } });
  expect(save.disabled).toBe(false);
});
