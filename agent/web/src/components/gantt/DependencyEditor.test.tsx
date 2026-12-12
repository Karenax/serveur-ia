import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { DependenciesLayer } from "./DependenciesLayer";
import { DependencyEditor, detecterCycle } from "./DependencyEditor";
import type { Lien } from "../../lib/gantt/types";
import { construireEchelle } from "../../lib/gantt/timeScale";

const taches = [
  { cle: "a", nom: "Analyse" },
  { cle: "b", nom: "Conception" },
  { cle: "c", nom: "Réalisation" },
];

const lien = (predecesseur: string, successeur: string, type: 1 | 2 | 3 | 4 = 2): Lien => ({
  predecesseur,
  successeur,
  type,
  decalage: 0,
  fermete: "forte",
});

const remplir = (predecesseur: string, successeur: string) => {
  fireEvent.change(screen.getByLabelText("Tâche qui précède"), { target: { value: predecesseur } });
  fireEvent.change(screen.getByLabelText("Tâche qui suit"), { target: { value: successeur } });
};

afterEach(cleanup);

describe("éditeur de dépendance", () => {
  it("crée un lien fin-début par défaut", () => {
    const valider = vi.fn();
    render(<DependencyEditor taches={taches} liens={[]} onValider={valider} onFermer={vi.fn()} />);
    remplir("a", "b");
    fireEvent.click(screen.getByRole("button", { name: "Créer le lien" }));
    expect(valider).toHaveBeenCalledWith({
      predecesseur: "a",
      successeur: "b",
      type: 2,
      decalage: 0,
      fermete: "forte",
    });
  });

  it("propose les quatre types et garde le décalage signé", () => {
    const valider = vi.fn();
    render(<DependencyEditor taches={taches} liens={[]} onValider={valider} onFermer={vi.fn()} />);
    expect(screen.getAllByRole("option").filter((option) => /début|fin/i.test(option.textContent ?? "")).length).toBeGreaterThanOrEqual(4);
    remplir("a", "b");
    fireEvent.change(screen.getByLabelText("Type de lien"), { target: { value: "4" } });
    fireEvent.change(screen.getByLabelText("Décalage en jours ouvrés"), { target: { value: "-3" } });
    fireEvent.change(screen.getByLabelText("Fermeté"), { target: { value: "souple" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer le lien" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({ type: 4, decalage: -3, fermete: "souple" }));
  });

  it("refuse une tâche qui dépend d'elle-même et ramène le focus", () => {
    const valider = vi.fn();
    render(<DependencyEditor taches={taches} liens={[]} onValider={valider} onFermer={vi.fn()} />);
    remplir("a", "a");
    fireEvent.click(screen.getByRole("button", { name: "Créer le lien" }));
    expect(screen.getByRole("alert").textContent).toBe("Une tâche ne peut pas dépendre d'elle-même.");
    expect(document.activeElement).toBe(screen.getByLabelText("Tâche qui suit"));
    expect(valider).not.toHaveBeenCalled();
  });

  it("refuse un cycle en nommant le chemin", () => {
    const valider = vi.fn();
    const liens = [lien("a", "b"), lien("b", "c")];
    expect(detecterCycle(liens, lien("c", "a"))).toEqual(["a", "b", "c"]);
    render(<DependencyEditor taches={taches} liens={liens} onValider={valider} onFermer={vi.fn()} />);
    remplir("c", "a");
    fireEvent.click(screen.getByRole("button", { name: "Créer le lien" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "Ce lien créerait un cycle : Réalisation → Analyse → Conception → Réalisation.",
    );
    expect(valider).not.toHaveBeenCalled();
  });

  it("borne le décalage et signale le champ", () => {
    const valider = vi.fn();
    render(<DependencyEditor taches={taches} liens={[]} onValider={valider} onFermer={vi.fn()} />);
    remplir("a", "b");
    const champ = screen.getByLabelText("Décalage en jours ouvrés") as HTMLInputElement;
    fireEvent.change(champ, { target: { value: "4000" } });
    expect(champ.value).toBe("4000");
    fireEvent.click(screen.getByRole("button", { name: "Créer le lien" }));
    expect(screen.getByRole("alert").textContent).toContain("entre −3650 et 3650");
    expect(document.activeElement).toBe(screen.getByLabelText("Décalage en jours ouvrés"));
    expect(valider).not.toHaveBeenCalled();
  });

  it("modifie puis retire un lien existant", () => {
    const valider = vi.fn();
    const supprimer = vi.fn();
    const existant = { ...lien("a", "b"), type: 3 as const, decalage: 2 };
    render(
      <DependencyEditor
        taches={taches}
        liens={[existant]}
        lien={existant}
        onValider={valider}
        onSupprimer={supprimer}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText("Décalage en jours ouvrés"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le lien" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({ type: 3, decalage: 5 }));
    fireEvent.click(screen.getByRole("button", { name: "Retirer le lien" }));
    expect(supprimer).toHaveBeenCalledWith(existant);
  });

  it("ferme par Échap ou par Annuler", () => {
    const fermer = vi.fn();
    render(<DependencyEditor taches={taches} liens={[]} onValider={vi.fn()} onFermer={fermer} />);
    fireEvent.keyDown(screen.getByRole("form", { name: "Nouvelle dépendance" }), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(fermer).toHaveBeenCalledTimes(2);
  });
});

describe("calque des dépendances", () => {
  const echelle = construireEchelle({ debut: "2027-01-04", fin: "2027-01-15", zoom: "jour" });
  const lignes = [
    { cle: "a", index: 0, debut: "2027-01-04", fin: "2027-01-06" },
    { cle: "b", index: 1, debut: "2027-01-07", fin: "2027-01-11" },
    { cle: "c", index: 2, debut: "2027-01-12", fin: "2027-01-14" },
  ];

  it("trace une arête orientée par lien et nomme le type", () => {
    const selection = vi.fn();
    render(
      <DependenciesLayer
        echelle={echelle}
        lignes={lignes}
        liens={[lien("a", "b"), { ...lien("b", "c"), type: 3, decalage: 2, fermete: "souple" }]}
        onSelection={selection}
      />,
    );
    expect(document.querySelectorAll(".gantt-arete")).toHaveLength(2);
    expect(screen.getByText("Prédécesseur → Successeur · Fin-début")).toBeTruthy();
    expect(screen.getByText("Prédécesseur → Successeur · Fin-fin · décalage 2 j · souple")).toBeTruthy();
    expect(document.querySelectorAll("marker")).toHaveLength(4);
    fireEvent.click(document.querySelector(".gantt-arete") as Element);
    expect(selection).toHaveBeenCalledWith("a->b");
  });

  it("compte les dépendances masquées par un groupe replié", () => {
    render(
      <DependenciesLayer
        echelle={echelle}
        lignes={lignes.slice(0, 2)}
        liens={[lien("a", "b"), lien("b", "c")]}
      />,
    );
    expect(document.querySelectorAll(".gantt-arete")).toHaveLength(1);
    expect(screen.getByRole("status").textContent).toContain("1 lien dans un groupe replié.");
  });
});
