/**
 * Jeux simulés du chantier Gantt (GAN-E02).
 *
 * Les composants se développent sur ces objets avant que le serveur soit
 * branché, puis les tests les réutilisent. Les données sont fictives, jamais
 * copiées d'un projet réel, et les dates restent dans un calendrier français.
 */
import type {
  Affectation,
  Calendrier,
  EtatProjet,
  Instantane,
  Lien,
  Projection,
  ReponseSimulation,
  Ressource,
  Tache,
  TacheProjetee,
} from "./types";

const JOUR = 86_400_000;

const iso = (temps: number) => new Date(temps).toISOString().slice(0, 10);

/** Ajoute des jours ouvrés dans la semaine type du jeu (lundi à vendredi). */
export function ajouterOuvres(debut: string, jours: number): string {
  let temps = Date.parse(`${debut}T00:00:00Z`);
  for (let restant = jours; restant > 0; ) {
    temps += JOUR;
    const jour = new Date(temps).getUTCDay();
    if (jour !== 0 && jour !== 6) restant -= 1;
  }
  return iso(temps);
}

const semaine: Calendrier = {
  semaine: {
    lundi: true,
    mardi: true,
    mercredi: true,
    jeudi: true,
    vendredi: true,
    samedi: false,
    dimanche: false,
  },
  feries: ["2027-01-01", "2027-04-05"],
  jours_speciaux_non_qualifies: false,
};

const tache = (
  cle: string,
  nom: string,
  options: Partial<Tache> = {},
): Tache => ({
  cle,
  nom,
  type: "tache",
  duree: 1,
  parent: null,
  contrainte: null,
  avancement: 0,
  priorite: "normale",
  responsable: null,
  debut: null,
  debut_observe: null,
  fin_observee: null,
  cout_manuel: null,
  ...options,
});

const projeter = (valeur: Tache): TacheProjetee => ({
  cle: valeur.cle,
  nom: valeur.nom,
  debut: valeur.debut,
  duree: valeur.duree,
  avancement: valeur.avancement,
  jalon: valeur.type === "jalon",
  fin_affichee:
    valeur.type === "jalon" || !valeur.debut
      ? valeur.debut
      : ajouterOuvres(valeur.debut, Math.max(valeur.duree - 1, 0)),
  contrainte: valeur.contrainte,
  cout_manuel: valeur.cout_manuel,
});

function assembler(
  projet: Instantane["projet"],
  taches: Tache[],
  liens: Lien[],
  ressources: Ressource[],
  affectations: Affectation[],
  absences: Instantane["absences"],
  revision = 1,
): EtatProjet {
  const instantane: Instantane = {
    format: "kiara.gantt.contrat/1",
    version_moteur: "1.0.0",
    revision,
    projet,
    calendrier: semaine,
    taches,
    liens,
    ressources,
    affectations,
    absences,
  };
  const projection: Projection = {
    format: "kiara.gantt.projection/1",
    origine: "kiara",
    calendrier: semaine,
    taches: taches.map(projeter),
    liens,
    ressources,
    affectations,
    absences,
    avertissements: [],
    source: { fichier: null, octets: null, sha256: null },
  };
  return { revision, engine_version: instantane.version_moteur, instantane, projection, diagnostics: [] };
}

/** Petit planning : deux groupes, un jalon, trois liens, deux ressources. */
export function petitPlanning(): EtatProjet {
  const taches: Tache[] = [
    tache("lot-cadrage", "Lot cadrage", { type: "groupe", duree: 0, debut: "2027-01-04" }),
    tache("atelier", "Atelier besoins", { parent: "lot-cadrage", duree: 5, debut: "2027-01-04", avancement: 100 }),
    tache("cahier", "Rédaction du cahier", {
      parent: "lot-cadrage",
      duree: 10,
      debut: "2027-01-11",
      avancement: 40,
      responsable: "alice",
    }),
    tache("comite", "Comité de validation", {
      parent: "lot-cadrage",
      type: "jalon",
      duree: 0,
      debut: "2027-01-25",
    }),
    tache("lot-realisation", "Lot réalisation", { type: "groupe", duree: 0, debut: "2027-02-01" }),
    tache("developpement", "Développement", {
      parent: "lot-realisation",
      duree: 40,
      debut: "2027-02-01",
      avancement: 15,
      responsable: "bob",
    }),
    tache("recette", "Recette", { parent: "lot-realisation", duree: 5, debut: "2027-03-29" }),
  ];
  const liens: Lien[] = [
    { predecesseur: "atelier", successeur: "cahier", type: 2, decalage: 0, fermete: "forte" },
    { predecesseur: "cahier", successeur: "comite", type: 2, decalage: 0, fermete: "forte" },
    { predecesseur: "developpement", successeur: "recette", type: 2, decalage: 0, fermete: "forte" },
  ];
  const ressources: Ressource[] = [
    { cle: "alice", nom: "Alice Martin", role: "Chef de projet", courriel: null, telephone: null, taux: { standard: 55 } },
    { cle: "bob", nom: "Bob Nguyen", role: "Développeur", courriel: null, telephone: null, taux: { standard: 40 } },
  ];
  const affectations: Affectation[] = [
    { tache: "cahier", ressource: "alice", role: null, charge: 50, responsable: true },
    { tache: "developpement", ressource: "bob", role: null, charge: 100, responsable: true },
  ];
  return assembler(
    { cle: "refonte-portail", nom: "Refonte du portail", devise: "EUR", debut_reference: "2027-01-04" },
    taches,
    liens,
    ressources,
    affectations,
    [{ ressource: "bob", debut: "2027-02-15", fin: "2027-02-19" }],
  );
}

