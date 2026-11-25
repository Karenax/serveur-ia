/**
 * Calendrier du projet et règles visuelles (GAN-F09).
 *
 * L'écran tient une copie du calendrier : semaine type, jours fériés et période
 * de projet. Avant d'enregistrer, il montre l'incidence estimée — jours ouvrés
 * gagnés ou perdus et fin estimée — pour qu'une exception ne se valide pas à
 * l'aveugle. Le calendrier n'est jamais modifié en place : le brouillon local
 * part dans l'aperçu.
 */
import { useMemo, useRef, useState } from "react";
import type { Calendrier, JourSemaine } from "../../lib/gantt/types";
import {
  JOURS,
  ajouterFerie,
  basculerJour,
  dateValide,
  incidence,
  retirerFerie,
} from "../../lib/gantt/calendar";

type Props = {
  calendrier: Calendrier;
  debutProjet: string | null;
  finProjet: string | null;
  canEdit?: boolean;
  onValider: (calendrier: Calendrier) => void;
  onFermer: () => void;
};

export function CalendarEditor({
  calendrier,
  debutProjet,
  finProjet,
  canEdit = true,
  onValider,
  onFermer,
}: Props) {
  const [brouillon, setBrouillon] = useState<Calendrier>(calendrier);
  const [ferie, setFerie] = useState("");
  const [erreur, setErreur] = useState("");
  const ferieRef = useRef<HTMLInputElement | null>(null);

  const impact = useMemo(
    () =>
      debutProjet && finProjet
        ? incidence(calendrier, brouillon, debutProjet, finProjet)
        : null,
    [calendrier, brouillon, debutProjet, finProjet],
  );

  function ajouter() {
    const resultat = ajouterFerie(brouillon, ferie.trim());
    if ("erreur" in resultat) {
      setErreur(resultat.erreur);
      ferieRef.current?.focus();
      return;
    }
    setErreur("");
    setBrouillon(resultat);
    setFerie("");
  }

  const modifie = JSON.stringify(brouillon) !== JSON.stringify(calendrier);

  return (
    <section className="gantt-calendrier" aria-label="Calendrier du projet">
      <h4>Calendrier du projet</h4>
      <p className="gantt-calendrier-aide">
        Un jour ouvré est un jour déclaré travaillé et non férié. Les jours ouvrés servent aux
        durées et aux marges ; un jour retiré ici décale les tâches qui le traversent.
      </p>

      <fieldset className="gantt-calendrier-semaine">
        <legend>Semaine type</legend>
        {JOURS.map((jour) => (
          <label key={jour.cle} className="gantt-calendrier-case">
            <input
              type="checkbox"
              aria-label={jour.libelle}
              checked={!!brouillon.semaine[jour.cle as JourSemaine]}
              disabled={!canEdit}
              onChange={() => setBrouillon(basculerJour(brouillon, jour.cle))}
            />
            {jour.libelle}
          </label>
        ))}
      </fieldset>

      <fieldset className="gantt-calendrier-feries">
        <legend>Jours fériés</legend>
        {brouillon.feries.length === 0 ? (
          <p className="gantt-calendrier-vide">Aucun jour férié déclaré.</p>
        ) : (
          <ul className="gantt-calendrier-liste">
            {brouillon.feries.map((jour) => (
              <li key={jour}>
                <span>{jour.split("-").reverse().join("/")}</span>
                <button
                  type="button"
                  className="button secondary sm"
                  aria-label={`Retirer le ${jour}`}
                  disabled={!canEdit}
                  onClick={() => setBrouillon(retirerFerie(brouillon, jour))}
                >
                  Retirer
                </button>
              </li>
            ))}
          </ul>
        )}
        <label>
          Ajouter un jour férié
          <input
            ref={ferieRef}
            type="date"
            value={ferie}
            disabled={!canEdit}
            onChange={(event) => setFerie(event.target.value)}
          />
        </label>
        <button type="button" className="button secondary sm" disabled={!canEdit} onClick={ajouter}>
          Ajouter
        </button>
      </fieldset>

      {erreur && (
        <p className="gantt-calendrier-erreur" role="alert">
          {erreur}
        </p>
      )}

      {impact ? (
        <div className="gantt-calendrier-incidence" role="status">
          <p>{impact.phrase}</p>
          <p className="gantt-calendrier-detail">
            {impact.joursAvant} jour(s) ouvré(s) avant, {impact.joursApres} après
            {impact.finAvant && impact.finApres
              ? ` · fin estimée du ${impact.finAvant.split("-").reverse().join("/")} au ${impact.finApres
                  .split("-")
                  .reverse()
                  .join("/")}`
              : ""}
          </p>
          <p className="gantt-calendrier-detail">
            Estimation avant ordonnancement complet : elle compare les jours ouvrés, elle ne
            recalcule pas les liens.
          </p>
        </div>
      ) : (
        <p className="gantt-calendrier-note">
          L'incidence s'affiche dès que le projet a une période connue.
        </p>
      )}

      <div className="gantt-calendrier-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canEdit || !modifie}
          onClick={() => onValider(brouillon)}
        >
          Enregistrer le calendrier
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
