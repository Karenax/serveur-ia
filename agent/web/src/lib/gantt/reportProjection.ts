/**
 * Projection commune des rapports, côté client (GAN-G05).
 *
 * Même règle que `gantt/reports/projection.py` : une seule sélection décrit ce que
 * montrent le tableau, le diagramme, l'image et le PDF. Le client n'invente pas de
 * contenu : il valide la sélection avant l'envoi, applique les droits aux colonnes
 * et compare deux rendus par la révision et l'empreinte que le serveur renvoie.
 * Aucune empreinte n'est recalculée ici, car un hachage client différent ferait
 * croire à deux contenus distincts.
 */

export const RENDUS = ["tableau", "gantt", "charge"] as const;
export type RenduRapport = (typeof RENDUS)[number];

export const COLONNES = [
  "cle",
  "nom",
  "type",
  "debut",
  "fin",
  "duree",
  "avancement",
  "responsable",
] as const;

/** Colonnes dont l'affichage dépend du droit de voir les coûts. */
export const COLONNES_SENSIBLES = ["cout", "cout_saisi", "taux", "montant"] as const;
export const COLONNES_INTERDITES = ["notes_privees", "jeton", "empreinte_interne"] as const;

export type ColonneRapport =
  | (typeof COLONNES)[number]
  | (typeof COLONNES_SENSIBLES)[number];

export const LIBELLES: Record<string, string> = {
  cle: "N°",
  nom: "Tâche",
  type: "Type",
  debut: "Début",
  fin: "Fin",
  duree: "Durée",
  avancement: "Avancement",
  responsable: "Responsable",
  cout: "Coût",
  cout_saisi: "Coût saisi",
  taux: "Taux",
  montant: "Montant",
};

export type SelectionRapport = {
  debut: string | null;
  fin: string | null;
  taches: string[];
  colonnes: string[];
  rendu: RenduRapport;
  legende: boolean;
  titre: string;
};

export type Rapport = {
  revision: number;
  empreinte: string;
  titre: string;
  rendu: RenduRapport;
  periode: { debut: string | null; fin: string | null };
  colonnes: string[];
  colonnes_masquees: string[];
  lignes: Record<string, unknown>[];
  totaux: Record<string, number>;
  sans_donnees: boolean;
  avertissements: string[];
};

export type AnomalieSelection = { champ: string; message: string };

export const selectionVide = (): SelectionRapport => ({
  debut: null,
  fin: null,
  taches: [],
  colonnes: [...COLONNES],
  rendu: "tableau",
  legende: true,
  titre: "Planning",
});

const dateIso = (valeur: string | null): number | null => {
  if (!valeur) return null;
  const temps = Date.parse(`${valeur}T00:00:00Z`);
  return Number.isNaN(temps) ? null : temps;
};

/** Colonnes réellement écrites dans le rapport, une fois les droits appliqués. */
export function colonnesVisibles(
  colonnes: string[],
  canViewCosts: boolean,
): { colonnes: string[]; masquees: string[] } {
  const masquees = colonnes.filter(
    (colonne) => (COLONNES_SENSIBLES as readonly string[]).includes(colonne) && !canViewCosts,
  );
  return { colonnes: colonnes.filter((colonne) => !masquees.includes(colonne)), masquees };
}

/**
 * Contrôles faits avant l'envoi, pour montrer le refus à l'écran plutôt qu'un
 * message d'erreur générique revenu du serveur.
 */
