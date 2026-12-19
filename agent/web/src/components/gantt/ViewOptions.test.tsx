import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ViewOptions } from "./ViewOptions";
import {
  FILTRE_VIDE,
  chargerVue,
  clePreferences,
  enregistrerVue,
  filtrerTaches,
  type Filtre,
} from "../../lib/gantt/viewPreferences";
import type { Tache, TacheProjetee } from "../../lib/gantt/types";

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
  { ...tache("lot", "Lot cadrage"), type: "groupe", duree: 0 },
  tache("a", "Études de marché", { parent: "lot", avancement: 100, responsable: "alice" }),
  tache("b", "Rédaction", { parent: "lot", avancement: 40, debut: "2027-02-01" }),
  tache("c", "Recette", { avancement: 0, debut: "2027-03-01" }),
];
const projection: TacheProjetee[] = [
  { cle: "lot", nom: "Lot cadrage", debut: "2027-01-04", duree: 0, avancement: 0, jalon: false, fin_affichee: "2027-03-05", contrainte: null, cout_manuel: null },
  { cle: "a", nom: "Études de marché", debut: "2027-01-04", duree: 2, avancement: 100, jalon: false, fin_affichee: "2027-01-05", contrainte: null, cout_manuel: null },
  { cle: "b", nom: "Rédaction", debut: "2027-02-01", duree: 2, avancement: 40, jalon: false, fin_affichee: "2027-02-02", contrainte: null, cout_manuel: null },
  { cle: "c", nom: "Recette", debut: "2027-03-01", duree: 2, avancement: 0, jalon: false, fin_affichee: "2027-03-02", contrainte: null, cout_manuel: null },
];

afterEach(cleanup);

const cles = (filtre: Filtre, options = {}) =>
  filtrerTaches(taches, projection, filtre, { aujourdhui: "2027-01-10", ...options }).map((valeur) => valeur.cle);

describe("filtrage", () => {
  it("cherche sans casse ni accents et garde le groupe parent", () => {
    expect(cles({ ...FILTRE_VIDE, recherche: "etudes" })).toEqual(["lot", "a"]);
    expect(cles({ ...FILTRE_VIDE, recherche: "ETUDES DE MARCHE" })).toEqual(["lot", "a"]);
  });

  it("filtre l'avancement, le responsable, l'échéance et le retard", () => {
    expect(cles({ ...FILTRE_VIDE, avancement: "termine" })).toEqual(["lot", "a"]);
    expect(cles({ ...FILTRE_VIDE, avancement: "en_cours" })).toEqual(["lot", "b"]);
    expect(cles({ ...FILTRE_VIDE, responsable: "alice" })).toEqual(["lot", "a"]);
    expect(cles({ ...FILTRE_VIDE, echeance: "2027-02-10" })).toEqual(["lot", "a", "b"]);
    expect(cles({ ...FILTRE_VIDE, retard: true }, { aujourdhui: "2027-02-10" })).toEqual(["lot", "b"]);
  });

  it("filtre le chemin critique quand le calcul existe et une date à atteindre", () => {
    expect(cles({ ...FILTRE_VIDE, cheminCritique: true }, { critiques: ["b"] })).toEqual(["lot", "b"]);
    expect(cles({ ...FILTRE_VIDE, cheminCritique: true })).toEqual(["lot", "a", "b", "c"]);
    expect(cles({ ...FILTRE_VIDE, dateAtteindre: "2027-02-01" })).toEqual(["lot", "b"]);
  });

  it("rend toutes les tâches quand aucun filtre n'est actif", () => {
    expect(cles(FILTRE_VIDE)).toEqual(["lot", "a", "b", "c"]);
  });
});

