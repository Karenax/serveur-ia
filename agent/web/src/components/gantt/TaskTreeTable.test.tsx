import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { TaskTreeTable } from "./TaskTreeTable";
import type { Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string, options: Partial<Tache> = {}): Tache => ({
  cle,
  nom,
  type: "tache",
  duree: 2,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: "2027-01-04",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
  ...options,
});

const taches: Tache[] = [
  tache("lot-a", "Lot cadrage", { type: "groupe", duree: 0 }),
  tache("phase-a", "Phase analyse", { type: "groupe", duree: 0, parent: "lot-a" }),
  tache("etudes-1", "Études", { parent: "phase-a", duree: 5, avancement: 40, responsable: "alice" }),
  tache("etudes-2", "Études", { parent: "phase-a", duree: 3, avancement: 10 }),
  tache("lot-b", "Lot réalisation", { type: "groupe", duree: 0 }),
  tache("dev", "Développement", { parent: "lot-b", duree: 20, avancement: 75 }),
  tache("jalon", "Comité", { parent: "lot-b", type: "jalon", duree: 0 }),
];

const responsables = { alice: "Alice Martin" };

afterEach(cleanup);

const lignes = () => screen.getAllByRole("row").filter((ligne) => ligne.hasAttribute("data-cle"));

describe("hierarchie et identite", () => {
  it("affiche trois niveaux et distingue deux taches homonymes", () => {
    render(<TaskTreeTable taches={taches} responsables={responsables} />);
    const etudes = screen.getAllByText("Études");
    expect(etudes).toHaveLength(2);
    expect(lignes()[0].getAttribute("aria-level")).toBe("1");
    expect(lignes()[1].getAttribute("aria-level")).toBe("2");
    expect(lignes()[2].getAttribute("aria-level")).toBe("3");
    expect(lignes()[2].getAttribute("data-cle")).toBe("etudes-1");
    expect(screen.getByText("Alice Martin")).toBeTruthy();
    expect(lignes()[2].className).toContain("gantt-row-tache");
    expect(lignes()[6].className).toContain("gantt-row-jalon");
  });

  it("conserve la ligne focus au rafraichissement des memes cles", () => {
    const { rerender } = render(<TaskTreeTable taches={taches} responsables={responsables} />);
    const deuxieme = lignes()[1] as HTMLElement;
    deuxieme.focus();
    rerender(
      <TaskTreeTable
        taches={taches.map((valeur) =>
          valeur.cle === "phase-a" ? { ...valeur, nom: "Phase analyse détaillée" } : valeur,
        )}
        responsables={responsables}
      />,
    );
    expect(document.activeElement?.getAttribute("data-cle")).toBe("phase-a");
    expect(screen.getByText("Phase analyse détaillée")).toBeTruthy();
  });
});

describe("navigation clavier", () => {
  it("parcourt les lignes et replie un groupe sans perdre le focus", () => {
    render(<TaskTreeTable taches={taches} />);
    const premiere = lignes()[0] as HTMLElement;
    premiere.focus();
    fireEvent.keyDown(premiere, { key: "ArrowDown" });
    expect(document.activeElement?.getAttribute("data-cle")).toBe("phase-a");
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "ArrowLeft" });
    expect(lignes().map((ligne) => ligne.getAttribute("data-cle"))).not.toContain("etudes-1");
    expect(document.activeElement?.getAttribute("data-cle")).toBe("phase-a");
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "ArrowRight" });
    expect(lignes().map((ligne) => ligne.getAttribute("data-cle"))).toContain("etudes-1");
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "End" });
    expect(document.activeElement?.getAttribute("data-cle")).toBe("jalon");
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: "Home" });
    expect(document.activeElement?.getAttribute("data-cle")).toBe("lot-a");
  });

  it("ouvre le detail par Entree sur une tache simple", () => {
    const ouvrir = vi.fn();
    render(<TaskTreeTable taches={taches} onOuvrir={ouvrir} />);
    const dev = lignes().find((ligne) => ligne.getAttribute("data-cle") === "dev") as HTMLElement;
    dev.focus();
    fireEvent.keyDown(dev, { key: "Enter" });
    expect(ouvrir).toHaveBeenCalledWith("dev");
  });
});

