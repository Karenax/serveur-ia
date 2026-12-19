/**
 * Diagramme de charge des ressources (GAN-F03).
 *
 * Le composant montre la charge par ressource ou par rôle, la capacité et le
 * dépassement, période par période, et fournit à côté la même information en
 * table : un lecteur qui ne voit pas les barres garde les chiffres. La période
 * ouverte nomme les tâches qui composent le total, pour qu'un 150 % ne reste
 * jamais un nombre anonyme.
 */
import { useMemo, useState } from "react";
import type { Absence, Affectation, Calendrier, Ressource, TacheProjetee } from "../../lib/gantt/types";
import {
  calculerCharge,
  joursDeLaTache,
  type Granularite,
  type PeriodeCharge,
  type Regroupement,
} from "../../lib/gantt/resourceLoad";
import { joursEntre, positionDate, type Echelle } from "../../lib/gantt/timeScale";

type Props = {
  taches: TacheProjetee[];
  affectations: Affectation[];
  ressources: Ressource[];
  absences?: Absence[];
  calendrier: Calendrier;
  onOuvrirTache?: (cle: string) => void;
  /** Révèle les tâches contributrices dans le diagramme, sans ouvrir chaque fiche. */
  onVoirDiagramme?: (cles: string[]) => void;
  /** Échelle du planning : la charge est alors aussi tracée sur la même abscisse. */
  echelle?: Echelle;
};

const nombre = (valeur: number) => {
  const arrondi = Math.round(valeur * 100) / 100;
  return Number.isInteger(arrondi)
    ? String(arrondi)
    : arrondi.toFixed(2).replace(/0$/, "").replace(".", ",");
};

const dateFr = (jour: string) => jour.split("-").reverse().join("/");

const libellePeriode = (periode: PeriodeCharge, granularite: Granularite) =>
  granularite === "jour"
    ? dateFr(periode.debut)
    : `semaine du ${dateFr(periode.debut)} au ${dateFr(periode.fin)}`;

const pourcentage = (periode: PeriodeCharge) => {
  if (periode.capacite <= 0) return "hors capacité";
  return `${Math.round((periode.charge / periode.capacite) * 100)} %`;
};