export function validerSelection(selection: SelectionRapport): AnomalieSelection[] {
  const anomalies: AnomalieSelection[] = [];
  if (!selection.colonnes.length) {
    anomalies.push({ champ: "colonnes", message: "Choisissez au moins une colonne." });
  }
  const reservees = selection.colonnes.filter((colonne) =>
    (COLONNES_INTERDITES as readonly string[]).includes(colonne),
  );
  if (reservees.length) {
    anomalies.push({
      champ: "colonnes",
      message: `Colonne réservée au serveur : ${reservees.join(", ")}.`,
    });
  }
  const connues = [...COLONNES, ...COLONNES_SENSIBLES] as string[];
  const inconnues = selection.colonnes.filter(
    (colonne) => !connues.includes(colonne) && !reservees.includes(colonne),
  );
  if (inconnues.length) {
    anomalies.push({
      champ: "colonnes",
      message: `Colonne inconnue : ${inconnues.join(", ")}.`,
    });
  }
  if (!(RENDUS as readonly string[]).includes(selection.rendu)) {
    anomalies.push({ champ: "rendu", message: "Rendu inconnu." });
  }
  const debut = dateIso(selection.debut);
  const fin = dateIso(selection.fin);
  if (selection.debut && debut === null) {
    anomalies.push({ champ: "debut", message: "La date de début n'est pas une date valide." });
  }
  if (selection.fin && fin === null) {
    anomalies.push({ champ: "fin", message: "La date de fin n'est pas une date valide." });
  }
  if (debut !== null && fin !== null && fin < debut) {
    anomalies.push({ champ: "fin", message: "La période est inversée." });
  }
  return anomalies;
}

/** Corps envoyé au serveur : la sélection validée, sans champ en trop. */
export function corpsSelection(selection: SelectionRapport): Record<string, unknown> {
  return {
    debut: selection.debut || null,
    fin: selection.fin || null,
    taches: selection.taches,
    colonnes: selection.colonnes,
    rendu: selection.rendu,
    legende: selection.legende,
    titre: selection.titre.trim() || "Planning",
  };
}

/** Deux rendus décrivent-ils la même révision et le même contenu ? */
export function identiques(premier: Rapport | null, second: Rapport | null): boolean {
  if (!premier || !second) return false;
  return premier.revision === second.revision && premier.empreinte === second.empreinte;
}

/** Phrase de période, lisible sans connaître le format ISO. */
export function libellePeriode(rapport: Rapport): string {
  const { debut, fin } = rapport.periode;
  if (!debut && !fin) return "Tout le planning";
  const jour = (valeur: string | null) => (valeur ? valeur.split("-").reverse().join("/") : null);
  if (debut && fin) return `Du ${jour(debut)} au ${jour(fin)}`;
  if (debut) return `À partir du ${jour(debut)}`;
  return `Jusqu'au ${jour(fin)}`;
}

/** Ce qu'il faut dire à l'utilisateur quand le rapport ne contient rien. */
export function messageVide(rapport: Rapport): string | null {
  if (!rapport.sans_donnees) return null;
  return rapport.periode.debut || rapport.periode.fin
    ? "Aucune tâche sur cette période. Élargissez les dates ou choisissez d'autres tâches."
    : "Aucune tâche à reporter pour le moment.";
}

/** Ligne de totaux affichée sous le tableau, sans les compteurs internes. */
export function ligneTotaux(rapport: Rapport): string[] {
  const cellules = rapport.colonnes.map((colonne) => {
    if (colonne === "duree" && rapport.totaux.duree !== undefined) {
      return `${rapport.totaux.duree} j`;
    }
    if (colonne === "avancement" && rapport.totaux.avancement_moyen !== undefined) {
      return `${rapport.totaux.avancement_moyen} %`;
    }
    return "";
  });
  return cellules;
}

/** Valeur affichable d'une cellule, sans jamais rendre « undefined ». */
export function valeurCellule(ligne: Record<string, unknown>, colonne: string): string {
  const valeur = ligne[colonne];
  if (valeur === null || valeur === undefined || valeur === "") {
    return colonne === "duree" ? "0 j" : "";
  }
  if (colonne === "avancement") return `${valeur} %`;
  if (colonne === "duree") return `${valeur} j`;
  if (colonne === "debut" || colonne === "fin") {
    return String(valeur).split("-").reverse().join("/");
  }
  return String(valeur);
}
