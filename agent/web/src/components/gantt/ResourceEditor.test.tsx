import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ResourceEditor } from "./ResourceEditor";
import type { Absence, Ressource } from "../../lib/gantt/types";

const ressource = (cle: string, nom: string, options: Partial<Ressource> = {}): Ressource => ({
  cle,
  nom,
  role: null,
  courriel: null,
  telephone: null,
  taux: {},
  ...options,
});

const ressources: Ressource[] = [
  ressource("alice", "Alice Martin", { role: "Chef de projet", taux: { standard: 55 } }),
  ressource("externe-1", "Alice Martin", { role: "Prestataire" }),
];
const absences: Absence[] = [{ ressource: "alice", debut: "2027-02-15", fin: "2027-02-19" }];
const personnes = [{ cle: "personne-alice", nom: "Alice Martin", uuid: "8c1f2d3e-4a5b" }];

afterEach(cleanup);

describe("ressources", () => {
  it("crée une ressource avec ses taux et ses indisponibilités", () => {
    const valider = vi.fn();
    render(
      <ResourceEditor ressources={ressources} absences={absences} onValider={valider} onFermer={vi.fn()} />,
    );
    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Camille Durand" } });
    fireEvent.change(screen.getByLabelText("Rôle"), { target: { value: "Architecte" } });
    fireEvent.change(screen.getByLabelText("Courriel"), { target: { value: "camille@example.test" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un taux" }));
    fireEvent.change(screen.getByLabelText("Taux 1"), { target: { value: "62.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter une indisponibilité" }));
    fireEvent.change(screen.getByLabelText("Début de l'indisponibilité 1"), { target: { value: "2027-03-01" } });
    fireEvent.change(screen.getByLabelText("Fin de l'indisponibilité 1"), { target: { value: "2027-03-05" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la ressource" }));
    expect(valider).toHaveBeenCalledWith({
      action: "creer",
      resource_id: null,
      name: "Camille Durand",
      role: "Architecte",
      contacts: "camille@example.test",
      phone: null,
      active: true,
      rates: { standard: 62.5 },
      absences: [{ debut: "2027-03-01", fin: "2027-03-05" }],
    });
  });

  it("préremplit une ressource existante et l'enregistre", () => {
    const valider = vi.fn();
    render(
      <ResourceEditor ressources={ressources} absences={absences} onValider={valider} onFermer={vi.fn()} />,
    );
    fireEvent.change(screen.getByLabelText("Ressource"), { target: { value: "alice" } });
    expect((screen.getByLabelText("Nom") as HTMLInputElement).value).toBe("Alice Martin");
    expect((screen.getByLabelText("Taux 1") as HTMLInputElement).value).toBe("55");
    expect((screen.getByLabelText("Début de l'indisponibilité 1") as HTMLInputElement).value).toBe("2027-02-15");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la ressource" }));
    expect(valider).toHaveBeenCalledWith(
      expect.objectContaining({
        action: "modifier",
        resource_id: "alice",
        rates: { standard: 55 },
        absences: [{ debut: "2027-02-15", fin: "2027-02-19" }],
      }),
    );
  });

  it("distingue deux ressources homonymes par leur identifiant", () => {
    render(<ResourceEditor ressources={ressources} onValider={vi.fn()} onFermer={vi.fn()} />);
    const options = screen.getAllByRole("option").map((valeur) => valeur.textContent);
    expect(options).toContain("Alice Martin · alice");
    expect(options).toContain("Alice Martin · externe-1");
  });

  it("refuse un nom vide, un taux négatif et une absence inversée", () => {
    const valider = vi.fn();
    render(<ResourceEditor ressources={ressources} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Créer la ressource" }));
    expect(screen.getByRole("alert").textContent).toBe("Saisissez le nom de la ressource.");
    expect(document.activeElement).toBe(screen.getByLabelText("Nom"));

    fireEvent.change(screen.getByLabelText("Nom"), { target: { value: "Camille" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un taux" }));
    fireEvent.change(screen.getByLabelText("Taux 1"), { target: { value: "-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la ressource" }));
    expect(screen.getByRole("alert").textContent).toBe("Un taux est un nombre positif.");

    fireEvent.change(screen.getByLabelText("Taux 1"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter une indisponibilité" }));
    fireEvent.change(screen.getByLabelText("Début de l'indisponibilité 1"), { target: { value: "2027-03-05" } });
    fireEvent.change(screen.getByLabelText("Fin de l'indisponibilité 1"), { target: { value: "2027-03-01" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer la ressource" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "Une indisponibilité se termine avant de commencer.",
    );
    expect(valider).not.toHaveBeenCalled();
  });

  it("archive sans perdre les affectations et le dit", () => {
    const valider = vi.fn();
    render(
      <ResourceEditor ressources={ressources} absences={absences} onValider={valider} onFermer={vi.fn()} />,
    );
    fireEvent.change(screen.getByLabelText("Ressource"), { target: { value: "alice" } });
    fireEvent.click(screen.getByLabelText("Ressource active"));
    expect(screen.getByText(/Archiver conserve les affectations/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la ressource" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({ active: false, action: "modifier" }));
  });

  it("demande confirmation avant de retirer une ressource", () => {
    const valider = vi.fn();
    render(<ResourceEditor ressources={ressources} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Ressource"), { target: { value: "externe-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Retirer la ressource" }));
    expect(screen.getByRole("alertdialog").textContent).toContain("Les affectations existantes");
    fireEvent.click(screen.getByRole("button", { name: "Retirer" }));
    expect(valider).toHaveBeenCalledWith({ action: "supprimer", resource_id: "externe-1" });
  });

  it("lie une personne du référentiel sans confondre ressource externe", () => {
    render(
      <ResourceEditor
        ressources={ressources}
        personnes={personnes}
        onValider={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByLabelText("Personne du référentiel"), {
      target: { value: "personne-alice" },
    });
    expect((screen.getByLabelText("Nom") as HTMLInputElement).value).toBe("Alice Martin");
    expect(screen.getAllByRole("option").map((valeur) => valeur.textContent)).toContain("Ressource externe");
  });
});
