/**
 * Gestes de la chronologie (GAN-E08).
 *
 * Un geste ne modifie jamais la tâche : il produit une projection locale, puis
 * des opérations typées que la simulation serveur vérifie. Les opérations
 * reprennent les noms du moteur C12 — `tache_modifier` pour une date ou une
 * durée, `tache_deplacer` réservé au changement de parent — et non des noms
 * inventés côté écran.
 */
import { useCallback, useRef, useState } from "react";
import type { Operation, Tache } from "../../lib/gantt/types";
import { ajouterJours } from "../../lib/gantt/timeScale";

export type ModeGeste = "deplacer" | "redimensionner";

export type Geste = { cle: string; mode: ModeGeste; deltaJours: number };

export type ProjectionGeste = { cle: string; mode: ModeGeste; deltaJours: number } | null;

/** Seuil en pixels avant qu'un geste ne soit considéré comme un déplacement. */
const SEUIL_PX = 4;

const estGroupe = (tache: Tache) => tache.type === "groupe";

/** Opération équivalente au geste, ou `null` si le geste ne change rien. */
export function operationDepuisGeste(geste: Geste, tache: Tache): Operation | null {
  if (estGroupe(tache) || geste.deltaJours === 0) return null;
  if (geste.mode === "deplacer") {
    if (!tache.debut) return null;
    return {
      type: "tache_modifier",
      valeurs: { cle: tache.cle, debut: ajouterJours(tache.debut, geste.deltaJours) },
    };
  }
  if (tache.type === "jalon") return null;
  const duree = Math.max(0, tache.duree + geste.deltaJours);
  if (duree === tache.duree) return null;
  return { type: "tache_modifier", valeurs: { cle: tache.cle, duree } };
}

/** Phrase affichée pendant le geste, au futur, sans jargon. */
export function descriptionGeste(geste: Geste, tache: Tache): string {
  const jours = Math.abs(geste.deltaJours);
  const unite = jours === 1 ? "jour" : "jours";
  if (geste.mode === "deplacer") {
    if (!tache.debut) return `${tache.nom} n'a pas de date de début à déplacer.`;
    const date = ajouterJours(tache.debut, geste.deltaJours);
    return `${tache.nom} : début ${geste.deltaJours > 0 ? "retardé" : "avancé"} de ${jours} ${unite}, au ${date
      .split("-")
      .reverse()
      .join("/")}.`;
  }
  const duree = Math.max(0, tache.duree + geste.deltaJours);
  return `${tache.nom} : durée de ${tache.duree} à ${duree} ${duree === 1 ? "jour ouvré" : "jours ouvrés"}.`;
}

/** Opérations correspondant à un geste, éventuellement vides. */
export function operationsDepuisGeste(geste: Geste, tache: Tache): Operation[] {
  const operation = operationDepuisGeste(geste, tache);
  return operation ? [operation] : [];
}

type Options = {
  largeurJour: number;
  taches: Tache[];
  onOperations: (operations: Operation[], geste: Geste) => void;
};

/**
 * Suit un geste de la souris ou du clavier. `commencer` prend l'abscisse de
 * départ, `bouger` la convertit en jours, `terminer` remet les opérations au
 * parent et `annuler` efface tout. Échap appelle `annuler` sans jamais écrire.
 */
export function useGestesTimeline({ largeurJour, taches, onOperations }: Options) {
  const [projection, setProjection] = useState<ProjectionGeste>(null);
  // Les références rendent un geste lisible dans la même rafale d'événements,
  // sans attendre le rendu suivant.
  const depart = useRef<number | null>(null);
  const courante = useRef<ProjectionGeste>(null);

  const commencer = useCallback((cle: string, mode: ModeGeste, abscisse: number) => {
    depart.current = abscisse;
    const valeur = { cle, mode, deltaJours: 0 };
    courante.current = valeur;
    setProjection(valeur);
  }, []);

  const bouger = useCallback(
    (abscisse: number) => {
      if (depart.current === null) return;
      // Seuil : un simple clic ne déclenche pas de geste de déplacement.
      const delta =
        Math.abs(abscisse - depart.current) < SEUIL_PX
          ? 0
          : Math.round((abscisse - depart.current) / Math.max(1, largeurJour));
      if (courante.current) {
        courante.current = { ...courante.current, deltaJours: delta };
        setProjection(courante.current);
      }
    },
    [largeurJour],
  );

  const annuler = useCallback(() => {
    depart.current = null;
    courante.current = null;
    setProjection(null);
  }, []);

  const terminer = useCallback(() => {
    const geste = courante.current;
    depart.current = null;
    courante.current = null;
    setProjection(null);
    if (geste && geste.deltaJours !== 0) {
      const tache = taches.find((valeur) => valeur.cle === geste.cle);
      if (tache) {
        const operations = operationsDepuisGeste(geste, tache);
        if (operations.length) onOperations(operations, geste);
      }
    }
  }, [taches, onOperations]);

  const projectionDe = useCallback(
    (tache: Tache): { debut: string | null; duree: number } => {
      if (!projection || projection.cle !== tache.cle) {
        return { debut: tache.debut, duree: tache.duree };
      }
      if (projection.mode === "deplacer") {
        return {
          debut: tache.debut ? ajouterJours(tache.debut, projection.deltaJours) : tache.debut,
          duree: tache.duree,
        };
      }
      return { debut: tache.debut, duree: Math.max(0, tache.duree + projection.deltaJours) };
    },
    [projection],
  );

  return { projection, commencer, bouger, terminer, annuler, projectionDe };
}
