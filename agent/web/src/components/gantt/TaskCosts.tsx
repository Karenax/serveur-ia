/**
 * Coûts d'une tâche et du projet (GAN-F04).
 *
 * Le composant montre le coût calculé, le coût saisi et le montant retenu avec
 * sa règle d'origine, puis le total du projet. Sans la faculté des coûts, les
 * montants ne sont pas affichés du tout : ni zéro, ni « non disponible » avec
 * une valeur derrière. Les montants saisis par l'ERP restent prioritaires : un
 * coût manuel remplace toujours le calculé, et le tableau le dit ligne à ligne.
 */
import { useMemo } from "react";
import type {
  Affectation,
  Calendrier,
  Ressource,
  Tache,
  TacheProjetee,
} from "../../lib/gantt/types";
import { HEURES_PAR_JOUR, calculerCouts } from "../../lib/gantt/taskCosts";

type Props = {
  taches: Tache[];
  projection: TacheProjetee[];
  affectations: Affectation[];
  ressources: Ressource[];
  calendrier: Calendrier;
  devise: string;
  canViewCosts: boolean;
};

const LIBELLES: Record<string, string> = {
  saisi: "montant saisi",
  calcule: "calculé",
  somme: "somme des enfants",
  "sans-travail": "sans travail facturé",
};

const montant = (valeur: number, devise: string) => {
  const texte = valeur
    .toFixed(2)
    .replace(".", ",")
    .replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return `${texte} ${devise}`;
};

export function TaskCosts({
  taches,
  projection,
  affectations,
  ressources,
  calendrier,
  devise,
  canViewCosts,
}: Props) {
  const couts = useMemo(
    () => calculerCouts({ taches, projection, affectations, ressources, calendrier, devise }),
    [taches, projection, affectations, ressources, calendrier, devise],
  );

  return (
    <section className="gantt-couts" aria-label="Coûts du planning">
      <h4>Coûts</h4>

      {!canViewCosts ? (
        <p className="gantt-couts-masque">
          Les montants ne sont pas affichés pour votre compte. Demandez la faculté des coûts à
          l'administrateur du projet.
        </p>
      ) : (
        <>
          <p className="gantt-couts-aide">
            Coût calculé : quotité × jours ouvrés × {HEURES_PAR_JOUR} heures × taux horaire. Un
            montant saisi, venu de l'ERP ou de la fiche, remplace le calculé pour sa tâche.
          </p>

          <p className="gantt-couts-total">
            Total du projet <strong>{montant(couts.total, couts.devise)}</strong>
            <span className="gantt-couts-detail">
              dont calculé {montant(couts.totalCalcule, couts.devise)} et saisi{" "}
              {montant(couts.totalSaisi, couts.devise)}
            </span>
          </p>

          {taches.length === 0 ? (
            <p className="gantt-couts-vide">Aucune tâche : aucun coût à présenter.</p>
          ) : (
            <table className="gantt-couts-table">
              <caption>Coût par tâche, montant retenu et règle d'origine</caption>
              <thead>
                <tr>
                  <th scope="col">Tâche</th>
                  <th scope="col">Jours ouvrés</th>
                  <th scope="col">Calculé</th>
                  <th scope="col">Saisi</th>
                  <th scope="col">Retenu</th>
                  <th scope="col">Origine</th>
                </tr>
              </thead>
              <tbody>
                {couts.lignes.map((ligne) => (
                  <tr key={ligne.cle}>
                    <th scope="row">{ligne.nom}</th>
                    <td>{ligne.jours}</td>
                    <td>{montant(ligne.calcule, couts.devise)}</td>
                    <td>{ligne.manuel === null ? "—" : montant(ligne.manuel, couts.devise)}</td>
                    <td>{montant(ligne.retenu, couts.devise)}</td>
                    <td>{LIBELLES[ligne.origine]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {couts.avertissements.length > 0 && (
            <ul className="gantt-couts-avertissements">
              {couts.avertissements.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
