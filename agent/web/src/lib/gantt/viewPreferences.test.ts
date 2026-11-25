import { describe, expect, it } from "vitest";
import {
  FILTRE_VIDE,
  MAX_REFERENCES,
  SECTION_FORMULES,
  SECTION_REFERENCES,
  chargerColonnesCalculees,
  chargerReferences,
  chargerReglages,
  chargerVue,
  clePreferences,
  cleReglages,
  enregistrerColonnesCalculees,
  enregistrerReferences,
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

describe("colonnes calculées mémorisées", () => {
  const COURTE = { cle: "marge", expression: "duree * 2" };

  it("se relisent à l'identique, par projet et par opérateur", () => {
    const stockage = memoire();
    enregistrerColonnesCalculees(stockage, "p1", "fred", [COURTE]);
    expect(chargerColonnesCalculees(stockage, "p1", "fred")).toEqual([COURTE]);
    expect(chargerColonnesCalculees(stockage, "p1", "autre")).toEqual([]);
    expect(chargerColonnesCalculees(stockage, "p2", "fred")).toEqual([]);
  });

  it("range sa liste à part des réglages du diagramme", () => {
    const stockage = memoire();
    enregistrerColonnesCalculees(stockage, "p1", "fred", [COURTE]);
    enregistrerReglages(stockage, "p1", "fred", "diagramme", REGLAGES);
    expect(cleReglages("p1", "fred", SECTION_FORMULES)).not.toBe(
      cleReglages("p1", "fred", "diagramme"),
    );
    expect(chargerReglages(stockage, "p1", "fred", "diagramme", REGLAGES)).toEqual(REGLAGES);
    expect(chargerColonnesCalculees(stockage, "p1", "fred")).toEqual([COURTE]);
  });

  it("écarte une clé fautive, une expression qui ne s'analyse plus et un doublon", () => {
    const stockage = memoire();
    stockage.setItem(
      cleReglages("p1", "fred", SECTION_FORMULES),
      JSON.stringify([
        COURTE,
        { cle: "Marge haute", expression: "duree" },
        { cle: "casse", expression: "duree *" },
        { cle: "marge", expression: "duree" },
      ]),
    );
    expect(chargerColonnesCalculees(stockage, "p1", "fred")).toEqual([COURTE]);
  });

  it("rend une liste vide sur un contenu illisible", () => {
    const stockage = memoire();
    stockage.setItem(cleReglages("p1", "fred", SECTION_FORMULES), '{"cle":"marge"}');
    expect(chargerColonnesCalculees(stockage, "p1", "fred")).toEqual([]);
  });
});

describe("références mémorisées", () => {
  const REFERENCE = {
    cle: "ref-1",
    nom: "Référence 1",
    date: "2027-01-04",
    taches: [{ cle: "t-lot", nom: "Lot", debut: "2027-01-04", duree: 5 }],
  };
  const SECONDE = { ...REFERENCE, cle: "ref-2", nom: "Référence 2" };

  it("se relisent avec la référence affichée", () => {
    const stockage = memoire();
    enregistrerReferences(stockage, "p1", "fred", {
      choisie: "ref-2",
      references: [REFERENCE, SECONDE],
    });
    expect(chargerReferences(stockage, "p1", "fred")).toEqual({
      choisie: "ref-2",
      references: [REFERENCE, SECONDE],
    });
    expect(chargerReferences(stockage, "p1", "autre").references).toEqual([]);
  });

  it("affiche la plus récente quand la référence choisie a disparu", () => {
    const stockage = memoire();
    enregistrerReferences(stockage, "p1", "fred", {
      choisie: "ref-9",
      references: [REFERENCE, SECONDE],
    });
    expect(chargerReferences(stockage, "p1", "fred").choisie).toBe("ref-1");
  });

  it("écarte une référence incomplète sans perdre les autres", () => {
    const stockage = memoire();
    stockage.setItem(
      cleReglages("p1", "fred", SECTION_REFERENCES),
      JSON.stringify({
        choisie: "ref-1",
        references: [
          REFERENCE,
          { cle: "ref-3", nom: "Référence 3", date: "hier", taches: [] },
          { cle: "ref-4", nom: "Référence 4", date: null, taches: [{ cle: "t-lot", debut: 4 }] },
        ],
      }),
    );
    expect(chargerReferences(stockage, "p1", "fred")).toEqual({
      choisie: "ref-1",
      references: [REFERENCE],
    });
  });

  it("borne le nombre de références gardées", () => {
    const stockage = memoire();
    const nombreuses = Array.from({ length: MAX_REFERENCES + 2 }, (_, index) => ({
      ...REFERENCE,
      cle: `ref-${index + 1}`,
    }));
    enregistrerReferences(stockage, "p1", "fred", { choisie: "ref-1", references: nombreuses });
    expect(chargerReferences(stockage, "p1", "fred").references).toHaveLength(MAX_REFERENCES);
  });

  it("rend un état vide sur un contenu illisible", () => {
    const stockage = memoire();
    stockage.setItem(cleReglages("p1", "fred", SECTION_REFERENCES), "nope");
    expect(chargerReferences(stockage, "p1", "fred")).toEqual({ choisie: "", references: [] });
  });
});
