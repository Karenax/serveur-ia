/**
 * Réglages visuels du diagramme (GAN-F09).
 *
 * L'écran règle les repères (aujourd'hui, jalons, liens), le contraste des
 * barres, les colonnes affichées et la période du projet. Aucun de ces réglages
 * ne modifie le planning : ils changent la lecture, et la période fixe rappelle
 * qu'elle peut masquer des tâches hors bornes. Le choix est mémorisé par projet et
 * par opérateur, comme le filtre de la vue.
 */
import { useRef, useState } from "react";

export type ReglagesDiagramme = {
  aujourdhui: boolean;
  jalons: boolean;
  dependances: boolean;
  contraste: "neutre" | "fort";
  champs: string[];
  periode: "auto" | "fixe";
  debut: string | null;
  fin: string | null;
};

export const REGLAGES_VIDES: ReglagesDiagramme = {
  aujourdhui: true,
  jalons: true,
  dependances: true,
  contraste: "neutre",
  champs: ["debut", "fin", "duree", "responsable"],
  periode: "auto",
  debut: null,
  fin: null,
};

export const CHAMPS_AFFICHABLES: { cle: string; libelle: string }[] = [
  { cle: "debut", libelle: "Début" },
  { cle: "fin", libelle: "Fin" },
  { cle: "duree", libelle: "Durée" },
  { cle: "responsable", libelle: "Responsable" },
  { cle: "avancement", libelle: "Avancement" },
];

const JOUR = /^\d{4}-\d{2}-\d{2}$/;

/** Vrai quand une valeur relue du stockage décrit encore un réglage applicable. */
export function reglagesValides(valeur: ReglagesDiagramme): boolean {
  const champsConnus = valeur.champs.every((cle) =>
    CHAMPS_AFFICHABLES.some((champ) => champ.cle === cle),
  );
  const datesValides =
    (valeur.debut === null || JOUR.test(valeur.debut)) &&
    (valeur.fin === null || JOUR.test(valeur.fin));
  return (
    (valeur.contraste === "neutre" || valeur.contraste === "fort") &&
    (valeur.periode === "auto" || valeur.periode === "fixe") &&
    valeur.champs.length > 0 &&
    champsConnus &&
    datesValides &&
    (valeur.periode === "auto" ||
      (valeur.debut !== null && valeur.fin !== null && valeur.debut <= valeur.fin))
  );
}

type Props = {
  reglages: ReglagesDiagramme;
  canEdit?: boolean;
  onValider: (reglages: ReglagesDiagramme) => void;
  onFermer: () => void;
};

export function ChartSettings({ reglages, canEdit = true, onValider, onFermer }: Props) {
  const [locaux, setLocaux] = useState<ReglagesDiagramme>(reglages);
  const [erreur, setErreur] = useState("");
  const debutRef = useRef<HTMLInputElement | null>(null);

  function basculerChamp(cle: string) {
    setLocaux((precedent) => ({
      ...precedent,
      champs: precedent.champs.includes(cle)
        ? precedent.champs.filter((valeur) => valeur !== cle)
        : [...precedent.champs, cle],
    }));
  }

  function enregistrer() {
    if (locaux.periode === "fixe") {
      if (!locaux.debut || !locaux.fin) {
        setErreur("Une période fixe demande un début et une fin.");
        debutRef.current?.focus();
        return;
      }
      if (locaux.fin < locaux.debut) {
        setErreur("La fin de période précède son début.");
        debutRef.current?.focus();
        return;
      }
    }
    if (locaux.champs.length === 0) {
      setErreur("Gardez au moins une colonne affichée.");
      return;
    }
    setErreur("");
    onValider(locaux);
  }

  return (
    <section className="gantt-reglages" aria-label="Réglages du diagramme">
      <h4>Réglages du diagramme</h4>
      <p className="gantt-reglages-aide">
        Ces réglages changent l'affichage, pas le planning. Une période fixe peut masquer des
        tâches hors bornes : elles restent dans le projet.
      </p>

      <fieldset className="gantt-reglages-reperes">
        <legend>Repères</legend>
        <label className="gantt-reglages-case">
          <input
            type="checkbox"
            checked={locaux.aujourdhui}
            disabled={!canEdit}
            onChange={() => setLocaux({ ...locaux, aujourdhui: !locaux.aujourdhui })}
          />
          Ligne d'aujourd'hui
        </label>
        <label className="gantt-reglages-case">
          <input
            type="checkbox"
            checked={locaux.jalons}
            disabled={!canEdit}
            onChange={() => setLocaux({ ...locaux, jalons: !locaux.jalons })}
          />
          Jalons
        </label>
        <label className="gantt-reglages-case">
          <input
            type="checkbox"
            checked={locaux.dependances}
            disabled={!canEdit}
            onChange={() => setLocaux({ ...locaux, dependances: !locaux.dependances })}
          />
          Liens de dépendance
        </label>
      </fieldset>

      <label>
        Contraste des barres
        <select
          value={locaux.contraste}
          disabled={!canEdit}
          onChange={(event) =>
            setLocaux({ ...locaux, contraste: event.target.value as ReglagesDiagramme["contraste"] })
          }
        >
          <option value="neutre">Neutre</option>
          <option value="fort">Contraste renforcé</option>
        </select>
      </label>

      <fieldset className="gantt-reglages-champs">
        <legend>Colonnes affichées</legend>
        {CHAMPS_AFFICHABLES.map((champ) => (
          <label key={champ.cle} className="gantt-reglages-case">
            <input
              type="checkbox"
              aria-label={champ.libelle}
              checked={locaux.champs.includes(champ.cle)}
              disabled={!canEdit}
              onChange={() => basculerChamp(champ.cle)}
            />
            {champ.libelle}
          </label>
        ))}
      </fieldset>

      <fieldset className="gantt-reglages-periode">
        <legend>Période affichée</legend>
        <label className="gantt-reglages-case">
          <input
            type="radio"
            name="periode"
            checked={locaux.periode === "auto"}
            disabled={!canEdit}
            onChange={() => setLocaux({ ...locaux, periode: "auto" })}
          />
          Calculée sur les tâches
        </label>
        <label className="gantt-reglages-case">
          <input
            type="radio"
            name="periode"
            checked={locaux.periode === "fixe"}
            disabled={!canEdit}
            onChange={() => setLocaux({ ...locaux, periode: "fixe" })}
          />
          Fixe
        </label>
        {locaux.periode === "fixe" && (
          <>
            <label>
              Début de période
              <input
                ref={debutRef}
                type="date"
                value={locaux.debut ?? ""}
                disabled={!canEdit}
                onChange={(event) => setLocaux({ ...locaux, debut: event.target.value || null })}
              />
            </label>
            <label>
              Fin de période
              <input
                type="date"
                value={locaux.fin ?? ""}
                disabled={!canEdit}
                onChange={(event) => setLocaux({ ...locaux, fin: event.target.value || null })}
              />
            </label>
          </>
        )}
      </fieldset>

      {erreur && (
        <p className="gantt-reglages-erreur" role="alert">
          {erreur}
        </p>
      )}

      <div className="gantt-reglages-actions">
        <button type="button" className="button primary sm" disabled={!canEdit} onClick={enregistrer}>
          Appliquer les réglages
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
