import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { HtmlReportOptions, OPTIONS_DEFAUT, resumeRapport } from "./HtmlReportOptions";

afterEach(cleanup);

const rendre = (props: Partial<Parameters<typeof HtmlReportOptions>[0]> = {}) =>
  render(
    <HtmlReportOptions
      revision={14}
      titre="Refonte du portail"
      onPreparer={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

describe("rapport HTML", () => {
  it("part de toutes les sections en thème clair", () => {
    rendre();
    expect(screen.getByText(/Refonte du portail · révision 14/)).toBeTruthy();
    expect(
      screen.getByText(/5 section\(s\) — Synthèse, Tâches, Ressources, Calendrier, Diagramme/),
    ).toBeTruthy();
    expect(OPTIONS_DEFAUT.theme).toBe("clair");
  });

  it("décrit les cinq sections proposées", () => {
    rendre();
    for (const nom of ["Synthèse", "Tâches", "Ressources", "Calendrier", "Diagramme"]) {
      expect(screen.getByLabelText(new RegExp(nom))).toBeTruthy();
    }
  });

  it("retire une section et met le résumé à jour", () => {
    rendre();
    fireEvent.click(screen.getByLabelText(/Calendrier/));
    const case_ = screen.getByLabelText(/Calendrier/) as HTMLInputElement;
    expect(case_.checked).toBe(false);
    const resume = screen.getByText(/4 section\(s\)/).textContent ?? "";
    expect(resume).not.toContain("Calendrier");
  });

  it("refuse un rapport sans section", () => {
    rendre();
    for (const nom of ["Synthèse", "Tâches", "Ressources", "Calendrier", "Diagramme"]) {
      fireEvent.click(screen.getByLabelText(new RegExp(nom)));
    }
    expect(screen.getByRole("alert").textContent).toContain("au moins une section");
    const bouton = screen.getByRole("button", { name: "Préparer le rapport" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("change de thème sans perdre les sections", () => {
    rendre();
    fireEvent.click(screen.getByLabelText("Sombre"));
    expect(screen.getByText(/thème sombre/)).toBeTruthy();
    expect(screen.getByText(/5 section\(s\)/)).toBeTruthy();
  });

  it("transmet les sections et dit que le fichier vient du serveur", () => {
    const onPreparer = vi.fn();
    rendre({ onPreparer });
    fireEvent.click(screen.getByLabelText(/Ressources/));
    fireEvent.click(screen.getByRole("button", { name: "Préparer le rapport" }));
    const [options, message] = onPreparer.mock.calls[0];
    expect(options.sections).not.toContain("ressources");
    expect(message).toContain("révision 14");
    expect(message).toContain("exporteur du serveur");
  });

  it("résume les sections dans l'ordre du document", () => {
    expect(resumeRapport({ sections: ["diagramme", "synthese"], theme: "clair" })).toBe(
      "2 section(s) — Synthèse, Diagramme — thème clair",
    );
  });

  it("reste en lecture seule sans droit d'export", () => {
    rendre({ canExport: false });
    const bouton = screen.getByRole("button", { name: "Préparer le rapport" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(screen.getByRole("button", { name: "Fermer" })).toBeTruthy();
  });
});
