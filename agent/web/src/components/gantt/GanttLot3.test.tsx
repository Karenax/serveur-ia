import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ConflitRevision, ErreurGantt, appliquer, lireDrapeaux, lireEtat, simuler } from "../../lib/gantt/api";
import { apercuSimulation, jalonsSansDate, petitPlanning } from "../../lib/gantt/fixtures";
import type { EtatProjet, ReponseSimulation } from "../../lib/gantt/types";
import { GanttWorkspace } from "./GanttWorkspace";

vi.mock("../../lib/gantt/api", async (importOriginal) => {
  const reel = await importOriginal<typeof import("../../lib/gantt/api")>();
  return {
    ...reel,
    lireEtat: vi.fn(),
    lireDrapeaux: vi.fn(),
    simuler: vi.fn(),
    appliquer: vi.fn(),
  };
});

const capacites = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};

const reponse = (etat: EtatProjet, revision = etat.revision): ReponseSimulation => ({
  ...apercuSimulation(etat),
  revision,
});

beforeEach(() => {
  vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
  vi.mocked(lireDrapeaux).mockResolvedValue(capacites);
  vi.mocked(simuler).mockImplementation(async (_p, corps) => reponse(petitPlanning(), corps.expected_revision));
  vi.mocked(appliquer).mockResolvedValue({ revision: 2 } as never);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.localStorage.clear();
});

/** Ouvre l'aperçu via le formulaire de création. */
async function ouvrirApercu() {
  const bouton = screen.getByRole("button", { name: "Créer une tâche" });
  bouton.focus();
  fireEvent.click(bouton);
  fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Nouvelle étape" } });
  fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
  await screen.findByRole("region", { name: "Aperçu du planning" });
}

