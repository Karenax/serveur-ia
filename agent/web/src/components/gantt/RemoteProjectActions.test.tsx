import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MESSAGES, PARCOURS, RemoteProjectActions, type FichierDistant } from "./RemoteProjectActions";

afterEach(cleanup);

const fichiers: FichierDistant[] = [
  { nom: "planning.gan", url: "https://dav.exemple/plans/planning.gan", etag: '"v3"' },
  { nom: "archive.gan", url: "https://dav.exemple/plans/archive.gan", etag: null },
];

const rendre = (props: Partial<Parameters<typeof RemoteProjectActions>[0]> = {}) =>
  render(
    <RemoteProjectActions
      fichiers={fichiers}
      dossier="https://dav.exemple/plans/"
      onLister={vi.fn()}
      onOuvrir={vi.fn()}
      onPublier={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

describe("fichiers distants", () => {
  it("liste les fichiers avec leur version et sans version", () => {
    rendre();
    expect(screen.getByText("planning.gan")).toBeTruthy();
    expect(screen.getByText(/version v3/)).toBeTruthy();
    expect(screen.getByText(/sans version/)).toBeTruthy();
    expect(screen.getByText("https://dav.exemple/plans/")).toBeTruthy();
  });

  it("n'ouvre ni ne publie sans fichier choisi", () => {
    rendre();
    const lire = screen.getByRole("button", { name: "Lire le fichier" }) as HTMLButtonElement;
    const publier = screen.getByRole("button", { name: "Publier" }) as HTMLButtonElement;
    expect(lire.disabled).toBe(true);
    expect(publier.disabled).toBe(true);
  });

  it("transmet la version observée à la publication", () => {
    const onPublier = vi.fn();
    rendre({ onPublier });
    fireEvent.click(screen.getByLabelText(/planning\.gan/));
    fireEvent.click(screen.getByRole("button", { name: "Publier" }));
    expect(onPublier).toHaveBeenCalledWith("https://dav.exemple/plans/planning.gan", '"v3"', false);
  });

  it("publie une copie sans version attendue", () => {
    const onPublier = vi.fn();
    rendre({ onPublier });
    fireEvent.click(screen.getByLabelText(/planning\.gan/));
    fireEvent.click(screen.getByRole("button", { name: "Publier une copie" }));
    expect(onPublier).toHaveBeenCalledWith("https://dav.exemple/plans/planning.gan", '"v3"', true);
  });

  it("explique un conflit sans le masquer", () => {
    rendre({ etat: { type: "conflit", message: MESSAGES.conflit } });
    expect(screen.getByRole("status").textContent).toContain("rien n'a été remplacé");
  });

  it("propose de se reconnecter quand la session a expiré", () => {
    const onReconnecter = vi.fn();
    rendre({ etat: { type: "session_expiree", message: MESSAGES.session_expiree }, onReconnecter });
    expect(screen.getByRole("alert").textContent).toContain("session");
    fireEvent.click(screen.getByRole("button", { name: "Se reconnecter" }));
    expect(onReconnecter).toHaveBeenCalledTimes(1);
    const publier = screen.getByRole("button", { name: "Publier" }) as HTMLButtonElement;
    expect(publier.disabled).toBe(true);
  });

  it("nomme un fichier verrouillé", () => {
    rendre({ etat: { type: "verrouille", message: MESSAGES.verrouille } });
    expect(screen.getByRole("status").textContent).toContain("verrouillé");
  });

  it("respecte l'absence de droit de partage", () => {
    rendre({ canShare: false });
    const publier = screen.getByRole("button", { name: "Publier une copie" }) as HTMLButtonElement;
    expect(publier.disabled).toBe(true);
  });

  it("affiche la matrice sans revendiquer d'échange direct avec le cloud", () => {
    rendre();
    expect(screen.getByText("GanttProject Cloud")).toBeTruthy();
    const cloud = PARCOURS.find((ligne) => ligne.service === "GanttProject Cloud");
    expect(cloud?.direct).toBe(false);
    expect(screen.getAllByRole("cell", { name: "non" }).length).toBeGreaterThan(2);
  });

  it("lance la liste à la demande", () => {
    const onLister = vi.fn();
    rendre({ onLister });
    fireEvent.click(screen.getByRole("button", { name: "Lister le dossier" }));
    expect(onLister).toHaveBeenCalledTimes(1);
  });
});
