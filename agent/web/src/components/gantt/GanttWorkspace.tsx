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
import { TaskTreeTable, type LigneVisible } from "./TaskTreeTable";
import { Timeline } from "./Timeline";
import { DependenciesLayer } from "./DependenciesLayer";
import { DependencyEditor } from "./DependencyEditor";
import type { Lien } from "../../lib/gantt/types";
import { bornesDesTaches, type Zoom } from "../../lib/gantt/timeScale";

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
  const [selection, setSelection] = useState<string | null>(null);
  const [lignesVisibles, setLignesVisibles] = useState<LigneVisible[]>([]);
  const [zoom, setZoom] = useState<Zoom>("semaine");
  const [liens, setLiens] = useState<Lien[]>([]);
  const [editionLien, setEditionLien] = useState<{ lien?: Lien; defaut?: { predecesseur?: string; successeur?: string } } | null>(null);
  const [avis, setAvis] = useState("");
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
    setSelection(null);
    setLignesVisibles([]);
    setLiens([]);
    setEditionLien(null);
    setAvis("");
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
        setLiens(nouvelEtat.instantane.liens);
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
  const responsables = useMemo(
    () =>
      Object.fromEntries(
        (etat?.instantane.ressources ?? []).map((ressource) => [ressource.cle, ressource.nom]),
      ),
    [etat],
  );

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

  const bornes = useMemo(
    () => bornesDesTaches(lignesVisibles.map((ligne) => ({ debut: ligne.debut, fin: ligne.fin }))),
    [lignesVisibles],
  );
  const joursChomes = useMemo(
    () => new Set(etat?.instantane.calendrier.feries ?? []),
    [etat],
  );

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
        <TaskTreeTable
          taches={taches}
          projection={etat.projection.taches}
          responsables={responsables}
          selection={selection}
          onSelection={setSelection}
          lectureSeule={lectureSeule}
          onLignesChange={setLignesVisibles}
        />
      )}

      {etat && bornes && lignesVisibles.length > 0 && (
        <Timeline
          lignes={lignesVisibles}
          debut={bornes.debut}
          fin={bornes.fin}
          zoom={zoom}
          joursChomes={joursChomes}
          selection={selection}
          onSelection={setSelection}
          onZoom={setZoom}
        />
      )}

      {etat && avis && (
        <p className="gantt-avis" role="status">
          {avis}
        </p>
      )}

      {etat && !lectureSeule && taches.length > 0 && (
        <div className="gantt-actions">
          <button type="button" className="button secondary sm" onClick={() => setEditionLien({})}>
            Relier deux tâches
          </button>
        </div>
      )}

      {editionLien && (
        <DependencyEditor
          taches={taches.map((tache) => ({ cle: tache.cle, nom: tache.nom }))}
          liens={liens}
          lien={editionLien.lien ?? null}
          defaut={editionLien.defaut}
          onValider={(candidat) => {
            setLiens((precedent) => [
              ...precedent.filter(
                (lien) => lien.predecesseur !== candidat.predecesseur || lien.successeur !== candidat.successeur,
              ),
              candidat,
            ]);
            setEditionLien(null);
            setAvis("Lien ajouté au brouillon. Il sera enregistré avec le planning.");
          }}
          onSupprimer={(cible) => {
            setLiens((precedent) =>
              precedent.filter(
                (lien) => lien.predecesseur !== cible.predecesseur || lien.successeur !== cible.successeur,
              ),
            );
            setEditionLien(null);
            setAvis("Lien retiré du brouillon.");
          }}
          onFermer={() => setEditionLien(null)}
        />
      )}

      {etat && bornes && lignesVisibles.length > 0 && (
        <Timeline
          lignes={lignesVisibles}
          debut={bornes.debut}
          fin={bornes.fin}
          zoom={zoom}
          joursChomes={joursChomes}
          selection={selection}
          onSelection={setSelection}
          onZoom={setZoom}
          calque={(echelle, lignes) => (
            <DependenciesLayer
              echelle={echelle}
              lignes={lignes}
              liens={liens}
              selection={selection}
              onSelection={setSelection}
            />
          )}
        />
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
