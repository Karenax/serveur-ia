import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MsProjectExchange } from "./MsProjectExchange";
import type { Tache } from "../../lib/gantt/types";

const tache = (cle: string, nom: string): Tache => ({
  cle,
  nom,
  type: "tache",
  duree: 5,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: "2027-02-15",
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
});

const taches = [tache("1", "Cadrage"), tache("2", "Revue")];

afterEach(cleanup);

describe("échange Microsoft Project", () => {
  it("annonce les conversions et les champs non représentés", () => {
    render(<MsProjectExchange taches={taches} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    expect(screen.getByText(/durées converties à huit heures par jour/)).toBeTruthy();
    expect(screen.getByText("versions de référence")).toBeTruthy();
    expect(screen.getByText(/2 tâche\(s\) à convertir/)).toBeTruthy();
  });

  it("prépare un MSPDI quand le format est retenu", () => {
    const preparer = vi.fn();
    render(<MsProjectExchange taches={taches} onPreparer={preparer} onFermer={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Préparer le fichier MSPDI" }));
    expect(preparer).toHaveBeenCalledWith(
      "MSPDI préparé pour 2 tâche(s) : durées converties à huit heures par jour, liens et jalons écrits.",
    );
  });

  it("refuse le format binaire en le nommant", () => {
    render(<MsProjectExchange taches={taches} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Format"), { target: { value: "mpp" } });
    expect(screen.getByRole("alert").textContent).toContain("Format MPP binaire non pris en charge");
    expect(
      (screen.getByRole("button", { name: "Préparer le fichier MSPDI" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("n'exporte pas sans tâche", () => {
    render(<MsProjectExchange taches={[]} onPreparer={vi.fn()} onFermer={vi.fn()} />);
    expect(
      (screen.getByRole("button", { name: "Préparer le fichier MSPDI" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("reste consultable sans droits d'écriture", () => {
    render(
      <MsProjectExchange taches={taches} canEdit={false} onPreparer={vi.fn()} onFermer={vi.fn()} />,
    );
    expect((screen.getByLabelText("Format") as HTMLSelectElement).disabled).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Préparer le fichier MSPDI" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });
});
