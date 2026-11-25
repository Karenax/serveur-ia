import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ChartExport, PROFIL_DEFAUT, geometrie, resume } from "./ChartExport";
import type { TacheProjetee } from "../../lib/gantt/types";

const tache = (cle: string, debut: string, duree = 3): TacheProjetee => ({
  cle,
  nom: `Tâche ${cle}`,
  debut,
  duree,
  avancement: 0,
  jalon: duree === 0,
  fin_affichee: debut,
  contrainte: null,
  cout_manuel: null,
});

const taches = [tache("1", "2027-02-15"), tache("2", "2027-02-22", 0), tache("3", "2027-03-01", 8)];

const rendre = (props: Partial<Parameters<typeof ChartExport>[0]> = {}) =>
  render(
    <ChartExport
      taches={taches}
      revision={12}
      empreinte={"0".repeat(64)}
      onPreparer={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

afterEach(() => {
  cleanup();
  document.body.classList.remove("gantt-impression");
});

describe("export d'images", () => {
  it("part d'un profil PNG lisible et le résume", () => {
    rendre();
    expect(screen.getByText(/PNG 1494 × \d+ px/)).toBeTruthy();
    expect(screen.getByRole("img", { name: /Aperçu de l'image 1494 pixels/ })).toBeTruthy();
    expect(PROFIL_DEFAUT.format).toBe("png");
  });

  it("suit la largeur choisie", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Largeur"), { target: { value: "800" } });
    expect(screen.getByText(/PNG 800 × \d+ px/)).toBeTruthy();
  });

  it("annonce un fond opaque en JPEG", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Format"), { target: { value: "jpeg" } });
    expect(screen.getByText(/JPEG \d+ × \d+ px/)).toBeTruthy();
    expect(screen.getByText(/JPEG écrit sur fond opaque/)).toBeTruthy();
  });

  it("réduit l'échelle plutôt que de sortir du cadre", () => {
    const etale = [...taches, tache("4", "2027-08-02", 5)];
    const calcul = geometrie(etale, { ...PROFIL_DEFAUT, largeur: 800, echelle: 12 });
    expect(calcul.echelle).toBeLessThan(12);
    expect(calcul.avertissements[0]).toMatch(/Échelle réduite/);
    expect(calcul.jours).toBeGreaterThan(20);
  });

  it("signale un diagramme trop étroit pour la largeur", () => {
    const calcul = geometrie([tache("1", "2027-02-15")], { ...PROFIL_DEFAUT, echelle: 2 });
    expect(calcul.avertissements.some((message) => message.includes("occupe que"))).toBe(true);
  });

  it("découpe en pages au-delà d'une page", () => {
    const beaucoup = Array.from({ length: 60 }, (_, rang) =>
      tache(String(rang + 1), "2027-02-15", 2),
    );
    const calcul = geometrie(beaucoup, PROFIL_DEFAUT);
    expect(calcul.lignesParPage).toBeLessThan(60);
    expect(calcul.pages).toBe(2);
    expect(resume(PROFIL_DEFAUT, calcul)).toContain("2 pages");
  });

  it("refuse la charge sans données de charge", () => {
    const onPreparer = vi.fn();
    rendre({ onPreparer });
    fireEvent.change(screen.getByLabelText("Contenu"), { target: { value: "charge" } });
    expect(screen.getByRole("alert").textContent).toContain("Aucune charge calculée");
    const bouton = screen.getByRole("button", { name: "Préparer l'image" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("dessine la charge quand elle est fournie", () => {
    rendre({
      groupesCharge: [
        {
          cle: "r1",
          nom: "Ada",
          role: "Concepteur",
          periodes: [
            { cle: "2027-02-15", debut: "2027-02-15", fin: "2027-02-15", charge: 2, capacite: 1, depassement: 1, taches: ["1"] },
            { cle: "2027-02-16", debut: "2027-02-16", fin: "2027-02-16", charge: 1, capacite: 1, depassement: 0, taches: ["1"] },
          ],
          charge: 3,
          capacite: 2,
          depassement: 1,
        },
      ],
    });
    fireEvent.change(screen.getByLabelText("Contenu"), { target: { value: "charge" } });
    expect(screen.getByText(/Ada · 3\.0 \/ 2\.0/)).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("transmet le profil et dit que le fichier vient du serveur", () => {
    const onPreparer = vi.fn();
    rendre({ onPreparer });
    fireEvent.click(screen.getByRole("button", { name: "Préparer l'image" }));
    expect(onPreparer).toHaveBeenCalledTimes(1);
    const [profil, message] = onPreparer.mock.calls[0];
    expect(profil.format).toBe("png");
    expect(message).toMatch(/PNG 1494/);
    expect(message).toContain("exporteur du serveur");
  });

  it("imprime l'aperçu en isolant la planche", () => {
    const imprimer = vi.fn();
    const original = window.print;
    Object.defineProperty(window, "print", { value: imprimer, configurable: true });
    rendre();
    fireEvent.click(screen.getByRole("button", { name: "Imprimer l'aperçu" }));
    expect(imprimer).toHaveBeenCalledTimes(1);
    expect(document.body.classList.contains("gantt-impression")).toBe(false);
    Object.defineProperty(window, "print", { value: original, configurable: true });
  });

  it("reste en lecture seule sans droit d'export", () => {
    rendre({ canExport: false });
    const bouton = screen.getByRole("button", { name: "Préparer l'image" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(screen.getByRole("button", { name: "Fermer" })).toBeTruthy();
  });
});
