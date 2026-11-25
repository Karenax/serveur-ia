import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { AssignmentEditor } from "./AssignmentEditor";
import type { Affectation, Ressource } from "../../lib/gantt/types";

const ressources: Ressource[] = [
  { cle: "alice", nom: "Alice Martin", role: null, courriel: null, telephone: null, taux: {} },
  { cle: "bruno", nom: "Bruno Petit", role: null, courriel: null, telephone: null, taux: {} },
  { cle: "chloe", nom: "Chloé Roux", role: null, courriel: null, telephone: null, taux: {} },
];

const affectations: Affectation[] = [
  { tache: "t1", ressource: "alice", role: "pilotage", charge: 100, responsable: true },
  { tache: "t1", ressource: "bruno", role: null, charge: 30, responsable: false },
  { tache: "t2", ressource: "chloe", role: null, charge: 100, responsable: false },
];

const tache = { cle: "t1", nom: "Cadrage", responsable: "alice" };

afterEach(cleanup);

describe("affectations", () => {
  it("liste les personnes de la tâche et résume la charge", () => {
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    expect(screen.getByText("Alice Martin")).toBeTruthy();
    expect(screen.getByText("Bruno Petit")).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText(/Charge cumulée/).textContent).toContain("130 %");
    expect(screen.getByText(/au-delà de 100 %/)).toBeTruthy();
    expect(screen.getByText(/Responsable de la tâche : Alice Martin/)).toBeTruthy();
  });

  it("affecte une personne avec sa charge et son rôle", () => {
    const operations = vi.fn();
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={operations}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText("Personne à affecter"), { target: { value: "chloe" } });
    fireEvent.change(screen.getByLabelText("Charge en pourcentage"), { target: { value: "40" } });
    fireEvent.change(screen.getByLabelText("Rôle sur la tâche"), { target: { value: "appui" } });
    fireEvent.click(screen.getByRole("button", { name: "Affecter" }));
    expect(operations).toHaveBeenCalledWith(
      [
        {
          type: "affectation",
          valeurs: {
            action: "creer",
            task_id: "t1",
            resource_id: "chloe",
            load_percent: 40,
            role: "appui",
            responsible: false,
          },
        },
      ],
      "Chloé Roux affectée à 40 %.",
    );
  });

  it("modifie la charge d'une affectation existante", () => {
    const operations = vi.fn();
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={operations}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Modifier l'affectation de Bruno Petit" }));
    expect(screen.getByText(/Affectation de/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Charge en pourcentage"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer l'affectation" }));
    expect(operations).toHaveBeenCalledWith(
      [
        {
          type: "affectation",
          valeurs: {
            action: "modifier",
            task_id: "t1",
            resource_id: "bruno",
            load_percent: 60,
            role: null,
            responsible: false,
          },
        },
      ],
      "Affectation de Bruno Petit modifiée : 60 %.",
    );
  });

  it("déplace la coordination sur une seule personne", () => {
    const operations = vi.fn();
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={operations}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Modifier l'affectation de Bruno Petit" }));
    fireEvent.click(screen.getByLabelText("Coordination de l'affectation"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer l'affectation" }));
    const [operationsEnvoyees, message] = operations.mock.calls[0];
    expect(operationsEnvoyees).toHaveLength(2);
    expect(operationsEnvoyees[0].valeurs).toMatchObject({
      action: "modifier",
      resource_id: "alice",
      responsible: false,
    });
    expect(operationsEnvoyees[1].valeurs).toMatchObject({
      action: "modifier",
      resource_id: "bruno",
      responsible: true,
    });
    expect(message).toContain("coordination");
  });

  it("refuse une charge hors bornes et une personne absente", () => {
    const operations = vi.fn();
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={operations}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Affecter" }));
    expect(screen.getByRole("alert").textContent).toBe("Choisissez la personne à affecter.");
    expect(document.activeElement).toBe(screen.getByLabelText("Personne à affecter"));

    fireEvent.change(screen.getByLabelText("Personne à affecter"), { target: { value: "chloe" } });
    fireEvent.change(screen.getByLabelText("Charge en pourcentage"), { target: { value: "1200" } });
    fireEvent.click(screen.getByRole("button", { name: "Affecter" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "La charge est un pourcentage entre 0 et 1000.",
    );
    expect(operations).not.toHaveBeenCalled();
  });

  it("retire une affectation après confirmation", () => {
    const operations = vi.fn();
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        onOperations={operations}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retirer l'affectation de Bruno Petit" }));
    expect(screen.getByRole("alertdialog").textContent).toContain("Retirer cette affectation ?");
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(operations).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Retirer l'affectation de Bruno Petit" }));
    fireEvent.click(screen.getByRole("button", { name: "Retirer" }));
    expect(operations).toHaveBeenCalledWith(
      [{ type: "affectation", valeurs: { action: "supprimer", task_id: "t1", resource_id: "bruno" } }],
      "Retrait de Bruno Petit : le changement reste dans l'historique de la révision.",
    );
  });

  it("reste consultable sans droits d'écriture", () => {
    render(
      <AssignmentEditor
        tache={tache}
        affectations={affectations}
        ressources={ressources}
        canEdit={false}
        onOperations={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    expect((screen.getByRole("button", { name: "Affecter" }) as HTMLButtonElement).disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Retirer l'affectation de Bruno Petit" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect((screen.getByLabelText("Personne à affecter") as HTMLSelectElement).disabled).toBe(true);
  });
});
