import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { PlanPreview } from "./PlanPreview";
import { descriptionGeste, operationDepuisGeste, operationsDepuisGeste } from "./TimelineInteractions";
import type { ReponseSimulation, Tache } from "../../lib/gantt/types";

const tache = (options: Partial<Tache> = {}): Tache => ({
  cle: "cahier",
  nom: "Rédaction du cahier",
  type: "tache",
  duree: 10,
  parent: "lot",
  contrainte: null,
  avancement: 40,
  priorite: "normale",
  responsable: null,
  debut: "2027-01-11",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
  ...options,
});

const simulation = (options: Partial<ReponseSimulation> = {}): ReponseSimulation => ({
  revision: 14,
  engine_version: "1.0.0",
  preview_sha256: "a".repeat(64),
  projection: {
    format: "kiara.gantt.projection/1",
    origine: "kiara",
    calendrier: {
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
    },
    taches: [],
    liens: [],
    ressources: [],
    affectations: [],
    absences: [],
    avertissements: [],
    source: { fichier: null, octets: null, sha256: null },
  },
  diff: {
    changements: [
      {
        tache: "cahier",
        champ: "debut",
        cause: "lien",
        reference: "atelier",
        avant: "2027-01-11",
        apres: "2027-01-13",
        message: "Début déplacé par le lien fin-début depuis Atelier besoins.",
      },
      {
        tache: "atelier",
        champ: "fin",
        cause: "duree",
        reference: null,
        avant: "2027-01-08",
        apres: "2027-01-12",
        message: "Fin déplacée par la durée.",
      },
    ],
    ajoutees: ["recette"],
    retirees: [],
    tronque: false,
  },
  diagnostics: [],
  alertes: [],
  preview_token: "kga1.jeu",
  taches_impactees: ["cahier", "atelier"],
  ...options,
});

afterEach(cleanup);

describe("gestes vers opérations", () => {
  it("convertit un déplacement et un redimensionnement en tache_modifier", () => {
    expect(operationDepuisGeste({ cle: "cahier", mode: "deplacer", deltaJours: 2 }, tache())).toEqual({
      type: "tache_modifier",
      valeurs: { cle: "cahier", debut: "2027-01-13" },
    });
    expect(operationDepuisGeste({ cle: "cahier", mode: "redimensionner", deltaJours: -3 }, tache())).toEqual({
      type: "tache_modifier",
      valeurs: { cle: "cahier", duree: 7 },
    });
  });

  it("ne produit rien sans changement ou sur un groupe", () => {
    expect(operationDepuisGeste({ cle: "cahier", mode: "deplacer", deltaJours: 0 }, tache())).toBeNull();
    expect(operationDepuisGeste({ cle: "lot", mode: "deplacer", deltaJours: 2 }, tache({ type: "groupe", duree: 0 }))).toBeNull();
    expect(operationsDepuisGeste({ cle: "cahier", mode: "redimensionner", deltaJours: -20 }, tache({ duree: 3 }))).toEqual([
      { type: "tache_modifier", valeurs: { cle: "cahier", duree: 0 } },
    ]);
  });

  it("décrit le geste en français, au futur", () => {
    expect(descriptionGeste({ cle: "cahier", mode: "deplacer", deltaJours: 2 }, tache())).toBe(
      "Rédaction du cahier : début retardé de 2 jours, au 13/01/2027.",
    );
    expect(descriptionGeste({ cle: "cahier", mode: "redimensionner", deltaJours: -3 }, tache())).toBe(
      "Rédaction du cahier : durée de 10 à 7 jours ouvrés.",
    );
  });
});

describe("aperçu du planning", () => {
  it("affiche le dernier jour travaillé de la projection dans le détail", () => {
    const changement = simulation().diff.changements[1];
    const avant = { cle: "atelier", nom: "Atelier", debut: "2027-01-04", fin_affichee: "2027-01-07",
      duree: 4, avancement: 0, jalon: false, contrainte: null, cout_manuel: null };
    const apercu = simulation();
    apercu.diff.changements = [changement];
    apercu.projection.taches = [{ ...avant, fin_affichee: "2027-01-11", duree: 6 }];
    render(<PlanPreview simulation={apercu} projectionAvant={[avant]} onAppliquer={vi.fn()} onAnnuler={vi.fn()} />);
    expect(screen.getByText("07/01/2027")).toBeTruthy();
    expect(screen.getByText("11/01/2027")).toBeTruthy();
    expect(screen.queryByText("12/01/2027")).toBeNull();
  });

  it("montre les changements, leurs raisons et les compteurs", () => {
    render(
      <PlanPreview
        simulation={simulation()}
        taches={[{ cle: "cahier", nom: "Rédaction du cahier" }]}
        onAppliquer={vi.fn()}
        onAnnuler={vi.fn()}
      />,
    );
    expect(screen.getByText("2 dates modifiées · 1 tâche créée")).toBeTruthy();
    expect(screen.getByText("Rédaction du cahier")).toBeTruthy();
    expect(screen.getAllByText("11/01/2027").length).toBeGreaterThan(0);
    expect(screen.getByText("Début déplacé par le lien fin-début depuis Atelier besoins.")).toBeTruthy();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Aperçu du planning" }));
  });

  it("désactive Appliquer sur une alerte bloquante", () => {
    const appliquer = vi.fn();
    render(
      <PlanPreview
        simulation={simulation({
          alertes: [
            { code: "CYCLE", gravite: "bloquant", chemin: "liens", message: "Le lien créerait un cycle." },
          ],
        })}
        onAppliquer={appliquer}
        onAnnuler={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("cycle");
    const bouton = screen.getByRole("button", { name: "Appliquer" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    fireEvent.click(bouton);
    expect(appliquer).not.toHaveBeenCalled();
  });

  it("conserve le geste en conflit et propose de rejouer l'aperçu", () => {
    const actualiser = vi.fn();
    render(
      <PlanPreview
        simulation={simulation()}
        conflit
        onAppliquer={vi.fn()}
        onAnnuler={vi.fn()}
        onActualiser={actualiser}
      />,
    );
    expect(screen.getByText("Le planning a changé depuis l'ouverture. Votre geste est conservé.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Actualiser l'aperçu" }));
    expect(actualiser).toHaveBeenCalled();
  });

  it("applique, annule, revient au déclencheur et rend le focus", () => {
    const appliquer = vi.fn();
    const annuler = vi.fn();
    const declencheur = document.createElement("button");
    document.body.appendChild(declencheur);
    const { rerender } = render(
      <PlanPreview simulation={simulation()} onAppliquer={appliquer} onAnnuler={annuler} />,
    );
    fireEvent.keyDown(screen.getByRole("region", { name: "Aperçu du planning" }), {
      key: "Enter",
      ctrlKey: true,
    });
    expect(appliquer).toHaveBeenCalledTimes(1);
    rerender(
      <PlanPreview
        simulation={simulation()}
        onAppliquer={appliquer}
        onAnnuler={annuler}
        focusRetour={declencheur}
      />,
    );
    fireEvent.keyDown(screen.getByRole("region", { name: "Aperçu du planning" }), { key: "Escape" });
    expect(annuler).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(declencheur);
    declencheur.remove();
  });
});
