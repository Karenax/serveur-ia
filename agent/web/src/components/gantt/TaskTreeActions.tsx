/**
 * Barre d'actions de structure (GAN-E09).
 *
 * Les actions s'appliquent à la sélection courante. Le retrait reste un retrait
 * de brouillon : le contrat de commandes ne porte pas encore de suppression de
 * tâche, et un bouton qui échouerait à l'enregistrement serait pire que pas de
 * bouton. Le libellé le dit.
 */
import { useState } from "react";
import type { Lien, Operation, Tache } from "../../lib/gantt/types";
import {
  aRetirer,
  coller,
  copier,
  descendre,
  desindenter,
  indenter,
  monter,
  type Presse,
} from "../../lib/gantt/taskTree";

type Props = {
  taches: Tache[];
  liens: Lien[];
  selection: string[];
  lectureSeule?: boolean;
  onTaches: (taches: Tache[], message: string) => void;
  onOperations: (operations: Operation[], message: string) => void;
  onRetirer: (cles: string[]) => void;
  nouvelleCle?: () => string;
  archivage?: boolean;
};

export function TaskTreeActions({
  taches,
  liens,
  selection,
  lectureSeule = false,
  onTaches,
  onOperations,
  onRetirer,
  nouvelleCle,
  archivage = false,
}: Props) {
  const [presse, setPresse] = useState<Presse | null>(null);
  const [confirmation, setConfirmation] = useState<string[] | null>(null);
  const premiere = selection[0];

  const appliquer = (modifiees: Tache[], message: string) => {
    if (modifiees !== taches) onTaches(modifiees, message);
  };

  if (!taches.length) return null;

  return (
    <div className="gantt-structure" role="group" aria-label="Organisation du planning">
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !premiere}
        onClick={() => appliquer(monter(taches, premiere), "Tâche montée.")}
      >
        Monter
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !premiere}
        onClick={() => appliquer(descendre(taches, premiere), "Tâche descendue.")}
      >
        Descendre
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !premiere}
        onClick={() => appliquer(indenter(taches, premiere), "Tâche indentée.")}
      >
        Indenter
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !premiere}
        onClick={() => appliquer(desindenter(taches, premiere), "Tâche désindentée.")}
      >
        Désindenter
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={!selection.length}
        onClick={() => {
          const copie = copier(taches, liens, selection, String(Date.now().toString(36)));
          setPresse(copie);
        }}
      >
        Copier
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !presse}
        onClick={() =>
          presse &&
          onOperations(
            coller(presse, premiere && taches.find((valeur) => valeur.cle === premiere)?.type === "groupe" ? premiere : null, nouvelleCle),
            presse.taches.length === 1 ? "1 tâche collée." : `${presse.taches.length} tâches collées.`,
          )
        }
      >
        Coller
      </button>
      <button
        type="button"
        className="button secondary sm"
        disabled={lectureSeule || !selection.length}
        onClick={() => setConfirmation(aRetirer(taches, selection))}
      >
        {archivage ? "Archiver" : "Retirer du brouillon"}
      </button>

      {presse && (
        <p className="gantt-structure-note" role="status">
          {presse.taches.length === 1 ? "1 tâche copiée" : `${presse.taches.length} tâches copiées`}
          {presse.liens.length ? `, ${presse.liens.length} lien(s) interne(s)` : ""}
          {presse.externes.length
            ? `. ${presse.externes.length} lien(s) externe(s) demandent un choix et ne sont pas recréés.`
            : "."}
        </p>
      )}

      {confirmation && (
        <div className="gantt-structure-confirmation" role="alertdialog" aria-label="Confirmer le retrait">
          <p>
            {archivage ? "Archiver" : "Retirer"} {confirmation.length === 1 ? "1 tâche" : `${confirmation.length} tâches`} ?
            {archivage ? " Les liens et affectations associés seront retirés du planning." : ""}
          </p>
          <div className="gantt-structure-actions">
            <button
              type="button"
              className="button primary sm"
              onClick={() => {
                onRetirer(confirmation);
                setConfirmation(null);
              }}
            >
              {archivage ? "Préparer l’archivage" : "Retirer"}
            </button>
            <button type="button" className="button secondary sm" onClick={() => setConfirmation(null)}>
              Annuler
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
