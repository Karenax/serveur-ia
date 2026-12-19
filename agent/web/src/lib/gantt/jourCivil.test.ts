import { afterEach, describe, expect, it, vi } from "vitest";
import { jourCivilLocal } from "./timeScale";

const decalageMinutes = (instant: Date) => -instant.getTimezoneOffset();

describe("jour civil local du Gantt", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("suit les composantes locales de la date, pas le jour UTC", () => {
    const instant = new Date(2026, 6, 1, 23, 30);
    const attendu = `${instant.getFullYear()}-${String(instant.getMonth() + 1).padStart(2, "0")}-${String(
      instant.getDate(),
    ).padStart(2, "0")}`;
    expect(jourCivilLocal(instant)).toBe(attendu);
  });

  it("complète les mois et les jours sur deux chiffres", () => {
    expect(jourCivilLocal(new Date(2026, 0, 5, 8, 0))).toBe("2026-01-05");
    expect(jourCivilLocal(new Date(2026, 11, 9, 8, 0))).toBe("2026-12-09");
  });

  it("bascule de jour à minuit local, en hiver comme en été", () => {
    for (const [annee, mois, jour] of [
      [2026, 0, 15],
      [2026, 6, 15],
      [2026, 11, 31],
    ] as const) {
      const veille = new Date(annee, mois, jour, 23, 59, 59);
      const lendemain = new Date(annee, mois, jour + 1, 0, 0, 0);
      expect(jourCivilLocal(veille)).toBe(jourCivilLocal(new Date(annee, mois, jour, 12, 0)));
      expect(jourCivilLocal(lendemain)).not.toBe(jourCivilLocal(veille));
    }
  });

  it("ne confond pas le jour local avec le jour UTC au début de la nuit", () => {
    const tot = new Date(2026, 6, 1, 0, 30);
    if (decalageMinutes(tot) <= 0) return;
    // Fuseau à l'est de Greenwich : à 0 h 30 locales, UTC est encore la veille.
    expect(tot.toISOString().slice(0, 10)).toBe("2026-06-30");
    expect(jourCivilLocal(tot)).toBe("2026-07-01");
  });

  it("accepte l'instant courant par défaut via l'horloge simulée", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 2, 3, 22, 45));
    expect(jourCivilLocal()).toBe("2026-03-03");
  });
});
