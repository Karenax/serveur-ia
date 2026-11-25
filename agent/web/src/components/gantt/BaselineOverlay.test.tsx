import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { BaselineOverlay } from "./BaselineOverlay";
import { comparerBaseline, libelleEcart, type BaselineVue } from "../../lib/gantt/baseline";
import type { TacheProjetee } from "../../lib/gantt/types";

const projetee = (
  cle: string,
  nom: string,
  debut: string | null,
  fin: string | null,
  duree: number,
): TacheProjetee => ({
  cle,
  nom,
  debut,
  duree,
  avancement: 0,
  jalon: false,
  fin_affichee: fin,
  contrainte: null,
  cout_manuel: null,
});

const reference: BaselineVue = {
  cle: "b1",
  nom: "Version initiale",
  date: "2027-01-04",
  taches: [
    { cle: "1", nom: "Cadrage", debut: "2027-01-04", duree: 5 },
    { cle: "2", nom: "Retirée", debut: "2027-01-04", duree: 3 },
    { cle: "3", nom: "Incomplète", debut: null, duree: null },
  ],
};

const taches = [
  projetee("1", "Cadrage", "2027-01-11", "2027-01-15", 5),
  projetee("3", "Incomplète", "2027-01-11", "2027-01-12", 2),
  projetee("4", "Ajoutée", "2027-01-18", "2027-01-19", 2),
];

afterEach(cleanup);

describe("versions de référence", () => {
  it("compte déplacées, ajoutées, retirées et inchangées", () => {
    const comparaison = comparerBaseline(reference, taches);
    expect(comparaison.deplacees).toBe(1);
    expect(comparaison.retirees).toBe(1);
    expect(comparaison.ajoutees).toBe(1);
    expect(comparaison.inchangees).toBe(0);
    expect(comparaison.avertissements[0]).toContain("incomplète");
  });

  it("compte l'écart en jours avec un signe lisible", () => {
    expect(libelleEcart(7)).toBe("+7 jours");
    expect(libelleEcart(-1)).toBe("−1 jour");
    expect(libelleEcart(0)).toBe("à l'identique");
    expect(libelleEcart(null)).toBe("—");
  });

  it("affiche le résumé et le détail de la référence choisie", () => {
    render(<BaselineOverlay baselines={[reference]} taches={taches} onFermer={vi.fn()} />);
    const resume = screen.getByRole("status");
    expect(resume.textContent).toContain("Version initiale");
    expect(resume.textContent).toContain("1 déplacée(s)");
    const cadrage = screen.getByRole("rowheader", { name: "Cadrage" }).closest("tr")!;
    expect(cadrage.textContent).toContain("déplacée");
    expect(cadrage.textContent).toContain("+7 jours");
  });

  it("signale une baseline incomplète au lieu d'inventer un écart", () => {
    render(<BaselineOverlay baselines={[reference]} taches={taches} onFermer={vi.fn()} />);
    const incomplete = screen.getByRole("rowheader", { name: "Incomplète" }).closest("tr")!;
    expect(incomplete.textContent).toContain("incomplète");
    expect(incomplete.textContent).toContain("dates absentes de la baseline");
    expect(screen.getByText(/incomplète, écart non calculable/)).toBeTruthy();
  });

  it("bascule d'une référence à l'autre et compte les consultations", () => {
    const seconde: BaselineVue = {
      cle: "b2",
      nom: "Version 2",
      date: "2027-02-01",
      taches: [{ cle: "1", nom: "Cadrage", debut: "2027-01-11", duree: 5 }],
    };
    render(<BaselineOverlay baselines={[reference, seconde]} taches={taches} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Référence à comparer"), { target: { value: "b2" } });
    expect(screen.getByRole("status").textContent).toContain("Version 2");
    expect(screen.getByRole("status").textContent).toContain("Consultée 1 fois");
    expect(screen.getByRole("status").textContent).toContain("0 déplacée(s)");
  });

  it("suit la référence retenue par le parent et lui rend le changement", () => {
    const seconde: BaselineVue = {
      cle: "b2",
      nom: "Version 2",
      date: "2027-02-01",
      taches: [{ cle: "1", nom: "Cadrage", debut: "2027-01-11", duree: 5 }],
    };
    const choisir = vi.fn();
    render(
      <BaselineOverlay
        baselines={[reference, seconde]}
        choisie="b2"
        onChoisir={choisir}
        taches={taches}
        onFermer={vi.fn()}
      />,
    );
    expect((screen.getByLabelText("Référence à comparer") as HTMLSelectElement).value).toBe("b2");
    expect(screen.getByRole("status").textContent).toContain("Version 2");
    fireEvent.change(screen.getByLabelText("Référence à comparer"), { target: { value: "b1" } });
    expect(choisir).toHaveBeenCalledWith("b1");
  });

  it("retombe sur la première référence si celle retenue n'existe plus", () => {
    const seconde: BaselineVue = {
      cle: "b2",
      nom: "Version 2",
      date: "2027-02-01",
      taches: [{ cle: "1", nom: "Cadrage", debut: "2027-01-11", duree: 5 }],
    };
    render(
      <BaselineOverlay baselines={[reference, seconde]} choisie="disparue" taches={taches} onFermer={vi.fn()} />,
    );
    expect((screen.getByLabelText("Référence à comparer") as HTMLSelectElement).value).toBe("b1");
  });

  it("explique l'absence de référence", () => {
    render(<BaselineOverlay baselines={[]} taches={taches} onFermer={vi.fn()} />);
    expect(screen.getByText(/Aucune version de référence sur ce planning/)).toBeTruthy();
  });

  it("ouvre la tâche depuis la ligne comparée", () => {
    const ouvrir = vi.fn();
    render(
      <BaselineOverlay baselines={[reference]} taches={taches} onOuvrirTache={ouvrir} onFermer={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Cadrage" }));
    expect(ouvrir).toHaveBeenCalledWith("1");
  });
});
