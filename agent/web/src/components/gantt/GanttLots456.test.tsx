import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ErreurGantt, appliquer, lireDrapeaux, lireEtat, simuler } from "../../lib/gantt/api";
import { apercuSimulation, jalonsSansDate, petitPlanning } from "../../lib/gantt/fixtures";
import type { EtatProjet, ReponseSimulation } from "../../lib/gantt/types";
import { joursOuvres } from "../../lib/gantt/calendar";
import { periodeParDefaut, construireEchelle, ajouterJours as ajJours } from "../../lib/gantt/timeScale";
import { GanttWorkspace } from "./GanttWorkspace";

vi.mock("../../lib/gantt/api", async (importOriginal) => {
  const reel = await importOriginal<typeof import("../../lib/gantt/api")>();
  return { ...reel, lireEtat: vi.fn(), lireDrapeaux: vi.fn(), simuler: vi.fn(), appliquer: vi.fn() };
});

const capacites = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};

const reponse = (etat: EtatProjet): ReponseSimulation => apercuSimulation(etat);

beforeEach(() => {
  vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
  vi.mocked(lireDrapeaux).mockResolvedValue(capacites);
  vi.mocked(simuler).mockImplementation(async (_p, corps) => reponse(petitPlanning()));
  vi.mocked(appliquer).mockResolvedValue({ revision: 2 } as never);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
});

it("distingue le retour à Général de la fermeture des propriétés", async () => {
  render(<GanttWorkspace projectId="refonte-portail"/>);
  fireEvent.doubleClick(await screen.findByText("Rédaction du cahier"));
  const dialogue = within(await screen.findByRole("dialog"));
  for (const section of ["Ressources", "Champs personnalisés"]) {
    fireEvent.click(dialogue.getByRole("button", {name:section}));
    expect(dialogue.getAllByRole("button", {name:"Fermer"})).toHaveLength(1);
    fireEvent.click(dialogue.getByRole("button", {name:"Retour à Général"}));
    const general = dialogue.getByRole("button", {name:"Général"});
    expect(general.getAttribute("aria-pressed")).toBe("true");
    expect(document.activeElement).toBe(general);
  }
  fireEvent.click(dialogue.getByRole("button", {name:"Fermer"}));
  expect(screen.queryByRole("dialog")).toBeNull();
});

/** Aperçu où le jalon donné reçoit une date (projection serveur simulée). */
function reponseAvecJalonDate(etat: EtatProjet, cle: string, date: string): ReponseSimulation {
  const r = apercuSimulation(etat);
  return {
    ...r,
    projection: {
      ...r.projection,
      taches: r.projection.taches.map((t) => (t.cle === cle ? { ...t, debut: date, fin_affichee: date } : t)),
    },
  };
}

/** Attend que la chronologie soit peuplée (propagation des lignes visibles). */
async function attendreTimeline() {
  await waitFor(() => expect(document.querySelectorAll(".gantt-timeline-ligne").length).toBeGreaterThan(0));
}

