/**
 * Types du contrat Gantt, miroir de `project_planning_schemas.py` (GAN-B06),
 * de la projection B05, de la simulation C12, de l'import D11 et de l'export D14.
 *
 * Rien n'est inventé ici : chaque champ existe dans le contrat serveur. Un champ
 * absent du serveur ne doit pas être ajouté au client, car une valeur affichée
 * sans source donnerait une fausse assurance.
 */

export type JourSemaine =
  | "lundi"
  | "mardi"
  | "mercredi"
  | "jeudi"
  | "vendredi"
  | "samedi"
  | "dimanche";

export type Calendrier = {
  semaine: Record<JourSemaine, boolean>;
  feries: string[];
  jours_speciaux_non_qualifies?: boolean;
};

export type Projet = {
  cle: string;
  nom: string;
  devise: string;
  debut_reference: string | null;
};

export type Contrainte = { date: string; code: number };

export type TypeTache = "tache" | "jalon" | "groupe";

export type Tache = {
  cle: string;
  nom: string;
  type: TypeTache;
  duree: number;
  parent: string | null;
  contrainte: Contrainte | null;
  avancement: number;
  priorite: string;
  responsable: string | null;
  debut: string | null;
  debut_observe: string | null;
  fin_observee: string | null;
  cout_manuel: string | null;
  ordre?: number;
};

export type TypeLien = 1 | 2 | 3 | 4;
export type Fermete = "forte" | "souple";

export type Lien = {
  predecesseur: string;
  successeur: string;
  type: TypeLien;
  decalage: number;
  fermete: Fermete;
};

export type Ressource = {
  cle: string;
  nom: string;
  role: string | null;
  courriel: string | null;
  telephone: string | null;
  taux: Record<string, number>;
  active?: boolean;
};

export type Affectation = {
  tache: string;
  ressource: string;
  role: string | null;
  charge: number;
  responsable: boolean;
};

export type Absence = { ressource: string; debut: string; fin: string };

/** Instantané du contrat B02 : ce que le moteur reçoit et rend. */
export type Instantane = {
  format: string;
  version_moteur: string;
  revision: number;
  projet: Projet;
  calendrier: Calendrier;
  taches: Tache[];
  liens: Lien[];
  ressources: Ressource[];
  affectations: Affectation[];
  absences: Absence[];
  empreinte?: string;
};

export type Alerte = {
  code: string;
  gravite: "bloquant" | "avertissement";
  chemin: string;
  message: string;
};

export type Diagnostic = { code: string; tache: string; message: string };

export type DateTache = {
  cle: string;
  debut: string | null;
  fin_exclusive: string | null;
  fin_affichee: string | null;
  duree: number;
  jalon: boolean;
  raison: string;
  debut_observe: string | null;
  fin_observee: string | null;
};

export type Explication = {
  tache: string;
  champ: string;
  cause: string;
  reference: string | null;
  avant: string | null;
  apres: string | null;
  message: string;
};

export type CauseJalon = {
  cause: string;
  reference: string | null;
  message: string;
};

export type Diff = {
  changements: Explication[];
  ajoutees: string[];
  retirees: string[];
  tronque: boolean;
};

/** Projection comparable A08, telle que `GET /gantt/state` la rend. */
export type TacheProjetee = {
  cle: string;
  nom: string;
  debut: string | null;
  duree: number;
  avancement: number;
  jalon: boolean;
  fin_affichee: string | null;
  contrainte: Contrainte | null;
  cout_manuel: string | null;
};

export type Projection = {
  format: string;
  origine: string;
  calendrier: Calendrier;
  taches: TacheProjetee[];
  liens: Lien[];
  ressources: Ressource[];
  affectations: Affectation[];
  absences: Absence[];
  avertissements: string[];
  source: { fichier: string | null; octets: number | null; sha256: string | null };
};

export type EtatProjet = {
  revision: number;
  engine_version: string;
  instantane: Instantane;
  projection: Projection;
  diagnostics: Diagnostic[];
  chemin_critique?: { critiques: string[]; marges?: { cle: string; marge_totale: number; marge_libre: number }[] };
  operateur?: string;
  annulation_disponible?: boolean;
  jalons_metier?: Record<string, {
    position: number;
    previsionnelle: string | null;
    contractuelle: string | null;
    reelle: string | null;
  }>;
  predecesseurs_determinants?: Record<string, string[]>;
  causes_jalons?: Record<string, CauseJalon[]>;
};

export type Drapeaux = {
  can_read: boolean;
  can_simulate: boolean;
  can_edit: boolean;
  can_view_costs: boolean;
  can_export: boolean;
  can_share: boolean;
};

/** Réponse de C12 : aperçu sans mutation, jeton et diff. */
export type ReponseSimulation = {
  revision: number;
  engine_version: string;
  preview_sha256: string;
  projection: Projection;
  taches?: Tache[];
  chemin_critique?: EtatProjet["chemin_critique"];
  diff: Diff;
  diagnostics: Diagnostic[];
  alertes: Alerte[];
  preview_token: string;
  taches_impactees: string[];
  predecesseurs_determinants?: Record<string, string[]>;
  causes_jalons?: Record<string, CauseJalon[]>;
};

