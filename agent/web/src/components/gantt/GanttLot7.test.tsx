import { planningApi, type Baseline } from "../../lib/projectPlanning";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { appliquer, lireDrapeaux, lireEtat, simuler } from "../../lib/gantt/api";
import { apercuSimulation, petitPlanning } from "../../lib/gantt/fixtures";
import type { EtatProjet, ReponseSimulation } from "../../lib/gantt/types";
import { construireEchelle, positionDate } from "../../lib/gantt/timeScale";
import { GanttWorkspace } from "./GanttWorkspace";
import { Timeline, type LigneTimeline } from "./Timeline";
import { CriticalPathView } from "./CriticalPathView";
import { ResourceTimeline } from "./ResourceTimeline";
import { TaskCosts } from "./TaskCosts";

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

beforeEach(() => {
  vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
  vi.mocked(lireDrapeaux).mockResolvedValue(capacites);
  vi.mocked(simuler).mockImplementation(async (_p, _corps) => apercuSimulation(petitPlanning()));
  vi.mocked(appliquer).mockResolvedValue({ revision: 2 } as never);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  window.localStorage.clear();
});

async function attendreTimeline() {
  await waitFor(() => expect(document.querySelectorAll(".gantt-timeline-ligne").length).toBeGreaterThan(0));
}

const lignesBase: LigneTimeline[] = [
  { cle: "a", nom: "A", type: "tache", niveau: 0, debut: "2027-01-04", fin: "2027-01-08", avancement: 0 },
  { cle: "b", nom: "B", type: "tache", niveau: 0, debut: "2027-01-11", fin: "2027-01-15", avancement: 0 },
  { cle: "c", nom: "C", type: "jalon", niveau: 0, debut: null, fin: null, avancement: 0 },
];

describe("lot 7 — référence et écarts sur la même ligne", () => {
  it("trace la barre fantôme et le badge d'écart quand une référence est fournie", () => {
    const reference = new Map([
      ["a", { debut: "2027-01-04", fin: "2027-01-07" }],
      ["b", { debut: "2027-01-08", fin: "2027-01-13" }],
      ["c", { debut: null, fin: null }],
    ]);
    render(
      <Timeline
        lignes={lignesBase}
        debut="2027-01-04"
        fin="2027-01-31"
        zoom="semaine"
        reference={reference}
      />,
    );
    // Barre fantôme sur les lignes datées référencées, pas sur le jalon sans date.
    expect(document.querySelectorAll(".gantt-barre-reference")).toHaveLength(2);
    const badges = [...document.querySelectorAll(".gantt-ecart")].map((b) => b.textContent);
    expect(badges).toContain("à l'heure"); // a : même début
    expect(badges).toContain("+3 j"); // b : 08/01 → 11/01
    expect(badges).toContain("sans date"); // c : dans la référence, sans date des deux côtés
  });

  it("distingue « hors référence » d'une tâche absente de la référence", () => {
    const reference = new Map([["a", { debut: "2027-01-04", fin: "2027-01-07" }]]);
    render(
      <Timeline lignes={lignesBase} debut="2027-01-04" fin="2027-01-31" zoom="semaine" reference={reference} />,
    );
    const badges = [...document.querySelectorAll(".gantt-ecart")].map((b) => b.textContent);
    expect(badges).toContain("hors référence"); // b et c ne figurent pas dans la référence
    expect(document.querySelectorAll(".gantt-barre-reference")).toHaveLength(1);
  });

  it("n'affiche ni fantôme ni badge sans référence", () => {
    render(<Timeline lignes={lignesBase} debut="2027-01-04" fin="2027-01-31" zoom="semaine" />);
    expect(document.querySelectorAll(".gantt-barre-reference")).toHaveLength(0);
    expect(document.querySelectorAll(".gantt-ecart")).toHaveLength(0);
  });

  it("fige une référence puis relit l'écart après déplacement (workspace)", async () => {
    const etat = petitPlanning();
    vi.mocked(lireEtat).mockResolvedValue(etat);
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
      baseline, can_edit: true, revision: 2, dates: etat.projection.taches.map(tache =>
        ({ cle: tache.cle, nom: tache.nom, debut: tache.debut, fin: tache.fin_affichee, duree: tache.duree })),
    });
    render(<GanttWorkspace projectId="recette-lot7" />);
    await attendreTimeline();
    // Ouvre le panneau Référence et fige la projection courante.
    fireEvent.click(screen.getByLabelText("Référence"));
    const panneau = await screen.findByRole("region", { name: "Versions de référence" });
    fireEvent.click(within(panneau).getByRole("button", { name: "Figer la référence actuelle" }));
    await waitFor(() =>
      expect(document.querySelectorAll(".gantt-barre-reference").length).toBeGreaterThan(0),
    );
    expect(document.querySelectorAll(".gantt-ecart")).toHaveLength(
      document.querySelectorAll(".gantt-timeline-ligne").length,
    );
    // Déplace « Atelier besoins » de 3 jours : l'écart se relit sur la même ligne.
    const deplace = apercuSimulation(etat);
    deplace.projection = {
      ...deplace.projection,
      taches: deplace.projection.taches.map((t) =>
        t.cle === "atelier" ? { ...t, debut: "2027-01-07", fin_affichee: "2027-01-11" } : t,
      ),
    };
    vi.mocked(simuler).mockImplementation(async () => deplace);
    const ligne = document.querySelector('.gantt-timeline-ligne[data-cle="atelier"]') as HTMLElement;
    fireEvent.click(ligne); // sélection
    // Simule le geste via l'aperçu : on force la simulation en modifiant par le formulaire.
    fireEvent.keyDown(document.querySelector('tr[data-cle="atelier"]') as HTMLElement, { key: "Enter" });
    const form = await screen.findByRole("form", { name: "Édition de la tâche" });
    fireEvent.change(within(form).getByLabelText("Début"), { target: { value: "2027-01-07" } });
    fireEvent.submit(form);
    await screen.findByRole("region", { name: "Aperçu du planning" });
    await waitFor(() => {
      const badge = document.querySelector('.gantt-timeline-ligne[data-cle="atelier"] .gantt-ecart');
      expect(badge?.textContent).toBe("+3 j");
    });
  });
});

