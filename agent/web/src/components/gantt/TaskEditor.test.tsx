import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TaskEditor, validerTache } from "./TaskEditor";
import type { Tache } from "../../lib/gantt/types";

const tache = (options: Partial<Tache> = {}): Tache => ({
  cle: "t1",
  nom: "Rédaction du cahier",
  type: "tache",
  duree: 10,
  parent: "lot",
  contrainte: null,
  avancement: 40,
  priorite: "haute",
  responsable: "alice",
  debut: "2027-01-11",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
  ...options,
});

const responsables = [{ cle: "alice", nom: "Alice Martin" }];

afterEach(cleanup);

describe("validation des champs", () => {
  it("accepte une tâche complète", () => {
    expect(
      validerTache({
        title: "Études",
        duration_days: 5,
        start_date: "2027-01-04",
        constraint_code: null,
        constraint_date: null,
        priority: "normale",
        responsible_id: null,
      }),
    ).toEqual({});
  });

  it("refuse un titre vide, une durée hors bornes et une date invalide", () => {
    const erreurs = validerTache({
      title: "  ",
      duration_days: 10_001,
      start_date: "2027-02-30",
      constraint_code: null,
      constraint_date: null,
      priority: "normale",
      responsible_id: null,
    });
    expect(erreurs.title).toBe("Saisissez un titre.");
    expect(erreurs.duration_days).toContain("0 à 10 000");
    expect(erreurs.start_date).toBe("La date de début doit être une date valide.");
  });

  it("exige une date avec la contrainte et un type avec la date", () => {
    expect(
      validerTache({
        title: "Études",
        duration_days: 5,
        start_date: null,
        constraint_code: 1,
        constraint_date: null,
        priority: "normale",
        responsible_id: null,
      }).constraint,
    ).toBe("Une contrainte exige une date.");
    expect(
      validerTache({
        title: "Études",
        duration_days: 5,
        start_date: null,
        constraint_code: null,
        constraint_date: "2027-01-04",
        priority: "normale",
        responsible_id: null,
      }).constraint,
    ).toBe("Choisissez le type de contrainte qui porte cette date.");
  });
});

describe("formulaire de tâche", () => {
  it("préremplit la tâche et rend les champs du contrat", () => {
    render(<TaskEditor tache={tache()} responsables={responsables} onValider={vi.fn()} onFermer={vi.fn()} />);
    expect((screen.getByLabelText("Titre") as HTMLInputElement).value).toBe("Rédaction du cahier");
    expect((screen.getByLabelText("Durée en jours ouvrés") as HTMLInputElement).value).toBe("10");
    expect((screen.getByLabelText("Début") as HTMLInputElement).value).toBe("2027-01-11");
    expect((screen.getByLabelText("Priorité") as HTMLSelectElement).value).toBe("haute");
    expect((screen.getByLabelText("Responsable") as HTMLSelectElement).value).toBe("alice");
    expect(screen.getByLabelText("Avancement (%)")).toBeTruthy();
  });

  it("crée une tâche et rend les champs validés", () => {
    const valider = vi.fn();
    render(<TaskEditor responsables={responsables} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Nouvelle tâche" } });
    fireEvent.change(screen.getByLabelText("Durée en jours ouvrés"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Début"), { target: { value: "2027-02-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));
    expect(valider).toHaveBeenCalledWith(
      {
        title: "Nouvelle tâche",
        duration_days: 3,
        type: "tache",
        start_date: "2027-02-01",
        constraint_code: null,
        constraint_date: null,
        priority: "normale",
        responsible_id: null,
      },
      "creer",
    );
  });

  it("ramène le focus sur le titre vide puis sur la durée", () => {
    const valider = vi.fn();
    render(<TaskEditor onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));
    expect(screen.getByRole("alert").textContent).toBe("Saisissez un titre.");
    expect(document.activeElement).toBe(screen.getByLabelText("Titre"));
    expect(valider).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Études" } });
    fireEvent.change(screen.getByLabelText("Durée en jours ouvrés"), { target: { value: "-2" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));
    expect(document.activeElement).toBe(screen.getByLabelText("Durée en jours ouvrés"));
    expect(valider).not.toHaveBeenCalled();
  });

  it("signale une contrainte sans date et focalise le type", () => {
    const valider = vi.fn();
    render(<TaskEditor onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Études" } });
    fireEvent.change(screen.getByLabelText("Contrainte"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la tâche" }));
    expect(screen.getByRole("alert").textContent).toBe("Une contrainte exige une date.");
    expect(document.activeElement).toBe(screen.getByLabelText("Contrainte"));
    expect(valider).not.toHaveBeenCalled();
  });

  it("convertit une tâche en jalon avec une durée nulle", () => {
    const valider = vi.fn();
    render(<TaskEditor tache={tache({ duree: 4 })} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Convertir en jalon" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({ duration_days: 0 }), "jalon");
  });

  it("ne propose ni type jalon ni conversion sur un projet", () => {
    const valider = vi.fn();
    render(<TaskEditor autoriserJalons={false} onValider={valider} onFermer={vi.fn()} />);
    expect(screen.queryByRole("option", { name: "Jalon" })).toBeNull();
    cleanup();
    render(<TaskEditor tache={tache({ duree: 4 })} autoriserJalons={false}
      onValider={valider} onFermer={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Convertir en jalon" })).toBeNull();
  });

  it("duplique sans modifier la tâche d'origine", () => {
    const valider = vi.fn();
    const origine = tache();
    const copie = { ...origine };
    render(<TaskEditor tache={origine} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Rédaction du cahier bis" } });
    fireEvent.click(screen.getByRole("button", { name: "Dupliquer" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({ title: "Rédaction du cahier bis" }), "dupliquer");
    expect(origine).toEqual(copie);
  });

  it("refuse d'éditer la durée d'une tâche récapitulative", () => {
    const valider = vi.fn();
    render(<TaskEditor tache={tache({ type: "groupe", duree: 0 })} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la tâche" }));
    expect(screen.getByRole("status").textContent).toContain("tâche récapitulative");
    expect(valider).not.toHaveBeenCalled();
  });

  it("ferme par Échap ou par Annuler", () => {
    const fermer = vi.fn();
    render(<TaskEditor onValider={vi.fn()} onFermer={fermer} />);
    fireEvent.keyDown(screen.getByRole("form", { name: "Nouvelle tâche" }), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(fermer).toHaveBeenCalledTimes(2);
  });
});
