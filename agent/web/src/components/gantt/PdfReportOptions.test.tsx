import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { OPTIONS_PDF_DEFAUT, PdfReportOptions, resumePdf } from "./PdfReportOptions";

afterEach(cleanup);

const rendre = (props: Partial<Parameters<typeof PdfReportOptions>[0]> = {}) =>
  render(
    <PdfReportOptions
      revision={14}
      titre="Refonte du portail"
      onPreparer={vi.fn()}
      onFermer={vi.fn()}
      {...props}
    />,
  );

describe("rapport PDF", () => {
  it("part de trois sections en A4 portrait", () => {
    rendre();
    expect(OPTIONS_PDF_DEFAUT.sections).toEqual(["synthese", "taches", "diagramme"]);
    expect(screen.getByText(/Refonte du portail · révision 14/)).toBeTruthy();
    expect(
      screen.getByText(/3 section\(s\) · A4 portrait · échelle 100 % · pages numérotées/),
    ).toBeTruthy();
  });

  it("suit le papier et l'orientation choisis", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Papier"), { target: { value: "a3" } });
    fireEvent.change(screen.getByLabelText("Orientation"), { target: { value: "paysage" } });
    expect(screen.getByText(/A3 paysage/)).toBeTruthy();
  });

  it("suit l'échelle du diagramme", () => {
    rendre();
    fireEvent.change(screen.getByLabelText("Échelle du diagramme"), {
      target: { value: "150" },
    });
    expect(screen.getByText(/échelle 150 %/)).toBeTruthy();
  });

  it("signale une pagination retirée", () => {
    rendre();
    fireEvent.click(screen.getByLabelText("Pagination"));
    expect(screen.getByText(/sans pagination/)).toBeTruthy();
    expect(screen.getByText(/les pages ne portent pas leur numéro/)).toBeTruthy();
  });

  it("refuse un PDF sans section", () => {
    rendre();
    for (const nom of ["Synthèse", "Tâches", "Ressources", "Calendrier", "Diagramme"]) {
      const case_ = screen.queryByLabelText(nom) as HTMLInputElement | null;
      if (case_?.checked) fireEvent.click(case_);
    }
    expect(screen.getByRole("alert").textContent).toContain("au moins une section");
    const bouton = screen.getByRole("button", { name: "Préparer le PDF" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("transmet les options et dit que le fichier vient du serveur", () => {
    const onPreparer = vi.fn();
    rendre({ onPreparer });
    fireEvent.click(screen.getByLabelText("Ressources"));
    fireEvent.click(screen.getByRole("button", { name: "Préparer le PDF" }));
    const [options, message] = onPreparer.mock.calls[0];
    expect(options.sections).toEqual(["synthese", "taches", "ressources", "diagramme"]);
    expect(options.format).toBe("a4");
    expect(message).toContain("révision 14");
    expect(message).toContain("exporteur du serveur");
  });

  it("résume les options en une ligne", () => {
    expect(
      resumePdf({ ...OPTIONS_PDF_DEFAUT, format: "letter", orientation: "paysage", pagination: false }),
    ).toBe("3 section(s) · Lettre paysage · échelle 100 % · sans pagination");
  });

  it("reste en lecture seule sans droit d'export", () => {
    rendre({ canExport: false });
    const bouton = screen.getByRole("button", { name: "Préparer le PDF" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(screen.getByRole("button", { name: "Fermer" })).toBeTruthy();
  });
});