/**
 * Grand planning : `nombre` tâches réparties en groupes de vingt, chaînées par
 * un lien fin-début sur trois pour éprouver le rendu et la charge de lecture.
 */
export function grandPlanning(nombre = 400, liensCible = 0): EtatProjet {
  const taches: Tache[] = [];
  const liens: Lien[] = [];
  let debut = "2027-01-04";
  for (let index = 0; index < nombre; index += 1) {
    const groupe = Math.floor(index / 20);
    if (index % 20 === 0) {
      taches.push(tache(`groupe-${groupe}`, `Lot ${groupe + 1}`, { type: "groupe", duree: 0, debut }));
    }
    const cle = `tache-${index}`;
    taches.push(tache(cle, `Tâche ${index + 1}`, { parent: `groupe-${groupe}`, duree: 2, debut }));
    if (index >= 3 && index % 3 === 0) {
      liens.push({ predecesseur: `tache-${index - 3}`, successeur: cle, type: 2, decalage: 0, fermete: "forte" });
    }
    if (index % 20 !== 19) debut = ajouterOuvres(debut, 2);
  }
  // Tous les arcs vont d'un index inférieur vers un index supérieur.
  for (let distance = 1; distance < nombre && liens.length < liensCible; distance += 1) {
    for (let suivant = distance; suivant < nombre && liens.length < liensCible; suivant += 1) {
      if (distance === 3 && suivant % 3 === 0) continue;
      liens.push({ predecesseur: `tache-${suivant - distance}`, successeur: `tache-${suivant}`,
        type: 2, decalage: 0, fermete: "forte" });
    }
  }
  return assembler(
    { cle: "grand-planning", nom: "Programme pluriannuel", devise: "EUR", debut_reference: "2027-01-04" },
    taches,
    liens,
    [],
    [],
    [],
  );
}

/**
 * Projet de recette « huit jalons sans date » (refonte éditeur, lot 0).
 *
 * Reproduit le cas du portail en 4.0.27 : huit jalons sans aucune date, donc
 * aucune chronologie affichable. Les noms sont fictifs ; le calendrier garde
 * les jours fériés du scénario de démonstration (25 décembre, 1er janvier).
 */
export function jalonsSansDate(): EtatProjet {
  const calendrier: Calendrier = {
    semaine: {
      lundi: true,
      mardi: true,
      mercredi: true,
      jeudi: true,
      vendredi: true,
      samedi: false,
      dimanche: false,
    },
    feries: ["2026-12-25", "2027-01-01"],
    jours_speciaux_non_qualifies: false,
  };
  const noms = [
    "Lancement du projet",
    "Validation du CDC",
    "Revue de conception",
    "Fin des études",
    "FAT",
    "Livraison",
    "SAT",
    "Réception définitive",
  ];
  const taches: Tache[] = noms.map((nom, index) =>
    tache(`jalon-${index + 1}`, nom, { type: "jalon", duree: 0, debut: null }),
  );
  const instantane: Instantane = {
    format: "kiara.gantt.contrat/1",
    version_moteur: "1.0.0",
    revision: 1,
    projet: { cle: "recette-jalons", nom: "Projet de démonstration 0753", devise: "EUR", debut_reference: null },
    calendrier,
    taches,
    liens: [],
    ressources: [],
    affectations: [],
    absences: [],
  };
  const projection: Projection = {
    format: "kiara.gantt.projection/1",
    origine: "kiara",
    calendrier,
    taches: taches.map(projeter),
    liens: [],
    ressources: [],
    affectations: [],
    absences: [],
    avertissements: [],
    source: { fichier: null, octets: null, sha256: null },
  };
  return { revision: 1, engine_version: instantane.version_moteur, instantane, projection, diagnostics: [] };
}

/** Les positions viennent du métier. L'ordre des clés du serveur peut être différent. */
export function jalonsMetierQuatorze(dates = false): EtatProjet {
  const etat = jalonsSansDate();
  const noms = [
    "Réception", "Remise offre", "Réception commande", "RLP", "KOM", "PDR", "CDR",
    "FDR", "Go fabrication", "Réception CISS", "Livraison", "Mise en service", "Validation client", "Clôture",
  ];
  const taches = noms.map((nom, position) => tache(`etape-${String(14 - position).padStart(2, "0")}`, nom, {
    type: "jalon", duree: 0, debut: dates ? ajouterOuvres("2026-11-23", position * 2) : null,
  }));
  etat.jalons_metier = Object.fromEntries(taches.map(({ cle, debut }, position) => [cle, {
    position, previsionnelle: debut, contractuelle: null, reelle: null,
  }]));
  etat.instantane.taches = [...taches].reverse();
  etat.projection.taches = etat.instantane.taches.map(projeter);
  return etat;
}

