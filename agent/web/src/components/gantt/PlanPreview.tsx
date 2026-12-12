/**
 * Aperçu commun des modifications de planning (GAN-E08).
 *
 * Il montre ce que le serveur a simulé — dates avant et après, raisons — et ne
 * décide rien : Appliquer écrit le lot entier, Annuler le jette, Actualiser
 * relance la simulation sans perdre le geste. Une alerte bloquante désactive
 * Appliquer au lieu de laisser l'utilisateur découvrir le refus après coup.
 */
import { useEffect, useRef } from "react";
import { libelleType } from "./DependenciesLayer";
import type { Lien, Operation, Projection, ReponseSimulation } from "../../lib/gantt/types";

const formatDate = (valeur: string | null | undefined) =>
  valeur && /^\d{4}-\d{2}-\d{2}$/.test(valeur) ? valeur.split("-").reverse().join("/") : valeur ?? "—";

const pluriel = (nombre: number, singulier: string, plurielMot: string) =>
  `${nombre} ${nombre === 1 ? singulier : plurielMot}`;

type Props = {
  simulation: ReponseSimulation | null;
  chargement?: boolean;
  erreur?: string | null;
  conflit?: boolean;
  onAppliquer: () => void;
  onAnnuler: () => void;
  onActualiser?: () => void;
  taches?: { cle: string; nom: string }[];
  focusRetour?: HTMLElement | null;
  /** Aperçu calculé sur une révision antérieure à l'état courant : non appliquable. */
  perime?: boolean;
  /** Fin de projet constatée avant le geste, pour comparer la livraison avant/après. */
  finProjetAvant?: string | null;
  projectionAvant?: Projection["taches"];
  compact?: boolean;
  operations?: Operation[];
  liensAvant?: Lien[];
  onDetailsLien?: () => void;
  onModifier?: () => void;
};

