import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TaskTreeActions } from "./TaskTreeActions";
import {
  aRetirer,
  coller,
  copier,
  descendre,
  desindenter,
  indenter,
  monter,
} from "../../lib/gantt/taskTree";
import type { Lien, Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string, parent: string | null = null): Tache => ({
  cle,
  nom,
  type: parent ? "tache" : "tache",
  duree: 2,
  parent,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: "2027-01-04",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
});

const taches: Tache[] = [
  { ...tache("lot-a", "Lot A"), type: "groupe", duree: 0 },
  tache("a1", "A1", "lot-a"),
  tache("a2", "A2", "lot-a"),
  { ...tache("lot-b", "Lot B"), type: "groupe", duree: 0 },
  tache("b1", "B1", "lot-b"),
];
const liens: Lien[] = [
  { predecesseur: "a1", successeur: "a2", type: 2, decalage: 0, fermete: "forte" },
  { predecesseur: "a2", successeur: "b1", type: 2, decalage: 1, fermete: "souple" },
];

afterEach(cleanup);

describe("structure", () => {
  it("monte et descend une tâche parmi ses frères seulement", () => {
    expect(monter(taches, "a2").map((valeur) => valeur.cle)).toEqual(["lot-a", "a2", "a1", "lot-b", "b1"]);
    expect(monter(taches, "a1")).toBe(taches);
    expect(descendre(taches, "a1").map((valeur) => valeur.cle)).toEqual(["lot-a", "a2", "a1", "lot-b", "b1"]);
    expect(descendre(taches, "a2")).toBe(taches);
  });

  it("indente sous le frère précédent et désindente vers le grand-parent", () => {
    const indentees = indenter(taches, "a2");
    expect(indentees.find((valeur) => valeur.cle === "a2")?.parent).toBe("a1");
    expect(indenter(taches, "a1")).toBe(taches);
    const remontees = desindenter(taches, "b1");
    expect(remontees.find((valeur) => valeur.cle === "b1")?.parent).toBeNull();
  });
});

describe("copie et retrait", () => {
  it("copie un groupe avec ses descendants et remappe les liens internes", () => {
    const presse = copier(taches, liens, ["lot-a"], "x1");
    expect(presse.taches.map((valeur) => valeur.cle)).toEqual([
      "copie-x1-lot-a",
      "copie-x1-a1",
      "copie-x1-a2",
    ]);
    expect(presse.taches.find((valeur) => valeur.cle === "copie-x1-a1")?.parent).toBe("copie-x1-lot-a");
    expect(presse.liens).toEqual([
      { predecesseur: "copie-x1-a1", successeur: "copie-x1-a2", type: 2, decalage: 0, fermete: "forte" },
    ]);
    expect(presse.externes).toEqual([liens[1]]);
  });

  it("colle en créations et en liens, avec le parent cible pour les racines", () => {
    const presse = copier(taches, liens, ["a1", "a2"], "x2");
    const operations = coller(presse, "lot-b");
    expect(operations).toHaveLength(3);
    expect(operations[0]).toEqual({
      type: "tache_creer",
      valeurs: expect.objectContaining({ cle: "copie-x2-a1", parent: "lot-b" }),
    });
    expect(operations[2]).toEqual({
      type: "lien",
      valeurs: {
        action: "creer",
        predecesseur: "copie-x2-a1",
        successeur: "copie-x2-a2",
        type: 2,
        decalage: 0,
        fermete: "forte",
      },
    });
  });

  it("retire une tâche et tous ses descendants", () => {
    expect(aRetirer(taches, ["lot-a"])).toEqual(["lot-a", "a1", "a2"]);
    expect(aRetirer(taches, ["a1", "b1"])).toEqual(["a1", "b1"]);
  });
});

describe("barre d'actions", () => {
  const monterFn = vi.fn();
  const operations = vi.fn();
  const retirer = vi.fn();

  it("applique les commandes de structure à la sélection", () => {
    render(
      <TaskTreeActions
        taches={taches}
        liens={liens}
        selection={["a2"]}
        onTaches={monterFn}
        onOperations={operations}
        onRetirer={retirer}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Monter" }));
    expect(monterFn).toHaveBeenCalledWith(expect.any(Array), "Tâche montée.");
    fireEvent.click(screen.getByRole("button", { name: "Indenter" }));
    expect(monterFn).toHaveBeenCalledWith(expect.any(Array), "Tâche indentée.");
    expect(monterFn).toHaveBeenCalledTimes(2);
  });

  it("copie, annonce les liens externes et colle les opérations", () => {
    render(
      <TaskTreeActions
        taches={taches}
        liens={liens}
        selection={["a1", "a2"]}
        onTaches={monterFn}
        onOperations={operations}
        onRetirer={retirer}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Copier" }));
    expect(screen.getByRole("status").textContent).toContain("2 tâches copiées");
    expect(screen.getByRole("status").textContent).toContain("1 lien(s) externe(s)");
    fireEvent.click(screen.getByRole("button", { name: "Coller" }));
    expect(operations).toHaveBeenCalledWith(expect.any(Array), "2 tâches collées.");
  });

  it("demande confirmation avant de retirer du brouillon", () => {
    render(
      <TaskTreeActions
        taches={taches}
        liens={liens}
        selection={["lot-a"]}
        onTaches={monterFn}
        onOperations={operations}
        onRetirer={retirer}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retirer du brouillon" }));
    expect(screen.getByRole("alertdialog").textContent).toContain("3 tâches");
    fireEvent.click(screen.getByRole("button", { name: "Retirer" }));
    expect(retirer).toHaveBeenCalledWith(["lot-a", "a1", "a2"]);
  });

  it("désactive les commandes en lecture seule", () => {
    render(
      <TaskTreeActions
        taches={taches}
        liens={liens}
        selection={["a1"]}
        lectureSeule
        onTaches={monterFn}
        onOperations={operations}
        onRetirer={retirer}
      />,
    );
    expect((screen.getByRole("button", { name: "Monter" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Retirer du brouillon" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