describe("lot 7 — chemin critique", () => {
  it("surligne les lignes critiques quand la case est cochée", async () => {
    vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
    render(<GanttWorkspace projectId="recette-lot7" />);
    await attendreTimeline();
    expect(document.querySelectorAll(".gantt-timeline-ligne.is-critique")).toHaveLength(0);
    const options = document.querySelector(".gantt-viewbar-options") as HTMLElement;
    fireEvent.click(within(options).getByLabelText("Chemin critique"));
    await waitFor(() =>
      expect(document.querySelectorAll(".gantt-timeline-ligne.is-critique").length).toBeGreaterThan(0),
    );
  });

  it("donne la marge de chaque tâche, les critiques d'abord", () => {
    const etat = petitPlanning();
    render(
      <CriticalPathView taches={etat.instantane.taches} liens={etat.instantane.liens} />,
    );
    const libelles = [...document.querySelectorAll(".gantt-critique-liste .gantt-critique-marge")].map(
      (m) => m.textContent?.trim(),
    );
    expect(libelles.length).toBeGreaterThan(3);
    expect(libelles[0]).toBe("marge nulle");
    expect(libelles.some((l) => l?.startsWith("marge ") && l !== "marge nulle")).toBe(true);
  });
});

describe("lot 7 — charge sur la même échelle", () => {
  it("trace les affectations et absences sur l'échelle du planning", () => {
    const etat = petitPlanning();
    const echelle = construireEchelle({
      debut: "2027-01-04",
      fin: "2027-04-30",
      zoom: "semaine",
      aujourdhui: "2027-01-04",
      joursChomes: new Set(),
    });
    render(
      <ResourceTimeline
        taches={etat.projection.taches}
        affectations={etat.instantane.affectations}
        ressources={etat.instantane.ressources}
        absences={etat.instantane.absences}
        calendrier={etat.instantane.calendrier}
        echelle={echelle}
      />,
    );
    // Deux affectations sur des tâches datées + une absence de Bob.
    expect(document.querySelectorAll(".gantt-charge-echelle-barre")).toHaveLength(2);
    expect(document.querySelectorAll(".gantt-charge-echelle-absence")).toHaveLength(1);
    // Alignement : la barre de « Rédaction du cahier » commence à la même abscisse que sur le diagramme.
    const barre = document.querySelector(
      '.gantt-charge-echelle-barre[title^="Rédaction du cahier"]',
    ) as HTMLElement;
    expect(barre.style.left).toBe(`${positionDate(echelle, "2027-01-11")}px`);
  });

  it("ouvre la charge depuis la barre de vue avec l'échelle du planning", async () => {
    vi.mocked(lireEtat).mockResolvedValue(petitPlanning());
    render(<GanttWorkspace projectId="recette-lot7" />);
    await attendreTimeline();
    fireEvent.click(screen.getByRole("button", { name: /Vue/ }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Charge" }));
    await screen.findByRole("region", { name: "Diagramme de charge" });
    expect(document.querySelectorAll(".gantt-charge-echelle-barre")).toHaveLength(2);
  });
});

describe("lot 7 — masquage des coûts", () => {
  it("masque les montants sans la faculté can_view_costs", () => {
    const etat = petitPlanning();
    render(
      <TaskCosts
        taches={etat.instantane.taches}
        projection={etat.projection.taches}
        affectations={etat.instantane.affectations}
        ressources={etat.instantane.ressources}
        calendrier={etat.instantane.calendrier}
        devise="EUR"
        canViewCosts={false}
      />,
    );
    expect(document.querySelector(".gantt-couts-masque")?.textContent).toContain(
      "Les montants ne sont pas affichés",
    );
    expect(document.querySelector(".gantt-couts-table")).toBeNull();
  });
});
