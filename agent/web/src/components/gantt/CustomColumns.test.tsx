import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { CustomColumns } from "./CustomColumns";
import type { ProprietePerso } from "../../lib/gantt/customFields";

const proprietes: ProprietePerso[] = [
  { cle: "lot", nom: "Lot", type: "texte", defaut: null, ordre: 0, visible: true, archive: false },
  { cle: "budget", nom: "Budget", type: "nombre", defaut: null, ordre: 1, visible: true, archive: false },
];

afterEach(cleanup);

describe("colonnes personnalisées", () => {
  it("liste les propriétés avec leur clé et leur type", () => {
    render(<CustomColumns proprietes={proprietes} onValider={vi.fn()} onFermer={vi.fn()} />);
    expect(screen.getByRole("rowheader", { name: /Lot/ })).toBeTruthy();
    expect(screen.getByText("lot")).toBeTruthy();
    expect(screen.getAllByText("Nombre").length).toBeGreaterThan(0);
    expect(screen.getByText(/lot → Lot · budget → Budget/)).toBeTruthy();
  });

  it("ajoute une propriété avec une clé proposée depuis le libellé", () => {
    const valider = vi.fn();
    render(<CustomColumns proprietes={proprietes} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Libellé"), { target: { value: "Date de livraison" } });
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "date" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByText("date-de-livraison")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la configuration" }));
    expect(valider).toHaveBeenCalledWith([
      expect.objectContaining({ cle: "lot" }),
      expect.objectContaining({ cle: "budget" }),
      expect.objectContaining({ cle: "date-de-livraison", nom: "Date de livraison", type: "date" }),
    ]);
  });

  it("refuse une clé déjà prise", () => {
    render(<CustomColumns proprietes={proprietes} onValider={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Libellé"), { target: { value: "Autre" } });
    fireEvent.change(screen.getByLabelText("Clé d'échange, facultative"), { target: { value: "lot" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("alert").textContent).toBe("La clé lot existe déjà.");
    expect(document.activeElement).toBe(screen.getByLabelText("Libellé"));
  });

  it("renomme sans changer la clé d'échange", () => {
    const valider = vi.fn();
    render(<CustomColumns proprietes={proprietes} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Libellé de budget"), {
      target: { value: "Budget prévisionnel" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la configuration" }));
    const [envoyees] = valider.mock.calls[0];
    expect(envoyees[1]).toMatchObject({ cle: "budget", nom: "Budget prévisionnel" });
    expect(screen.getByText(/budget → Budget prévisionnel/)).toBeTruthy();
  });

  it("bascule visibilité et archivage", () => {
    const valider = vi.fn();
    render(<CustomColumns proprietes={proprietes} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByLabelText("Visible lot"));
    fireEvent.click(screen.getByLabelText("Archivée budget"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la configuration" }));
    const [envoyees] = valider.mock.calls[0];
    expect(envoyees[0]).toMatchObject({ cle: "lot", visible: false });
    expect(envoyees[1]).toMatchObject({ cle: "budget", archive: true });
  });

  it("vérifie une valeur selon son type et refuse une saisie douteuse", () => {
    render(<CustomColumns proprietes={proprietes} onValider={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Propriété"), { target: { value: "budget" } });
    fireEvent.change(screen.getByLabelText("Valeur"), { target: { value: "beaucoup" } });
    fireEvent.click(screen.getByRole("button", { name: "Vérifier" }));
    expect(screen.getByRole("alert").textContent).toBe("beaucoup n'est pas un nombre.");

    fireEvent.change(screen.getByLabelText("Valeur"), { target: { value: "1 200,50" } });
    fireEvent.click(screen.getByRole("button", { name: "Vérifier" }));
    expect(screen.getByText("Valeur acceptée pour ce type.")).toBeTruthy();
  });

  it("déplace une propriété dans l'ordre", () => {
    const valider = vi.fn();
    render(<CustomColumns proprietes={proprietes} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Descendre lot" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la configuration" }));
    const [envoyees] = valider.mock.calls[0];
    expect(envoyees.map((valeur: ProprietePerso) => valeur.cle)).toEqual(["budget", "lot"]);
  });

  it("reste en lecture seule sans droits", () => {
    render(
      <CustomColumns proprietes={proprietes} canEdit={false} onValider={vi.fn()} onFermer={vi.fn()} />,
    );
    expect((screen.getByRole("button", { name: "Ajouter" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByLabelText("Libellé") as HTMLInputElement).disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Enregistrer la configuration" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });
});
