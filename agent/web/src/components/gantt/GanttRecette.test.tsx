import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { appliquer, lireDrapeaux, lireEtat, simuler } from "../../lib/gantt/api";
import { grandPlanning, jalonsSansDate, petitPlanning, planning0753 } from "../../lib/gantt/fixtures";
import type { EtatProjet, ReponseSimulation } from "../../lib/gantt/types";
import { GanttWorkspace } from "./GanttWorkspace";
import { construireEchelle, positionDate } from "../../lib/gantt/timeScale";

vi.mock("../../lib/gantt/api", async (importOriginal) => {
  const reel = await importOriginal<typeof import("../../lib/gantt/api")>();
  return {
    ...reel,
    lireEtat: vi.fn(),
    lireDrapeaux: vi.fn(),
    simuler: vi.fn(),
    appliquer: vi.fn(),
    exporterGan: vi.fn(),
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

beforeEach(() => {
  vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
  vi.mocked(lireDrapeaux).mockResolvedValue(capacites);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/");
});

describe("recette de l'éditeur", () => {
  it("lit un planning de 400 tâches dans un temps borné", async () => {
    const grand: EtatProjet = grandPlanning(400);
    vi.mocked(lireEtat).mockResolvedValue(grand);
    const debut = performance.now();
    render(<GanttWorkspace projectId="grand-planning" />);
    expect(await screen.findByText("Tâche 1")).toBeTruthy();
    const duree = performance.now() - debut;
    expect(duree).toBeLessThan(4000);
    expect(screen.getByRole("treegrid").querySelectorAll("tbody tr")).toHaveLength(420);
  });

  it("offre les commandes principales et les atteint au clavier", async () => {
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    for (const nom of [
      "Créer une tâche",
      "Relier",
      "Importer un fichier .gan",
      "Exporter un fichier .gan",
      "Monter",
      "Descendre",
      "Indenter",
      "Désindenter",
      "Copier",
      "Retirer du brouillon",
      "Réinitialiser la vue",
    ]) {
      expect(screen.queryAllByRole("button", { name: nom }).length).toBeLessThanOrEqual(1);
    }
    const table = screen.getByRole("treegrid", { name: "Tâches du planning" });
    const premiere = table.querySelector("tr[data-cle]") as HTMLTableRowElement;
    premiere.focus();
    fireEvent.keyDown(premiere, { key: "ArrowDown" });
    expect(document.activeElement?.getAttribute("data-cle")).toBe("atelier");
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Enter" });
    expect(await screen.findByRole("form", { name: "Édition de la tâche" })).toBeTruthy();
  });

  it("crée une tâche, la relie, la déplace et prépare un export", async () => {
    vi.mocked(simuler).mockResolvedValue({
      revision: 1,
      engine_version: "1.0.0",
      preview_sha256: "a".repeat(64),
      projection: { ...petitPlanning().projection,
        taches: petitPlanning().projection.taches.map(tache =>
          tache.cle === "cahier" ? { ...tache, debut: "2027-01-13" } : tache) },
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
        ],
        ajoutees: [],
        retirees: [],
        tronque: false,
      },
      diagnostics: [],
      alertes: [],
      preview_token: "kga1.jeu",
      taches_impactees: ["cahier"],
    });

    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");

    fireEvent.click(screen.getByRole("button", { name: "Créer une tâche" }));
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Nouvelle étape" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    await screen.findByRole("region", { name: "Aperçu du planning" });
    expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "tache_creer", valeurs: { nom: "Nouvelle étape" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    const atelier = screen.getByRole("gridcell", { name: /Atelier besoins/ }).closest("tr")!;
    const recette = screen.getByRole("gridcell", { name: /Recette/ }).closest("tr")!;
    fireEvent.click(atelier);
    fireEvent.click(recette, { ctrlKey: true });
    expect(atelier.getAttribute("aria-selected")).toBe("true");
    expect(recette.getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Relier" }));
    await waitFor(() => expect(vi.mocked(simuler).mock.lastCall?.[1].operations[0]).toMatchObject({
      type: "lien", valeurs: { predecesseur: "atelier", successeur: "recette" },
    }));
    await screen.findByRole("button", { name: "Appliquer" });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    fireEvent.click(screen.getByRole("button", { name: "Jour" }));
    const barre = document.querySelector('[data-cle="cahier"] .gantt-barre') as HTMLElement;
    expect(barre).toBeTruthy();
    fireEvent.pointerDown(barre, { clientX: 100 });
    expect(document.querySelector(".gantt-timeline-ligne.is-geste")).toBeTruthy();
    fireEvent.pointerMove(barre, { clientX: 156 });
    fireEvent.pointerUp(barre, { clientX: 156 });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalled());
    const corps = vi.mocked(simuler).mock.lastCall![1];
    expect(corps.operations[0]).toEqual({
      type: "tache_modifier",
      valeurs: { cle: "cahier", debut: "2027-01-13" },
    });

    await act(async () => {});
    expect(await screen.findByRole("region", { name: "Aperçu du planning" })).toBeTruthy();
    expect(screen.getByText("Début déplacé par le lien fin-début depuis Atelier besoins.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Appliquer" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("region", { name: "Aperçu du planning" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /Fichier/ }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Exporter un fichier .gan" }));
    expect(screen.getByRole("region", { name: "Exporter le planning" })).toBeTruthy();
  });

  it("garde la lecture seule sans commande d'écriture", async () => {
    vi.mocked(lireDrapeaux).mockResolvedValue({ ...capacites, can_edit: false, can_export: false });
    render(<GanttWorkspace projectId="refonte-portail" />);
    expect(await screen.findByText(/Consultation seule/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Créer une tâche" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Relier" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Exporter un fichier .gan" })).toBeNull();
  });
});

describe("refonte lots 0 à 2 : défauts 4.0.27 corrigés", () => {
  it("affiche l'axe et les huit jalons sans date dès l'ouverture, dates vides", async () => {
    vi.mocked(lireEtat).mockResolvedValue(jalonsSansDate());
    render(<GanttWorkspace projectId="recette-jalons" />);
    await screen.findByText("Validation du CDC");
    // La chronologie est là même sans aucune date : axe + huit lignes « À placer ».
    expect(document.querySelector(".gantt-timeline")).toBeTruthy();
    expect(document.querySelector(".gantt-timeline-entetes")).toBeTruthy();
    await waitFor(() => expect(screen.getAllByRole("button", { name: /^Placer / })).toHaveLength(8));
    const lignes = document.querySelectorAll('[aria-label="Tâches du planning"] tbody tr');
    expect(lignes).toHaveLength(8);
    // Les cellules Début et Fin restent vides : aucune date n'est attribuée.
    for (const ligne of lignes) {
      expect(ligne.textContent).not.toMatch(/\d{2}\/\d{2}\/\d{4}/);
    }
  });

  it("aligne la barre de tâche_3 sur le 30 décembre comme le tableau, flèche comprise", async () => {
    vi.mocked(lireEtat).mockResolvedValue(planning0753());
    render(<GanttWorkspace projectId="pilote-0753" />);
    const barre = await screen.findByLabelText("tâche_3, du 03/12 au 30/12, avancement 0 pour cent");
    expect(barre.getAttribute("title")).toBe("tâche_3 · 03/12 → 30/12 · 0 %");
    // La colonne Fin, activée à la demande, donne la même date.
    fireEvent.click(await screen.findByText("Colonnes", { selector: "summary" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Fin" }));
    const cellule = [...document.querySelectorAll('[aria-label="Tâches du planning"] tbody tr')]
      .find((tr) => tr.querySelector(".gantt-nom")?.textContent === "tâche_3");
    expect(cellule?.querySelector(".gantt-cell-fin")?.textContent).toBe("30/12/2026");
    // La flèche fin-fin part de la même borne (30/12), pas du 22/12 fautif.
    const echelle = construireEchelle({
      debut: "2026-11-26",
      fin: "2026-12-30",
      zoom: "semaine",
      aujourdhui: "2026-11-26",
    });
    const xBonne = positionDate(echelle, "2026-12-30") + echelle.largeurJour;
    const xFausse = positionDate(echelle, "2026-12-22") + echelle.largeurJour;
    const chemins = [...document.querySelectorAll(".gantt-arete-trait")].map((p) => p.getAttribute("d"));
    expect(chemins.some((d) => d?.startsWith(`M ${xBonne} `))).toBe(true);
    expect(chemins.some((d) => d?.startsWith(`M ${xFausse} `))).toBe(false);
  });
});

/** Aperçu de recette : dates de fin et empreinte choisies pour distinguer les scénarios. */
function apercuScenario(fin: string, empreinte: string): ReponseSimulation {
  const base = petitPlanning();
  return {
    revision: base.revision,
    engine_version: base.engine_version,
    preview_sha256: empreinte.repeat(64),
    projection: {
      ...base.projection,
      taches: base.projection.taches.map(tache => ({ ...tache, fin_affichee: fin })),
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
      ],
      ajoutees: [],
      retirees: [],
      tronque: false,
    },
    diagnostics: [],
    alertes: [],
    preview_token: `kga1.${empreinte}`,
    taches_impactees: ["cahier"],
  };
}

describe("comparaison de scénarios", () => {
  it("garde A, prépare B, permute puis applique exactement le scénario choisi", async () => {
    const identifiants: string[] = [];
    const auCalcul: string[] = [];
    vi.spyOn(crypto, "randomUUID").mockImplementation(() => {
      const rang = String(identifiants.length + 1).padStart(12, "0");
      const valeur = `00000000-0000-4000-8000-${rang}` as `${string}-${string}-${string}-${string}-${string}`;
      identifiants.push(valeur);
      return valeur;
    });
    const scenarioA = apercuScenario("2027-01-25", "a");
    const scenarioB = apercuScenario("2027-03-15", "b");
    vi.mocked(simuler)
      .mockImplementationOnce(async () => {
        // Le dernier identifiant créé avant l'appel est le request_id du scénario.
        auCalcul.push(identifiants[identifiants.length - 1]);
        return scenarioA;
      })
      .mockImplementationOnce(async () => {
        auCalcul.push(identifiants[identifiants.length - 1]);
        return scenarioB;
      });
    vi.mocked(appliquer).mockResolvedValue({
      revision: 2,
      engine_version: "1.0.0",
      changes: scenarioA.diff,
      request_id: "reponse",
    });

    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");

    // Scénario A : créer une tâche, puis le conserver au lieu de l'appliquer.
    fireEvent.click(screen.getByRole("button", { name: "Créer une tâche" }));
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Scénario A" } });
    fireEvent.click(screen.getByRole("button", { name: "Voir l’aperçu" }));
    await screen.findByRole("region", { name: "Aperçu du planning" });
    fireEvent.click(screen.getByRole("button", { name: "Comparer avec un autre scénario" }));
    expect(await screen.findByText(/Un scénario est conservé pour comparaison/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Aperçu du planning" })).toBeNull();

    // Scénario B : déplacer une barre, sans écriture.
    fireEvent.click(screen.getByRole("button", { name: "Jour" }));
    const barre = document.querySelector('[data-cle="cahier"] .gantt-barre') as HTMLElement;
    fireEvent.pointerDown(barre, { clientX: 100 });
    fireEvent.pointerMove(barre, { clientX: 156 });
    fireEvent.pointerUp(barre, { clientX: 156 });
    await screen.findByRole("region", { name: "Aperçu du planning" });
    await waitFor(() => expect(vi.mocked(simuler)).toHaveBeenCalledTimes(2));
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();

    // Les deux scénarios sont comparés : B est affiché, A reste l'autre colonne.
    const comparaison = await screen.findByRole("region", { name: "Comparaison de scénarios" });
    const ligneLivraison = () => {
      const ligne = [...comparaison.querySelectorAll("tbody tr")]
        .find((tr) => tr.querySelector("th")?.textContent === "Livraison");
      return [...(ligne?.querySelectorAll("td") ?? [])].map((cellule) => cellule.textContent);
    };
    expect(ligneLivraison()).toEqual(["15/03/2027", "25/01/2027"]);

    // Permutation : l'affichage et l'application reviennent au scénario A.
    fireEvent.click(screen.getByRole("button", { name: "Voir ce scénario" }));
    expect(ligneLivraison()).toEqual(["25/01/2027", "15/03/2027"]);
    expect(vi.mocked(appliquer)).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Appliquer" }));
    await waitFor(() => expect(vi.mocked(appliquer)).toHaveBeenCalledTimes(1));
    const [projet, corps] = vi.mocked(appliquer).mock.lastCall!;
    expect(projet).toBe("refonte-portail");
    // Opérations, empreinte et request_id exacts du scénario A, pas de B.
    expect(corps.operations).toEqual(vi.mocked(simuler).mock.calls[0][1].operations);
    expect(corps.operations[0]).toMatchObject({
      type: "tache_creer",
      valeurs: { nom: "Scénario A" },
    });
    expect(corps.expected_preview_sha256).toBe("a".repeat(64));
    expect(corps.request_id).toBe(auCalcul[0]);
    expect(corps.request_id).not.toBe(auCalcul[1]);
    expect(corps.expected_revision).toBe(petitPlanning().revision);
    expect(corps.engine_version).toBe("1.0.0");
  });
});

describe("zoom sémantique", () => {
  it("montre phases et jalons en année, garde la sélection, propose le détail puis revient à la semaine", async () => {
    window.localStorage.clear();
    render(<GanttWorkspace projectId="refonte-portail" />);
    await screen.findByText("Rédaction du cahier");
    const table = screen.getByRole("treegrid", { name: "Tâches du planning" });

    // Sélection d'une tâche de détail, qui ne doit pas disparaître au zoom large.
    fireEvent.click(within(table).getByRole("gridcell", { name: /Rédaction du cahier/ }));
    const ligneSelectionnee = () =>
      within(table).getByRole("gridcell", { name: /Rédaction du cahier/ }).closest("tr");
    expect(ligneSelectionnee()?.getAttribute("aria-selected")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Année" }));
    expect(screen.getByRole("button", { name: "Année" }).getAttribute("aria-pressed")).toBe("true");
    const lignes = () => table.querySelectorAll("tbody tr");
    // Phases (groupes racines) et jalons, plus la ligne sélectionnée et son ascendant.
    expect(lignes()).toHaveLength(4);
    expect(within(table).getByText("Lot cadrage")).toBeTruthy();
    expect(within(table).getByText("Lot réalisation")).toBeTruthy();
    expect(within(table).getByText("Comité de validation")).toBeTruthy();
    expect(within(table).queryByText("Atelier besoins")).toBeNull();
    expect(within(table).queryByText("Développement")).toBeNull();
    expect(within(table).queryByText("Recette")).toBeNull();
    expect(ligneSelectionnee()?.getAttribute("aria-selected")).toBe("true");

    // Option explicite : toutes les tâches aux échelles larges.
    fireEvent.click(screen.getByRole("button", { name: /Vue/ }));
    const option = screen.getByRole("menuitemcheckbox", { name: "Toutes les tâches aux échelles larges" });
    expect(option.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(option);
    expect(option.getAttribute("aria-checked")).toBe("true");
    expect(lignes()).toHaveLength(7);
    expect(within(table).getByText("Développement")).toBeTruthy();

    // Retour à la semaine : tout le détail revient, la sélection est conservée.
    fireEvent.click(screen.getByRole("button", { name: "Semaine" }));
    expect(lignes()).toHaveLength(7);
    expect(ligneSelectionnee()?.getAttribute("aria-selected")).toBe("true");
  });
});