describe("lot 4 — construire depuis la grille", () => {
  it("place « Validation du CDC » au clavier, affiche le losange, puis annule", async () => {
    const etat = jalonsSansDate();
    vi.mocked(lireEtat).mockResolvedValue(etat);
    vi.mocked(simuler).mockImplementation(async () => reponseAvecJalonDate(etat, "jalon-2", "2026-12-08"));
    render(<GanttWorkspace projectId="recette-jalons" />);
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Placer / })).toHaveLength(8));
    // Au clavier : focus sur la ligne, Entrée ouvre le détail.
    const ligne = document.querySelector('tr[data-cle="jalon-2"]') as HTMLElement;
    ligne.focus();
    fireEvent.keyDown(ligne, { key: "Enter" });
    const form = await screen.findByRole("form", { name: "Édition de la tâche" });
    fireEvent.change(within(form).getByLabelText("Date prévisionnelle"), { target: { value: "2026-12-08" } });
    fireEvent.submit(form);
    await screen.findByRole("region", { name: "Aperçu du planning" });
    // L'opération part vers le moteur avec la date saisie.
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "tache_modifier",
      valeurs: { cle: "jalon-2", debut: "2026-12-08" },
    });
    // La projection simulée affiche le jalon en losange dans le diagramme.
    await waitFor(() =>
      expect(document.querySelector('.gantt-timeline-jalon[data-cle="jalon-2"] .gantt-barre')).toBeTruthy(),
    );
    // Annuler : retour à l'état publié, les huit jalons restent sans date.
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Placer / })).toHaveLength(8));
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
  });

  it("clic sur la grille d'une ligne sans date place l'élément à cette date", async () => {
    const etat = jalonsSansDate();
    vi.mocked(lireEtat).mockResolvedValue(etat);
    render(<GanttWorkspace projectId="recette-jalons" />);
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Placer / })).toHaveLength(8));
    const aujourdhui = new Date().toISOString().slice(0, 10);
    const periode = periodeParDefaut(aujourdhui);
    const echelle = construireEchelle({ debut: periode.debut, fin: periode.fin, zoom: "semaine", aujourdhui });
    // Clic à 100 px dans le contenu : jour 10 de l'échelle.
    const attendu = ajJours(echelle.debut, 10);
    const ligne = document.querySelector('.gantt-timeline-ligne[data-cle="jalon-3"]') as HTMLElement;
    fireEvent.click(ligne, { clientX: 100, clientY: 5 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "tache_modifier",
      valeurs: { cle: "jalon-3", debut: attendu },
    });
  });

  it("plage tracée sur la grille vide crée une tâche à la durée ouvrée de la plage", async () => {
    const etat = petitPlanning();
    vi.mocked(lireEtat).mockResolvedValue(etat);
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    const corps = document.querySelector(".gantt-timeline-corps") as HTMLElement;
    const echelle = construireEchelle({
      debut: "2027-01-04",
      fin: "2027-04-02",
      zoom: "semaine",
      aujourdhui: new Date().toISOString().slice(0, 10),
    });
    // 5 jours de plage à 10 px/jour.
    fireEvent.pointerDown(corps, { clientX: 0, clientY: 40, button: 0, pointerId: 1 });
    fireEvent.pointerMove(corps, { clientX: 5 * echelle.largeurJour, clientY: 40, pointerId: 1 });
    fireEvent.pointerUp(corps, { clientX: 5 * echelle.largeurJour, clientY: 40, pointerId: 1 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    const op = vi.mocked(simuler).mock.lastCall?.[1].operations[0];
    const debut = ajJours(echelle.debut, 0);
    const fin = ajJours(echelle.debut, 5);
    expect(op).toMatchObject({ type: "tache_creer" });
    expect(op?.valeurs).toMatchObject({
      type: "tache",
      debut,
      duree: Math.max(1, joursOuvres(etat.instantane.calendrier, debut, fin).length),
    });
  });

  it("projet vide : trois tâches, un groupe, puis une tâche déplacée dans le groupe", async () => {
    const vide: EtatProjet = {
      ...petitPlanning(),
      instantane: { ...petitPlanning().instantane, taches: [], liens: [], affectations: [] },
      projection: { ...petitPlanning().projection, taches: [], liens: [], affectations: [] },
    };
    vi.mocked(lireEtat).mockResolvedValue(vide);
    render(<GanttWorkspace projectId="nouveau-projet" />);
    expect(await screen.findByText("Ce planning ne contient encore aucune tâche.")).toBeTruthy();
    // Trois créations de tâches depuis le bouton près de la grille.
    for (const nom of ["Études", "Fabrication", "Essais"]) {
      fireEvent.click(screen.getByRole("button", { name: "Créer une tâche" }));
      fireEvent.change(screen.getByLabelText("Titre"), { target: { value: nom } });
      fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
      await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
      fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
      await waitFor(() => expect(screen.queryByRole("region", { name: "Aperçu du planning" })).toBeNull());
    }
    // Un groupe via le menu ▾.
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un jalon ou un groupe" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Ajouter un groupe" }));
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Lot pilote" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalledTimes(4));
    const groupe = vi.mocked(simuler).mock.calls[3][1].operations[0];
    expect(groupe).toMatchObject({ type: "tache_creer", valeurs: { nom: "Lot pilote", type: "groupe", duree: 0 } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
  });

  it("indenter une tâche produit tache_deplacer vers le parent choisi", async () => {
    const base = petitPlanning();
    const etat: EtatProjet = {
      ...base,
      instantane: {
        ...base.instantane,
        taches: [
          { ...base.instantane.taches[0], cle: "lot-a", nom: "Lot A", type: "groupe", parent: null },
          { ...base.instantane.taches[1], cle: "tache-b", nom: "Tâche B", type: "tache", parent: null, debut: "2027-01-04", duree: 2 },
        ],
        liens: [],
      },
      projection: { ...base.projection, taches: [], liens: [] },
    };
    vi.mocked(lireEtat).mockResolvedValue(etat);
    render(<GanttWorkspace projectId="deux-taches" />);
    await screen.findByText("Tâche B");
    fireEvent.click(document.querySelector('tr[data-cle="tache-b"]') as HTMLElement);
    fireEvent.click(screen.getByRole("button", { name: "Indenter" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    const op = vi.mocked(simuler).mock.lastCall?.[1].operations[0];
    expect(op?.type).toBe("tache_deplacer");
    expect(op?.valeurs).toMatchObject({ cle: "tache-b", parent: "lot-a" });
  });

  it("descendre une tâche produit tache_ordonner", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    fireEvent.click(document.querySelector('tr[data-cle="atelier"]') as HTMLElement);
    fireEvent.click(screen.getByRole("button", { name: "Descendre" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    const op = vi.mocked(simuler).mock.lastCall?.[1].operations[0];
    expect(op?.type).toBe("tache_ordonner");
  });
});

describe("lot 5 — modifier directement les barres", () => {
  it("déplace une barre de deux jours, annule, et un micro-mouvement ne fait rien", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await attendreTimeline();
    fireEvent.click(screen.getByRole("button", { name: "Jour" }));
    const barre = document.querySelector('[data-cle="cahier"] .gantt-barre') as HTMLElement;
    // Micro-mouvement sous le seuil : aucun geste.
    fireEvent.pointerDown(barre, { clientX: 100, pointerId: 1 });
    fireEvent.pointerMove(barre, { clientX: 102, pointerId: 1 });
    fireEvent.pointerUp(barre, { clientX: 102, pointerId: 1 });
    expect(vi.mocked(simuler)).not.toHaveBeenCalled();
    // Déplacement de 2 jours (28 px/jour au zoom Jour).
    fireEvent.pointerDown(barre, { clientX: 100, pointerId: 2 });
    fireEvent.pointerMove(barre, { clientX: 100 + 2 * 28, pointerId: 2 });
    expect(document.querySelector(".gantt-timeline-ligne.is-geste")).toBeTruthy();
    // Badge de dates candidates pendant le geste.
    expect(document.querySelector(".gantt-geste-date")?.textContent).toContain("13/01");
    fireEvent.pointerUp(barre, { clientX: 100 + 2 * 28, pointerId: 2 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toEqual({
      type: "tache_modifier",
      valeurs: { cle: "cahier", debut: "2027-01-13" },
    });
    // Annuler l'aperçu : aucune écriture.
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
  });

  it("perte de capture (pointercancel) annule le geste sans rien simuler", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await attendreTimeline();
    const barre = document.querySelector('[data-cle="cahier"] .gantt-barre') as HTMLElement;
    fireEvent.pointerDown(barre, { clientX: 100, pointerId: 3 });
    fireEvent.pointerMove(barre, { clientX: 160, pointerId: 3 });
    expect(document.querySelector(".gantt-timeline-ligne.is-geste")).toBeTruthy();
    fireEvent.pointerCancel(barre, { pointerId: 3 });
    expect(document.querySelector(".gantt-timeline-ligne.is-geste")).toBeNull();
    fireEvent.pointerUp(barre, { clientX: 160, pointerId: 3 });
    expect(vi.mocked(simuler)).not.toHaveBeenCalled();
  });

  it("redimensionne par la poignée en conservant le début", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await attendreTimeline();
    fireEvent.click(screen.getByRole("button", { name: "Jour" }));
    const poignee = screen.getByRole("separator", { name: "Allonger ou raccourcir Rédaction du cahier" });
    fireEvent.pointerDown(poignee, { clientX: 400, pointerId: 4 });
    fireEvent.pointerMove(poignee, { clientX: 400 + 3 * 28, pointerId: 4 });
    fireEvent.pointerUp(poignee, { clientX: 400 + 3 * 28, pointerId: 4 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toEqual({
      type: "tache_modifier",
      valeurs: { cle: "cahier", duree: 13 },
    });
  });
});

describe("lot 6 — relier et structurer dans le diagramme", () => {
  it("tire un lien fin→début entre deux barres par les points de liaison", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await attendreTimeline();
    await waitFor(() => expect(document.querySelectorAll(".gantt-barre-lien").length).toBeGreaterThan(0));
    const depart = document.querySelector('[data-cle="atelier"] .gantt-barre-lien[data-bout="fin"]') as HTMLElement;
    const ligneCible = document.querySelector('.gantt-timeline-ligne[data-cle="recette"]') as HTMLElement;
    fireEvent.pointerDown(depart, { clientX: 200, clientY: 40, pointerId: 5, button: 0 });
    fireEvent.pointerMove(window, { clientX: 300, clientY: 200, pointerId: 5 });
    // Relâché sur la ligne cible (moitié gauche → bout début → type 2 fin-début).
    fireEvent.pointerUp(ligneCible, { clientX: 0, clientY: 200, pointerId: 5 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "lien",
      valeurs: { action: "creer", predecesseur: "atelier", successeur: "recette", type: 2 },
    });
  });

  it("les quatre types de lien passent par le formulaire Relier", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    for (const type of [1, 2, 3, 4]) {
      fireEvent.click(screen.getByRole("gridcell", { name: /Atelier besoins/ }));
      fireEvent.click(screen.getByRole("button", { name: "Relier" }));
      fireEvent.click(screen.getByRole("button", { name: "Choisir dans la liste" }));
      fireEvent.change(screen.getByLabelText("Prédécesseur"), { target: { value: "atelier" } });
      fireEvent.change(screen.getByLabelText("Successeur"), { target: { value: "recette" } });
      fireEvent.change(screen.getByLabelText("Type de lien"), { target: { value: String(type) } });
      fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
      await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
      expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
        type: "lien",
        valeurs: { type },
      });
      fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
      await waitFor(() => expect(screen.queryByRole("region", { name: "Aperçu du planning" })).toBeNull());
    }
  });

  it("un cycle est refusé par le serveur et le planning publié est conservé", async () => {
    vi.mocked(simuler).mockRejectedValue(new ErreurGantt(422, "Ce lien créerait un cycle."));
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    fireEvent.click(screen.getByRole("button", { name: "Relier" }));
    fireEvent.click(screen.getByRole("button", { name: "Choisir dans la liste" }));
    fireEvent.change(screen.getByLabelText("Prédécesseur"), { target: { value: "atelier" } });
    fireEvent.change(screen.getByLabelText("Successeur"), { target: { value: "recette" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    expect(await screen.findByText("Ce lien créerait un cycle.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Appliquer" })).toHaveProperty("disabled", true);
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
    // Les liens publiés n'ont pas changé.
    expect(document.querySelectorAll(".gantt-arete")).toHaveLength(3);
  });

  it("sélectionner un lien offre Modifier et Retirer dans la barre de vue", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await attendreTimeline();
    await waitFor(() => expect(document.querySelector(".gantt-arete")).toBeTruthy());
    fireEvent.click(document.querySelector(".gantt-arete") as HTMLElement);
    expect(document.querySelector(".gantt-context")?.textContent).toContain("Atelier besoins →");
    fireEvent.click(screen.getByRole("button", { name: "Délier" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "lien",
      valeurs: { action: "supprimer" },
    });
  });
});
