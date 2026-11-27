import type { Instantane, Operation } from "./types";

export type DivergenceTransfert = {
  id: string;
  nom: string;
  indices: number[];
  valeurs: { champ: string; projet: unknown; fichier: unknown }[];
};

const CHAMPS: Record<string, string> = {
  nom: "Titre", debut: "Début", duree: "Durée ouvrée", avancement: "Avancement", parent: "Groupe parent",
  contrainte: "Contrainte", type: "Type de lien", decalage: "Décalage", fermete: "Fermeté",
  semaine: "Jours travaillés", feries: "Jours fériés", role: "Rôle", courriel: "Courriel",
  telephone: "Téléphone", taux: "Taux", absences: "Absences", charge: "Charge", responsable: "Responsable",
};

/** Un .gan ne fournit pas de révision commune. Toute valeur publiée différente doit être arbitrée. */
export function divergencesTransfert(operations: Operation[], etat: Instantane): DivergenceTransfert[] {
  const noms = new Map(etat.taches.map(tache => [tache.cle, tache.nom]));
  const differences: DivergenceTransfert[] = [];
  function ajouter(indices: number[], nom: string, projet: object, fichier: object) {
    const valeurs = Object.entries(fichier).filter(([champ, valeur]) =>
      champ in CHAMPS && JSON.stringify(valeur) !== JSON.stringify(Reflect.get(projet, champ)),
    ).map(([champ, valeur]) => ({
      champ: CHAMPS[champ],
      // Une hiérarchie se compare par identité et s'affiche par titre.
      projet: champ === "parent" ? noms.get(String(Reflect.get(projet, champ))) : Reflect.get(projet, champ),
      fichier: champ === "parent" ? noms.get(String(valeur)) ?? (valeur ? "Nouveau groupe" : null) : valeur,
    }));
    if (valeurs.length) differences.push({ id: String(indices[0]), nom, indices, valeurs });
  }

  operations.forEach(({ type, valeurs }, index) => {
    if (type === "tache_modifier") {
      const tache = etat.taches.find(element => element.cle === valeurs.cle);
      if (tache) ajouter([index], tache.nom, tache, valeurs);
    }
    if (type === "calendrier") {
      ajouter([index], "Calendrier du projet", {
        semaine: Object.values(etat.calendrier.semaine), feries: etat.calendrier.feries,
      }, valeurs);
    }
    if (type === "ressource" && valeurs.action === "modifier") {
      const ressource = etat.ressources.find(element => element.cle === valeurs.cle);
      if (ressource) ajouter([index], ressource.nom, {
        ...ressource, absences: etat.absences.filter(element => element.ressource === ressource.cle)
          .map(({ debut, fin }) => ({ debut, fin })),
      }, valeurs);
    }
    if (type === "affectation" && valeurs.action === "modifier") {
      const affectation = etat.affectations.find(element =>
        element.tache === valeurs.tache && element.ressource === valeurs.ressource);
      if (affectation) ajouter([index], `Affectation · ${noms.get(affectation.tache) ?? "Tâche"}`, affectation, valeurs);
    }
    if (type === "lien" && valeurs.action === "supprimer") {
      const lien = etat.liens.find(element =>
        element.predecesseur === valeurs.predecesseur && element.successeur === valeurs.successeur);
      const replacement = operations.findIndex((element, rang) => rang > index && element.type === "lien" &&
        element.valeurs.action === "creer" && element.valeurs.predecesseur === valeurs.predecesseur &&
        element.valeurs.successeur === valeurs.successeur);
      if (lien && replacement >= 0) ajouter([index, replacement],
        `Lien · ${noms.get(lien.predecesseur)} → ${noms.get(lien.successeur)}`, lien, operations[replacement].valeurs);
    }
  });
  return differences;
}
