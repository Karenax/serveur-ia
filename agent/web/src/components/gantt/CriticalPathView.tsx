/**
 * Chemin critique et marges d'un planning (GAN-F08).
 *
 * Le panneau nomme la chaîne critique dans l'ordre du calcul et donne la marge
 * de chaque tâche. Une tâche sans marge est dite critique ; un cycle est nommé
 * au lieu d'être ignoré. La sélection passe par des boutons, donc le clavier
 * atteint chaque tâche.
 */
import { useMemo } from "react";
import type { Lien, Tache } from "../../lib/gantt/types";
import { cheminCritique } from "../../lib/gantt/criticalPath";

type Props = {
  taches: Tache[];
  liens: Lien[];
  analyse?: { critiques: string[] };
  selection?: string | null;
  onSelection?: (cle: string) => void;
};

export function CriticalPathView({ taches, liens, analyse, selection, onSelection }: Props) {
  const calcul = useMemo(() => cheminCritique(taches, liens), [taches, liens]);

  const critiques = analyse?.critiques ?? calcul.critiques;

  if (!analyse && calcul.cycle) {
    return (
      <section className="gantt-critique" aria-label="Chemin critique">
        <h4>Chemin critique</h4>
        <p className="gantt-critique-erreur" role="alert">
          Cycle détecté : {calcul.cycle.join(" → ")}. Aucune marge n'est calculable tant qu'un
          lien ferme la boucle.
        </p>
      </section>
    );
  }

  if (taches.length === 0) {
    return (
      <section className="gantt-critique" aria-label="Chemin critique">
        <h4>Chemin critique</h4>
        <p className="gantt-critique-vide">Aucune tâche : aucun chemin critique à calculer.</p>
      </section>
    );
  }

  return (
    <section className="gantt-critique" aria-label="Chemin critique">
      <h4>Chemin critique</h4>
      <p className="gantt-critique-resume">
        {critiques.length === 0
          ? "Aucune tâche sans marge."
          : `${critiques.length} ${critiques.length === 1 ? "tâche" : "tâches"} sans marge, dans l'ordre du calcul.`}
      </p>
      <ol className="gantt-critique-liste">
        {calcul.ordre
          .map((cle) => ({ cle, marge: calcul.marges[cle] ?? 0 }))
          .sort((a, b) => a.marge - b.marge || calcul.ordre.indexOf(a.cle) - calcul.ordre.indexOf(b.cle))
          .map(({ cle, marge }) => {
            const tache = taches.find((valeur) => valeur.cle === cle);
            if (!tache) return null;
            return (
              <li key={cle}>
                <button
                  type="button"
                  className="button secondary sm"
                  aria-pressed={selection === cle}
                  onClick={() => onSelection?.(cle)}
                >
                  {tache.nom}
                  <span className="gantt-critique-marge">
                    {" "}
                    {marge <= 0 ? "marge nulle" : `marge ${marge} j`}
                  </span>
                </button>
              </li>
            );
          })}
      </ol>
    </section>
  );
}