export function PlanPreview({
  simulation,
  chargement = false,
  erreur = null,
  conflit = false,
  onAppliquer,
  onAnnuler,
  onActualiser,
  taches = [],
  focusRetour = null,
  perime = false,
  finProjetAvant,
  projectionAvant,
  compact = false,
  operations = [],
  liensAvant = [],
  onDetailsLien,
  onModifier,
}: Props) {
  const titre = useRef<HTMLHeadingElement | null>(null);

  useEffect(() => {
    titre.current?.focus({ preventScroll: true });
  }, [simulation]);

  const fermer = () => {
    if (simulation && chargement) return;
    onAnnuler();
    focusRetour?.focus({ preventScroll: true });
  };

  const avantParCle = new Map(projectionAvant?.map((tache) => [tache.cle, tache]));
  const apresParCle = new Map(simulation?.projection.taches.map((tache) => [tache.cle, tache]));
  const noms = new Map(taches.map((tache) => [tache.cle, tache.nom]));
  apresParCle.forEach(({ cle, nom }) => noms.set(cle, nom));
  const nomDe = (cle: string) => noms.get(cle) ?? "Élément du planning";
  const texteMetier = (texte: string) => {
    return texte.replace(/[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}/gi, nomDe).replace(/^opération \d+ \(lien\)\s*:\s*/i, "");
  };
  const operationsLien = operations.filter(op => op.type === "lien");
  const retrait = operationsLien.find(op => op.valeurs.action === "supprimer");
  const ajout = operationsLien.find(op => op.valeurs.action === "creer");
  const lien = ajout ? ajout.valeurs as Lien : retrait && (liensAvant.find(valeur =>
    valeur.predecesseur === retrait.valeurs.predecesseur && valeur.successeur === retrait.valeurs.successeur) ?? retrait.valeurs as Lien);
  const resumeLien = lien ? `${ajout ? retrait ? "Modifier" : "Relier" : "Retirer"} ${nomDe(lien.predecesseur)} → ${nomDe(lien.successeur)}` : null;
  const sansDate = simulation?.projection.taches.filter(tache => tache.jalon && !tache.debut).length ?? 0;
  const sourceSansDate = simulation && ajout && lien && !apresParCle.get(lien.predecesseur)?.debut ? nomDe(lien.predecesseur) : null;
  const changements = (simulation?.diff.changements ?? []).map((changement) => {
    if (!projectionAvant || (changement.champ !== "fin" && changement.champ !== "debut")) return changement;
    const champ = changement.champ === "fin" ? "fin_affichee" : "debut";
    return {
      ...changement,
      avant: avantParCle.get(changement.tache)?.[champ] ?? null,
      apres: apresParCle.get(changement.tache)?.[champ] ?? null,
    };
  }).filter(({ champ, avant, apres, tache }, _, toutes) => {
    if (!["debut", "fin"].includes(champ)) return champ !== "lien" || !resumeLien;
    if (avant === apres) return false;
    return champ !== "fin" || !apresParCle.get(tache)?.jalon || !toutes.some(valeur =>
      valeur.tache === tache && valeur.champ === "debut" && valeur.avant === avant && valeur.apres === apres);
  });
  const deplacement = changements.find(valeur => valeur.champ === "debut" && apresParCle.get(valeur.tache)?.jalon);
  const datesModifiees = changements.filter(({ champ }) => champ === "debut" || champ === "fin").length;
  const autresChamps = changements.length - datesModifiees;
  const bloquantes = (simulation?.alertes ?? []).filter((alerte) => alerte.gravite === "bloquant");
  const creations = simulation?.diff.ajoutees.length ?? 0;
  const retraits = simulation?.diff.retirees.length ?? 0;
  // Livraison : fin de projet avant le geste contre fin simulée après.
  const finApres = simulation
    ? (simulation.projection.taches
        .map((tache) => tache.fin_affichee)
        .filter((valeur): valeur is string => !!valeur)
        .sort()
        .slice(-1)[0] ?? null)
    : null;
  const livraisonChangee = !!simulation && finProjetAvant !== undefined && (finProjetAvant ?? null) !== finApres;
  const peutAppliquer = !!simulation && !chargement && !perime && !conflit && !bloquantes.length;

  return (
    <section
      className={`gantt-apercu${compact ? " gantt-apercu--compact" : ""}`}
      aria-label="Aperçu du planning"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          fermer();
        }
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && peutAppliquer) {
          event.preventDefault();
          onAppliquer();
        }
      }}
    >
      <h4 ref={titre} tabIndex={-1}>
        Aperçu du planning
      </h4>

      {chargement && <p role="status">Calcul de l'aperçu…</p>}
      {erreur && (
        <p className="gantt-apercu-erreur" role="alert">
          {texteMetier(erreur)}
        </p>
      )}

      {conflit && (
        <div className="gantt-apercu-conflit" role="alert">
          <p>Le planning a changé depuis l'ouverture. Votre geste est conservé.</p>
          {onActualiser && (
            <button type="button" className="button secondary sm" onClick={onActualiser}>
              Actualiser l'aperçu
            </button>
          )}
        </div>
      )}

      {perime && !conflit && (
        <p className="gantt-apercu-erreur" role="alert">
          Cet aperçu date d'une révision antérieure : actualisez-le avant d'appliquer.
        </p>
      )}

      {simulation && (
        <>
          <p className="gantt-apercu-resume">
            {resumeLien && <strong>{resumeLien}{ajout && lien ? ` · ${libelleType(lien.type)} · ${lien.decalage > 0 ? "+" : ""}${lien.decalage} j ouvrés · ${lien.fermete}` : ""} · </strong>}
            {sourceSansDate && `${sourceSansDate} reste à dater. `}
            {resumeLien && deplacement && `${nomDe(deplacement.tache)} ${formatDate(deplacement.avant)} → ${formatDate(deplacement.apres)}. `}
            {[
              datesModifiees ? pluriel(datesModifiees, "date modifiée", "dates modifiées") : "",
              autresChamps ? pluriel(autresChamps, "autre champ modifié", "autres champs modifiés") : "",
              creations ? pluriel(creations, "tâche créée", "tâches créées") : "",
              retraits ? pluriel(retraits, "tâche retirée", "tâches retirées") : "",
            ]
              .filter(Boolean)
              .join(" · ") || "Aucun changement de date."}
            {resumeLien && sansDate > 0 && ` · ${pluriel(sansDate, "jalon à dater", "jalons à dater")}`}
            {simulation.diff.tronque ? " Liste tronquée." : ""}
          </p>

          {livraisonChangee && (
            <p className="gantt-apercu-resume" data-testid="livraison">
              {resumeLien || sansDate ? "Fin calculée" : "Livraison du projet"} {formatDate(finProjetAvant ?? null)} → {formatDate(finApres)}
            </p>
          )}

          {changements.length > 0 && (
            <details className="gantt-apercu-details" open={!compact || undefined}>
              <summary>Détail des changements</summary>
              <div className="planning-table-scroll">
                <table className="data-table compact gantt-apercu-table">
                  <caption className="sr-only">Changements simulés</caption>
                  <thead>
                    <tr>
                      <th scope="col">Tâche</th>
                      <th scope="col">Champ</th>
                      <th scope="col">Avant</th>
                      <th scope="col">Après</th>
                      <th scope="col">Raison</th>
                    </tr>
                  </thead>
                  <tbody>
                    {changements.map((changement, index) => (
                      <tr key={`${changement.tache}-${changement.champ}-${index}`}>
                        <th scope="row">{nomDe(changement.tache)}</th>
                        <td>{changement.champ === "debut" ? "Début" : changement.champ === "fin" ? "Fin" : changement.champ}</td>
                        <td>{formatDate(changement.avant)}</td>
                        <td>{formatDate(changement.apres)}</td>
                        <td>{texteMetier(changement.message)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}

          {bloquantes.length > 0 && (
            <ul className="gantt-apercu-alertes" role="alert">
              {bloquantes.map((alerte) => (
                <li key={`${alerte.code}-${alerte.chemin}`}>{texteMetier(alerte.message)}</li>
              ))}
            </ul>
          )}
        </>
      )}

      <div className="gantt-apercu-actions">
        {!chargement && onDetailsLien && <button type="button" className="button secondary sm" onClick={onDetailsLien}>Détails du lien</button>}
        {!chargement && onModifier && <button type="button" className="button secondary sm" onClick={onModifier}>Modifier la saisie</button>}
        <button
          type="button"
          className="button primary sm"
          // Une erreur d'application n'empêche pas le rejeu à l'identique
          // (même request_id) quand la réponse a été perdue.
          disabled={!peutAppliquer}
          onClick={onAppliquer}
        >
          Appliquer
        </button>
        <button type="button" className="button secondary sm" onClick={fermer} disabled={!!simulation && chargement}>
          Annuler
        </button>
      </div>
    </section>
  );
}
