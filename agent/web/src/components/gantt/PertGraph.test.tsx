import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PertGraph } from "./PertGraph";
import { CriticalPathView } from "./CriticalPathView";
import type { Lien, Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string, duree: number, type: Tache["type"] = "tache"): Tache => ({
  cle,
  nom,
  type,
  duree,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: null,
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
});

const lien = (predecesseur: string, successeur: string, decalage = 0): Lien => ({
  predecesseur,
  successeur,
  type: 2,
  decalage,
  fermete: "forte",
});

const diamant: Tache[] = [
  tache("a", "Cadrage", 2),
  tache("b", "Étude", 3),
  tache("c", "Revue", 1),
  tache("d", "Livraison", 2),
];
const liensDiamant: Lien[] = [lien("a", "b"), lien("a", "c"), lien("b", "d"), lien("c", "d")];

afterEach(cleanup);

describe("réseau PERT", () => {
  it("marque le chemin critique d'un diamant", () => {
    render(<PertGraph taches={diamant} liens={liensDiamant} />);
    expect(screen.getByText("3 tâche(s) critique(s)")).toBeTruthy();
    const etude = screen.getByRole("rowheader", { name: "Étude" }).closest("tr")!;
    expect(etude.textContent).toContain("critique");
    expect(etude.textContent).toContain("oui");
  });

  it("n'appelle pas critique une branche qui a de la marge", () => {
    render(
      <PertGraph
        taches={[tache("a", "Cadrage", 2), tache("b", "Longue", 5), tache("c", "Courte", 1), tache("d", "Fin", 1)]}
        liens={[lien("a", "b"), lien("a", "c"), lien("b", "d"), lien("c", "d")]}
      />,
    );
    const courte = screen.getByRole("rowheader", { name: "Courte" }).closest("tr")!;
    expect(courte.textContent).toContain("4 jours de marge");
    expect(courte.textContent).toContain("non");
  });

  it("place chaque successeur après ses prédécesseurs", () => {
    render(<PertGraph taches={diamant} liens={liensDiamant} />);
    const niveaux = ["Cadrage", "Étude", "Revue", "Livraison"].map(
      (nom) => screen.getByRole("rowheader", { name: nom }).closest("tr")!.children[1].textContent,
    );
    expect(niveaux).toEqual(["1", "2", "2", "3"]);
  });

  it("donne la même information sous forme de boutons et de table", () => {
    const selection = vi.fn();
    render(<PertGraph taches={diamant} liens={liensDiamant} onSelection={selection} />);
    fireEvent.click(screen.getByRole("button", { name: /Revue/ }));
    expect(selection).toHaveBeenCalledWith("c");
    expect(screen.getAllByRole("button", { name: /Revue/ }).length).toBe(1);
  });

  it("ouvre la tâche depuis la table", () => {
    const ouvrir = vi.fn();
    render(<PertGraph taches={diamant} liens={liensDiamant} onOuvrirTache={ouvrir} />);
    fireEvent.click(screen.getByRole("button", { name: "Livraison" }));
    expect(ouvrir).toHaveBeenCalledWith("d");
  });

  it("accepte un projet sans lien", () => {
    render(<PertGraph taches={[tache("a", "Seule", 3)]} liens={[]} />);
    const seule = screen.getByRole("rowheader", { name: "Seule" }).closest("tr")!;
    expect(seule.textContent).toContain("critique");
    expect(screen.getByText("0 lien(s) pris en compte.")).toBeTruthy();
  });

  it("nomme un cycle au lieu de calculer", () => {
    render(
      <PertGraph
        taches={[tache("a", "A", 1), tache("b", "B", 1)]}
        liens={[lien("a", "b"), lien("b", "a")]}
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("Un cycle empêche le calcul");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("explique l'absence de tâche", () => {
    render(<PertGraph taches={[]} liens={[]} />);
    expect(screen.getByText(/Aucune tâche datée à placer/)).toBeTruthy();
  });
});


describe("chemin critique", () => {
  it("nomme la chaîne sans marge et laisse choisir une tâche", () => {
    const selection = vi.fn();
    render(<CriticalPathView taches={diamant} liens={liensDiamant} onSelection={selection} />);
    expect(screen.getByText(/3 tâches sans marge/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Livraison/ }));
    expect(selection).toHaveBeenCalledWith("d");
  });

  it("explique un projet vide", () => {
    render(<CriticalPathView taches={[]} liens={[]} />);
    expect(screen.getByText(/Aucune tâche : aucun chemin critique/)).toBeTruthy();
  });
});
