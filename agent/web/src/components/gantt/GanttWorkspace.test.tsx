import { planningApi, type Baseline } from "../../lib/projectPlanning";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import {
  approuverProposition,
  lireDrapeaux,
  lireEtat,
  refuserProposition,
  revoirProposition,
} from "../../lib/gantt/api";
import { petitPlanning } from "../../lib/gantt/fixtures";
import type { EtatProjet } from "../../lib/gantt/types";
import { GanttWorkspace } from "./GanttWorkspace";

vi.mock("../../lib/gantt/api", async (importOriginal) => {
  const reel = await importOriginal<typeof import("../../lib/gantt/api")>();
  return {
    ...reel,
    lireEtat: vi.fn(),
    lireDrapeaux: vi.fn(),
    revoirProposition: vi.fn(),
    approuverProposition: vi.fn(),
    refuserProposition: vi.fn(),
  };
});

const etatParDefaut = petitPlanning();
const capacites = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};

beforeEach(() => {
  vi.mocked(lireEtat).mockResolvedValue(etatParDefaut);
  vi.mocked(lireDrapeaux).mockResolvedValue(capacites);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

/** Ouvre le menu « Vue » de la barre de commandes, où vivent les panneaux de réglage. */
function ouvrirMenuVue() {
  fireEvent.click(screen.getByRole("button", { name: /Vue/ }));
}

describe("montage de la vue Diagramme", () => {
  it("affiche le bandeau, la révision et les tâches avec leur hiérarchie", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    expect(await screen.findByText("Rédaction du cahier")).toBeTruthy();
    expect(screen.getByText(/Lot cadrage/)).toBeTruthy();
    expect(screen.getByRole("gridcell", { name: /Comité de validation/ })).toBeTruthy();
    expect(screen.getByRole("region", { name: "Diagramme du planning" }).dataset.revision).toBeDefined();
    expect(screen.getByRole("treegrid").querySelectorAll("tbody tr")).toHaveLength(7);
    expect(screen.getAllByText("04/01/2027").length).toBeGreaterThan(0);
  });

  it("n'interroge le serveur que lorsque la vue est active", async () => {
    render(<GanttWorkspace projectId="refonte-portail" active={false} />);
    expect(vi.mocked(lireEtat)).not.toHaveBeenCalled();
    expect(vi.mocked(lireDrapeaux)).not.toHaveBeenCalled();
  });

  it("montre l'état vide avec un axe de chronologie et la commande d'ajout", async () => {
    const vide: EtatProjet = {
      ...etatParDefaut,
      instantane: { ...etatParDefaut.instantane, taches: [], liens: [], affectations: [] },
      projection: { ...etatParDefaut.projection, taches: [], liens: [], affectations: [] },
    };
    vi.mocked(lireEtat).mockResolvedValue(vide);
    render(<GanttWorkspace projectId="nouveau-projet" />);
    expect(await screen.findByText("Ce planning ne contient encore aucune tâche.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(document.querySelector(".gantt-timeline")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Créer une tâche" })).toBeTruthy();
  });

  it("ne propose pas d'ajouter un jalon sur un projet", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un groupe" }));
    expect(screen.getByRole("menuitem", { name: "Ajouter un groupe" })).toBeTruthy();
    expect(screen.queryByRole("menuitem", { name: "Ajouter un jalon" })).toBeNull();
  });

  it("annonce la consultation seule quand l'écriture est refusée", async () => {
    vi.mocked(lireDrapeaux).mockResolvedValue({ ...capacites, can_edit: false, can_simulate: false });
    render(<GanttWorkspace projectId="refonte-portail" />);
    expect(
      await screen.findByText("Consultation seule : le planning ne peut pas être modifié."),
    ).toBeTruthy();
  });

  it("affiche un motif d'erreur et permet de réessayer", async () => {
    vi.mocked(lireEtat).mockRejectedValueOnce(new Error("Planning inaccessible."));
    render(<GanttWorkspace projectId="refonte-portail" />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Planning inaccessible.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    expect(await screen.findByText("Rédaction du cahier")).toBeTruthy();
  });

  it("ignore la réponse du projet précédent après un changement de projet", async () => {
    const second: EtatProjet = {
      ...etatParDefaut,
      revision: 9,
      instantane: { ...etatParDefaut.instantane, taches: etatParDefaut.instantane.taches.slice(0, 2) },
      projection: { ...etatParDefaut.projection, taches: etatParDefaut.projection.taches.slice(0, 2) },
    };
    const resolues = new Map<string, (etat: EtatProjet) => void>();
    vi.mocked(lireEtat).mockImplementation(
      (projectId, options) =>
        new Promise<EtatProjet>((resolve, reject) => {
          resolues.set(projectId, resolve);
          options?.signal?.addEventListener("abort", () => {
            const erreur = new Error("aborted");
            erreur.name = "AbortError";
            reject(erreur);
          });
        }),
    );
    const { rerender } = render(<GanttWorkspace projectId="premier" />);
    rerender(<GanttWorkspace projectId="second" />);
    await act(async () => {
      resolues.get("second")?.(second);
    });
    await waitFor(() =>
      expect(screen.getByRole("treegrid").querySelectorAll("tbody tr")).toHaveLength(2),
    );
    await act(async () => {
      resolues.get("premier")?.(etatParDefaut);
    });
    expect(screen.getByRole("treegrid").querySelectorAll("tbody tr")).toHaveLength(2);
    const tableau = screen.getByRole("treegrid", { name: "Tâches du planning" });
    expect(within(tableau).getAllByRole("row")).toHaveLength(3);
  });
});

