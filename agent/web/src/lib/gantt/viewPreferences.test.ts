import { describe, expect, it } from "vitest";
import {
  FILTRE_VIDE,
  chargerReglages,
  chargerVue,
  clePreferences,
  cleReglages,
  enregistrerReglages,
  enregistrerVue,
} from "./viewPreferences";

const memoire = () => {
  const donnees = new Map<string, string>();
  return {
    donnees,
    getItem: (cle: string) => donnees.get(cle) ?? null,
    setItem: (cle: string, valeur: string) => {
      donnees.set(cle, valeur);
    },
  };
};

const REGLAGES = {
  jalons: true,
  contraste: "neutre",
  champs: ["debut", "fin"],
  periode: "auto",
  debut: null as string | null,
  fin: null as string | null,
};

describe("vue mémorisée", () => {
  it("se relit par projet et par opérateur", () => {
    const stockage = memoire();
    enregistrerVue(stockage, "p1", "fred", { ...FILTRE_VIDE, recherche: "cahier" });
    expect(chargerVue(stockage, "p1", "fred").recherche).toBe("cahier");
    expect(chargerVue(stockage, "p1", "autre").recherche).toBe("");
    expect(chargerVue(stockage, "p2", "fred").recherche).toBe("");
  });

  it("complète une vue enregistrée à moitié avec les défauts", () => {
    const stockage = memoire();
    stockage.setItem(clePreferences("p1", "fred"), JSON.stringify({ avancement: "termine" }));
    const relue = chargerVue(stockage, "p1", "fred");
    expect(relue.avancement).toBe("termine");
    expect(relue.cheminCritique).toBe(false);
    expect(relue.recherche).toBe("");
  });

  it("rend les défauts sur une vue illisible", () => {
    const stockage = memoire();
    stockage.setItem(clePreferences("p1", "fred"), "{");
    expect(chargerVue(stockage, "p1", "fred")).toEqual(FILTRE_VIDE);
  });
});

describe("réglages d'écran mémorisés", () => {
  it("se relisent à l'identique, période fixe comprise", () => {
    const stockage = memoire();
    const pose = { ...REGLAGES, periode: "fixe", debut: "2027-02-01", fin: "2027-02-28" };
    enregistrerReglages(stockage, "p1", "fred", "diagramme", pose);
    expect(chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES)).toEqual(pose);
  });

  it("se rangent à part de la vue et par opérateur", () => {
    const stockage = memoire();
    enregistrerReglages(stockage, "p1", "fred", "diagramme", REGLAGES);
    expect(cleReglages("p1", "fred", "diagramme")).not.toBe(clePreferences("p1", "fred"));
    expect(chargerReglages(stockage, "p1", "autre", "diagramme", REGLAGES)).toEqual(REGLAGES);
    expect(chargerReglages(stockage, "p1", "fred", "autre", REGLAGES)).toEqual(REGLAGES);
  });

  it("écarte une clé inconnue", () => {
    const stockage = memoire();
    stockage.setItem(
      cleReglages("p1", "fred", "diagramme"),
      JSON.stringify({ jalons: false, reglageDisparu: 12 }),
    );
    const relu = chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES);
    expect(relu.jalons).toBe(false);
    expect("reglageDisparu" in relu).toBe(false);
  });

  it("retombe sur le défaut quand le type a changé", () => {
    const stockage = memoire();
    stockage.setItem(
      cleReglages("p1", "fred", "diagramme"),
      JSON.stringify({ jalons: "oui", champs: [1, 2], debut: 4 }),
    );
    const relu = chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES);
    expect(relu.jalons).toBe(true);
    expect(relu.champs).toEqual(["debut", "fin"]);
    expect(relu.debut).toBeNull();
  });

  it("rend les défauts quand le contrôle refuse la valeur", () => {
    const stockage = memoire();
    enregistrerReglages(stockage, "p1", "fred", "diagramme", {
      ...REGLAGES,
      periode: "semaine",
    });
    const relu = chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES, (valeur) =>
      valeur.periode === "auto" || valeur.periode === "fixe",
    );
    expect(relu.periode).toBe("auto");
  });

  it("ne partage pas ses listes avec le défaut", () => {
    const stockage = memoire();
    const relu = chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES);
    relu.champs.push("avancement");
    expect(REGLAGES.champs).toEqual(["debut", "fin"]);
    expect(chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES).champs).toEqual([
      "debut",
      "fin",
    ]);
  });

  it("n'échoue pas quand le stockage refuse l'écriture", () => {
    const refuse = {
      getItem: () => null,
      setItem: () => {
        throw new Error("quota");
      },
    };
    expect(() =>
      enregistrerReglages(refuse, "p1", "fred", "diagramme", REGLAGES),
    ).not.toThrow();
    expect(chargerReglages(refuse, "p1", "fred", "diagramme", REGLAGES)).toEqual(REGLAGES);
  });
});
