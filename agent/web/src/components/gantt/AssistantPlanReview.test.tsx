import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  AssistantPlanReview,
  ETATS,
  MOTIFS,
  peutAppliquer,
  type PropositionAssistant,
} from "./AssistantPlanReview";

afterEach(cleanup);

const proposition: PropositionAssistant = {
  recu: "recu-opaque",
  intention: "Décale la revue de cinq jours et préviens la livraison",
  revision: 12,
  empreinte: "a".repeat(64),
  operations: 2,
  lignes: [
    {
      cle: "2",
      nom: "Revue",
      avant: "2027-02-23",
      apres: "2027-03-02",
      raison: "décalage demandé",
    },
    {
      cle: "4",
      nom: "Livraison",
      avant: "2027-03-08",
      apres: "2027-03-15",
      raison: "lien fin-début avec la revue",
    },
  ],
  preuves: [
    { cle: "m1", titre: "Réunion du 12", date: "2027-03-08", nature: "explicite" },
    { cle: "n1", titre: "Note de cadrage", date: null, nature: "inferree" },
  ],
};

const rendre = (props: Partial<Parameters<typeof AssistantPlanReview>[0]> = {}) =>
  render(
    <AssistantPlanReview
      proposition={proposition}
      revisionVisible={12}
      onAccepter={vi.fn()}
      onRefuser={vi.fn()}
      onOuvrirTache={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

describe("revue de proposition", () => {
  it("montre l'intention, la révision et les lignes affectées", () => {
    rendre();
    expect(screen.getByText(/Décale la revue de cinq jours/)).toBeTruthy();
    expect(screen.getByText(/2 opération\(s\) · révision 12/)).toBeTruthy();
    expect(screen.getByText("Revue")).toBeTruthy();
    expect(screen.getByText("2027-03-02")).toBeTruthy();
    expect(screen.getByText(/lien fin-début avec la revue/)).toBeTruthy();
    expect(screen.getByText("Révision affichée : 12")).toBeTruthy();
  });

  it("distingue une date citée d'une date déduite", () => {
    rendre();
    expect(screen.getByText(/date citée/)).toBeTruthy();
    expect(screen.getByText(/date déduite, à confirmer/)).toBeTruthy();
  });

  it("ouvre la tâche depuis une ligne", () => {
    const onOuvrirTache = vi.fn();
    rendre({ onOuvrirTache });
    const boutons = screen.getAllByRole("button", { name: "Ouvrir" });
    fireEvent.click(boutons[1]);
    expect(onOuvrirTache).toHaveBeenCalledWith("4");
  });

  it("accepte une proposition applicable", () => {
    const onAccepter = vi.fn();
    rendre({ onAccepter });
    fireEvent.click(screen.getByRole("button", { name: "Accepter et appliquer" }));
    expect(onAccepter).toHaveBeenCalledTimes(1);
    expect(peutAppliquer("a_revoir", proposition, true)).toBe(true);
  });

  it("refuse une proposition", () => {
    const onRefuser = vi.fn();
    rendre({ onRefuser });
    fireEvent.click(screen.getByRole("button", { name: "Refuser" }));
    expect(onRefuser).toHaveBeenCalledWith("refus de l'opérateur");
  });

  it("bloque l'application sans droit d'écriture", () => {
    rendre({ canApply: false });
    const bouton = screen.getByRole("button", { name: "Accepter et appliquer" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("droit d'écriture");
    expect(peutAppliquer("a_revoir", proposition, false)).toBe(false);
  });

  it("dit qu'une proposition périmée doit être redemandée", () => {
    const onReprendre = vi.fn();
    rendre({ etat: "perimee", onReprendre });
    expect(screen.getByText(new RegExp(MOTIFS.perimee))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Demander une nouvelle proposition" }));
    expect(onReprendre).toHaveBeenCalledTimes(1);
    const bouton = screen.getByRole("button", { name: "Accepter et appliquer" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("garde la confirmation visible après application", () => {
    rendre({ etat: "appliquee", revisionVisible: 13 });
    expect(screen.getByText(new RegExp(ETATS.appliquee))).toBeTruthy();
    expect(screen.getByText("Révision affichée : 13")).toBeTruthy();
    const bouton = screen.getByRole("button", { name: "Accepter et appliquer" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("permet de reprendre une proposition après rechargement", () => {
    const onReprendre = vi.fn();
    rendre({ etat: "perimee", onReprendre, revisionVisible: 14 });
    expect(screen.getByText("Révision affichée : 14")).toBeTruthy();
  });

  it("reste lisible sans proposition ouverte", () => {
    rendre({ proposition: null });
    expect(screen.getByText(/Aucune proposition ouverte/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.getByRole("button", { name: "Fermer" })).toBeTruthy();
  });

  it("nomme chaque état sans jargon", () => {
    for (const etat of ["a_revoir", "appliquee", "refusee", "perimee"] as const) {
      expect(ETATS[etat].length).toBeGreaterThan(3);
      expect(MOTIFS[etat].length).toBeGreaterThan(10);
    }
  });
});
