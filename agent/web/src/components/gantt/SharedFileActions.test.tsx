import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import {
  LIBELLES_EMPLACEMENT,
  SharedFileActions,
  emplacementDe,
  type FichierLocal,
} from "./SharedFileActions";

afterEach(cleanup);

const fichier = (partiel: Partial<FichierLocal> = {}): FichierLocal => ({
  nom: "planning.gan",
  chemin: "C:\\Plans\\planning.gan",
  empreinte: "a".repeat(64),
  emplacement: "local",
  ...partiel,
});

const rendre = (props: Partial<Parameters<typeof SharedFileActions>[0]> = {}) =>
  render(
    <SharedFileActions onOuvrir={vi.fn()} onEnregistrer={vi.fn()} {...props} />,
  );

describe("fichier local", () => {
  it("n'affiche rien à enregistrer sans fichier ouvert", () => {
    rendre();
    expect(screen.getByText("Aucun fichier ouvert.")).toBeTruthy();
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    expect(enregistrer.disabled).toBe(true);
  });

  it("dit d'où vient le fichier et que l'écriture est permise", () => {
    rendre({ fichier: fichier({ chemin: "\\\\partage\\plans\\planning.gan", emplacement: "reseau" }) });
    expect(screen.getByText("planning.gan")).toBeTruthy();
    expect(screen.getByText(LIBELLES_EMPLACEMENT.reseau)).toBeTruthy();
    expect(screen.getByText("autorisée")).toBeTruthy();
    expect(screen.getByText("inchangé")).toBeTruthy();
  });

  it("reconnaît un partage, un disque cloud et un dossier local", () => {
    expect(emplacementDe("\\\\serveur\\plans\\a.gan")).toBe("reseau");
    expect(emplacementDe("//serveur/plans/a.gan")).toBe("reseau");
    expect(emplacementDe("C:\\Users\\Fred\\OneDrive\\plans\\a.gan")).toBe("cloud");
    expect(emplacementDe("C:\\Plans\\a.gan")).toBe("local");
  });

  it("refuse d'écraser un fichier modifié hors Kiara", () => {
    const onEnregistrer = vi.fn();
    rendre({ fichier: fichier({ modifieDepuis: true }), onEnregistrer });
    expect(screen.getByRole("alert").textContent).toContain("a changé depuis son ouverture");
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    expect(enregistrer.disabled).toBe(true);
    fireEvent.click(screen.getByLabelText(/Remplacer le fichier modifié/));
    const apres = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    expect(apres.disabled).toBe(false);
    fireEvent.click(apres);
    expect(onEnregistrer).toHaveBeenCalledWith("ecraser");
  });

  it("propose toujours une copie séparée quand l'écriture est permise", () => {
    const onEnregistrer = vi.fn();
    rendre({ fichier: fichier({ modifieDepuis: true }), onEnregistrer });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer une copie" }));
    expect(onEnregistrer).toHaveBeenCalledWith("copie");
    expect(screen.getByText(/l'original reste récupérable/)).toBeTruthy();
  });

  it("nomme un partage en lecture seule", () => {
    rendre({ fichier: fichier({ lectureSeule: true }) });
    expect(screen.getByText("refusée par le système")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("n'autorise pas l'écriture");
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    expect(enregistrer.disabled).toBe(true);
  });

  it("respecte l'absence de droit d'écriture", () => {
    rendre({ fichier: fichier(), canWrite: false });
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    expect(enregistrer.disabled).toBe(true);
  });

  it("signale que le client bureau n'est pas joint", () => {
    rendre({ fichier: fichier() });
    expect(screen.getByRole("status").textContent).toContain("client bureau");
  });

  it("ouvre un fichier récent avec son emplacement", () => {
    const onOuvrir = vi.fn();
    rendre({
      onOuvrir,
      recents: [
        fichier({ nom: "ancien.gan", chemin: "C:\\Users\\Fred\\Dropbox\\ancien.gan" }),
        fichier({ nom: "partage.gan", chemin: "\\\\serveur\\plans\\partage.gan" }),
      ],
    });
    expect(screen.getByText(/Disque cloud/)).toBeTruthy();
    expect(screen.getByText(/Partage réseau/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "partage.gan" }));
    expect(onOuvrir).toHaveBeenCalledWith("\\\\serveur\\plans\\partage.gan");
  });

  it("dit qu'il n'y a aucun fichier récent", () => {
    rendre({ fichier: fichier() });
    expect(screen.getByText("Aucun fichier récent.")).toBeTruthy();
  });
});