export type ReponseApplication = {
  revision: number;
  engine_version: string;
  changes: Diff;
  request_id: string;
};

/** Opérations reçues par le moteur : `{type, valeurs}` et rien d'autre. */
export type Operation = { type: string; valeurs: Record<string, unknown> };

export type CorpsSimulation = {
  instantane: Instantane;
  operations: Operation[];
  expected_revision?: number;
};

export type CorpsApplication = {
  instantane: Instantane;
  operations: Operation[];
  request_id: string;
  expected_revision: number;
  expected_preview_sha256: string;
  engine_version: string;
  jalons?: Record<string, string>;
  annulation_de?: string;
};

/** Aperçu d'import D11, borné à 200 opérations. */
export type Correspondance = {
  genre: string;
  uid: string | null;
  nom: string;
  action: string;
  cle: string | null;
  raison: string | null;
};

export type Proposition = {
  mode: ModeImport;
  correspondances: Correspondance[];
  creations: string[];
  doublons: string[];
  suppressions: string[];
  references_hors_perimetre: string[];
  differences: string[];
  dates_seules: boolean;
  decision_requise: boolean;
};

export type ModeImport = "nouveau" | "sous_planning" | "fusion" | "dates_seules";

export type ApercuImport = {
  revision?: number;
  empreinte: string;
  taille: number;
  mode: ModeImport;
  proposition: Proposition;
  operations: Operation[];
  constats: { code: string; message: string; chemin?: string | null }[];
  cardinalites: Record<string, number>;
  decision_requise: boolean;
  rapport: string[];
};

export type CorpsImport = {
  instantane: Instantane;
  operations: Operation[];
  request_id: string;
  expected_revision: number;
  expected_preview_sha256: string;
  engine_version: string;
  mode?: ModeImport;
  /** @deprecated Champ historique. L’import Gantt ne conserve pas le fichier original. */
  source_conservee?: false;
};

/** Métadonnées de l'export D14, lues dans les en-têtes de la réponse. */
export type ExportGan = {
  nom: string;
  revision: number;
  taille: number;
  empreinte: string;
  profil: string;
  avertissements: number;
  type: string;
  contenu: Blob;
};

/**
 * Commandes B06 : neuf modèles, avec leurs champs utiles au client. Les champs
 * communs `expected_revision` et `request_id` sont ajoutés par l'appelant.
 */
export type Commande =
  | "GanttTaskCreate"
  | "GanttTaskPatch"
  | "GanttTaskMove"
  | "GanttResourceCommand"
  | "GanttAllocationCommand"
  | "GanttLinkCommand"
  | "GanttCalendarCommand"
  | "GanttImportCommand"
  | "GanttCancelCommand";

export type Priorite = "basse" | "normale" | "haute" | "urgente";

export type ChampsTacheCreer = {
  title: string;
  parent_task_id?: string | null;
  duration_days?: number;
  start_date?: string | null;
  constraint_code?: number | null;
  constraint_date?: string | null;
  priority?: Priorite;
  responsible_id?: string | null;
};

export type ChampsTacheModifier = Partial<ChampsTacheCreer> & { task_id: string };

export type ChampsTacheDeplacer = {
  task_id: string;
  parent_task_id: string | null;
  order_index: number;
};

export type AbsenceRessource = { debut: string; fin: string };

export type ChampsRessource = {
  action: "creer" | "modifier" | "supprimer";
  resource_id?: string | null;
  name?: string | null;
  role?: string | null;
  contacts?: string | null;
  phone?: string | null;
  active?: boolean | null;
  /** Taux par profil. Absent = inchangé. */
  rates?: Record<string, number> | null;
  /** Indisponibilités. Absent = inchangées ; liste vide = toutes retirées. */
  absences?: AbsenceRessource[] | null;
};

export type ChampsAffectation = {
  action: "creer" | "modifier" | "supprimer";
  task_id?: string | null;
  resource_id?: string | null;
  load_percent?: number | null;
  responsible?: boolean | null;
  role?: string | null;
};

export type ChampsLien = {
  action: "creer" | "supprimer";
  predecessor_id: string;
  successor_id: string;
  link_type?: TypeLien;
  lag_days?: number;
  hardness?: Fermete;
};

export type ChampsCalendrier = {
  action: "creer" | "modifier" | "supprimer";
  calendar_id?: string | null;
  name?: string | null;
  week?: Record<JourSemaine, boolean>;
  holidays?: string[];
};

export type ChampsImport = {
  format: "gan";
  filename: string;
  content_sha256: string;
  include_calendar?: boolean;
  include_resources?: boolean;
};

export type ChampsAnnulation = { target_request_id: string; reason: string };

export type ChampCommande =
  | ChampsTacheCreer
  | ChampsTacheModifier
  | ChampsTacheDeplacer
  | ChampsRessource
  | ChampsAffectation
  | ChampsLien
  | ChampsCalendrier
  | ChampsImport
  | ChampsAnnulation;