describe("préférences de vue", () => {
  const memoire = () => {
    const donnees = new Map<string, string>();
    return {
      getItem: (cle: string) => donnees.get(cle) ?? null,
      setItem: (cle: string, valeur: string) => void donnees.set(cle, valeur),
    };
  };

  it("mémore la vue par projet et par opérateur", () => {
    const stockage = memoire();
    const filtre: Filtre = { ...FILTRE_VIDE, recherche: "recette", retard: true };
    enregistrerVue(stockage, "p1", "alice", filtre);
    enregistrerVue(stockage, "p1", "bob", { ...FILTRE_VIDE, avancement: "termine" });
    expect(chargerVue(stockage, "p1", "alice")).toEqual(filtre);
    expect(chargerVue(stockage, "p1", "bob").avancement).toBe("termine");
    expect(chargerVue(stockage, "p2", "alice")).toEqual(FILTRE_VIDE);
    expect(clePreferences("p1", "alice")).toBe("kiara.gantt.vue.alice.p1");
  });

  it("résiste à un stockage corrompu ou absent", () => {
    expect(chargerVue({ getItem: () => "{" }, "p1", "alice")).toEqual(FILTRE_VIDE);
    expect(chargerVue({ getItem: () => null }, "p1", "alice")).toEqual(FILTRE_VIDE);
    expect(() => enregistrerVue({ setItem: () => { throw new Error("plein"); } }, "p1", "alice", FILTRE_VIDE)).not.toThrow();
  });
});

describe("options de vue", () => {
  it("modifie un filtre et le réinitialise", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <ViewOptions filtre={FILTRE_VIDE} onChange={onChange} total={4} affichees={4} />,
    );
    fireEvent.change(screen.getByLabelText("Recherche dans la vue"), { target: { value: "recette" } });
    expect(onChange).toHaveBeenCalledWith({ ...FILTRE_VIDE, recherche: "recette" });
    expect(screen.queryByRole("button", { name: "Réinitialiser la vue" })).toBeNull();
    rerender(
      <ViewOptions
        filtre={{ ...FILTRE_VIDE, recherche: "recette" }}
        onChange={onChange}
        total={4}
        affichees={1}
      />,
    );
    expect(screen.getByRole("status").textContent).toBe("1 tâche affichée sur 4.");
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser la vue" }));
    expect(onChange).toHaveBeenCalledWith(FILTRE_VIDE);
  });

  it("trouve une tache par son nom sans toucher au filtre", () => {
    const onChange = vi.fn();
    const approcher = vi.fn();
    render(
      <ViewOptions
        filtre={FILTRE_VIDE}
        onChange={onChange}
        total={4}
        affichees={4}
        taches={taches.map(({ cle, nom }) => ({ cle, nom }))}
        onApprocher={approcher}
      />,
    );
    fireEvent.change(screen.getByLabelText("Trouver une tâche"), { target: { value: "recette" } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.keyDown(screen.getByLabelText("Trouver une tâche"), { key: "Enter" });
    expect(approcher).toHaveBeenCalledWith("c");
    fireEvent.change(screen.getByLabelText("Trouver une tâche"), { target: { value: "redaction" } });
    fireEvent.click(screen.getByRole("button", { name: "Rédaction" }));
    expect(approcher).toHaveBeenLastCalledWith("b");
    expect(onChange).not.toHaveBeenCalled();
  });

  it("explique l'absence de resultat et ferme sur Echap", () => {
    const fermer = vi.fn();
    render(
      <ViewOptions
        filtre={FILTRE_VIDE}
        onChange={vi.fn()}
        total={4}
        affichees={4}
        taches={[{ cle: "c", nom: "Recette" }]}
        onFermer={fermer}
      />,
    );
    fireEvent.change(screen.getByLabelText("Trouver une tâche"), { target: { value: "inconnue" } });
    expect(screen.getAllByRole("status").map((valeur) => valeur.textContent)).toContain(
      "Aucune tâche ne porte ce nom.",
    );
    fireEvent.keyDown(screen.getByLabelText("Trouver une tâche"), { key: "Escape" });
    expect(fermer).toHaveBeenCalled();
  });

  it("désactive le chemin critique sans calcul disponible", () => {
    render(<ViewOptions filtre={FILTRE_VIDE} onChange={vi.fn()} total={4} affichees={4} />);
    expect((screen.getByLabelText("Tâches critiques seulement") as HTMLInputElement).disabled).toBe(true);
  });
});
