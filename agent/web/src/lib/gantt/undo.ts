/**
 * Contre-opérations d'un historique local (GAN-F10).
 *
 * Même règle que `gantt/undo.py` : la contre-opération se construit à partir des
 * valeurs antérieures enregistrées, puis se vérifie sur l'état courant. Une
 * tâche retirée depuis, une affectation recréée entre-temps ou un état
 * antérieur absent sont des refus nommés, jamais une écriture forcée.
 */
import type { Operation } from "./types";

export type EvenementVue = {
  identifiant: string;
  acteur: string;
  horodatage: string;
  revision: number;
  operations: Operation[];
  causalite?: string | null;
  annule?: string | null;
};

export type ContreOperation = { operations: Operation[]; refus: string[] };

type Instantane = {
  taches?: { cle: string }[];
  affectations?: { tache: string; ressource: string }[];
};

export function inverser(evenement: EvenementVue, instantane: Instantane): ContreOperation {
  if (evenement.annule) {
    return { operations: [], refus: [`historique ${evenement.identifiant} : déjà annulé`] };
  }
  const taches = new Set((instantane.taches ?? []).map((valeur) => valeur.cle));
  const affectations = new Set(
    (instantane.affectations ?? []).map((valeur) => `${valeur.tache}/${valeur.ressource}`),
  );
  const operations: Operation[] = [];
  const refus: string[] = [];

  for (const operation of evenement.operations) {
    const valeurs = (operation.valeurs ?? {}) as Record<string, unknown>;
    const action = valeurs.action as string | undefined;
    if (operation.type === "tache") {
      const cle = String(valeurs.task_id ?? valeurs.cle ?? "");
      if (action === "creer") {
        if (!taches.has(cle)) refus.push(`tâche ${cle} : déjà absente, rien à annuler`);
        else operations.push({ type: "tache", valeurs: { action: "supprimer", task_id: cle } });
      } else if (action === "supprimer") {
        refus.push(`tâche ${cle} : suppression non reversible par l'historique`);
      } else if (!taches.has(cle)) {
        refus.push(`tâche ${cle} : modifiée ou retirée depuis l'écriture`);
      } else if (!valeurs.avant) {
        refus.push(`tâche ${cle} : état antérieur absent de l'historique`);
      } else {
        operations.push({
          type: "tache",
          valeurs: { action: "modifier", task_id: cle, ...(valeurs.avant as Record<string, unknown>) },
        });
      }
      continue;
    }
    if (operation.type === "affectation") {
      const tache = String(valeurs.task_id ?? "");
      const ressource = String(valeurs.resource_id ?? "");
      const presente = affectations.has(`${tache}/${ressource}`);
      if (action === "creer") {
        if (!presente) refus.push(`affectation ${tache}/${ressource} : déjà retirée`);
        else
          operations.push({
            type: "affectation",
            valeurs: { action: "supprimer", task_id: tache, resource_id: ressource },
          });
      } else if (action === "supprimer") {
        if (presente) refus.push(`affectation ${tache}/${ressource} : recréée depuis, conflit`);
        else if (!valeurs.avant)
          refus.push(`affectation ${tache}/${ressource} : valeurs antérieures absentes`);
        else
          operations.push({
            type: "affectation",
            valeurs: {
              action: "creer",
              task_id: tache,
              resource_id: ressource,
              ...(valeurs.avant as Record<string, unknown>),
            },
          });
      } else if (!presente) {
        refus.push(`affectation ${tache}/${ressource} : retirée depuis`);
      } else if (!valeurs.avant) {
        refus.push(`affectation ${tache}/${ressource} : valeurs antérieures absentes`);
      } else {
        operations.push({
          type: "affectation",
          valeurs: {
            action: "modifier",
            task_id: tache,
            resource_id: ressource,
            ...(valeurs.avant as Record<string, unknown>),
          },
        });
      }
      continue;
    }
    if (operation.type === "lien") {
      const predecesseur = valeurs.predecessor_id;
      const successeur = valeurs.successor_id;
      operations.push({
        type: "lien",
        valeurs: {
          action: action === "creer" ? "supprimer" : "creer",
          predecessor_id: predecesseur,
          successor_id: successeur,
        },
      });
      continue;
    }
    if (operation.type === "ressource" || operation.type === "calendrier") {
      if (!valeurs.avant) refus.push(`${operation.type} : valeurs antérieures absentes`);
      else
        operations.push({
          type: operation.type,
          valeurs:
            operation.type === "ressource"
              ? { action: "modifier", cle: valeurs.resource_id, ...(valeurs.avant as object) }
              : { ...(valeurs.avant as object) },
        });
      continue;
    }
    refus.push(`${operation.type} : action non annulable`);
  }
  return { operations, refus };
}

export const heureLisible = (horodatage: string) => {
  const date = new Date(horodatage);
  if (Number.isNaN(date.getTime())) return horodatage;
  return date.toISOString().slice(0, 16).replace("T", " ");
};