/**
 * Copie de recette du pilote 0753 (refonte éditeur, lot 0) : mêmes bornes
 * utiles et même calendrier (lundi-vendredi, aucun férié) que la capture du
 * 26 novembre 2026. `tâche_3` démarre le 3 décembre 2026 pour 20 jours ouvrés :
 * sa fin affichée est le 30 décembre, pas le 22 (fin calendaire fautive de la
 * 4.0.27). Fichier d'origine conservé hors dépôt dans l'espace de recette.
 */
export function planning0753(): EtatProjet {
  const calendrier: Calendrier = {
    semaine: {
      lundi: true,
      mardi: true,
      mercredi: true,
      jeudi: true,
      vendredi: true,
      samedi: false,
      dimanche: false,
    },
    feries: [],
    jours_speciaux_non_qualifies: false,
  };
  const taches: Tache[] = [
    tache("t0", "tâche_0 - essai 0753", { duree: 2, debut: "2026-11-26" }),
    tache("t1", "tâche_1", { duree: 3, debut: "2026-11-30" }),
    tache("t2", "tâche_2", { type: "groupe", duree: 0, debut: "2026-12-03" }),
    tache("t3", "tâche_3", { parent: "t2", duree: 20, debut: "2026-12-03" }),
    tache("t4", "tâche_4", { parent: "t2", duree: 2, debut: "2026-12-29" }),
  ];
  const liens: Lien[] = [
    { predecesseur: "t0", successeur: "t1", type: 2, decalage: 0, fermete: "forte" },
    { predecesseur: "t1", successeur: "t3", type: 2, decalage: 0, fermete: "forte" },
    { predecesseur: "t3", successeur: "t4", type: 3, decalage: 0, fermete: "forte" },
  ];
  const instantane: Instantane = {
    format: "kiara.gantt.contrat/1",
    version_moteur: "1.0.0",
    revision: 2,
    projet: { cle: "pilote-0753", nom: "0753 — recette locale", devise: "EUR", debut_reference: null },
    calendrier,
    taches,
    liens,
    ressources: [],
    affectations: [],
    absences: [],
  };
  const projection: Projection = {
    format: "kiara.gantt.projection/1",
    origine: "kiara",
    calendrier,
    taches: taches.map(projeter),
    liens,
    ressources: [],
    affectations: [],
    absences: [],
    avertissements: [],
    source: { fichier: null, octets: null, sha256: null },
  };
  return { revision: 2, engine_version: instantane.version_moteur, instantane, projection, diagnostics: [] };
}

/** Réponse d'aperçu cohérente avec un état, pour les composants sans serveur. */
export function apercuSimulation(etat: EtatProjet, operations = 2): ReponseSimulation {
  const changements = etat.projection.taches.slice(0, operations).map((valeur, index) => ({
    tache: valeur.cle,
    champ: "debut",
    cause: "lien",
    reference: index ? `tache-${index - 1}` : null,
    avant: valeur.debut,
    apres: valeur.debut ? ajouterOuvres(valeur.debut, 1) : null,
    message: "Début déplacé par le lien fin-début.",
  }));
  return {
    revision: etat.revision,
    engine_version: etat.engine_version,
    preview_sha256: "a".repeat(64),
    projection: etat.projection,
    diff: { changements, ajoutees: [], retirees: [], tronque: false },
    diagnostics: [],
    alertes: [],
    preview_token: "kga1.jeu.simule",
    taches_impactees: changements.map((valeur) => valeur.tache),
  };
}

/**
 * Scénario de conflit : l'utilisateur a préparé son geste sur `etat`, un autre
 * opérateur a enregistré entre-temps. Le serveur répondrait 409 ; le jeu fournit
 * l'état concurrent pour que l'écran puisse l'afficher sans réseau.
 */
export function scenarioConflit(etat: EtatProjet): { prepare: EtatProjet; concurrent: EtatProjet } {
  const concurrent: EtatProjet = {
    ...etat,
    revision: etat.revision + 1,
    instantane: { ...etat.instantane, revision: etat.revision + 1 },
    projection: {
      ...etat.projection,
      taches: etat.projection.taches.map((valeur, index) =>
        index === 0 && valeur.debut ? { ...valeur, debut: ajouterOuvres(valeur.debut, 1) } : valeur,
      ),
    },
  };
  return { prepare: etat, concurrent };
}

/** Fichier minimal accepté par l'aperçu d'import : utile aux tests d'écran. */
export function fichierGan(nom = "planning.gan"): File {
  const contenu = `<?xml version="1.0" encoding="UTF-8"?>
<project name="Jeu simulé" view-date="2027-01-04">
  <tasks>
    <task id="1" name="Tâche simulée" start="2027-01-04" duration="5"/>
  </tasks>
</project>
`;
  return new File([contenu], nom, { type: "application/x-ganttproject" });
}
