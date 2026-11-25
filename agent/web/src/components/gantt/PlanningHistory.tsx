/**
 * Historique, annulation et récupération du brouillon (GAN-F10).
 *
 * Le panneau lit un journal d'écritures : acteur, heure, effet et causalité.
 * Annuler construit une contre-opération vérifiée sur l'état courant ; un refus
 * est affiché tel quel, avec son motif, et rien n'est appliqué. Un brouillon
 * d'une autre révision est dit périmé plutôt que repris à l'aveugle.
 */
import { useMemo, useState } from "react";
import type { Operation } from "../../lib/gantt/types";
import { heureLisible, inverser, type EvenementVue } from "../../lib/gantt/undo";

export type BrouillonVue = {
  cle: string;
  operateur: string;
  revision: number;
  horodatage: string;
  operations: Operation[];
};

type Props = {
  evenements: EvenementVue[];
  revision: number;
  brouillon?: BrouillonVue | null;
  instantane: { taches?: { cle: string }[]; affectations?: { tache: string; ressource: string }[] };
  canEdit?: boolean;
  onOperations: (operations: Operation[], message: string) => void;
  onOublierBrouillon?: () => void;
  onFermer: () => void;
};

export function PlanningHistory({
  evenements,
  revision,
  brouillon = null,
  instantane,
  canEdit = true,
  onOperations,
  onOublierBrouillon,
  onFermer,
}: Props) {
  const [refus, setRefus] = useState<Record<string, string[]>>({});
  const [faits, setFaits] = useState<Record<string, string>>({});

  const journal = useMemo(
    () => [...evenements].sort((a, b) => b.horodatage.localeCompare(a.horodatage)),
    [evenements],
  );

  function annuler(evenement: EvenementVue) {
    const contre = inverser(evenement, instantane);
    if (contre.refus.length > 0) {
      setRefus((precedent) => ({ ...precedent, [evenement.identifiant]: contre.refus }));
      return;
    }
    setRefus((precedent) => ({ ...precedent, [evenement.identifiant]: [] }));
    setFaits((precedent) => ({
      ...precedent,
      [evenement.identifiant]: "contre-opération prête",
    }));
    onOperations(
      contre.operations,
      `Contre-opération de ${evenement.identifiant} préparée : vérifiez le plan avant de l'appliquer.`,
    );
  }

  return (
    <section className="gantt-historique" aria-label="Historique du planning">
      <h4>Historique</h4>
      <p className="gantt-historique-aide">
        Annuler ne revient pas en arrière : une contre-opération se prépare, puis s'applique comme
        une écriture, avec sa révision. Un refus explique pourquoi l'annulation n'est plus possible.
      </p>

      {journal.length === 0 ? (
        <p className="gantt-historique-vide">
          Aucune écriture dans cet historique. Les modifications appliquées depuis cet écran
          apparaissent ici.
        </p>
      ) : (
        <ol className="gantt-historique-liste">
          {journal.map((evenement) => {
            const motif = refus[evenement.identifiant];
            const fait = faits[evenement.identifiant];
            return (
              <li key={evenement.identifiant} className="gantt-historique-item">
                <p className="gantt-historique-entete">
                  <strong>{evenement.acteur}</strong>
                  <span>{heureLisible(evenement.horodatage)}</span>
                  <span>révision {evenement.revision}</span>
                  {evenement.causalite && <span>suite de {evenement.causalite}</span>}
                  {evenement.annule && <span className="gantt-historique-annule">annulé</span>}
                </p>
                <p className="gantt-historique-effet">
                  {evenement.operations.map((operation) => operation.type).join(", ") || "aucune opération"}
                </p>
                {!evenement.annule && motif?.length === 0 && fait && (
                  <p className="gantt-historique-fait">{fait}.</p>
                )}
                {motif && motif.length > 0 && (
                  <ul className="gantt-historique-refus" role="alert">
                    {motif.map((message) => (
                      <li key={message}>{message}</li>
                    ))}
                  </ul>
                )}
                <button
                  type="button"
                  className="button secondary sm"
                  disabled={!canEdit || !!evenement.annule}
                  aria-label={`Annuler ${evenement.identifiant}`}
                  onClick={() => annuler(evenement)}
                >
                  Annuler cette écriture
                </button>
              </li>
            );
          })}
        </ol>
      )}

      <div className="gantt-historique-brouillon">
        <h5>Brouillon</h5>
        {brouillon ? (
          <>
            <p className="gantt-historique-detail">
              {brouillon.operateur} · {brouillon.operations.length} opération(s) ·{" "}
              {heureLisible(brouillon.horodatage)} · révision {brouillon.revision}
            </p>
            {brouillon.revision === revision ? (
              <button
                type="button"
                className="button secondary sm"
                disabled={!canEdit}
                onClick={() =>
                  onOperations(
                    brouillon.operations,
                    "Brouillon repris : vérifiez le plan proposé avant de l'appliquer.",
                  )
                }
              >
                Reprendre le brouillon
              </button>
            ) : (
              <p className="gantt-historique-perime" role="status">
                Brouillon périmé : écrit sur la révision {brouillon.revision}, état courant en
                révision {revision}. Il n'est pas rejoué.
              </p>
            )}
            {onOublierBrouillon && (
              <button type="button" className="button secondary sm" onClick={onOublierBrouillon}>
                Oublier le brouillon
              </button>
            )}
          </>
        ) : (
          <p className="gantt-historique-vide">Aucun brouillon conservé pour cet écran.</p>
        )}
      </div>

      <div className="gantt-historique-actions">
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
