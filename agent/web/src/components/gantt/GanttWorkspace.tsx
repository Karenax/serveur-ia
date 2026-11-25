/**
 * Vue Diagramme du planning (GAN-E03).
 *
 * Le composant est monté une seule fois par projet actif. Il lit l'état et les
 * capacités du serveur, annule la requête précédente au changement de projet et
 * laisse les cartes suivantes ajouter la table hiérarchique (E04), la
 * chronologie (E05) et l'édition (E07). Rien n'est écrit ici : la vue est en
 * lecture, et le dit quand les droits ne permettent pas d'éditer.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ErreurGantt, lireDrapeaux, lireEtat } from "../../lib/gantt/api";
import type { Drapeaux, EtatProjet } from "../../lib/gantt/types";
import { LoadingState } from "../Ui";

const formatDate = (valeur: string | null | undefined) =>
  valeur ? valeur.split("-").reverse().join("/") : "—";

const messageErreur = (erreur: unknown) =>
  erreur instanceof ErreurGantt || erreur instanceof Error
    ? erreur.message
    : "Le planning est injoignable.";

type Props = {
  projectId: string;
  /** Faux quand l'onglet Planification n'est pas visible : aucune requête. */
  active?: boolean;
  /** Numéro de révision connu du parent, pour forcer une relecture après écriture. */
  revision?: number;
  onSaved?: () => void;
};

export function GanttWorkspace({ projectId, active = true, revision, onSaved }: Props) {
  const [etat, setEtat] = useState<EtatProjet | null>(null);
  const [drapeaux, setDrapeaux] = useState<Drapeaux | null>(null);
  const [erreur, setErreur] = useState("");
  const [chargement, setChargement] = useState(false);
  const [essai, setEssai] = useState(0);
  const monte = useRef(true);

  useEffect(() => {
    monte.current = true;
    return () => {
      monte.current = false;
    };
  }, []);

  useEffect(() => {
    if (!active) return;
    const controleur = new AbortController();
    setEtat(null);
    setDrapeaux(null);
    setErreur("");
    setChargement(true);
    Promise.all([
      lireEtat(projectId, { signal: controleur.signal }),
      lireDrapeaux(projectId, { signal: controleur.signal }),
    ])
      .then(([nouvelEtat, capacites]) => {
        if (controleur.signal.aborted) return;
        setEtat(nouvelEtat);
        setDrapeaux(capacites);
      })
      .catch((probleme: unknown) => {
        if (controleur.signal.aborted) return;
        setErreur(messageErreur(probleme));
      })
      .finally(() => {
        if (!controleur.signal.aborted && monte.current) setChargement(false);
      });
    return () => controleur.abort();
  }, [projectId, active, essai, revision]);

  const taches = etat?.instantane.taches ?? [];
  const lignes = useMemo(() => {
    const enfants = new Map<string | null, typeof taches>();
    for (const tache of taches) {
      const cle = tache.parent ?? null;
      enfants.set(cle, [...(enfants.get(cle) ?? []), tache]);
    }
    const sortie: { tache: (typeof taches)[number]; niveau: number }[] = [];
    const visiter = (parent: string | null, niveau: number) => {
      for (const tache of enfants.get(parent) ?? []) {
        sortie.push({ tache, niveau });
        visiter(tache.cle, niveau + 1);
      }
    };
    visiter(null, 0);
    return sortie;
  }, [taches]);

  const debut = useMemo(() => {
    const dates = taches.map((tache) => tache.debut).filter((valeur): valeur is string => !!valeur);
    return dates.length ? dates.sort()[0] : etat?.instantane.projet.debut_reference ?? null;
  }, [taches, etat]);

  const fin = useMemo(() => {
    const dates = etat?.projection.taches
      .map((tache) => tache.fin_affichee)
      .filter((valeur): valeur is string => !!valeur) ?? [];
    return dates.length ? dates.sort()[dates.length - 1] : null;
  }, [etat]);

  const lectureSeule = !!drapeaux && !drapeaux.can_edit;

  return (
    <section
      className="gantt-workspace planning-panel"
      aria-label="Diagramme du planning"
      data-project={projectId}
    >
      <div className="gantt-summary">
        <p className="gantt-summary-dates">
          <span>Début <strong>{formatDate(debut)}</strong></span>
          <span>Fin prévisionnelle <strong>{formatDate(fin)}</strong></span>
          <span>Révision <strong>{etat?.revision ?? "—"}</strong></span>
        </p>
        <p className="gantt-summary-count">
          {taches.length
            ? `${taches.length} ${taches.length === 1 ? "tâche" : "tâches"} et jalons dans ce planning.`
            : "Aucune tâche dans ce planning."}
        </p>
      </div>

      {lectureSeule && (
        <p className="gantt-readonly" role="status">
          Consultation seule : le planning ne peut pas être modifié.
        </p>
      )}

      {erreur && (
        <div className="gantt-error" role="alert">
          <p>{erreur}</p>
          <button type="button" className="button secondary sm" onClick={() => setEssai((valeur) => valeur + 1)}>
            Réessayer
          </button>
        </div>
      )}

      {chargement && !etat && !erreur && <LoadingState label="Chargement du planning" />}

      {etat && taches.length === 0 && (
        <div className="gantt-empty">
          <p>Ce planning ne contient encore aucune tâche.</p>
          <p>Les dates se recalculent à mesure que les tâches sont ajoutées.</p>
        </div>
      )}

      {etat && taches.length > 0 && (
        <div className="planning-table-scroll">
          <table className="data-table compact gantt-read-table">
            <caption className="sr-only">Tâches du planning</caption>
            <thead>
              <tr>
                <th scope="col">Tâche</th>
                <th scope="col">Début</th>
                <th scope="col">Fin</th>
                <th scope="col">Avancement</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map(({ tache, niveau }) => {
                const projetee = etat.projection.taches.find((valeur) => valeur.cle === tache.cle);
                return (
                  <tr key={tache.cle} className={`gantt-niveau-${Math.min(niveau, 3)}`}>
                    <th scope="row">
                      <span className="gantt-titre" style={{ paddingLeft: `${niveau * 1.1}rem` }}>
                        {tache.type === "groupe" ? "Groupe · " : tache.type === "jalon" ? "Jalon · " : ""}
                        {tache.nom}
                      </span>
                    </th>
                    <td>{formatDate(tache.debut)}</td>
                    <td>{formatDate(projetee?.fin_affichee)}</td>
                    <td>{tache.type === "groupe" ? "—" : `${tache.avancement} %`}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {etat && (
        <p className="gantt-footnote">
          <button
            type="button"
            className="button secondary sm"
            onClick={() => {
              setEssai((valeur) => valeur + 1);
              onSaved?.();
            }}
          >
            Recharger le planning
          </button>
        </p>
      )}
    </section>
  );
}
