/**
 * Session locale du planning (GAN-G13).
 *
 * Le relais Kiara tient le document hors ligne (`client-qwen/gantt_local.py`) ;
 * cet écran n'en garde que l'état : fichier, version, empreinte, modifications en
 * attente, conflit et reprise. Les règles sont les mêmes que dans le module
 * Python : une écriture après modification externe demande un accord, une fermeture
 * brutale laisse une copie de secours, et rien n'est présenté comme ordonnancé
 * hors ligne.
 */

export type EtatSession = "fermee" | "ouverte" | "modifiee" | "conflit" | "reprise";

export type SessionLocale = {
  fichier: string;
  version: number;
  empreinte: string;
  etat: EtatSession;
  taches: number;
  copieSecours: boolean;
  ordonnance: boolean;
};

export const MESSAGES: Record<string, string> = {
  fichier_modifie:
    "Le fichier a changé dehors depuis son ouverture : enregistrez une copie ou confirmez le remplacement.",
  absent: "Le fichier n'existe plus à cet emplacement.",
  document_illisible: "Le document local est illisible : reprenez la copie de secours si elle existe.",
  aucun: "Aucune version lisible : le document local n'a pas pu être récupéré.",
};

export function sessionNeuve(fichier: string): SessionLocale {
  return {
    fichier,
    version: 0,
    empreinte: "",
    etat: "ouverte",
    taches: 0,
    copieSecours: false,
    ordonnance: false,
  };
}

/** Une modification en mémoire : la version n'avance qu'à l'enregistrement. */
export function marquerModifiee(session: SessionLocale, taches: number): SessionLocale {
  return { ...session, etat: "modifiee", taches };
}

export function marquerEnregistree(session: SessionLocale, empreinte: string): SessionLocale {
  return {
    ...session,
    etat: "ouverte",
    version: session.version + 1,
    empreinte,
    copieSecours: true,
  };
}

export function marquerConflit(session: SessionLocale): SessionLocale {
  return { ...session, etat: "conflit" };
}

export type Decision = { permis: boolean; motif: string | null };

/** Peut-on écrire ce document maintenant ? */
export function deciderEnregistrement(
  session: SessionLocale,
  options: { ecraser?: boolean; copie?: boolean } = {},
): Decision {
  if (session.etat === "conflit" && !options.ecraser && !options.copie) {
    return { permis: false, motif: MESSAGES.fichier_modifie };
  }
  if (session.etat === "fermee") {
    return { permis: false, motif: MESSAGES.absent };
  }
  return { permis: true, motif: null };
}

export type Reprise = { session: SessionLocale | null; message: string };

/** Après une fermeture brutale : document principal, copie de secours, ou rien. */
export function reprendre(
  fichier: string,
  etat: { principal: boolean; secours: boolean },
): Reprise {
  if (etat.principal) {
    return {
      session: { ...sessionNeuve(fichier), etat: "reprise" },
      message: "Document principal retrouvé après fermeture.",
    };
  }
  if (etat.secours) {
    return {
      session: { ...sessionNeuve(fichier), etat: "reprise", copieSecours: true },
      message: "Document repris depuis la copie de secours.",
    };
  }
  return { session: null, message: MESSAGES.aucun };
}

/** Phrase d'état, sans jargon de stockage. */
export function libelleSession(session: SessionLocale | null): string {
  if (!session) return "Aucun document local ouvert.";
  const taches = `${session.taches} tâche(s)`;
  switch (session.etat) {
    case "ouverte":
      return `Document local ouvert, version ${session.version}, ${taches}.`;
    case "modifiee":
      return `Modifications non enregistrées, ${taches}.`;
    case "conflit":
      return "Le fichier a changé dehors : choisissez une copie ou un remplacement.";
    case "reprise":
      return `Document repris, version ${session.version}, ${taches}.`;
    default:
      return "Aucun document local ouvert.";
  }
}
