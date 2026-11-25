import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CalendarEditor } from "./CalendarEditor";
import { ChartSettings, REGLAGES_VIDES } from "./ChartSettings";
import type { Calendrier } from "../../lib/gantt/types";
import { incidence, joursOuvres } from "../../lib/gantt/calendar";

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
  feries: ["2027-01-01"],
};

const rendre = (options: Partial<Parameters<typeof CalendarEditor>[0]> = {}) =>
  render(
    <CalendarEditor
      calendrier={calendrier}
      debutProjet="2027-02-15"
      finProjet="2027-02-26"
      onValider={vi.fn()}
      onFermer={vi.fn()}
      {...options}
    />,
  );

afterEach(cleanup);

describe("calendrier du projet", () => {
  it("compte les jours ouvrés selon la semaine type et les fériés", () => {
    expect(joursOuvres(calendrier, "2027-02-15", "2027-02-19")).toHaveLength(5);
    expect(joursOuvres(calendrier, "2027-02-20", "2027-02-21")).toHaveLength(0);
    expect(
      joursOuvres({ ...calendrier, feries: ["2027-02-17"] }, "2027-02-15", "2027-02-19"),
    ).toHaveLength(4);
  });

  it("rend le samedi travaillé et montre l'incidence", () => {
    const valider = vi.fn();
    rendre({ onValider: valider });
    fireEvent.click(screen.getByLabelText("Samedi"));
    expect(screen.getByRole("status").textContent).toContain(
      "Le calendrier ajoute 1 jour(s) ouvré(s)",
    );
    expect(screen.getByRole("status").textContent).toContain("10 jour(s) ouvré(s) avant, 11 après");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le calendrier" }));
    expect(valider).toHaveBeenCalledWith(expect.objectContaining({
      semaine: expect.objectContaining({ samedi: true }),
    }));
  });

  it("ajoute un jour férié après validation", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Ajouter un jour férié"), {
      target: { value: "2027-02-17" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByText("17/02/2027")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("retire 1 jour(s) ouvré(s)");
  });

  it("refuse une date invalide et un doublon", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Ajouter un jour férié"), {
      target: { value: "2027-02-17" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    fireEvent.change(screen.getByLabelText("Ajouter un jour férié"), {
      target: { value: "2027-02-17" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("alert").textContent).toBe("2027-02-17 est déjà férié.");
  });

  it("retire un jour férié de la liste", () => {
    rendre();
    fireEvent.click(screen.getByRole("button", { name: "Retirer le 2027-01-01" }));
    expect(screen.getByText("Aucun jour férié déclaré.")).toBeTruthy();
  });

  it("désactive l'enregistrement tant que rien ne change", () => {
    rendre();
    const bouton = screen.getByRole("button", { name: "Enregistrer le calendrier" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText("Vendredi"));
    expect((screen.getByRole("button", { name: "Enregistrer le calendrier" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("explique l'absence de période connue", () => {
    rendre({ debutProjet: null, finProjet: null });
    expect(screen.getByText(/L'incidence s'affiche dès que le projet a une période connue/)).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("reste consultable sans droits d'écriture", () => {
    rendre({ canEdit: false });
    expect((screen.getByLabelText("Samedi") as HTMLInputElement).disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Enregistrer le calendrier" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("calcule une incidence nulle quand le calendrier ne change pas", () => {
    const resultat = incidence(calendrier, calendrier, "2027-02-15", "2027-02-26");
    expect(resultat.ecart).toBe(0);
    expect(resultat.phrase).toBe("Le nombre de jours ouvrés ne change pas sur cette période.");
  });
});


describe("réglages du diagramme", () => {
  it("applique repères, colonnes et période fixe", () => {
    const valider = vi.fn();
    render(<ChartSettings reglages={REGLAGES_VIDES} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Ligne d'aujourd'hui"));
    fireEvent.click(screen.getByLabelText("Réglages du diagramme"));
    fireEvent.click(screen.getByLabelText("Avancement"));
    fireEvent.click(screen.getByLabelText("Fixe"));
    fireEvent.change(screen.getByLabelText("Début de période"), { target: { value: "2027-02-01" } });
    fireEvent.change(screen.getByLabelText("Fin de période"), { target: { value: "2027-02-28" } });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer les réglages" }));
    expect(valider).toHaveBeenCalledWith(
      expect.objectContaining({
        aujourdhui: false,
        periode: "fixe",
        debut: "2027-02-01",
        fin: "2027-02-28",
        champs: expect.arrayContaining(["debut", "avancement"]),
      }),
    );
  });

  it("refuse une période fixe incomplète et une liste de colonnes vide", () => {
    render(<ChartSettings reglages={REGLAGES_VIDES} onValider={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Fixe"));
    fireEvent.click(screen.getByRole("button", { name: "Appliquer les réglages" }));
    expect(screen.getByRole("alert").textContent).toBe("Une période fixe demande un début et une fin.");
    expect(document.activeElement).toBe(screen.getByLabelText("Début de période"));

    fireEvent.click(screen.getByLabelText("Calculée sur les tâches"));
    for (const libelle of ["Début", "Fin", "Durée", "Responsable"]) {
      fireEvent.click(screen.getByLabelText(libelle));
    }
    fireEvent.click(screen.getByRole("button", { name: "Appliquer les réglages" }));
    expect(screen.getByRole("alert").textContent).toBe("Gardez au moins une colonne affichée.");
  });
});
