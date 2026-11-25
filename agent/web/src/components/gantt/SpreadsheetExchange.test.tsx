import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SpreadsheetExchange } from "./SpreadsheetExchange";
import type { Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string): Tache => ({
  cle,
  nom,
  type: "tache",
  duree: 5,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: "2027-02-15",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
});

const taches = [tache("1", "Cadrage"), tache("2", "Revue")];

afterEach(cleanup);

describe("échange tableur", () => {
  it("annonce les colonnes et les limites de compatibilité", () => {
    render(<SpreadsheetExchange taches={taches} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    expect(screen.getByText(/Colonnes exportées : cle, nom, type, debut/)).toBeTruthy();
    expect(screen.getByText("2 ligne(s) prête(s).", { exact: false })).toBeTruthy();
    expect(screen.getByText("100 000 lignes au plus")).toBeTruthy();
    expect(screen.getByText("un CSV renommé en .xlsx est refusé")).toBeTruthy();
  });

  it("prépare le classeur avec la feuille nommée", () => {
    const preparer = vi.fn();
    render(<SpreadsheetExchange taches={taches} onPreparer={preparer} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nom de la feuille"), { target: { value: "Tâches" } });
    fireEvent.click(screen.getByRole("button", { name: "Préparer le classeur" }));
    const [lignes, message] = preparer.mock.calls[0];
    expect(lignes).toHaveLength(2);
    expect(lignes[0]).toMatchObject({ cle: "1", nom: "Cadrage", debut: "2027-02-15" });
    expect(message).toContain("Classeur « Tâches » préparé");
  });

  it("n'exporte pas un classeur sans ligne", () => {
    render(<SpreadsheetExchange taches={[]} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    expect(screen.getByText(/Aucune tâche à exporter/)).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Préparer le classeur" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("refuse une feuille sans nom", () => {
    render(<SpreadsheetExchange taches={taches} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nom de la feuille"), { target: { value: "  " } });
    expect(
      (screen.getByRole("button", { name: "Préparer le classeur" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("reste consultable sans droits d'écriture", () => {
    render(
      <SpreadsheetExchange taches={taches} canEdit={false} onPreparer={vi.fn()} onFermer={vi.fn()} />,
    );
    expect((screen.getByLabelText("Nom de la feuille") as HTMLInputElement).disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Préparer le classeur" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });
});