export function ResourceTimeline({
  taches,
  affectations,
  ressources,
  absences = [],
  calendrier,
  onOuvrirTache,
  onVoirDiagramme,
  echelle,
}: Props) {
  const [granularite, setGranularite] = useState<Granularite>("semaine");
  const [regroupement, setRegroupement] = useState<Regroupement>("ressource");
  const [ouverte, setOuverte] = useState<{ groupe: string; periode: string } | null>(null);

  const groupes = useMemo(
    () =>
      calculerCharge({
        taches,
        affectations,
        ressources,
        absences,
        calendrier,
        granularite,
        regroupement,
      }),
    [taches, affectations, ressources, absences, calendrier, granularite, regroupement],
  );

  const noms = useMemo(
    () => new Map(taches.map((tache) => [tache.cle, tache.nom])),
    [taches],
  );

  const periodeChoisie = useMemo(() => {
    if (!ouverte) return null;
    const groupe = groupes.find((valeur) => valeur.cle === ouverte.groupe);
    const periode = groupe?.periodes.find((valeur) => valeur.cle === ouverte.periode);
    return groupe && periode ? { groupe, periode } : null;
  }, [ouverte, groupes]);

  /**
   * Charge apportée par chaque tâche sur la période ouverte. Le calcul reprend
   * la part d'affectation de `calculerCharge`, bornée aux jours ouvrés de la
   * période : la contribution affichée n'est donc jamais un total inventé.
   */
  const contributions = useMemo(() => {
    const resultat = new Map<string, number>();
    if (!periodeChoisie) return resultat;
    const { groupe, periode } = periodeChoisie;
    const parRessource = new Map(ressources.map((ressource) => [ressource.cle, ressource]));
    const tachesParCle = new Map(taches.map((tache) => [tache.cle, tache]));
    for (const cle of periode.taches) {
      const tache = tachesParCle.get(cle);
      if (!tache) {
        resultat.set(cle, 0);
        continue;
      }
      const jours = joursDeLaTache(tache, calendrier).filter(
        (jour) => jour >= periode.debut && jour <= periode.fin,
      );
      let charge = 0;
      for (const affectation of affectations) {
        if (affectation.tache !== cle || affectation.charge <= 0) continue;
        const ressource = parRessource.get(affectation.ressource);
        if (!ressource) continue;
        const libelle = affectation.role || ressource.role || null;
        const cleGroupe = regroupement === "ressource" ? ressource.cle : (libelle ?? "sans-role");
        if (cleGroupe !== groupe.cle) continue;
        charge += (affectation.charge / 100) * jours.length;
      }
      resultat.set(cle, Math.round(charge * 100) / 100);
    }
    return resultat;
  }, [periodeChoisie, taches, affectations, ressources, calendrier, regroupement]);

  const vide = groupes.length === 0;
  const messageVide = !ressources.length
    ? "Aucune ressource dans ce planning : la charge ne peut pas être calculée."
    : !affectations.length
      ? "Aucune personne affectée : la charge est nulle partout."
      : "Aucune charge sur les tâches datées de ce planning.";

  /** Barres d'affectation et absences tracées sur la même échelle que le diagramme. */
  const parRessource = useMemo(() => {
    if (!echelle) return [];
    const tachesParCle = new Map(taches.map((tache) => [tache.cle, tache]));
    return ressources.map((ressource) => {
      const barres = affectations
        .filter((affectation) => affectation.ressource === ressource.cle)
        .map((affectation) => tachesParCle.get(affectation.tache))
        .filter((tache): tache is TacheProjetee => !!tache?.debut && !!tache.fin_affichee)
        .map((tache) => ({
          cle: tache.cle,
          nom: tache.nom,
          debut: tache.debut as string,
          fin: tache.fin_affichee as string,
        }));
      const abs = absences.filter((absence) => absence.ressource === ressource.cle);
      const groupe = groupes.find((valeur) => valeur.cle === ressource.cle);
      return { ressource, barres, abs, surcharge: (groupe?.depassement ?? 0) > 0 };
    });
  }, [echelle, ressources, affectations, taches, absences, groupes]);

  return (
    <section className="gantt-charge" aria-label="Diagramme de charge">
      <h4>Charge des ressources</h4>
      <p className="gantt-charge-aide">
        Une journée-personne est la capacité d'une personne à temps plein sur un jour ouvré. Le
        dépassement est la part de charge au-delà de cette capacité.
      </p>

      {echelle && parRessource.length > 0 && (
        <div className="gantt-charge-echelle">
          <h5>Sur l'échelle du planning</h5>
          <div
            className="gantt-charge-echelle-corps"
            style={{ width: `${echelle.totalJours * echelle.largeurJour}px` }}
          >
            {parRessource.map(({ ressource, barres, abs, surcharge }) => (
              <div
                key={ressource.cle}
                className={[
                  "gantt-charge-echelle-ligne",
                  surcharge ? "is-surcharge" : "",
                ].filter(Boolean).join(" ")}
              >
                <span className="gantt-charge-echelle-nom">{ressource.nom}</span>
                <div className="gantt-charge-echelle-piste">
                  {barres.map((barre) => (
                    <span
                      key={barre.cle}
                      className="gantt-charge-echelle-barre"
                      title={`${barre.nom} · ${dateFr(barre.debut)} → ${dateFr(barre.fin)}`}
                      style={{
                        left: `${positionDate(echelle, barre.debut)}px`,
                        width: `${Math.max(
                          echelle.largeurJour,
                          (joursEntre(barre.debut, barre.fin) + 1) * echelle.largeurJour,
                        )}px`,
                      }}
                    />
                  ))}
                  {abs.map((absence) => (
                    <span
                      key={`${absence.debut}-${absence.fin}`}
                      className="gantt-charge-echelle-absence"
                      title={`Absence du ${dateFr(absence.debut)} au ${dateFr(absence.fin)}`}
                      style={{
                        left: `${positionDate(echelle, absence.debut)}px`,
                        width: `${Math.max(
                          echelle.largeurJour,
                          (joursEntre(absence.debut, absence.fin) + 1) * echelle.largeurJour,
                        )}px`,
                      }}
                    />
                  ))}
                </div>
                {surcharge && <span className="gantt-charge-alerte">surcharge</span>}
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="gantt-charge-reglages">
        <label>
          Regrouper par
          <select
            value={regroupement}
            onChange={(event) => {
              setRegroupement(event.target.value as Regroupement);
              setOuverte(null);
            }}
          >
            <option value="ressource">Ressource</option>
            <option value="role">Rôle</option>
          </select>
        </label>
        <label>
          Granularité
          <select
            value={granularite}
            onChange={(event) => {
              setGranularite(event.target.value as Granularite);
              setOuverte(null);
            }}
          >
            <option value="semaine">Semaine</option>
            <option value="jour">Jour</option>
          </select>
        </label>
      </div>

      {vide ? (
        <p className="gantt-charge-vide">{messageVide}</p>
      ) : (
        <ul className="gantt-charge-groupes">
          {groupes.map((groupe) => (
            <li key={groupe.cle} className="gantt-charge-groupe">
              <p className="gantt-charge-entete">
                <strong>{groupe.nom}</strong>
                {groupe.role && <span className="gantt-charge-role">{groupe.role}</span>}
                <span>
                  {nombre(groupe.charge)} j pour {nombre(groupe.capacite)} j de capacité
                </span>
                {groupe.depassement > 0 && (
                  <span className="gantt-charge-alerte">
                    Surcharge de {nombre(groupe.depassement)} j
                  </span>
                )}
              </p>
              <ol className="gantt-charge-barres">
                {groupe.periodes.map((periode) => {
                  const actif =
                    ouverte?.groupe === groupe.cle && ouverte?.periode === periode.cle;
                  return (
                    <li key={periode.cle}>
                      <button
                        type="button"
                        className={[
                          "gantt-charge-barre",
                          periode.depassement > 0 ? "gantt-charge-barre-surcharge" : "",
                          actif ? "gantt-charge-barre-active" : "",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                        aria-pressed={actif}
                        aria-label={`${libellePeriode(periode, granularite)}, charge ${nombre(
                          periode.charge,
                        )} jour-personne, ${pourcentage(periode)}`}
                        onClick={() => setOuverte({ groupe: groupe.cle, periode: periode.cle })}
                      >
                        <span className="gantt-charge-barre-valeur">{pourcentage(periode)}</span>
                        <span className="gantt-charge-barre-date">{dateFr(periode.debut)}</span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </li>
          ))}
        </ul>
      )}

      {!vide && (
        <table className="gantt-charge-table">
          <caption>Charge par période, mêmes chiffres que les barres</caption>
          <thead>
            <tr>
              <th scope="col">Personne ou rôle</th>
              <th scope="col">Période</th>
              <th scope="col">Charge</th>
              <th scope="col">Capacité</th>
              <th scope="col">Dépassement</th>
              <th scope="col">Tâches</th>
            </tr>
          </thead>
          <tbody>
            {groupes.flatMap((groupe) =>
              groupe.periodes.map((periode) => (
                <tr key={`${groupe.cle}-${periode.cle}`}>
                  <th scope="row">{groupe.nom}</th>
                  <td>{libellePeriode(periode, granularite)}</td>
                  <td>{nombre(periode.charge)} j</td>
                  <td>{nombre(periode.capacite)} j</td>
                  <td>{periode.depassement > 0 ? `${nombre(periode.depassement)} j` : "—"}</td>
                  <td>{periode.taches.length}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      )}

      {periodeChoisie && (
        <div className="gantt-charge-detail" role="status">
          <p>
            {periodeChoisie.groupe.nom}, {libellePeriode(periodeChoisie.periode, granularite)} :
            charge {nombre(periodeChoisie.periode.charge)} jour-personne pour{" "}
            {nombre(periodeChoisie.periode.capacite)} de capacité
            {periodeChoisie.periode.depassement > 0
              ? `, dépassement de ${nombre(periodeChoisie.periode.depassement)} jour-personne.`
              : "."}
          </p>
          <p>
            Tâches qui composent ce total : {periodeChoisie.periode.taches.map((cle) => noms.get(cle) ?? cle).join(", ")}.
          </p>
          <ul className="gantt-charge-contributions">
            {periodeChoisie.periode.taches.map((cle) => {
              const nom = noms.get(cle) ?? cle;
              const charge = contributions.get(cle) ?? 0;
              return (
                <li key={cle}>
                  {onOuvrirTache ? (
                    <button
                      type="button"
                      className="lien-bouton"
                      onClick={() => onOuvrirTache(cle)}
                    >
                      {nom}
                    </button>
                  ) : (
                    <span>{nom}</span>
                  )}
                  {charge > 0 && (
                    <span className="gantt-charge-contribution">
                      {`${nombre(charge)} j-personne`}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
          {onVoirDiagramme && (
            <div className="gantt-charge-actions">
              <button
                type="button"
                className="button secondary sm"
                onClick={() => onVoirDiagramme(periodeChoisie.periode.taches)}
              >
                Voir ces tâches dans le Gantt
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
