/**
 * Réseau PERT et chemin critique (GAN-F08).
 *
 * Les tâches sont placées par niveau, dans un ordre stable : un prédécesseur est
 * toujours à gauche de son successeur. La sélection passe par les boutons, donc
 * le clavier atteint chaque nœud, et une table donne la même information sous
 * forme textuelle. Les branches critiques sont marquées par leur marge nulle.
 */
import { useMemo, useState } from "react";
import type { Lien, Tache } from "../../lib/gantt/types";
import { cheminCritique, niveaux } from "../../lib/gantt/criticalPath";

type Props = {
  taches: Tache[];
  liens: Lien[];
  selection?: string | null;
  onSelection?: (cle: string) => void;
  onOuvrirTache?: (cle: string) => void;
};

const margeLisible = (marge: number | undefined) => {
  if (marge === undefined) return "—";
  if (marge <= 0) return "critique";
  return `${marge} ${marge === 1 ? "jour" : "jours"} de marge`;
};

export function PertGraph({ taches, liens, selection, onSelection, onOuvrirTache }: Props) {
  const [zoom, setZoom] = useState<"compact" | "confort">("compact");
  const calcul = useMemo(() => cheminCritique(taches, liens), [taches, liens]);
  const rangs = useMemo(() => niveaux(taches, liens), [taches, liens]);
  const parCle = useMemo(() => new Map(taches.map((tache) => [tache.cle, tache])), [taches]);
  const retenues = useMemo(
    () => taches.filter((tache) => rangs[tache.cle] !== undefined),
    [taches, rangs],
  );
  const colonnes = Math.max(1, ...Object.values(rangs).map((rang) => rang + 1));

  if (calcul.cycle) {
    return (
      <section className="gantt-pert" aria-label="Réseau PERT">
        <h4>Réseau PERT</h4>
        <p className="gantt-pert-erreur" role="alert">
          Un cycle empêche le calcul : {calcul.cycle.join(" → ")}. Retirez un lien avant de
          relire les marges.
        </p>
      </section>
    );
  }

  if (retenues.length === 0) {
    return (
      <section className="gantt-pert" aria-label="Réseau PERT">
        <h4>Réseau PERT</h4>
        <p className="gantt-pert-vide">
          Aucune tâche datée à placer : le réseau apparaît dès qu'une tâche existe.
        </p>
      </section>
    );
  }

  return (
    <section
      className={`gantt-pert gantt-pert-${zoom}`}
      aria-label="Réseau PERT"
      style={{ ["--colonnes-pert" as string]: String(colonnes) }}
    >
      <h4>Réseau PERT</h4>
      <p className="gantt-pert-aide">
        Chaque nœud est une tâche, placée après ses prédécesseurs. Une branche critique a une
        marge nulle : tout retard y décale la fin du projet.
      </p>

      <div className="gantt-pert-reglages">
        <span>{calcul.critiques.length} tâche(s) critique(s)</span>
        <button type="button" className="button secondary sm" onClick={() => setZoom(zoom === "compact" ? "confort" : "compact")}>
          {zoom === "compact" ? "Vue confort" : "Vue compacte"}
        </button>
      </div>

      <ol className="gantt-pert-noeuds">
        {retenues.map((tache) => {
          const critique = calcul.critiques.includes(tache.cle);
          const choisi = selection === tache.cle;
          return (
            <li
              key={tache.cle}
              className={[
                "gantt-pert-noeud",
                critique ? "gantt-pert-critique" : "",
                choisi ? "gantt-pert-choisi" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              style={{ gridColumn: (rangs[tache.cle] ?? 0) + 1 }}
            >
              <button
                type="button"
                aria-pressed={choisi}
                onClick={() => onSelection?.(tache.cle)}
              >
                <span className="gantt-pert-nom">{tache.nom}</span>
                <span className="gantt-pert-marge">{margeLisible(calcul.marges[tache.cle])}</span>
              </button>
            </li>
          );
        })}
      </ol>

      <table className="gantt-pert-table">
        <caption>Alternative textuelle du réseau : marge et niveau de chaque tâche</caption>
        <thead>
          <tr>
            <th scope="col">Tâche</th>
            <th scope="col">Niveau</th>
            <th scope="col">Début au plus tôt</th>
            <th scope="col">Marge</th>
            <th scope="col">Critique</th>
          </tr>
        </thead>
        <tbody>
          {retenues.map((tache) => (
            <tr key={tache.cle}>
              <th scope="row">
                {onOuvrirTache ? (
                  <button type="button" className="button secondary sm" onClick={() => onOuvrirTache(tache.cle)}>
                    {tache.nom}
                  </button>
                ) : (
                  tache.nom
                )}
              </th>
              <td>{(rangs[tache.cle] ?? 0) + 1}</td>
              <td>jour {calcul.debutAuPlusTot[tache.cle] ?? 0}</td>
              <td>{margeLisible(calcul.marges[tache.cle])}</td>
              <td>{calcul.critiques.includes(tache.cle) ? "oui" : "non"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <p className="gantt-pert-note">
        {parCle.size === taches.length
          ? `${liens.length} lien(s) pris en compte.`
          : `${liens.length} lien(s), dont certains vers une tâche hors réseau.`}
      </p>
    </section>
  );
}
