import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { GanImportWizard } from "./GanImportWizard";
import { GanExportDialog } from "./GanExportDialog";
import { ConflitRevision } from "../../lib/gantt/api";
import { petitPlanning } from "../../lib/gantt/fixtures";
import type { ApercuImport, ExportGan, Operation } from "../../lib/gantt/types";

vi.mock("../../lib/gantt/api", async (importOriginal) => {
  const reel = await importOriginal<typeof import("../../lib/gantt/api")>();
  return { ...reel, apercuImport: vi.fn(), exporterGan: vi.fn() };
});

const { apercuImport, exporterGan } = await import("../../lib/gantt/api");

const operations: Operation[] = [
  { type: "tache_creer", valeurs: { cle: "t1", nom: "Études" } },
  { type: "tache_modifier", valeurs: { cle: "t2", debut: "2027-02-01" } },
];

const apercu = (options: Partial<ApercuImport> = {}): ApercuImport => ({
  empreinte: "a".repeat(64),
  taille: 2048,
  mode: "fusion",
  proposition: {
    mode: "fusion",
    correspondances: [
      { genre: "tache", uid: "1", nom: "Études", action: "modifier", cle: "t1", raison: null },
    ],
    creations: ["t2"],
    doublons: [],
    suppressions: [],
    references_hors_perimetre: [],
    differences: [],
    dates_seules: false,
    decision_requise: false,
  },
  operations,
  constats: [{ code: "LOT_VIDE", message: "Le lot B ne contient aucune tâche." }],
  cardinalites: { taches: 2, liens: 1 },
  decision_requise: false,
  rapport: ["Profil 3.3.3330 lu."],
  ...options,
});

