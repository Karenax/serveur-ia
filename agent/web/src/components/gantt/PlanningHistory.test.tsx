import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PlanningHistory, type BrouillonVue } from "./PlanningHistory";
import type { EvenementVue } from "../../lib/gantt/undo";

const evenements: EvenementVue[] = [
  {
    identifiant: "e1",
    acteur: "fred",
    horodatage: "2026-11-24T10:00:00+00:00",
    revision: 4,
    operations: [
      { type: "tache", valeurs: { action: "modifier", task_id: "1", avant: { title: "Cadrage" } } },
    ],
    causalite: null,
    annule: null,
  },
  {
    identifiant: "e2",
    acteur: "anna",
    horodatage: "2026-11-24T11:00:00+00:00",
    revision: 5,
    operations: [{ type: "affectation", valeurs: { action: "creer", task_id: "1", resource_id: "r1" } }],
    causalite: "e1",
    annule: null,
  },
];

const instantane = { taches: [{ cle: "1" }], affectations: [{ tache: "1", ressource: "r1" }] };

const brouillon: BrouillonVue = {
  cle: "brouillon-fred-5",
  operateur: "fred",
  revision: 5,
  horodatage: "2026-11-24T12:00:00+00:00",
  operations: [{ type: "lien", valeurs: { action: "creer" } }],
};

const rendre = (options: Partial<Parameters<typeof PlanningHistory>[0]> = {}) =>
  render(
    <PlanningHistory
      evenements={evenements}
      revision={5}
      instantane={instantane}
      onOperations={vi.fn()}
      onFermer={vi.fn()}
      {...options}
    />,
  );

afterEach(cleanup);

describe("historique du planning", () => {
  it("liste les écritures du plus récent au plus ancien avec acteur et causalité", () => {
    rendre();
    const items = screen.getAllByRole("listitem");
    expect(items[0].textContent).toContain("anna");
    expect(items[0].textContent).toContain("suite de e1");
    expect(items[1].textContent).toContain("fred");
  });

  it("prépare une contre-opération sans l'appliquer", () => {
    const operations = vi.fn();
    rendre({ onOperations: operations });
    fireEvent.click(screen.getByRole("button", { name: "Annuler e2" }));
    expect(operations).toHaveBeenCalledWith(
      [{ type: "affectation", valeurs: { action: "supprimer", task_id: "1", resource_id: "r1" } }],
      "Contre-opération de e2 préparée : vérifiez le plan avant de l'appliquer.",
    );
    expect(screen.getByText("contre-opération prête.")).toBeTruthy();
  });

  it("refuse une annulation devenue incompatible et explique pourquoi", () => {
    const operations = vi.fn();
    rendre({ onOperations: operations, instantane: { taches: [], affectations: [] } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler e2" }));
    expect(screen.getByRole("alert").textContent).toBe("affectation 1/r1 : déjà retirée");
    expect(operations).not.toHaveBeenCalled();
  });

  it("désactive l'annulation d'une écriture déjà annulée", () => {
    rendre({ evenements: [{ ...evenements[0], annule: "e0" }] });
    expect(screen.getByText("annulé")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Annuler e1" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("reprend un brouillon à la bonne révision", () => {
    const operations = vi.fn();
    rendre({ brouillon, onOperations: operations });
    fireEvent.click(screen.getByRole("button", { name: "Reprendre le brouillon" }));
    expect(operations).toHaveBeenCalledWith(
      [{ type: "lien", valeurs: { action: "creer" } }],
      "Brouillon repris : vérifiez le plan proposé avant de l'appliquer.",
    );
  });

  it("signale un brouillon périmé sans le rejouer", () => {
    rendre({ brouillon: { ...brouillon, revision: 3 }, revision: 5 });
    expect(screen.getByRole("status").textContent).toContain("Brouillon périmé");
    expect(screen.queryByRole("button", { name: "Reprendre le brouillon" })).toBeNull();
  });

  it("explique l'absence d'historique et de brouillon", () => {
    rendre({ evenements: [], brouillon: null });
    expect(screen.getByText(/Aucune écriture dans cet historique/)).toBeTruthy();
    expect(screen.getByText(/Aucun brouillon conservé/)).toBeTruthy();
  });

  it("reste consultable sans droits d'écriture", () => {
    rendre({ canEdit: false });
    expect(
      (screen.getByRole("button", { name: "Annuler e1" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });
});
