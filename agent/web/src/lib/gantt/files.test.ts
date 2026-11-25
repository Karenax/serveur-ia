import { afterEach, describe, expect, it, vi } from "vitest";
import {
  LIMITE_OCTETS,
  cheminRefuse,
  choisirFichierNatif,
  clientNatif,
  enregistrerNatif,
  nomExport,
  nomSansChemin,
  telecharger,
  verifierFichierGan,
} from "./files";

const fichier = (nom: string, taille: number) => ({ nom, taille, type: "application/x-ganttproject" });

afterEach(() => {
  vi.unstubAllGlobals();
  delete (globalThis as { __TAURI__?: unknown }).__TAURI__;
});

describe("bornes du fichier", () => {
  it("accepte un .gan sous la limite", () => {
    expect(verifierFichierGan(fichier("planning.gan", 2048))).toEqual({ ok: true });
    expect(verifierFichierGan(fichier("PLANNING.GAN", LIMITE_OCTETS))).toEqual({ ok: true });
  });

  it("refuse une autre extension, un fichier vide ou trop gros", () => {
    expect(verifierFichierGan(fichier("planning.xml", 10))).toEqual({
      ok: false,
      motif: "Choisissez un fichier GanttProject au format .gan.",
    });
    expect(verifierFichierGan(fichier("planning.gan", 0))).toEqual({
      ok: false,
      motif: "Le fichier est vide.",
    });
    expect(verifierFichierGan(fichier("planning.gan", LIMITE_OCTETS + 1))).toEqual({
      ok: false,
      motif: "Choisissez un fichier .gan de 5 Mo maximum.",
    });
  });
});

describe("chemins", () => {
  it("extrait le nom d'un chemin Windows ou POSIX", () => {
    expect(nomSansChemin("D:\\Projets\\Refonte\\planning.gan")).toBe("planning.gan");
    expect(nomSansChemin("/home/fred/planning.gan")).toBe("planning.gan");
    expect(nomSansChemin("planning.gan")).toBe("planning.gan");
    expect(nomSansChemin("D:\\Projets\\")).toBe("Projets");
  });

  it("refuse les dossiers système, les partages et les chemins de périphérique", () => {
    expect(cheminRefuse("C:\\Windows\\planning.gan")).toContain("dossier système");
    expect(cheminRefuse("C:\\Program Files\\Kiara\\planning.gan")).toContain("dossier système");
    expect(cheminRefuse("\\\\?\\C:\\planning.gan")).toContain("périphérique");
    expect(cheminRefuse("\\\\serveur\\partage\\planning.gan")).toContain("partages réseau");
    expect(cheminRefuse("planning.gan")).toContain("chemin absolu");
    expect(cheminRefuse("")).toContain("emplacement");
    expect(cheminRefuse("D:\\Projets\\Refonte\\planning.gan")).toBeNull();
  });
});

describe("enregistrement et client natif", () => {
  it("nomme l'export sans caractère interdit et garde l'extension", () => {
    expect(nomExport({ nom: "refonte:rev14.gan", revision: 14 }, "Refonte")).toBe("refonte-rev14.gan");
    expect(nomExport({ nom: "refonte", revision: 14 }, "Refonte")).toBe("refonte-rev14.gan");
    expect(nomExport({ nom: "", revision: 3 }, "Refonte du portail")).toBe("Refonte du portail-rev3.gan");
  });

  it("rend un motif clair quand le navigateur ne sait pas télécharger", () => {
    vi.stubGlobal("URL", { ...URL, createObjectURL: undefined });
    expect(telecharger(new Blob(["<project/>"]), "planning.gan")).toEqual({
      ok: false,
      motif: "Le téléchargement n'est pas disponible dans cet environnement.",
    });
    vi.unstubAllGlobals();
  });

  it("télécharge quand le navigateur le permet", () => {
    const creer = vi.fn(() => "blob:kiara");
    const revoquer = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL: creer, revokeObjectURL: revoquer });
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    expect(telecharger(new Blob(["<project/>"]), "D:\\Exports\\planning.gan")).toEqual({ ok: true });
    expect(creer).toHaveBeenCalled();
    expect(clic).toHaveBeenCalled();
    expect(revoquer).toHaveBeenCalledWith("blob:kiara");
    clic.mockRestore();
  });

  it("détecte le client natif et refuse un chemin protégé avant l'appel", async () => {
    expect(clientNatif()).toBeNull();
    expect(await choisirFichierNatif()).toBeNull();
    expect(await enregistrerNatif("D:\\planning.gan", new Uint8Array([1]))).toBe(false);

    const invoke = vi.fn(async (commande: string) =>
      commande === "gantt_choisir_fichier" ? { nom: "planning.gan", taille: 2048, chemin: "D:\\planning.gan" } : null,
    );
    (globalThis as { __TAURI__?: unknown }).__TAURI__ = { invoke };
    expect(await choisirFichierNatif()).toEqual({
      nom: "planning.gan",
      taille: 2048,
      type: "application/x-ganttproject",
    });
    await expect(enregistrerNatif("C:\\Windows\\planning.gan", new Uint8Array([1]))).rejects.toThrow(
      "dossier système",
    );
    expect(await enregistrerNatif("D:\\planning.gan", new Uint8Array([1, 2]))).toBe(true);
    expect(invoke).toHaveBeenLastCalledWith("gantt_enregistrer_fichier", {
      chemin: "D:\\planning.gan",
      contenu: [1, 2],
    });
  });
});