describe("tri et colonnes", () => {
  it("trie les freres sans casser la hierarchie ni l'ordre metier", () => {
    const copie = JSON.parse(JSON.stringify(taches)) as Tache[];
    render(<TaskTreeTable taches={taches} />);
    const ordreMetier = lignes().map((ligne) => ligne.getAttribute("data-cle"));
    fireEvent.click(screen.getByRole("button", { name: "Trier par Tâche" }));
    const tries = lignes().map((ligne) => ligne.getAttribute("data-cle"));
    expect(tries).not.toEqual(ordreMetier);
    expect(tries.indexOf("lot-a")).toBeLessThan(tries.indexOf("phase-a"));
    expect(tries.indexOf("phase-a")).toBeLessThan(tries.indexOf("etudes-1"));
    expect(tries.indexOf("lot-b")).toBeLessThan(tries.indexOf("dev"));
    expect(taches).toEqual(copie);
    fireEvent.click(screen.getByRole("button", { name: "Trier par Tâche" }));
    fireEvent.click(screen.getByRole("button", { name: "Trier par Tâche" }));
    expect(lignes().map((ligne) => ligne.getAttribute("data-cle"))).toEqual(ordreMetier);
  });

  it("masque une colonne et ajuste sa largeur au clavier", () => {
    render(<TaskTreeTable taches={taches} />);
    expect(screen.getByRole("columnheader", { name: /Responsable/ })).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Responsable"));
    expect(screen.queryByRole("columnheader", { name: /Responsable/ })).toBeNull();
    fireEvent.click(screen.getByLabelText("Responsable"));
    const poignee = screen.getByRole("separator", { name: "Largeur de Tâche" });
    const avant = Number(poignee.getAttribute("aria-valuenow"));
    poignee.focus();
    fireEvent.keyDown(poignee, { key: "ArrowRight" });
    expect(Number(screen.getByRole("separator", { name: "Largeur de Tâche" }).getAttribute("aria-valuenow"))).toBe(
      avant + 20,
    );
  });

  it("annonce l'absence de tache quand le filtre ne rend rien", () => {
    render(<TaskTreeTable taches={[]} />);
    expect(screen.getByText("Aucune tâche ne correspond à ce filtre.")).toBeTruthy();
    const tableau = screen.getByRole("treegrid", { name: "Tâches du planning" });
    expect(within(tableau).queryAllByRole("row")).toHaveLength(1);
  });
});

describe("révélation et trace", () => {
  const cles = () => lignes().map((ligne) => ligne.getAttribute("data-cle"));

  it("ouvre les ascendants à l'affichage sans toucher au repli mémorisé", () => {
    const { rerender } = render(<TaskTreeTable taches={taches} />);
    fireEvent.click(screen.getByRole("button", { name: "Replier Lot cadrage" }));
    expect(cles()).not.toContain("phase-a");
    rerender(<TaskTreeTable taches={taches} reveler={{ cle: "etudes-1" }} revelation={new Set(["etudes-1"])} />);
    expect(cles()).toContain("phase-a");
    expect(cles()).toContain("etudes-1");
    rerender(<TaskTreeTable taches={taches} />);
    expect(cles()).not.toContain("phase-a");
    expect(cles()).not.toContain("etudes-1");
  });

  it("atténue les lignes hors trace", () => {
    render(<TaskTreeTable taches={taches} trace={new Set(["dev"])} />);
    const dev = lignes().find((ligne) => ligne.getAttribute("data-cle") === "dev") as HTMLElement;
    const jalon = lignes().find((ligne) => ligne.getAttribute("data-cle") === "jalon") as HTMLElement;
    expect(dev.className).not.toContain("is-cause-muted");
    expect(jalon.className).toContain("is-cause-muted");
  });
});