const choixFichier = (nom = "planning.gan") => {
  const input = screen.getByLabelText("Fichier .gan") as HTMLInputElement;
  const fichier = new File(["<project/>"], nom, { type: "application/x-ganttproject" });
  fireEvent.change(input, { target: { files: [fichier] } });
  return fichier;
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("assistant d'import", () => {
  it("attend un arbitrage pour chaque divergence du transfert et garde un lien indivisible", async () => {
    const etat = petitPlanning().instantane;
    const cible = etat.taches.find(tache => tache.type === "tache")!;
    const lien = etat.liens[0];
    const paire = { predecesseur: lien.predecesseur, successeur: lien.successeur };
    const changement = { type: "tache_modifier", valeurs: { cle: cible.cle, duree: cible.duree + 1 } };
    const supprimer = { type: "lien", valeurs: { ...paire, action: "supprimer" } };
    const remplacer = { type: "lien", valeurs: { ...lien, action: "creer", decalage: lien.decalage + 1 } };
    vi.mocked(apercuImport).mockResolvedValue(apercu({ operations: [changement, supprimer, remplacer], revision: 14 }));
    const continuer = vi.fn();
    render(<GanImportWizard projectId="p1" revision={14} canEdit transfert={etat} onOperations={continuer} onFermer={vi.fn()} />);
    choixFichier();
    await screen.findByRole("region", { name: "Conflits possibles" });
    expect((screen.getByRole("button", { name: /Continuer/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getAllByRole("radio", { name: "Garder le projet" })[0]);
    fireEvent.click(screen.getAllByRole("radio", { name: "Reprendre le fichier" })[1]);
    fireEvent.click(screen.getByRole("button", { name: "Continuer avec 2 opération(s)" }));
    expect(continuer).toHaveBeenCalledWith([supprimer, remplacer], "fusion", expect.any(Object));
  });

  it("lit le fichier et laisse choisir les opérations à retenir", async () => {
    vi.mocked(apercuImport).mockResolvedValue(apercu());
    const operationsChoisies = vi.fn();
    render(
      <GanImportWizard
        projectId="p1"
        revision={14}
        canEdit
        onOperations={operationsChoisies}
        onFermer={vi.fn()}
      />,
    );
    const fichier = choixFichier();
    expect(await screen.findByText("2 Ko")).toBeTruthy();
    expect(apercuImport).toHaveBeenCalledWith("p1", fichier, "fusion", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    expect(screen.getByText("Profil 3.3.3330 lu.")).toBeTruthy();
    expect(screen.getByText("Le lot B ne contient aucune tâche.")).toBeTruthy();
    expect(screen.getByText("taches")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("checkbox")[1]);
    fireEvent.click(screen.getByRole("button", { name: "Continuer avec 1 opération(s)" }));
    expect(operationsChoisies).toHaveBeenCalledWith([operations[0]], "fusion", expect.any(Object));
  });

  it("invalide l’aperçu au changement de mode et affiche un refus serveur", async () => {
    vi.mocked(apercuImport).mockResolvedValue(apercu({ mode: "dates_seules" }));
    const { rerender } = render(
      <GanImportWizard projectId="p1" revision={14} canEdit onOperations={vi.fn()} onFermer={vi.fn()} />,
    );
    fireEvent.click(screen.getByLabelText(/Dates seules/));
    choixFichier("dates.gan");
    expect(await screen.findByText("2 Ko")).toBeTruthy();
    expect(apercuImport).toHaveBeenLastCalledWith("p1", expect.any(File), "dates_seules", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    fireEvent.click(screen.getByLabelText(/Complet/));
    expect(screen.queryByRole("button", { name: /Continuer/ })).toBeNull();

    vi.mocked(apercuImport).mockRejectedValue(new Error("racine de fichier inconnue"));
    rerender(
      <GanImportWizard projectId="p1" revision={14} canEdit onOperations={vi.fn()} onFermer={vi.fn()} />,
    );
    choixFichier("mauvais.gan");
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toBe("racine de fichier inconnue"),
    );
  });

  it("désactive l'import sans droit d'écriture", () => {
    render(
      <GanImportWizard projectId="p1" revision={14} canEdit={false} onOperations={vi.fn()} onFermer={vi.fn()} />,
    );
    expect((screen.getByLabelText("Fichier .gan") as HTMLInputElement).disabled).toBe(true);
    expect(screen.getByText(/Révision du planning lue : 14/)).toBeTruthy();
  });
});

describe("dialogue d'export", () => {
  const etat = petitPlanning();
  const fichier: ExportGan = {
    nom: "refonte-rev14.gan",
    revision: 14,
    taille: 4096,
    empreinte: "b".repeat(64),
    profil: "3.3.3330",
    avertissements: 2,
    type: "application/x-ganttproject",
    contenu: new Blob(["<project/>"], { type: "application/x-ganttproject" }),
  };

  it("prépare le fichier et montre ses métadonnées", async () => {
    vi.mocked(exporterGan).mockResolvedValue(fichier);
    render(
      <GanExportDialog projectId="p1" instantane={etat.instantane} revision={14} onFermer={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Préparer l'export" }));
    expect(await screen.findByText("refonte-rev14.gan")).toBeTruthy();
    expect(screen.getByText("4 Ko")).toBeTruthy();
    expect(screen.getByText("2 point(s) de compatibilité")).toBeTruthy();
    expect(screen.getByText(/Le format ne porte pas tous les champs Kiara/)).toBeTruthy();
    expect(exporterGan).toHaveBeenCalledWith("p1", {
      instantane: etat.instantane,
      expected_revision: 14,
      profil: "3.3.3330",
    });
    expect((screen.getByRole("button", { name: "Télécharger" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("signale un conflit de révision sans inventer de fichier", async () => {
    vi.mocked(exporterGan).mockRejectedValue(new ConflitRevision("Révision du planning dépassée"));
    render(
      <GanExportDialog projectId="p1" instantane={etat.instantane} revision={14} onFermer={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Préparer l'export" }));
    expect(
      await screen.findByText("Le planning a changé depuis l'ouverture. Rechargez la vue avant d'exporter."),
    ).toBeTruthy();
    expect((screen.getByRole("button", { name: "Télécharger" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
