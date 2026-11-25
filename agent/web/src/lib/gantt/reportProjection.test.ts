import { describe, expect, it } from "vitest";
import {
  COLONNES,
  colonnesVisibles,
  corpsSelection,
  identiques,
  libellePeriode,
  ligneTotaux,
  messageVide,
  selectionVide,
  validerSelection,
  valeurCellule,
} from "./reportProjection";
import type { Rapport } from "./reportProjection";

const rapport = (partiel: Partial<Rapport> = {}): Rapport => ({
  revision: 4,
  empreinte: "a".repeat(64),
  titre: "Planning",
  rendu: "tableau",
  periode: { debut: null, fin: null },
  colonnes: [...COLONNES],
  colonnes_masquees: [],
  lignes: [],
  totaux: { lignes: 0 },
  sans_donnees: false,
  avertissements: [],
  ...partiel,
});

describe("projection des rapports", () => {
  it("part d'une sélection complète sans période", () => {
    const selection = selectionVide();
    expect(selection.rendu).toBe("tableau");
    expect(selection.colonnes).toEqual([...COLONNES]);
    expect(selection.legende).toBe(true);
    expect(validerSelection(selection)).toEqual([]);
  });

  it("masque les colonnes de coût sans droit et les nomme", () => {
    const sans = colonnesVisibles(["cle", "nom", "cout", "montant"], false);
    expect(sans.colonnes).toEqual(["cle", "nom"]);
    expect(sans.masquees).toEqual(["cout", "montant"]);
    const avec = colonnesVisibles(["cle", "nom", "cout"], true);
    expect(avec.colonnes).toContain("cout");
    expect(avec.masquees).toEqual([]);
  });

  it("refuse une sélection vide, inconnue ou réservée", () => {
    const vide = validerSelection({ ...selectionVide(), colonnes: [] });
    expect(vide[0].champ).toBe("colonnes");
    const inconnue = validerSelection({ ...selectionVide(), colonnes: ["cle", "budget"] });
    expect(inconnue[0].message).toContain("budget");
    const reservee = validerSelection({ ...selectionVide(), colonnes: ["notes_privees"] });
    expect(reservee[0].message).toContain("réservée");
  });

  it("refuse une période inversée ou illisible", () => {
    const inversee = validerSelection({
      ...selectionVide(),
      debut: "2027-03-01",
      fin: "2027-02-01",
    });
    expect(inversee.map((anomalie) => anomalie.champ)).toContain("fin");
    const illisible = validerSelection({ ...selectionVide(), debut: "31/02/2027" });
    expect(illisible[0].message).toContain("date valide");
  });

  it("envoie un titre de repli quand le champ est vide", () => {
    const corps = corpsSelection({ ...selectionVide(), titre: "   " });
    expect(corps.titre).toBe("Planning");
    expect(corps.debut).toBeNull();
    expect(corps.taches).toEqual([]);
  });

  it("compare deux rendus par révision et empreinte", () => {
    expect(identiques(rapport(), rapport({ rendu: "gantt" }))).toBe(true);
    expect(identiques(rapport(), rapport({ revision: 5 }))).toBe(false);
    expect(identiques(null, rapport())).toBe(false);
  });

  it("résume la période en français", () => {
    expect(libellePeriode(rapport())).toBe("Tout le planning");
    expect(
      libellePeriode(rapport({ periode: { debut: "2027-02-22", fin: "2027-02-28" } })),
    ).toBe("Du 22/02/2027 au 28/02/2027");
    expect(libellePeriode(rapport({ periode: { debut: "2027-02-22", fin: null } }))).toBe(
      "À partir du 22/02/2027",
    );
  });

  it("explique un rapport vide selon la période", () => {
    expect(messageVide(rapport())).toBeNull();
    expect(
      messageVide(rapport({ sans_donnees: true, periode: { debut: "2027-02-22", fin: null } })),
    ).toContain("Élargissez les dates");
    expect(messageVide(rapport({ sans_donnees: true }))).toContain("pour le moment");
  });

  it("aligne les totaux sur les colonnes et formate les cellules", () => {
    const totaux = ligneTotaux(
      rapport({
        colonnes: ["cle", "duree", "avancement", "nom"],
        totaux: { lignes: 3, duree: 10, avancement_moyen: 16.67 },
      }),
    );
    expect(totaux).toEqual(["", "10 j", "16.67 %", ""]);
    expect(valeurCellule({ duree: 3 }, "duree")).toBe("3 j");
    expect(valeurCellule({ debut: "2027-02-22" }, "debut")).toBe("22/02/2027");
    expect(valeurCellule({ nom: null }, "nom")).toBe("");
    expect(valeurCellule({}, "duree")).toBe("0 j");
  });
});
