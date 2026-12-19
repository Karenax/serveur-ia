/**
 * Options de vue de la chronologie (GAN-E10).
 *
 * Trouver et filtrer sont deux gestes différents : chercher désigne une tâche
 * et la fait approcher sans masquer le planning ; filtrer retire des lignes de
 * la vue. Le texte de Trouver ne touche jamais au filtre. Les filtres actifs
 * sont résumés pour qu'un filtre oublié ne fasse pas croire à un planning vide.
 *
 * Les filtres s'appliquent à l'affichage et se mémorisent par projet et
 * opérateur. Le compteur dit toujours combien de tâches sont retenues sur le
 * total.
 */
import { useMemo, useState } from "react";
import type { Filtre } from "../../lib/gantt/viewPreferences";
import { FILTRE_VIDE, filtreActif, sansAccents } from "../../lib/gantt/viewPreferences";

type Personne = { cle: string; nom: string };

type Props = {
  filtre: Filtre;
  onChange: (filtre: Filtre) => void;
  responsables?: Personne[];
  critiques?: string[];
  total: number;
  affichees: number;
  /** Toutes les tâches du planning, pour une recherche réelle hors filtre. */
  taches?: Personne[];
  onApprocher?: (cle: string) => void;
  /** Ferme le panneau : Échap dans les champs ou bouton de fermeture. */
  onFermer?: () => void;
  idTitre?: string;
};

const LIBELLE_CHAMP: Record<keyof Filtre, string> = {
  recherche: "Recherche",
  avancement: "Avancement",
  echeance: "Échéance",
  retard: "En retard",
  responsable: "Responsable",
  cheminCritique: "Chemin critique",
  dateAtteindre: "Date à atteindre",
};

const LIBELLE_AVANCEMENT: Record<Filtre["avancement"], string> = {
  tous: "Tous",
  non_commence: "Non commencé",
  en_cours: "En cours",
  termine: "Terminé",
};

/** Filtres actifs, sous une forme lisible et retirable un par un. */
export function filtresActifs(filtre: Filtre): { cle: keyof Filtre; libelle: string }[] {
  const actifs: { cle: keyof Filtre; libelle: string }[] = [];
  const recherche = filtre.recherche.trim();
  if (recherche) actifs.push({ cle: "recherche", libelle: `Recherche « ${recherche} »` });
  if (filtre.avancement !== "tous") {
    actifs.push({ cle: "avancement", libelle: `Avancement : ${LIBELLE_AVANCEMENT[filtre.avancement]}` });
  }
  if (filtre.echeance) actifs.push({ cle: "echeance", libelle: `Au plus tard le ${dateFr(filtre.echeance)}` });
  if (filtre.retard) actifs.push({ cle: "retard", libelle: "En retard" });
  if (filtre.responsable) actifs.push({ cle: "responsable", libelle: "Responsable choisi" });
  if (filtre.cheminCritique) actifs.push({ cle: "cheminCritique", libelle: "Chemin critique" });
  if (filtre.dateAtteindre) {
    actifs.push({ cle: "dateAtteindre", libelle: `Autour du ${dateFr(filtre.dateAtteindre)}` });
  }
  return actifs;
}

const dateFr = (valeur: string) => valeur.split("-").reverse().join("/");

export function ViewOptions({
  filtre,
  onChange,
  responsables = [],
  critiques = [],
  total,
  affichees,
  taches,
  onApprocher,
  onFermer,
  idTitre = "gantt-filtres-titre",
}: Props) {
  const [trouver, setTrouver] = useState("");
  const modifier = <Cle extends keyof Filtre>(cle: Cle, valeur: Filtre[Cle]) =>
    onChange({ ...filtre, [cle]: valeur });
  const actif = filtreActif(filtre);
  const actifs = filtresActifs(filtre);
  const resultats = useMemo(() => {
    const recherche = sansAccents(trouver.trim());
    if (!recherche) return [];
    return (taches ?? []).filter((tache) => sansAccents(tache.nom).includes(recherche)).slice(0, 8);
  }, [taches, trouver]);
  const approcher = (cle: string) => {
    setTrouver("");
    onApprocher?.(cle);
  };

  return (
    <div
      className="gantt-vue"
      role="search"
      aria-label="Trouver et filtrer le planning"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !onFermer) return;
        // Échap ferme le panneau et rend le focus à son ouvreur.
        event.stopPropagation();
        event.preventDefault();
        onFermer();
      }}
    >
      <div className="gantt-vue-entete">
        <h3 id={idTitre}>Trouver et filtrer</h3>
        {onFermer && (
          <button type="button" className="button secondary sm" onClick={onFermer}>
            Fermer les filtres
          </button>
        )}
      </div>

      <label className="gantt-vue-recherche">
        Trouver une tâche
        <input
          type="search"
          value={trouver}
          autoComplete="off"
          onChange={(event) => setTrouver(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && resultats[0]) {
              event.preventDefault();
              approcher(resultats[0].cle);
            }
          }}
        />
      </label>
      {resultats.length > 0 && (
        <ul className="gantt-vue-trouves" aria-label="Tâches trouvées">
          {resultats.map((resultat) => (
            <li key={resultat.cle}>
              <button type="button" className="button secondary sm" onClick={() => approcher(resultat.cle)}>
                {resultat.nom}
              </button>
            </li>
          ))}
        </ul>
      )}
      {trouver.trim() !== "" && resultats.length === 0 && (
        <p className="gantt-vue-aide" role="status">
          Aucune tâche ne porte ce nom.
        </p>
      )}

      <label>
        Recherche dans la vue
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

      <label className="gantt-vue-case">
        <input
          type="checkbox"
          checked={filtre.cheminCritique}
          disabled={!critiques.length}
          onChange={(event) => modifier("cheminCritique", event.target.checked)}
        />
        Tâches critiques seulement
      </label>

      {actif && (
        <>
          <div className="gantt-vue-resume" aria-label="Filtres actifs">
            <p>Filtres actifs :</p>
            <ul>
              {actifs.map(({ cle, libelle }) => (
                <li key={cle}>
                  <span>{libelle}</span>
                  <button
                    type="button"
                    className="gantt-vue-retirer"
                    aria-label={`Retirer ${LIBELLE_CHAMP[cle]}`}
                    onClick={() => modifier(cle, FILTRE_VIDE[cle])}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <button type="button" className="button secondary sm" onClick={() => onChange({ ...FILTRE_VIDE })}>
            Réinitialiser la vue
          </button>
        </>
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
    </div>
  );
}
