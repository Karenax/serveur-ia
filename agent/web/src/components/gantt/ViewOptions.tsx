/**
 * Options de vue de la chronologie (GAN-E10).
 *
 * Les filtres s'appliquent à l'affichage et se mémorisent par projet et
 * opérateur. Le compteur dit toujours combien de tâches sont retenues sur le
 * total, pour qu'un filtre oublié ne fasse pas croire à un planning vide.
 */
import type { Filtre } from "../../lib/gantt/viewPreferences";
import { FILTRE_VIDE, filtreActif } from "../../lib/gantt/viewPreferences";

type Personne = { cle: string; nom: string };

type Props = {
  filtre: Filtre;
  onChange: (filtre: Filtre) => void;
  responsables?: Personne[];
  critiques?: string[];
  total: number;
  affichees: number;
  suggestion?: { cle: string; nom: string } | null;
  onApprocher?: (cle: string) => void;
};

export function ViewOptions({
  filtre,
  onChange,
  responsables = [],
  critiques = [],
  total,
  affichees,
  suggestion = null,
  onApprocher,
}: Props) {
  const modifier = <Cle extends keyof Filtre>(cle: Cle, valeur: Filtre[Cle]) =>
    onChange({ ...filtre, [cle]: valeur });
  const actif = filtreActif(filtre);

  return (
    <div className="gantt-vue" role="search" aria-label="Filtrer le planning">
      <label className="gantt-vue-recherche">
        Rechercher une tâche
        <input
          type="search"
          value={filtre.recherche}
          onChange={(event) => modifier("recherche", event.target.value)}
        />
      </label>

      <label>
        Avancement
        <select
          value={filtre.avancement}
          onChange={(event) => modifier("avancement", event.target.value as Filtre["avancement"])}
        >
          <option value="tous">Tous</option>
          <option value="non_commence">Non commencé</option>
          <option value="en_cours">En cours</option>
          <option value="termine">Terminé</option>
        </select>
      </label>

      <label>
        Échéance au plus tard
        <input type="date" value={filtre.echeance} onChange={(event) => modifier("echeance", event.target.value)} />
      </label>

      <label>
        Responsable
        <select value={filtre.responsable} onChange={(event) => modifier("responsable", event.target.value)}>
          <option value="">Tous</option>
          {responsables.map((personne) => (
            <option key={personne.cle} value={personne.cle}>
              {personne.nom}
            </option>
          ))}
        </select>
      </label>

      <label>
        Date à atteindre
        <input
          type="date"
          value={filtre.dateAtteindre}
          onChange={(event) => modifier("dateAtteindre", event.target.value)}
        />
      </label>

      <label className="gantt-vue-case">
        <input
          type="checkbox"
          checked={filtre.retard}
          onChange={(event) => modifier("retard", event.target.checked)}
        />
        En retard
      </label>

      <label className="gantt-vue-case" title={critiques.length ? undefined : "Calcul disponible avec la carte F08"}>
        <input
          type="checkbox"
          checked={filtre.cheminCritique}
          disabled={!critiques.length}
          onChange={(event) => modifier("cheminCritique", event.target.checked)}
        />
        Chemin critique
      </label>

      {actif && (
        <button type="button" className="button secondary sm" onClick={() => onChange({ ...FILTRE_VIDE })}>
          Réinitialiser la vue
        </button>
      )}

      <p className="gantt-vue-compteur" role="status">
        {actif
          ? `${affichees} ${affichees === 1 ? "tâche affichée" : "tâches affichées"} sur ${total}.`
          : `${total} ${total === 1 ? "tâche" : "tâches"} dans ce planning.`}
      </p>

      {actif && affichees === 0 && (
        <p className="gantt-vue-vide" role="status">
          Aucune tâche ne correspond à ce filtre.
        </p>
      )}

      {suggestion && onApprocher && (
        <button
          type="button"
          className="button secondary sm gantt-vue-approcher"
          onClick={() => onApprocher(suggestion.cle)}
        >
          Approcher {suggestion.nom}
        </button>
      )}
    </div>
  );
}
