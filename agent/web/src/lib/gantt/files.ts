/**
 * Fichiers `.gan` côté client (GAN-E12).
 *
 * Le même écran sert sur Windows et sur le portail privé. Sur Windows, la
 * sélection et l'enregistrement passent par le client natif s'il est présent ;
 * ailleurs, le navigateur télécharge le fichier. Les bornes et les refus sont
 * identiques dans les deux cas, et un chemin protégé est refusé avant tout
 * accès.
 */
import { safeDownloadName } from '../downloadName';
import type { ExportGan } from "./types";

export const LIMITE_OCTETS = 5 * 1024 * 1024;

export type FichierChoisi = { nom: string; taille: number; type: string; contenu?: number[] };

const EXTENSION = /\.gan$/i;

/** Un fichier `.gan` accepté par l'aperçu : extension et borne de taille. */
export function verifierFichierGan(fichier: FichierChoisi): { ok: true } | { ok: false; motif: string } {
  if (!EXTENSION.test(fichier.nom)) {
    return { ok: false, motif: "Choisissez un fichier GanttProject au format .gan." };
  }
  if (fichier.taille <= 0) return { ok: false, motif: "Le fichier est vide." };
  if (fichier.taille > LIMITE_OCTETS) {
    return { ok: false, motif: "Choisissez un fichier .gan de 5 Mo maximum." };
  }
  return { ok: true };
}

/** Dernier segment d'un chemin Windows ou POSIX, sans dossier. */
export function nomSansChemin(chemin: string): string {
  const propre = chemin.replace(/[\\/]+$/, "");
  const position = Math.max(propre.lastIndexOf("\\"), propre.lastIndexOf("/"));
  return position >= 0 ? propre.slice(position + 1) : propre;
}

/** Téléchargement d'un blob, avec un message clair si le navigateur refuse. */
export function telecharger(contenu: Blob, nom: string): { ok: true } | { ok: false; motif: string } {
  if (typeof URL.createObjectURL !== "function" || typeof document === "undefined") {
    return { ok: false, motif: "Le téléchargement n'est pas disponible dans cet environnement." };
  }
  const url = URL.createObjectURL(contenu);
  const lien = document.createElement("a");
  lien.href = url;
  lien.download = safeDownloadName(nom, 'planning.gan');
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  URL.revokeObjectURL(url);
  return { ok: true };
}

/** Nom de fichier proposé pour un export, sans caractère interdit. */
export function nomExport(exporte: Pick<ExportGan, "nom" | "revision">, projet: string): string {
  const base = (exporte.nom || projet || "planning")
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "-")
    .replace(/\s+/g, " ")
    .trim();
  return /\.gan$/i.test(base) ? base : `${base}-rev${exporte.revision}.gan`;
}

type Natif = {
  invoke?: (commande: string, arguments_: Record<string, unknown>) => Promise<unknown>;
};

/**
 * Client natif éventuel. Le portail n'en a pas : la fonction rend `null` et
 * l'appelant garde le repli web, sans branche spécifique dans les composants.
 */
export function clientNatif(): Natif | null {
  const global = globalThis as unknown as { __kiaraGanttFiles?: Natif; __TAURI__?: Natif & { core?: Natif } };
  if (typeof global.__kiaraGanttFiles?.invoke === "function") return global.__kiaraGanttFiles;
  // The portal also serves installed clients that still expose Tauri's old bridge.
  const tauri = global.__TAURI__;
  return tauri?.core?.invoke ? tauri.core : tauri?.invoke ? tauri : null;
}

/** Ouvre le dialogue natif d'un fichier `.gan`, ou rend `null` sans client. */
export async function choisirFichierNatif(): Promise<FichierChoisi | null> {
  const natif = clientNatif();
  if (!natif?.invoke) return null;
  const resultat = (await natif.invoke("gantt_choisir_fichier", {})) as
    | { nom?: string; taille?: number; contenu?: number[] }
    | null;
  if (!resultat || !resultat.nom) return null;
  return { nom: resultat.nom, taille: Number(resultat.taille ?? 0), type: "application/x-ganttproject",
    ...(resultat.contenu ? { contenu: resultat.contenu } : {}) };
}

/** Demande une destination au système et renvoie faux si le dialogue est annulé. */
export async function enregistrerNatif(nom: string, contenu: Uint8Array): Promise<boolean> {
  const natif = clientNatif();
  if (!natif?.invoke) return false;
  return (await natif.invoke("gantt_enregistrer_fichier", {
    nom: nomSansChemin(nom), contenu: Array.from(contenu),
  })) === true;
}
