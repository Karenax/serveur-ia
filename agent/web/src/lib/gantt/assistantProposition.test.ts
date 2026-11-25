import { describe, expect, it } from "vitest";
import {
  dateFr,
  lienProposition,
  propositionDepuisRevue,
  recuDepuisUrl,
  revuePerimee,
  type RevueProposition,
} from "./assistantProposition";

const RECU = "eyJjaGFyZ2UiOiJ4Iiwic2lnbmF0dXJlIjoieSJ9";

const revue = (patch: Partial<RevueProposition> = {}): RevueProposition => ({
  projet: "p1",
  revision: 4,
  intention: "allonger l'étude",
  lignes: [
    { cle: "t1", nom: "Étude", avant: "2026-11-25", apres: "2026-11-27", raison: "durée modifiée" },
  ],
  tronquee: false,
  refus: null,
  recu: RECU,
  empreinte: "ab".repeat(32),
  expire_le: 1_800_000_000,
  operateur: "fred",
  conversation: "conv-1",
  perimee: false,
  ...patch,
});

describe("reçu porté par un lien", () => {
  it("se lit avec ou sans point d'interrogation", () => {
    expect(recuDepuisUrl(`?proposition=${RECU}`)).toBe(RECU);
    expect(recuDepuisUrl(`proposition=${RECU}`)).toBe(RECU);
  });

  it("ignore un lien vide, tronqué ou d'un autre genre", () => {
    expect(recuDepuisUrl("")).toBeNull();
    expect(recuDepuisUrl("?autre=1")).toBeNull();
    expect(recuDepuisUrl("?proposition=court")).toBeNull();
    expect(recuDepuisUrl("?proposition=pas%20un%20recu")).toBeNull();
  });

  it("se partage sans les dates calculées", () => {
    expect(lienProposition("/projets/p1/planification?onglet=diagramme", RECU)).toBe(
      `/projets/p1/planification?proposition=${RECU}`,
    );
  });
});

describe("traduction d'une revue", () => {
  it("garde les lignes et compte les opérations", () => {
    const proposition = propositionDepuisRevue(revue());
    expect(proposition.recu).toBe(RECU);
    expect(proposition.intention).toBe("allonger l'étude");
    expect(proposition.operations).toBe(1);
    expect(proposition.lignes[0]).toEqual({
      cle: "t1",
      nom: "Étude",
      avant: "2026-11-25",
      apres: "2026-11-27",
      raison: "durée modifiée",
    });
  });

  it("signale une revue périmée", () => {
    expect(revuePerimee(revue())).toBe(false);
    expect(revuePerimee(revue({ perimee: true }))).toBe(true);
    expect(
      revuePerimee(
        revue({ refus: { code: "revision_perimee", message: "le planning a changé" } }),
      ),
    ).toBe(true);
  });

  it("écrit une date française sans décaler le jour", () => {
    expect(dateFr("2026-11-25")).toBe("25/11/2026");
    expect(dateFr(null)).toBe("—");
  });
});
