import { afterEach, describe, expect, it, vi } from "vitest";
import {
  COMMANDES_B06,
  ConflitRevision,
  ErreurGantt,
  appliquer,
  apercuImport,
  cheminProjet,
  exporterGan,
  lireDrapeaux,
  lireEtat,
  simuler,
} from "./api";
import { fichierGan, petitPlanning, scenarioConflit } from "./fixtures";
import type { CorpsApplication, CorpsSimulation } from "./types";

type Faux = {
  statut?: number;
  corps?: unknown;
  entetes?: Record<string, string>;
  fichier?: Blob;
};

function installer(reponse: Faux = {}) {
  const appels: { url: string; init: RequestInit }[] = [];
  const faux = vi.fn(async (entree: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(entree);
    appels.push({ url, init });
    if (url.endsWith("/api/v1/session")) {
      return { ok: true, status: 200, json: async () => ({ token: "jeton" }) } as Response;
    }
    const signal = init.signal;
    if (signal?.aborted) {
      const erreur = new Error("aborted");
      erreur.name = "AbortError";
      throw erreur;
    }
    const statut = reponse.statut ?? 200;
    return {
      ok: statut >= 200 && statut < 300,
      status: statut,
      headers: new Headers(reponse.entetes ?? {}),
      json: async () => reponse.corps ?? {},
      blob: async () => reponse.fichier ?? new Blob([]),
    } as Response;
  });
  vi.stubGlobal("fetch", faux);
  return appels;
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("chemins et portail", () => {
  it("encode le projet et laisse le préfixe à agentPath", () => {
    expect(cheminProjet("refonte portail", "/state")).toBe(
      "/api/v1/projects/refonte%20portail/gantt/state",
    );
  });

  it("appelle la même route sous préfixe de portail", async () => {
    const appels = installer({ corps: petitPlanning() });
    window.history.replaceState({}, "", "/kiara/app/projets");
    await lireEtat("refonte-portail");
    const appel = appels.find((valeur) => valeur.url.includes("/gantt/state"));
    expect(appel?.url).toBe("/kiara/api/v1/projects/refonte-portail/gantt/state");
  });

  it("lit les capacités du serveur", async () => {
    installer({
      corps: {
        can_read: true,
        can_simulate: false,
        can_edit: false,
        can_view_costs: false,
        can_export: true,
        can_share: false,
      },
    });
    const drapeaux = await lireDrapeaux("refonte-portail");
    expect(drapeaux.can_simulate).toBe(false);
    expect(drapeaux.can_export).toBe(true);
  });
});

describe("simulation et application", () => {
  const etat = petitPlanning();
  const corps: CorpsSimulation = {
    instantane: etat.instantane,
    operations: [{ type: "tache_deplacer", valeurs: { task_id: "cahier", start_date: "2027-01-12" } }],
    expected_revision: etat.revision,
  };

  it("envoie l'instantané et les opérations", async () => {
    const appels = installer({ corps: { revision: 1, preview_sha256: "b".repeat(64) } });
    await simuler("refonte-portail", corps);
    const appel = appels.find((valeur) => valeur.url.endsWith("/gantt/simulate"));
    expect(appel?.init.method).toBe("POST");
    expect(JSON.parse(String(appel?.init.body)).operations).toHaveLength(1);
    expect(appel?.init.headers).toBeInstanceOf(Headers);
  });

  it("applique un lot avec son condensat et sa révision", async () => {
    const appels = installer({ corps: { revision: 2, request_id: "demande-0001" } });
    const application: CorpsApplication = {
      instantane: etat.instantane,
      operations: corps.operations,
      request_id: "demande-0001",
      expected_revision: 1,
      expected_preview_sha256: "b".repeat(64),
      engine_version: "1.0.0",
    };
    await appliquer("refonte-portail", application);
    const appel = appels.find((valeur) => valeur.url.endsWith("/gantt/apply"));
    expect(JSON.parse(String(appel?.init.body)).expected_preview_sha256).toBe("b".repeat(64));
  });

  it("traduit une révision périmée en conflit récupérable", async () => {
    installer({ statut: 409, corps: { detail: "Révision du planning dépassée" } });
    await expect(simuler("refonte-portail", corps)).rejects.toBeInstanceOf(ConflitRevision);
  });

  it("nomme un refus de droits sans détail métier", async () => {
    installer({ statut: 403, corps: { detail: "Consultation seule : le planning ne peut pas être modifié" } });
    let erreur: unknown;
    try {
      await appliquer("refonte-portail", {
        instantane: etat.instantane,
        operations: [],
        request_id: "demande-0002",
        expected_revision: 1,
        expected_preview_sha256: "c".repeat(64),
        engine_version: "1.0.0",
      });
    } catch (valeur) {
      erreur = valeur;
    }
    expect(erreur).toBeInstanceOf(ErreurGantt);
    expect((erreur as ErreurGantt).statut).toBe(403);
    expect((erreur as ErreurGantt).message).toContain("Consultation seule");
  });

  it("annule une requête en cours", async () => {
    installer();
    const controleur = new AbortController();
    controleur.abort();
    await expect(lireEtat("refonte-portail", { signal: controleur.signal })).rejects.toMatchObject({
      name: "AbortError",
    });
  });
});

describe("import et export", () => {
  it("téléverse le fichier en aperçu", async () => {
    const appels = installer({ corps: { empreinte: "d".repeat(64), taille: 120, mode: "fusion" } });
    await apercuImport("refonte-portail", fichierGan(), "dates_seules");
    const appel = appels.find((valeur) => valeur.url.endsWith("/imports/preview"));
    const corps = appel?.init.body;
    expect(corps).toBeInstanceOf(FormData);
    expect((corps as FormData).get("mode")).toBe("dates_seules");
    expect(((corps as FormData).get("fichier") as File).name).toBe("planning.gan");
  });

  it("lit les métadonnées d'export dans les en-têtes", async () => {
    installer({
      entetes: {
        "Content-Disposition": 'attachment; filename="refonte-rev14.gan"',
        "X-Export-Revision": "14",
        "X-Export-Taille": "2048",
        "X-Export-Empreinte": "e".repeat(64),
        "X-Export-Profil": "3.3.3330",
        "X-Export-Avertissements": "2",
        "Content-Type": "application/x-ganttproject",
      },
      fichier: new Blob(["<project/>"], { type: "application/x-ganttproject" }),
    });
    const etat = petitPlanning();
    const exporte = await exporterGan("refonte-portail", {
      instantane: etat.instantane,
      expected_revision: 14,
    });
    expect(exporte.nom).toBe("refonte-rev14.gan");
    expect(exporte.revision).toBe(14);
    expect(exporte.taille).toBe(2048);
    expect(exporte.profil).toBe("3.3.3330");
    expect(exporte.avertissements).toBe(2);
    expect(await exporte.contenu.text()).toContain("<project");
  });
});

describe("contrat B06", () => {
  it("déclare les neuf commandes, sans doublon", () => {
    expect(COMMANDES_B06).toHaveLength(9);
    expect(new Set(COMMANDES_B06).size).toBe(9);
  });

  it("porte les champs attendus par les schémas", () => {
    const champs = {
      GanttTaskCreate: ["title", "parent_task_id", "duration_days", "start_date", "constraint_code", "constraint_date", "priority", "responsible_id"],
      GanttTaskMove: ["task_id", "parent_task_id", "order_index"],
      GanttResourceCommand: ["action", "resource_id", "name", "role", "contacts", "phone", "active"],
      GanttAllocationCommand: ["action", "task_id", "resource_id", "load_percent", "responsible", "role"],
      GanttLinkCommand: ["action", "predecessor_id", "successor_id", "link_type", "lag_days", "hardness"],
      GanttCalendarCommand: ["action", "calendar_id", "name", "week", "holidays"],
      GanttImportCommand: ["format", "filename", "content_sha256", "include_calendar", "include_resources"],
      GanttCancelCommand: ["target_request_id", "reason"],
    } as const;
    for (const commande of COMMANDES_B06) {
      if (commande === "GanttTaskPatch") continue;
      expect(champs[commande as keyof typeof champs].length).toBeGreaterThan(0);
    }
    expect(champs.GanttLinkCommand).toContain("link_type");
    expect(champs.GanttTaskCreate).toContain("constraint_date");
  });
});

describe("jeux simulés", () => {
  it("rend un petit planning cohérent", () => {
    const etat = petitPlanning();
    expect(etat.projection.taches).toHaveLength(etat.instantane.taches.length);
    expect(etat.instantane.liens).toHaveLength(3);
    expect(etat.projection.taches.find((valeur) => valeur.cle === "comite")?.jalon).toBe(true);
  });

  it("construit un grand planning et un conflit lisible", () => {
    const etat = { ...petitPlanning(), revision: 4 };
    const { prepare, concurrent } = scenarioConflit(etat);
    expect(prepare.revision).toBe(4);
    expect(concurrent.revision).toBe(5);
    expect(concurrent.instantane.revision).toBe(5);
  });
});
