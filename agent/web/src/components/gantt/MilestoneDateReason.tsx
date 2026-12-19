/**
 * Explication de la date d'un jalon (GAN-E06).
 *
 * Les facteurs viennent du moteur Python (`causes_jalons`) : ce panneau les
 * affiche tels quels, sans recalcul ni déduction locale. Un moteur ancien, qui
 * ne fournit pas ces causes, est signalé sans supposer la raison de la date.
 */
import { useEffect, useMemo, useState } from "react";
import type { CauseJalon, Tache } from "../../lib/gantt/types";

type Props = {
  cle: string;
  /** Causes de début fournies par le moteur, rangées par clé de jalon. */
  causes?: Record<string, CauseJalon[]>;
  onReveal: (cle: string) => void;
  /** Reçoit les clés à surligner ; une liste vide retire le tracé. */
  onTrace?: (cles: string[]) => void;
  /** Conservés pour le raccordement existant ; les causes font autorité. */
  taches?: Tache[];
  predecesseurs?: Record<string, string[]>;
};

const dateFr = (jour: string) => jour.split("-").reverse().join("/");

const clePred = (facteur: CauseJalon): string | null =>
  facteur.cause === "PREDECESSEUR" && facteur.reference
    ? (facteur.reference.split("->")[0] || null)
    : null;

const libelle = (facteur: CauseJalon): string => {
  switch (facteur.cause) {
    case "CONTRAINTE":
      return facteur.reference ? `Contrainte du ${dateFr(facteur.reference)}` : "Contrainte";
    case "CALENDRIER":
      return "Calendrier";
    case "SAISIE":
      return "Date saisie";
    case "GROUPE":
      return "Groupe";
    case "SANS_DATE":
      return "Calcul";
    default:
      return facteur.cause;
  }
};

export function MilestoneDateReason({ cle, causes, predecesseurs, taches = [], onReveal, onTrace }: Props) {
  const facteurs = causes?.[cle];
  const [ouvert, setOuvert] = useState(false);

  /** Jalon et prédécesseurs cités par le moteur, sans parcours parallèle. */
  const clesTrace = useMemo(() => {
    const cles = new Set([cle]);
    for (const facteur of facteurs ?? []) {
      const pred = clePred(facteur);
      if (pred) cles.add(pred);
    }
    // Set parcourt également les clés ajoutées pendant cette boucle.
    for (const element of cles) {
      for (const parent of predecesseurs?.[element] ?? []) cles.add(parent);
    }
    return [...cles];
  }, [cle, facteurs, predecesseurs]);

  useEffect(() => {
    if (!ouvert) return;
    onTrace?.(clesTrace);
    return () => onTrace?.([]);
  }, [ouvert, clesTrace, onTrace]);

  const nomDe = (valeur: string) =>
    taches.find((tache) => tache.cle === valeur)?.nom ?? valeur;

  return (
    <div className="gantt-jalon-raison">
      <details onToggle={(event) => setOuvert(event.currentTarget.open)}>
        <summary>Pourquoi cette date ?</summary>
        <div className="gantt-jalon-raison-corps">
          {facteurs === undefined ? (
            <p className="gantt-jalon-raison-vide">
              La cause de cette date est indisponible.
            </p>
          ) : facteurs.length === 0 ? (
            <p className="gantt-jalon-raison-vide">Aucun facteur daté pour ce jalon.</p>
          ) : (
            <ul className="gantt-jalon-raison-liste">
              {facteurs.map((facteur, index) => {
                const pred = clePred(facteur);
                return (
                  <li key={`${facteur.cause}-${facteur.reference ?? index}`}>
                    {pred ? (
                      <button
                        type="button"
                        className="lien-bouton"
                        onClick={() => onReveal(pred)}
                      >
                        {nomDe(pred)}
                      </button>
                    ) : (
                      <strong>{libelle(facteur)}</strong>
                    )}
                    {!pred && (
                      <span className="gantt-jalon-raison-texte">{facteur.message}</span>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </details>
    </div>
  );
}
