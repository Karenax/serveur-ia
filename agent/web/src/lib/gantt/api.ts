/**
 * Client HTTP du chantier Gantt (GAN-E02).
 *
 * Le client réutilise `request` de `lib/http.ts` : jeton de session, en-tête
 * `X-Agent-Token`, activité, délai et annulation y sont déjà réglés une fois.
 * Les chemins passés ici sont **sans préfixe de portail** ; `agentFetch` ajoute
 * le préfixe `/kiara` ou `/agent` selon l'URL de la page. C'est ce qui rend le
 * même code utilisable sur Windows et sur le portail privé.
 */
import { safeDownloadName } from '../downloadName';
import { agentFetch } from "../agentRoutes";
import { request, token } from "../http";
import { HttpError } from "../httpError";
import type { RevueProposition } from "./assistantProposition";
import type {
  ApercuImport,
  CorpsApplication,
  CorpsImport,
  CorpsSimulation,
  Drapeaux,
  EtatProjet,
  ExportGan,
  ModeImport,
  ReponseApplication,
  ReponseSimulation,
} from "./types";

/** Les neuf modèles de commande du contrat B06, dans l'ordre du document. */
export const COMMANDES_B06 = [
  "GanttTaskCreate",
  "GanttTaskPatch",
  "GanttTaskMove",
  "GanttResourceCommand",
  "GanttAllocationCommand",
  "GanttLinkCommand",
  "GanttCalendarCommand",
  "GanttImportCommand",
  "GanttCancelCommand",
] as const;

/** Statut serveur et message lisible : aucune trace technique à l'écran. */
export class ErreurGantt extends Error {
  constructor(
    readonly statut: number,
    message: string,
  ) {
    super(message);
    this.name = "ErreurGantt";
  }
}

/** Révision périmée : le geste reste valable, l'aperçu doit être refait. */
export class ConflitRevision extends ErreurGantt {
  constructor(message: string) {
    super(409, message);
    this.name = "ConflitRevision";
  }
}

export type OptionsRequete = { signal?: AbortSignal };

const messageDe = (error: unknown, defaut: string) =>
  error instanceof Error && error.message ? error.message : defaut;

function traduire(error: unknown): never {
  if (error instanceof HttpError) {
    if (error.status === 409) throw new ConflitRevision(error.message);
    throw new ErreurGantt(error.status, error.message);
  }
  if (error instanceof Error && error.name === "AbortError") throw error;
  throw new ErreurGantt(0, messageDe(error, "Le planning est injoignable."));
}

/** Chemin sans préfixe : `agentPath` l'adapte au contexte Windows ou portail. */
export function cheminProjet(projectId: string, suffixe = ""): string {
  return `/api/v1/projects/${encodeURIComponent(projectId)}/gantt${suffixe}`;
}

export async function lireEtat(projectId: string, options: OptionsRequete = {}): Promise<EtatProjet> {
  try {
    return await request<EtatProjet>(cheminProjet(projectId, "/state"), { signal: options.signal });
  } catch (error) {
    return traduire(error);
  }
}

export async function lireDrapeaux(projectId: string, options: OptionsRequete = {}): Promise<Drapeaux> {
  try {
    return await request<Drapeaux>(cheminProjet(projectId, "/flags"), { signal: options.signal });
  } catch (error) {
    return traduire(error);
  }
}

/** Aperçu C12 : calcule, ne mute rien, rend le condensat et le jeton. */
export async function simuler(
  projectId: string,
  corps: CorpsSimulation,
  options: OptionsRequete = {},
): Promise<ReponseSimulation> {
  try {
    return await request<ReponseSimulation>(cheminProjet(projectId, "/simulate"), {
      method: "POST",
      body: JSON.stringify(corps),
      signal: options.signal,
      activity: "Simulation du planning",
    });
  } catch (error) {
    return traduire(error);
  }
}

export async function lireAnnulation(projectId: string) {
  try {
    return await request<{ id: string; revision: number; operations: CorpsSimulation["operations"] }>(
      cheminProjet(projectId, "/undo"),
    );
  } catch (erreur) {
    return traduire(erreur);
  }
}