describe("lot 3 — cycle d'édition sécurisé", () => {
  it("simuler ne publie rien et un double clic n'applique qu'une fois", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await ouvrirApercu();
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
    expect(screen.getByRole("region", { name: "Diagramme du planning" }).dataset.revision).toBeDefined();
    const appliquerBouton = screen.getByRole("button", { name: "Appliquer" });
    fireEvent.click(appliquerBouton);
    fireEvent.click(appliquerBouton);
    await waitFor(() => expect(vi.mocked(appliquer)).toHaveBeenCalledTimes(1));
    // Une seule révision écrite côté serveur.
    expect(vi.mocked(appliquer).mock.calls[0][1].request_id).toBeTruthy();
    expect(vi.mocked(appliquer).mock.calls[0][1].expected_preview_sha256).toBe("a".repeat(64));
  });

  it("réutilise le même request_id pour rejouer une application échouée", async () => {
    vi.mocked(appliquer).mockRejectedValueOnce(new ErreurGantt(500, "Coupure réseau."));
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await ouvrirApercu();
    fireEvent.click(screen.getByRole("button", { name: "Appliquer" }));
    await screen.findByText("Coupure réseau.");
    fireEvent.click(screen.getByRole("button", { name: "Appliquer" }));
    await waitFor(() => expect(vi.mocked(appliquer)).toHaveBeenCalledTimes(2));
    expect(vi.mocked(appliquer).mock.calls[1][1].request_id).toBe(
      vi.mocked(appliquer).mock.calls[0][1].request_id,
    );
  });

  it("une réponse périmée ne permet aucune application", async () => {
    vi.mocked(simuler).mockImplementation(async () => reponse(petitPlanning(), 99));
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await ouvrirApercu();
    const bouton = screen.getByRole("button", { name: "Appliquer" });
    expect(bouton).toHaveProperty("disabled", true);
    expect(screen.getByText(/révision antérieure/)).toBeTruthy();
    fireEvent.click(bouton);
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
  });

  it("un conflit conserve le brouillon et les écritures de l'autre opérateur", async () => {
    vi.mocked(simuler).mockImplementation(() => Promise.reject(new ConflitRevision("Un autre opérateur a enregistré.")));
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await ouvrirApercu();
    expect(await screen.findByText(/Votre geste est conservé/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Appliquer" })).toHaveProperty("disabled", true);
    expect(screen.getByRole("button", { name: "Actualiser l'aperçu" })).toBeTruthy();
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();
  });

  it("Échap ferme le formulaire et rend le focus au déclencheur", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    const bouton = screen.getByRole("button", { name: "Créer une tâche" });
    bouton.focus();
    fireEvent.click(bouton);
    const form = await screen.findByRole("form", { name: "Nouvelle tâche" });
    fireEvent.keyDown(form, { key: "Escape" });
    expect(screen.queryByRole("form", { name: "Nouvelle tâche" })).toBeNull();
    await waitFor(() => expect(document.activeElement).toBe(bouton));
  });

  it("l'aperçu affiche la livraison avant/après quand elle change", async () => {
    const etat = petitPlanning();
    const simulee: ReponseSimulation = {
      ...apercuSimulation(etat),
      projection: {
        ...etat.projection,
        taches: etat.projection.taches.map((t) =>
          t.cle === "recette" ? { ...t, fin_affichee: "2027-04-15" } : t,
        ),
      },
    };
    vi.mocked(simuler).mockResolvedValue(simulee);
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    await ouvrirApercu();
    const livraison = await screen.findByTestId("livraison");
    expect(livraison.textContent).toContain("Livraison du projet");
    expect(livraison.textContent).toContain("→");
  });

  it("protège le brouillon et ignore sa réponse après annulation", async () => {
    const enAttente: ((r: ReponseSimulation) => void)[] = [];
    vi.mocked(simuler).mockImplementation(
      () =>
        new Promise<ReponseSimulation>((resolve) => {
          enAttente.push(resolve);
        }),
    );
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    // Premier geste : création.
    fireEvent.click(screen.getByRole("button", { name: "Créer une tâche" }));
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Étape A" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalledTimes(1));
    const relier = screen.getByRole("button", { name: "Relier" });
    expect(relier).toHaveProperty("disabled", true);
    fireEvent.click(relier);
    expect(vi.mocked(simuler)).toHaveBeenCalledTimes(1);
    expect(screen.queryByLabelText("Prédécesseur")).toBeNull();
    // Une annulation explicite libère les commandes.
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    fireEvent.click(relier);
    fireEvent.click(screen.getByRole("button", { name: "Choisir dans la liste" }));
    fireEvent.change(screen.getByLabelText("Prédécesseur"), { target: { value: "atelier" } });
    fireEvent.change(screen.getByLabelText("Successeur"), { target: { value: "recette" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalledTimes(2));
    // La réponse du premier geste arrive en retard : elle doit être ignorée.
    const perimee = reponse(petitPlanning());
    perimee.diff.changements[0].message = "RÉPONSE PÉRIMÉE";
    const courante = reponse(petitPlanning());
    courante.diff.changements[0].message = "RÉPONSE COURANTE";
    const variation = courante.diff.changements[0];
    courante.projection = { ...courante.projection,
      taches: courante.projection.taches.map(tache =>
        tache.cle === variation.tache ? { ...tache, debut: variation.apres } : tache) };
    enAttente[0](perimee);
    await waitFor(() => expect(screen.queryByText("RÉPONSE PÉRIMÉE")).toBeNull());
    // La réponse courante s'affiche normalement.
    enAttente[1](courante);
    await screen.findByText("RÉPONSE COURANTE");
  });

  it("sur projet à huit jalons sans date, l'axe reste et rien n'est daté", async () => {
    vi.mocked(lireEtat).mockResolvedValue(jalonsSansDate());
    render(<GanttWorkspace projectId="recette-jalons" />);
    await screen.findByText("Validation du CDC");
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Placer / })).toHaveLength(8));
    expect(document.querySelector(".gantt-timeline")).toBeTruthy();
    expect(document.querySelectorAll(".gantt-barre")).toHaveLength(0);
  });
});