describe("réglages d'affichage mémorisés", () => {
  it("retrouve les réglages du diagramme après remontage", async () => {
    window.localStorage.clear();
    const premier = render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Réglages" }));
    const zone = screen.getByLabelText("Réglages du diagramme");
    fireEvent.click(within(zone).getByLabelText("Jalons"));
    fireEvent.click(within(zone).getByRole("button", { name: "Appliquer les réglages" }));
    expect(screen.getByText("Réglages d'affichage mémorisés pour ce projet.")).toBeTruthy();
    premier.unmount();

    render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Réglages" }));
    const reprise = within(screen.getByLabelText("Réglages du diagramme")).getByLabelText("Jalons");
    expect((reprise as HTMLInputElement).checked).toBe(false);
  });

  it("garde les réglages d'un projet pour lui seul", async () => {
    window.localStorage.clear();
    const premier = render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Réglages" }));
    const zone = screen.getByLabelText("Réglages du diagramme");
    fireEvent.click(within(zone).getByLabelText("Jalons"));
    fireEvent.click(within(zone).getByRole("button", { name: "Appliquer les réglages" }));
    premier.unmount();

    render(<GanttWorkspace projectId="autre-projet" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Réglages" }));
    const autre = within(screen.getByLabelText("Réglages du diagramme")).getByLabelText("Jalons");
    expect((autre as HTMLInputElement).checked).toBe(true);
  });

  it("retrouve les colonnes calculées après remontage", async () => {
    window.localStorage.clear();
    const premier = render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Formules" }));
    const zone = screen.getByLabelText("Colonnes calculées");
    fireEvent.change(within(zone).getByLabelText("Nom de la colonne"), {
      target: { value: "marge" },
    });
    fireEvent.change(within(zone).getByLabelText("Expression"), {
      target: { value: "duree * 2" },
    });
    fireEvent.click(within(zone).getByRole("button", { name: "Ajouter" }));
    fireEvent.click(within(zone).getByRole("button", { name: "Enregistrer les colonnes" }));
    expect(screen.getByText("1 colonne calculée retenue et mémorisée pour ce projet.")).toBeTruthy();
    premier.unmount();

    render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Formules" }));
    const reprise = within(screen.getByLabelText("Colonnes calculées")).getByRole("columnheader", {
      name: "marge",
    });
    expect(reprise).toBeTruthy();
  });

  it("garde une référence figée et celle qui s'affiche après remontage", async () => {
    window.localStorage.clear();
    const baseline: Baseline = {
      id: "ref-1", label: "Référence projet", capture_label: "Référence projet", kind: "review",
      created_at: "2027-01-04", revision: 1, actor_id: "recette", sha256: "", comment: "",
      active: true, metadata_revision: 1,
    };
    let cree = false;
    vi.spyOn(planningApi, "baselines").mockImplementation(async () =>
      ({ items: cree ? [baseline] : [], total: cree ? 1 : 0, offset: 0, limit: 25 }));
    vi.spyOn(planningApi, "createBaseline").mockImplementation(async () => { cree = true; return baseline; });
    vi.spyOn(planningApi, "baselineDates").mockResolvedValue({
      baseline, can_edit: true, revision: 2, dates: etatParDefaut.projection.taches.map(tache =>
        ({ cle: tache.cle, nom: tache.nom, debut: tache.debut, fin: tache.fin_affichee, duree: tache.duree })),
    });
    const premier = render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Références" }));
    fireEvent.click(screen.getByRole("button", { name: "Figer la référence actuelle" }));
    await screen.findByText("Référence de projet enregistrée.");
    expect(planningApi.createBaseline).toHaveBeenCalledWith("refonte-portail", etatParDefaut.revision, "review", expect.any(String));
    premier.unmount();

    render(<GanttWorkspace projectId="refonte-portail" operateur="fred" />);
    await screen.findByText("Rédaction du cahier");
    ouvrirMenuVue();
    fireEvent.click(screen.getByRole("menuitem", { name: "Références" }));
    const zoneReferences = screen.getByLabelText("Versions de référence");
    const choix = await within(zoneReferences).findByLabelText("Référence à comparer") as HTMLSelectElement;
    expect(choix.value).toBe("ref-1");
    await waitFor(() => expect(within(zoneReferences).getByRole("status").textContent).toContain("Référence projet"));
  });
});

describe("proposition ouverte par un lien", () => {
  const recu = "eyJjaGFyZ2UiOiJ4Iiwic2lnbmF0dXJlIjoieSJ9";
  const revue = {
    projet: "refonte-portail",
    revision: 3,
    intention: "allonger l'étude d'un jour",
    lignes: [
      { cle: "t-cadrage", nom: "Rédaction du cahier", avant: "2027-01-04", apres: "2027-01-05", raison: "durée modifiée" },
    ],
    tronquee: false,
    refus: null,
    recu,
    empreinte: "ab".repeat(32),
    expire_le: 1_800_000_000,
    operateur: "local",
    conversation: "conv-1",
    perimee: false,
  };

  afterEach(() => {
    window.history.pushState({}, "", "/");
  });

  it("affiche la revue du serveur puis applique la proposition acceptée", async () => {
    window.history.pushState({}, "", `/?proposition=${recu}`);
    vi.mocked(revoirProposition).mockResolvedValue(revue);
    vi.mocked(approuverProposition).mockResolvedValue({ etat: "approuvee", rejoue: false, revision: 4 });
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("allonger l'étude d'un jour");
    expect(vi.mocked(revoirProposition)).toHaveBeenCalledWith(
      "refonte-portail",
      recu,
      expect.anything(),
    );
    const tableau = screen.getByRole("table", { name: "Lignes et dates affectées" });
    expect(within(tableau).getByText("2027-01-04")).toBeTruthy();
    expect(within(tableau).getByText("2027-01-05")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Accepter et appliquer" }));
    await waitFor(() =>
      expect(vi.mocked(approuverProposition)).toHaveBeenCalledWith("refonte-portail", recu),
    );
    expect(
      await screen.findByText("Proposition appliquée : le planning passe en révision 4."),
    ).toBeTruthy();
  });

  it("dit le refus du serveur sans ouvrir de revue", async () => {
    window.history.pushState({}, "", `/?proposition=${recu}`);
    vi.mocked(revoirProposition).mockResolvedValue({
      ...revue,
      lignes: [],
      refus: { code: "autre_operateur", message: "cette proposition a été préparée par un autre opérateur" },
    });
    render(<GanttWorkspace projectId="refonte-portail" />);
    expect(
      await screen.findByText(/Proposition refusée : cette proposition a été préparée par un autre opérateur/),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Accepter et appliquer" })).toBeNull();
  });
});
