import { afterEach, describe, expect, it } from "vitest";
import { cleanup, renderHook } from "@testing-library/react";
import { useVueDiagramme } from "./useVueDiagramme";
import { cleReglages } from "../../lib/gantt/viewPreferences";

const cle = cleReglages("p1", "alice", "diagramme-vue");

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("préférences de la vue Diagramme", () => {
  it("relit une vue ancienne sans detailComplet en gardant zoom et largeur", () => {
    window.localStorage.setItem(cle, JSON.stringify({ zoom: "mois", largeurGauche: 320 }));
    const { result } = renderHook(() => useVueDiagramme("p1", "alice", 1200));
    expect(result.current.zoom).toBe("mois");
    expect(result.current.largeurGauche).toBe(320);
    expect(result.current.detailComplet).toBe(false);
  });

  it("ignore une préférence corrompue sans perdre les valeurs par défaut", () => {
    window.localStorage.setItem(cle, "{");
    const { result } = renderHook(() => useVueDiagramme("p1", "alice", 1200));
    expect(result.current.zoom).toBe("semaine");
    expect(result.current.detailComplet).toBe(false);
  });
});
