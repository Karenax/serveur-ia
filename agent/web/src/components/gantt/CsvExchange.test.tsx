import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CsvExchange } from "./CsvExchange";
import type { Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string, debut: string | null, duree: number): Tache => ({
  cle,
  nom,
  type: "tache",
  duree,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut,
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
});

const taches = [tache("1", "Cadrage", "2027-02-15", 5), tache("2", "=1+1", "2027-02-22", 1)];

const rendre = (options: Partial<Parameters<typeof CsvExchange>[0]> = {}) =>
  render(<CsvExchange taches={taches} onImporter={vi.fn()} onFermer={vi.fn()} {...options} />);

afterEach(cleanup);

describe("échange CSV", () => {
  it("analyse un contenu au délimiteur choisi", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Contenu à analyser"), {
      target: { value: "cle;nom;debut\n1;Cadrage;15/02/2027\n" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByText("3 colonne(s), 1 ligne(s) lue(s), 0 refus.")).toBeTruthy();
    expect(screen.getByText("nom")).toBeTruthy();
  });

  it("convertit une date française quand le profil le dit", () => {
    const importer = vi.fn();
    rendre({ onImporter: importer });
    fireEvent.change(screen.getByLabelText("Format de date"), { target: { value: "fr" } });
    fireEvent.change(screen.getByLabelText("Contenu à analyser"), {
      target: { value: "cle;debut\n1;15/02/2027\n" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    fireEvent.click(screen.getByRole("button", { name: "Retenir ces lignes" }));
    expect(importer).toHaveBeenCalledWith(
      [{ cle: "1", debut: "2027-02-15" }],
      "1 ligne(s) CSV prêtes à revoir avant import.",
    );
  });

  it("refuse une ligne au nombre de colonnes incohérent", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Contenu à analyser"), {
      target: { value: "cle;nom\n1;Cadrage;trop\n" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByRole("alert").textContent).toBe("ligne 2 : 3 valeurs pour 2 colonnes");
    expect(
      (screen.getByRole("button", { name: "Retenir ces lignes" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("signale un contenu vide", () => {
    rendre();
    fireEvent.click(screen.getByRole("button", { name: "Analyser" }));
    expect(screen.getByRole("alert").textContent).toBe("Le contenu est vide.");
  });

  it("neutralise une valeur de formule dans l'export", () => {
    rendre();
    fireEvent.click(screen.getByText("Export des tâches affichées"));
    expect(screen.getByText(/1 valeur\(s\) commencent par/)).toBeTruthy();
    expect(screen.getByText(/1;C'=1\+1|'=1\+1/)).toBeTruthy();
  });

  it("reste consultable sans droits d'écriture", () => {
    rendre({ canEdit: false });
    expect((screen.getByLabelText("Contenu à analyser") as HTMLTextAreaElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Analyser" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
