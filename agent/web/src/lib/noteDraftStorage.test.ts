import {afterEach, describe, expect, it, vi} from "vitest";
import {readNoteDraftText, removeNoteDraftText, writeNoteDraftText} from "./noteDraftStorage";

const draftKey = "note-fixture";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  sessionStorage.clear();
});

describe("stockage du brouillon de note", () => {
  it("retrouve le brouillon historique et conserve les nouvelles saisies dans l’onglet HTTPS", () => {
    vi.stubGlobal("window", {location: {protocol: "https:"}});
    localStorage.setItem(draftKey, "brouillon historique");
    expect(readNoteDraftText(draftKey)).toBe("brouillon historique");
    writeNoteDraftText(draftKey, "brouillon actuel");
    expect(readNoteDraftText(draftKey)).toBe("brouillon actuel");
    expect(sessionStorage.getItem(draftKey)).toBe("brouillon actuel");
    expect(localStorage.getItem(draftKey)).toBe("brouillon historique");
    removeNoteDraftText(draftKey);
    expect(readNoteDraftText(draftKey)).toBeNull();
  });

  it("conserve le stockage persistant pour le relais HTTP de l’application", () => {
    vi.stubGlobal("window", {location: {protocol: "http:"}});
    writeNoteDraftText(draftKey, "brouillon local");
    expect(readNoteDraftText(draftKey)).toBe("brouillon local");
    expect(localStorage.getItem(draftKey)).toBe("brouillon local");
    expect(sessionStorage.getItem(draftKey)).toBeNull();
  });
});
