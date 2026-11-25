import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  LocalProjectTransfer,
  apercuValide,
  conflitsSansIssue,
  type ApercuTransfert,
  type FichierLocalTransfert,
  type IssueConflit,
} from "./LocalProjectTransfer";

afterEach(cleanup);

const fichier: FichierLocalTransfert = {
  chemin: "C:\\Plans\\planning.json",
  version: 3,
  empreinte: "a".repeat(64),
  revisionExterne: "gan-42",
};

const conflit = {
  cle: "t1",
  genre: "tache" as const,
  message: "Tâche 1 modifiée des deux côtés",
  issues: ["garder_local", "garder_serveur"] as IssueConflit[],
};

const apercu = (partiel: Partial<ApercuTransfert> = {}): ApercuTransfert => ({
  projetId: "p1",
  revisionCible: 7,
  operations: 4,
  empreinte: "b".repeat(64),
  conflits: [],
  avertissements: [],
  ...partiel,
});

const rendre = (props: Partial<Parameters<typeof LocalProjectTransfer>[0]> = {}) =>
  render(
    <LocalProjectTransfer
      projets={[
        { id: "p1", nom: "Portail client" },
        { id: "p2", nom: "Refonte" },
      ]}
      projetActif={{ id: "p1", nom: "Portail client" }}
      fichierLocal={fichier}
      onChoisirProjet={vi.fn()}
      onPrevisualiser={vi.fn()}
      onAppliquer={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

describe("transfert du fichier local", () => {
  it("montre l'identité du fichier local", () => {
    rendre();
    expect(screen.getByText("C:\\Plans\\planning.json")).toBeTruthy();
    expect(screen.getByText("gan-42")).toBeTruthy();
    expect(screen.getByText("3")).toBeTruthy();
  });

  it("refuse le transfert sans fichier local", () => {
    rendre({ fichierLocal: null });
    expect(screen.getByText(/Aucun fichier local ouvert/)).toBeTruthy();
    const bouton = screen.getByRole("button", { name: "Appliquer au projet" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("demande un aperçu avant toute application", () => {
    const onAppliquer = vi.fn();
    rendre({ onAppliquer });
    expect(apercuValide(null, { id: "p1", nom: "Portail" }, true)).toEqual({
      valide: false,
      motif: "Demandez d'abord un aperçu du transfert.",
    });
    const bouton = screen.getByRole("button", { name: "Appliquer au projet" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(onAppliquer).not.toHaveBeenCalled();
  });

  it("invalide un aperçu préparé pour un autre projet", () => {
    rendre({ apercu: apercu({ projetId: "p2" }) });
    expect(screen.getByRole("alert").textContent).toContain("autre projet");
    const bouton = screen.getByRole("button", { name: "Appliquer au projet" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("invalide l'aperçu quand le droit d'écriture manque", () => {
    const verdict = apercuValide(apercu(), { id: "p1", nom: "Portail client" }, false);
    expect(verdict.valide).toBe(false);
    expect(verdict.motif).toContain("droit d'écriture");
    rendre({ apercu: apercu(), canEdit: false });
    expect(screen.getByRole("alert").textContent).toContain("droit d'écriture");
  });

  it("applique un aperçu sans conflit", () => {
    const onAppliquer = vi.fn();
    rendre({ apercu: apercu(), onAppliquer });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer au projet" }));
    expect(onAppliquer).toHaveBeenCalledWith({});
  });

  it("exige une issue pour chaque conflit", () => {
    const onAppliquer = vi.fn();
    rendre({ apercu: apercu({ conflits: [conflit] }), onAppliquer });
    expect(conflitsSansIssue([conflit], {})).toEqual(["t1"]);
    expect(screen.getByRole("alert").textContent).toContain("t1");
    const bouton = screen.getByRole("button", { name: "Appliquer au projet" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Issue pour t1"), {
      target: { value: "garder_local" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Appliquer au projet" }));
    expect(onAppliquer).toHaveBeenCalledWith({ t1: "garder_local" });
  });

  it("n'offre que les issues prévues par le conflit", () => {
    rendre({ apercu: apercu({ conflits: [conflit] }) });
    const choix = screen.getByLabelText("Issue pour t1") as HTMLSelectElement;
    const valeurs = Array.from(choix.options).map((option) => option.value);
    expect(valeurs).toEqual(["", "garder_local", "garder_serveur"]);
  });

  it("affiche les avertissements de l'aperçu", () => {
    rendre({ apercu: apercu({ avertissements: ["calendrier local plus permissif"] }) });
    expect(screen.getByText("calendrier local plus permissif")).toBeTruthy();
  });

  it("propose la récupération d'un brouillon après échec", () => {
    const onRecupererBrouillon = vi.fn();
    rendre({ brouillonRecuperable: true, onRecupererBrouillon });
    fireEvent.click(screen.getByRole("button", { name: "Récupérer le brouillon local" }));
    expect(onRecupererBrouillon).toHaveBeenCalledTimes(1);
  });

  it("change de projet par la liste", () => {
    const onChoisirProjet = vi.fn();
    rendre({ onChoisirProjet });
    fireEvent.change(screen.getByLabelText("Projet de destination"), {
      target: { value: "p2" },
    });
    expect(onChoisirProjet).toHaveBeenCalledWith("p2");
  });
});