/** Application C13 : une transaction, ou un refus complet. */
export async function appliquer(
  projectId: string,
  corps: CorpsApplication,
  options: OptionsRequete = {},
): Promise<ReponseApplication> {
  try {
    return await request<ReponseApplication>(cheminProjet(projectId, "/apply"), {
      method: "POST",
      body: JSON.stringify(corps),
      signal: options.signal,
      activity: "Enregistrement du planning",
    });
  } catch (error) {
    return traduire(error);
  }
}

/** Revue d'une proposition de l'assistant : lignes et dates relues par le moteur. */
export async function revoirProposition(
  projectId: string,
  recu: string,
  options: OptionsRequete = {},
): Promise<RevueProposition> {
  try {
    return await request<RevueProposition>(cheminProjet(projectId, "/assistant/revue"), {
      method: "POST",
      body: JSON.stringify({ recu }),
      signal: options.signal,
      activity: "Lecture de la proposition",
    });
  } catch (error) {
    return traduire(error);
  }
}

/** Accepte une proposition : la transaction du planning écrit, ou rien. */
export async function approuverProposition(
  projectId: string,
  recu: string,
  options: OptionsRequete = {},
): Promise<{ etat: string; rejoue: boolean; revision: number }> {
  try {
    return await request<{ etat: string; rejoue: boolean; revision: number }>(
      cheminProjet(projectId, "/assistant/approve"),
      {
        method: "POST",
        body: JSON.stringify({ recu }),
        signal: options.signal,
        activity: "Application de la proposition",
      },
    );
  } catch (error) {
    return traduire(error);
  }
}

/** Refuse une proposition : rien n'est appliqué, le motif est conservé. */
export async function refuserProposition(
  projectId: string,
  recu: string,
  motif = "",
  options: OptionsRequete = {},
): Promise<{ etat: string }> {
  try {
    return await request<{ etat: string }>(cheminProjet(projectId, "/assistant/refuse"), {
      method: "POST",
      body: JSON.stringify({ recu, motif }),
      signal: options.signal,
      activity: "Refus de la proposition",
    });
  } catch (error) {
    return traduire(error);
  }
}

/** Aperçu d'import D11 : le fichier part au serveur, borné côté serveur. */
export async function apercuImport(
  projectId: string,
  fichier: File,
  mode: ModeImport = "fusion",
  options: OptionsRequete & { parent?: string } = {},
): Promise<ApercuImport> {
  const corps = new FormData();
  corps.set("fichier", fichier, fichier.name);
  corps.set("mode", mode);
  if (options.parent) corps.set("parent", options.parent);
  try {
    return await request<ApercuImport>(cheminProjet(projectId, "/imports/preview"), {
      method: "POST",
      body: corps,
      signal: options.signal,
      activity: "Lecture du fichier GanttProject",
    });
  } catch (error) {
    return traduire(error);
  }
}

export async function appliquerImport(
  projectId: string,
  corps: CorpsImport,
  options: OptionsRequete = {},
): Promise<ReponseApplication> {
  try {
    return await request<ReponseApplication>(cheminProjet(projectId, "/imports/apply"), {
      method: "POST",
      body: JSON.stringify(corps),
      signal: options.signal,
      activity: "Import du planning",
    });
  } catch (error) {
    return traduire(error);
  }
}

export async function listerFichiersDistants(projectId: string, signal?: AbortSignal) {
  try {
    return await request<{ fichiers: { nom: string; url: string; etag: string | null }[] }>(
      cheminProjet(projectId, "/remote"), { signal },
    );
  } catch (erreur) {
    return traduire(erreur);
  }
}

export async function lireFichierDistant(projectId: string, nom: string, signal?: AbortSignal) {
  const reponse = await agentFetch(cheminProjet(projectId, `/remote/file?nom=${encodeURIComponent(nom)}`), { signal });
  if (!reponse.ok) {
    const detail = (await reponse.json().catch(() => null))?.detail;
    throw new ErreurGantt(reponse.status, typeof detail === "string" ? detail :
      detail?.message ?? "La lecture du fichier distant a échoué.");
  }
  const fichier = new File([await reponse.blob()], nom, { type: "application/x-ganttproject" });
  return { fichier, etag: reponse.headers.get("ETag") };
}

export async function publierFichierDistant(
  projectId: string, revision: number, nom: string, etag: string | null, copie: boolean, signal?: AbortSignal,
) {
  try {
    return await request<{ nom: string; etag: string | null; avertissements: string[] }>(
      cheminProjet(projectId, "/remote"), {
        method: "POST", body: JSON.stringify({ nom: nom || null, etag, copie, expected_revision: revision }),
        signal, activity: "Publication du planning",
      },
    );
  } catch (erreur) {
    return traduire(erreur);
  }
}

