/**
 * Superposition d'une baseline et écart courant (GAN-F07).
 *
 * L'écran choisit une baseline, montre le delta jour par jour et ligne par ligne,
 * et signale une baseline incomplète au lieu d'inventer un écart. La baseline
 * n'est jamais modifiée : seule la trace d'usage est tenue à part.
 */
import { useMemo, useState } from "react";
import type { TacheProjetee } from "../../lib/gantt/types";
import { comparerBaseline, libelleEcart, type BaselineVue } from "../../lib/gantt/baseline";

type Props = {
  baselines: BaselineVue[];
  taches: TacheProjetee[];
  onOuvrirTache?: (cle: string) => void;
  /** Fige la projection courante comme référence locale. */
  onFiger?: () => void;
  /** Référence affichée, tenue par le parent quand il la mémorise. */
  choisie?: string;
  onChoisir?: (cle: string) => void;
  onFermer: () => void;
};

const dateFr = (jour: string | null) => (jour ? jour.split("-").reverse().join("/") : "—");

const MARQUES: Record<string, string> = {
  inchangee: "inchangée",
  deplacee: "déplacée",
  ajoutee: "ajoutée",
  retiree: "retirée",
  incomplete: "incomplète",
};

export function BaselineOverlay({
  baselines,
  taches,
  onOuvrirTache,
  onFiger,
  choisie,
  onChoisir,
  onFermer,
}: Props) {
  const [locale, setLocale] = useState(baselines[0]?.cle ?? "");
  const [consultations, setConsultations] = useState<Record<string, number>>({});

  // La référence retenue vient du parent s'il la mémorise ; sinon l'écran la garde.
  const selection =
    choisie && baselines.some((valeur) => valeur.cle === choisie) ? choisie : locale;
  const baseline = baselines.find((valeur) => valeur.cle === selection) ?? null;
  const comparaison = useMemo(
    () => (baseline ? comparerBaseline(baseline, taches) : null),
    [baseline, taches],
  );

  function ouvrir(cle: string) {
    setLocale(cle);
    onChoisir?.(cle);
    setConsultations((precedent) => ({ ...precedent, [cle]: (precedent[cle] ?? 0) + 1 }));
  }

  return (
    <section className="gantt-baseline" aria-label="Versions de référence">
      <h4>Version de référence</h4>
      <p className="gantt-baseline-aide">
        Une baseline garde les dates du jour où elle a été figée. L'écart se lit en jours : un
        signe positif signifie un retard par rapport à la référence.
      </p>

      {baselines.length === 0 ? (
        <p className="gantt-baseline-vide">
          Aucune version de référence sur ce planning. Une référence figée ici reste dans ce
          navigateur : le serveur ne conserve pas encore les baselines.
        </p>
      ) : (
        <label>
          Référence à comparer
          <select value={selection} onChange={(event) => ouvrir(event.target.value)}>
            {baselines.map((valeur) => (
              <option key={valeur.cle} value={valeur.cle}>
                {valeur.nom}
                {valeur.date ? ` · ${dateFr(valeur.date)}` : ""}
              </option>
            ))}
          </select>
        </label>
      )}

      {comparaison && (
        <>
          <p className="gantt-baseline-resume" role="status">
            {comparaison.nom} : {comparaison.deplacees} déplacée(s), {comparaison.ajoutees}{" "}
            ajoutée(s), {comparaison.retirees} retirée(s), {comparaison.inchangees} inchangée(s).
            {consultations[comparaison.cle] ? ` Consultée ${consultations[comparaison.cle]} fois.` : ""}
          </p>

          <table className="gantt-baseline-table">
            <caption>Écart par tâche, référence et planning courant</caption>
            <thead>
              <tr>
                <th scope="col">Tâche</th>
                <th scope="col">État</th>
                <th scope="col">Début référence</th>
                <th scope="col">Début courant</th>
                <th scope="col">Écart début</th>
                <th scope="col">Écart fin</th>
              </tr>
            </thead>
            <tbody>
              {comparaison.lignes.map((ligne) => (
                <tr key={ligne.cle} className={`gantt-baseline-ligne gantt-baseline-${ligne.statut}`}>
                  <th scope="row">
                    {onOuvrirTache && ligne.debutCourant ? (
                      <button type="button" className="button secondary sm" onClick={() => onOuvrirTache(ligne.cle)}>
                        {ligne.nom}
                      </button>
                    ) : (
                      ligne.nom
                    )}
                  </th>
                  <td>{MARQUES[ligne.statut]}</td>
                  <td>{dateFr(ligne.debutBaseline)}</td>
                  <td>{dateFr(ligne.debutCourant)}</td>
                  <td>{ligne.statut === "incomplete" ? ligne.motif : libelleEcart(ligne.ecartDebut)}</td>
                  <td>{ligne.statut === "incomplete" ? "—" : libelleEcart(ligne.ecartFin)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {comparaison.avertissements.length > 0 && (
            <ul className="gantt-baseline-avertissements">
              {comparaison.avertissements.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}
        </>
      )}

      <div className="gantt-baseline-actions">
        {onFiger && (
          <button type="button" className="button secondary sm" onClick={onFiger}>
            Figer la référence actuelle
          </button>
        )}
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
