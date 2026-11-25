import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { TaskCosts } from "./TaskCosts";
import type {
  Affectation,
  Calendrier,
  Ressource,
  Tache,
  TacheProjetee,
} from "../../lib/gantt/types";

const calendrier: Calendrier = {
  semaine: {
    lundi: true,
    mardi: true,
    mercredi: true,
    jeudi: true,
    vendredi: true,
    samedi: false,
    dimanche: false,
  },
  feries: [],
};

const tache = (
  cle: string,
  nom: string,
  options: Partial<Tache> = {},
): Tache => ({
  cle,
  nom,
  type: "tache",
  duree: 1,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: null,
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
  ...options,
});

const projetee = (
  cle: string,
  debut: string | null,
  fin: string | null,
  duree: number,
  jalon = false,
): TacheProjetee => ({
  cle,
  nom: cle,
  debut,
  duree,
  avancement: 0,
  jalon,
  fin_affichee: fin,
  contrainte: null,
  cout_manuel: null,
});

const ressource = (cle: string, nom: string, taux: Record<string, number>): Ressource => ({
  cle,
  nom,
  role: null,
  courriel: null,
  telephone: null,
  taux,
});

const taches: Tache[] = [
  tache("g1", "Lot cadrage", { type: "groupe" }),
  tache("t1", "Cadrage", { parent: "g1", duree: 5 }),
  tache("t2", "Revue", { parent: "g1", duree: 2 }),
  tache("t3", "Suivi", { cout_manuel: "1200.00", duree: 1 }),
  tache("j1", "Jalon livraison", { type: "jalon", duree: 0 }),
];

const projection: TacheProjetee[] = [
  projetee("t1", "2027-02-15", "2027-02-19", 5),
  projetee("t2", "2027-02-15", "2027-02-16", 2),
  projetee("t3", "2027-02-17", "2027-02-17", 1),
  projetee("j1", "2027-02-19", "2027-02-19", 0, true),
];

const ressources: Ressource[] = [
  ressource("alice", "Alice Martin", { standard: 50 }),
  ressource("bruno", "Bruno Petit", { standard: 30 }),
  ressource("chloe", "Chloé Roux", { jour: 20, soir: 25 }),
];

const affectations: Affectation[] = [
  { tache: "t1", ressource: "alice", role: null, charge: 100, responsable: true },
  { tache: "t2", ressource: "bruno", role: null, charge: 50, responsable: false },
];

const rendre = (options: Partial<Parameters<typeof TaskCosts>[0]> = {}) =>
  render(
    <TaskCosts
      taches={taches}
      projection={projection}
      affectations={affectations}
      ressources={ressources}
      calendrier={calendrier}
      devise="EUR"
      canViewCosts
      {...options}
    />,
  );

const ligneDe = (nom: string) => screen.getByRole("rowheader", { name: nom }).closest("tr") as HTMLElement;

afterEach(cleanup);

describe("coûts", () => {
  it("calcule le coût des affectations et le total du projet", () => {
    rendre();
    const cadrage = ligneDe("Cadrage");
    expect(cadrage.textContent).toContain("2 000,00 EUR");
    expect(cadrage.textContent).toContain("calculé");
    const revue = ligneDe("Revue");
    expect(revue.textContent).toContain("240,00 EUR");
    expect(screen.getByText("3 440,00 EUR")).toBeTruthy();
    expect(screen.getByText(/dont calculé 2 240,00 EUR et saisi 1 200,00 EUR/)).toBeTruthy();
  });

  it("laisse le montant saisi primer sur le calculé", () => {
    rendre({ taches: taches.map((valeur) => (valeur.cle === "t1" ? { ...valeur, cout_manuel: "900.00" } : valeur)) });
    const cadrage = ligneDe("Cadrage");
    expect(cadrage.textContent).toContain("900,00 EUR");
    expect(cadrage.textContent).toContain("montant saisi");
    expect(screen.getByText("2 340,00 EUR")).toBeTruthy();
  });

  it("fait d'un groupe non saisi la somme de ses enfants", () => {
    rendre();
    const lot = ligneDe("Lot cadrage");
    expect(lot.textContent).toContain("2 240,00 EUR");
    expect(lot.textContent).toContain("somme des enfants");
  });

  it("signale un taux indéterminé au lieu de deviner", () => {
    rendre({
      affectations: [
        ...affectations,
        { tache: "t2", ressource: "chloe", role: null, charge: 100, responsable: false },
      ],
    });
    expect(
      screen.getByText(/Chloé Roux : plusieurs taux sans « standard », coût de Revue indéterminé/),
    ).toBeTruthy();
    expect(ligneDe("Revue").textContent).toContain("240,00 EUR");
  });

  it("arrondit au centime", () => {
    rendre({
      affectations: [
        { tache: "t2", ressource: "bruno", role: null, charge: 33.33, responsable: false },
      ],
    });
    expect(ligneDe("Revue").textContent).toContain("159,98 EUR");
  });

  it("ne facture aucun travail à un jalon", () => {
    rendre({
      affectations: [
        ...affectations,
        { tache: "j1", ressource: "alice", role: null, charge: 100, responsable: false },
      ],
    });
    expect(ligneDe("Jalon livraison").textContent).toContain("sans travail facturé");
  });

  it("masque les montants sans la faculté des coûts", () => {
    rendre({ canViewCosts: false });
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText(/EUR/)).toBeNull();
    expect(screen.getByText(/Les montants ne sont pas affichés/)).toBeTruthy();
  });
});
