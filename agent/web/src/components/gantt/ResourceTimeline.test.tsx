import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ResourceTimeline } from "./ResourceTimeline";
import type { Calendrier, Ressource, TacheProjetee } from "../../lib/gantt/types";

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

const taches: TacheProjetee[] = [
  {
    cle: "t1",
    nom: "Cadrage",
    debut: "2027-02-15",
    duree: 5,
    avancement: 0,
    jalon: false,
    fin_affichee: "2027-02-19",
    contrainte: null,
    cout_manuel: null,
  },
  {
    cle: "t2",
    nom: "Revue",
    debut: "2027-02-15",
    duree: 5,
    avancement: 0,
    jalon: false,
    fin_affichee: "2027-02-19",
    contrainte: null,
    cout_manuel: null,
  },
];

const ressources: Ressource[] = [
  {
    cle: "alice",
    nom: "Alice Martin",
    role: "Chef de projet",
    courriel: null,
    telephone: null,
    taux: {},
  },
];

const affectations = [
  { tache: "t1", ressource: "alice", role: null, charge: 100, responsable: true },
  { tache: "t2", ressource: "alice", role: null, charge: 50, responsable: false },
];

const barre = () =>
  screen.getByRole("button", { name: /semaine du 15\/02\/2027 au 19\/02\/2027/ });

afterEach(cleanup);

describe("charge des ressources", () => {
  it("montre un recouvrement à 150 % et nomme les deux tâches", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={affectations}
        ressources={ressources}
        calendrier={calendrier}
      />,
    );
    expect(barre().textContent).toContain("150 %");
    expect(screen.getAllByText("Alice Martin")).toHaveLength(2);
    expect(screen.getByText(/7,5 j pour 5 j de capacité/)).toBeTruthy();
    fireEvent.click(barre());
    const detail = screen.getByRole("status");
    expect(detail.textContent).toContain("dépassement de 2,5 jour-personne");
    expect(detail.textContent).toContain("Cadrage, Revue");
  });

  it("retire la capacité des jours d'absence", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={affectations}
        ressources={ressources}
        absences={[{ ressource: "alice", debut: "2027-02-16", fin: "2027-02-16" }]}
        calendrier={calendrier}
      />,
    );
    expect(screen.getByText(/4 j de capacité/)).toBeTruthy();
    expect(screen.getByText("Surcharge de 3,5 j")).toBeTruthy();
    expect(screen.getByRole("table").textContent).toContain("4 j");
  });

  it("bascule en vue par jour avec les mêmes chiffres", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={affectations}
        ressources={ressources}
        calendrier={calendrier}
      />,
    );
    fireEvent.change(screen.getByLabelText("Granularité"), { target: { value: "jour" } });
    const barres = screen.getAllByRole("button", { name: /jour-personne/ });
    expect(barres).toHaveLength(5);
    expect(barres[0].textContent).toContain("150 %");
    expect(screen.getAllByRole("row")).toHaveLength(6);
  });

  it("regroupe par rôle quand on le demande", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={affectations}
        ressources={ressources}
        calendrier={calendrier}
      />,
    );
    fireEvent.change(screen.getByLabelText("Regrouper par"), { target: { value: "role" } });
    expect(screen.getAllByText("Chef de projet").length).toBeGreaterThan(0);
    expect(screen.queryByText("Alice Martin")).toBeNull();
  });

  it("explique un planning sans ressource", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={[]}
        ressources={[]}
        calendrier={calendrier}
      />,
    );
    expect(
      screen.getByText("Aucune ressource dans ce planning : la charge ne peut pas être calculée."),
    ).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("explique un planning sans affectation", () => {
    render(
      <ResourceTimeline
        taches={taches}
        affectations={[]}
        ressources={ressources}
        calendrier={calendrier}
      />,
    );
    expect(screen.getByText("Aucune personne affectée : la charge est nulle partout.")).toBeTruthy();
  });

  it("ouvre la tâche contributrice depuis le détail", () => {
    const ouvrir = vi.fn();
    render(
      <ResourceTimeline
        taches={taches}
        affectations={affectations}
        ressources={ressources}
        calendrier={calendrier}
        onOuvrirTache={ouvrir}
      />,
    );
    fireEvent.click(barre());
    fireEvent.click(screen.getByRole("button", { name: "Revue" }));
    expect(ouvrir).toHaveBeenCalledWith("t2");
  });
});
