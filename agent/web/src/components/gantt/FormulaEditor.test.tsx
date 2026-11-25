import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { FormulaEditor } from "./FormulaEditor";

const lignes = [
  { libelle: "Cadrage", valeurs: { jours: 5, charge: 100, duree: 5 } },
  { libelle: "Revue", valeurs: { jours: 2, charge: 50, duree: 2 } },
];

afterEach(cleanup);

describe("colonnes calculées", () => {
  it("calcule une expression sur les lignes affichées", () => {
    render(
      <FormulaEditor
        lignes={lignes}
        colonnes={[{ cle: "effort", expression: "jours * charge / 100" }]}
        onValider={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    const ligneCadrage = screen.getByRole("rowheader", { name: "Cadrage" }).closest("tr")!;
    expect(ligneCadrage.textContent).toContain("5");
    const ligneRevue = screen.getByRole("rowheader", { name: "Revue" }).closest("tr")!;
    expect(ligneRevue.textContent).toContain("1");
  });

  it("n'invente pas de valeur quand une donnée manque", () => {
    render(
      <FormulaEditor
        lignes={[{ libelle: "Sans date", valeurs: { jours: 3 } }]}
        colonnes={[{ cle: "total", expression: "jours * duree" }]}
        onValider={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    expect(screen.getByRole("rowheader", { name: "Sans date" }).closest("tr")!.textContent).toContain("—");
  });

  it("ajoute une colonne après vérification de l'expression", () => {
    const valider = vi.fn();
    render(<FormulaEditor lignes={lignes} onValider={valider} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nom de la colonne"), { target: { value: "effort" } });
    fireEvent.change(screen.getByLabelText("Expression"), {
      target: { value: "jours * charge / 100" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les colonnes" }));
    expect(valider).toHaveBeenCalledWith([{ cle: "effort", expression: "jours * charge / 100" }]);
  });

  it("refuse un champ inconnu en le nommant", () => {
    render(<FormulaEditor lignes={lignes} onValider={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Nom de la colonne"), { target: { value: "x" } });
    fireEvent.change(screen.getByLabelText("Expression"), { target: { value: "budget * 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("alert").textContent).toBe("formule : champ « budget » inconnu");
  });

  it("refuse un nom vide et ramène le focus", () => {
    render(<FormulaEditor lignes={lignes} onValider={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Expression"), { target: { value: "jours" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("alert").textContent).toBe("Nommez la colonne calculée.");
    expect(document.activeElement).toBe(screen.getByLabelText("Nom de la colonne"));
  });

  it("masque les champs de coût sans la faculté et refuse la formule", () => {
    render(<FormulaEditor lignes={lignes} onValider={vi.fn()} onFermer={vi.fn()} />);
    expect(screen.getByText(/Champs disponibles/).textContent).not.toContain("cout");
    fireEvent.change(screen.getByLabelText("Nom de la colonne"), { target: { value: "marge" } });
    fireEvent.change(screen.getByLabelText("Expression"), { target: { value: "cout / jours" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "formule : champ « cout » réservé à la faculté des coûts",
    );
  });

  it("nomme un cycle entre colonnes", () => {
    render(
      <FormulaEditor
        lignes={lignes}
        colonnes={[
          { cle: "a", expression: "col.b + 1" },
          { cle: "b", expression: "col.a + 1" },
        ]}
        onValider={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert").textContent).toContain("cycle entre colonnes");
  });

  it("refuse une division par zéro au lieu d'afficher l'infini", () => {
    render(
      <FormulaEditor
        lignes={[{ libelle: "Zéro", valeurs: { jours: 3, duree: 0 } }]}
        colonnes={[{ cle: "ratio", expression: "jours / duree" }]}
        onValider={vi.fn()}
        onFermer={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert").textContent).toBe("formule : division par zéro");
  });
});
