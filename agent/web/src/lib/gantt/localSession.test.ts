import { describe, expect, it } from "vitest";
import {
  MESSAGES,
  deciderEnregistrement,
  libelleSession,
  marquerConflit,
  marquerEnregistree,
  marquerModifiee,
  reprendre,
  sessionNeuve,
} from "./localSession";

describe("session locale", () => {
  it("part ouverte, à la version zéro, sans ordonnancement", () => {
    const session = sessionNeuve("C:\\Plans\\planning.json");
    expect(session.version).toBe(0);
    expect(session.etat).toBe("ouverte");
    expect(session.ordonnance).toBe(false);
    expect(libelleSession(session)).toContain("version 0");
  });

  it("n'avance la version qu'à l'enregistrement", () => {
    const modifiee = marquerModifiee(sessionNeuve("a.json"), 4);
    expect(modifiee.version).toBe(0);
    expect(modifiee.etat).toBe("modifiee");
    const enregistree = marquerEnregistree(modifiee, "b".repeat(64));
    expect(enregistree.version).toBe(1);
    expect(enregistree.etat).toBe("ouverte");
    expect(enregistree.empreinte).toHaveLength(64);
  });

  it("refuse d'écrire sur un conflit sans accord", () => {
    const conflit = marquerConflit(marquerModifiee(sessionNeuve("a.json"), 2));
    expect(deciderEnregistrement(conflit)).toEqual({
      permis: false,
      motif: MESSAGES.fichier_modifie,
    });
    expect(deciderEnregistrement(conflit, { ecraser: true }).permis).toBe(true);
    expect(deciderEnregistrement(conflit, { copie: true }).permis).toBe(true);
  });

  it("refuse d'écrire sur une session fermée", () => {
    const fermee = { ...sessionNeuve("a.json"), etat: "fermee" as const };
    expect(deciderEnregistrement(fermee).permis).toBe(false);
  });

  it("autorise l'écriture d'une session modifiée", () => {
    expect(deciderEnregistrement(marquerModifiee(sessionNeuve("a.json"), 1)).permis).toBe(true);
  });

  it("reprend le document principal quand il est lisible", () => {
    const reprise = reprendre("a.json", { principal: true, secours: true });
    expect(reprise.session?.etat).toBe("reprise");
    expect(reprise.message).toContain("Document principal");
  });

  it("reprend la copie de secours quand le principal est perdu", () => {
    const reprise = reprendre("a.json", { principal: false, secours: true });
    expect(reprise.session?.copieSecours).toBe(true);
    expect(reprise.message).toContain("copie de secours");
  });

  it("le dit quand rien n'est récupérable", () => {
    const reprise = reprendre("a.json", { principal: false, secours: false });
    expect(reprise.session).toBeNull();
    expect(reprise.message).toBe(MESSAGES.aucun);
  });

  it("décrit chaque état sans jargon", () => {
    expect(libelleSession(null)).toBe("Aucun document local ouvert.");
    expect(libelleSession(marquerModifiee(sessionNeuve("a.json"), 3))).toContain(
      "Modifications non enregistrées",
    );
    expect(libelleSession(marquerConflit(sessionNeuve("a.json")))).toContain("changé dehors");
  });
});