export type ApercuFormat = {
  operations: CorpsSimulation["operations"];
  rapport: string[];
  refus: string[];
  avertissements: string[];
};

export async function apercuFormat(
  projectId: string, format: string, fichier: File, signal?: AbortSignal,
): Promise<ApercuFormat> {
  const corps = new FormData();
  corps.set("fichier", fichier, fichier.name);
  corps.set("format", format);
  try {
    return await request<ApercuFormat>(cheminProjet(projectId, "/imports/format/preview"),
      { method: "POST", body: corps, signal, activity: "Lecture du planning" });
  } catch (erreur) {
    return traduire(erreur);
  }
}

export async function telechargerRapport(
  projectId: string,
  etat: EtatProjet,
  format: string,
  options: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<string[]> {
  try {
    const travail = await request<{ id: string; nom_fichier: string | null; telechargeable: boolean }>(
      cheminProjet(projectId, "/reports"), {
        method: "POST",
        body: JSON.stringify({ instantane: etat.instantane, expected_revision: etat.revision, format, options }),
        signal,
        activity: "Génération du rapport",
      },
    );
    if (!travail.telechargeable || !travail.nom_fichier) {
      throw new ErreurGantt(0, "Le rapport n’a pas pu être généré.");
    }
    const chemin = cheminProjet(projectId, `/reports/${encodeURIComponent(travail.id)}`);
    const detail = await request<{ messages: string[] }>(chemin, { signal });
    const fichier = await agentFetch(`${chemin}/fichier`, { signal });
    if (!fichier.ok) throw new ErreurGantt(fichier.status, "Le rapport n’a pas pu être téléchargé.");
    const adresse = URL.createObjectURL(await fichier.blob());
    const lien = document.createElement("a");
    lien.href = adresse;
    lien.download = safeDownloadName(travail.nom_fichier);
    lien.click();
    window.setTimeout(() => URL.revokeObjectURL(adresse), 1000);
    return detail.messages;
  } catch (error) {
    return traduire(error);
  }
}

const nomDuFichier = (entete: string | null, defaut: string) => {
  const trouve = entete?.match(/filename="([^"]+)"/);
  return trouve?.[1] || defaut;
};

/**
 * Export D14 : le corps est un fichier, les métadonnées sont en en-têtes. On ne
 * passe pas par `request`, qui décode du JSON, mais par `agentFetch` pour garder
 * le jeton, le préfixe de portail et le signal.
 */
export async function exporterGan(
  projectId: string,
  corps: { instantane: unknown; expected_revision: number; profil?: string },
  options: OptionsRequete = {},
): Promise<ExportGan> {
  const entetes = new Headers({ "Content-Type": "application/json", "X-Agent-Token": await token() });
  let reponse: Response;
  try {
    reponse = await agentFetch(cheminProjet(projectId, "/exports/gan"), {
      method: "POST",
      headers: entetes,
      body: JSON.stringify(corps),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof Error && error.name === "AbortError") throw error;
    throw new ErreurGantt(0, "L'export est injoignable.");
  }
  if (!reponse.ok) {
    let message = "L'export a échoué.";
    try {
      const detail = (await reponse.json())?.detail;
      message = typeof detail === "string" ? detail : detail?.message ?? message;
    } catch {
      /* corps vide : le message par défaut suffit */
    }
    if (reponse.status === 409) throw new ConflitRevision(message);
    throw new ErreurGantt(reponse.status, message);
  }
  return {
    nom: nomDuFichier(reponse.headers.get("Content-Disposition"), "planning.gan"),
    revision: Number(reponse.headers.get("X-Export-Revision") ?? corps.expected_revision),
    taille: Number(reponse.headers.get("X-Export-Taille") ?? 0),
    empreinte: reponse.headers.get("X-Export-Empreinte") ?? "",
    profil: reponse.headers.get("X-Export-Profil") ?? "",
    avertissements: Number(reponse.headers.get("X-Export-Avertissements") ?? 0),
    type: reponse.headers.get("Content-Type") ?? "application/x-ganttproject",
    contenu: await reponse.blob(),
  };
}
