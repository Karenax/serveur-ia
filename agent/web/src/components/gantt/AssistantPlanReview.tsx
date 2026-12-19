/**
 * Revue d'une proposition de l'assistant (GAN-H05).
 *
 * Une réponse de l'assistant ne s'applique pas depuis le chat : elle ouvre cet
 * aperçu, qui montre d'abord les conséquences sur les dates et les preuves,
 * puis la péremption. L'empreinte et la révision restent disponibles, mais
 * repliées : elles servent au diagnostic et ne doivent pas masquer la décision.
 * L'acceptation passe par le reçu de `assistant_proposals.py`, et la révision
 * visible après confirmation est celle du service — jamais celle annoncée par
 * le texte.
 */
export type LigneProposee = {
  cle: string;
  nom: string;
  avant: string | null;
  apres: string | null;
  raison: string;
};

export type PropositionAssistant = {
  recu: string;
  intention: string;
  revision: number;
  empreinte: string;
  operations: number;
  lignes: LigneProposee[];
  preuves?: { cle: string; titre: string; date: string | null; nature: "explicite" | "inferree" }[];
};

export type EtatRevue = "a_revoir" | "appliquee" | "refusee" | "perimee";

export const ETATS: Record<EtatRevue, string> = {
  a_revoir: "Proposition à revoir",
  appliquee: "Proposition appliquée",
  refusee: "Proposition refusée",
  perimee: "Proposition périmée",
};

export const MOTIFS: Record<EtatRevue, string> = {
  a_revoir: "Vérifiez les dates et les raisons avant d'accepter.",
  appliquee: "Le planning a été mis à jour : la révision affichée est celle du service.",
  refusee: "Rien n'a été appliqué. Le refus est conservé avec son motif.",
  perimee: "Le planning a changé depuis l'aperçu : demandez une nouvelle proposition.",
};

type Props = {
  proposition: PropositionAssistant | null;
  etat?: EtatRevue;
  revisionVisible: number;
  canApply?: boolean;
  onAccepter: () => void;
  onRefuser: (motif: string) => void;
  onOuvrirTache: (cle: string) => void;
  onReprendre?: () => void;
  onFermer: () => void;
};

export function peutAppliquer(etat: EtatRevue, proposition: PropositionAssistant | null,
                              canApply: boolean): boolean {
  return Boolean(proposition) && canApply && etat === "a_revoir";
}

export function AssistantPlanReview({
  proposition,
  etat = "a_revoir",
  revisionVisible,
  canApply = true,
  onAccepter,
  onRefuser,
  onOuvrirTache,
  onReprendre,
  onFermer,
}: Props) {
  const appliquable = peutAppliquer(etat, proposition, canApply);

  if (!proposition) {
    return (
      <section className="gantt-assistant" aria-label="Proposition de l'assistant">
        <h4>Proposition de l'assistant</h4>
        <p className="gantt-assistant-vide">
          Aucune proposition ouverte : demandez un aperçu depuis la conversation du projet.
        </p>
        <div className="gantt-assistant-actions">
          <button type="button" className="button secondary sm" onClick={onFermer}>
            Fermer
          </button>
        </div>
      </section>
    );
  }

  const preuves = proposition.preuves ?? [];

  return (
    <section className="gantt-assistant" aria-label="Proposition de l'assistant">
      <h4>Proposition de l'assistant</h4>
      <p className="gantt-assistant-intention">{proposition.intention}</p>

      <p
        className={etat === "perimee" || etat === "refusee" ? "gantt-assistant-refus" : "gantt-assistant-avis"}
        role={etat === "perimee" || etat === "refusee" ? "alert" : "status"}
      >
        {`${ETATS[etat]} — ${MOTIFS[etat]}`}
      </p>

      {etat === "perimee" && onReprendre && (
        <button type="button" className="button secondary sm" onClick={onReprendre}>
          Demander une nouvelle proposition
        </button>
      )}

      <h5 className="gantt-assistant-sous-titre">Conséquences sur les dates</h5>
      {proposition.lignes.length === 0 ? (
        <p className="gantt-assistant-vide">Aucune date ne change dans cette proposition.</p>
      ) : (
        <table className="gantt-assistant-table">
          <caption>Lignes et dates affectées</caption>
          <thead>
            <tr>
              <th scope="col">Tâche</th>
              <th scope="col">Avant</th>
              <th scope="col">Après</th>
              <th scope="col">Raison</th>
              <th scope="col">Accès</th>
            </tr>
          </thead>
          <tbody>
            {proposition.lignes.map((ligne) => (
              <tr key={ligne.cle}>
                <td>{ligne.nom}</td>
                <td>{ligne.avant ?? "—"}</td>
                <td>{ligne.apres ?? "—"}</td>
                <td>{ligne.raison}</td>
                <td>
                  <button type="button" className="lien-bouton" onClick={() => onOuvrirTache(ligne.cle)}>
                    Ouvrir
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {preuves.length > 0 && (
        <>
          <h5 className="gantt-assistant-sous-titre">Preuves</h5>
          <ul className="gantt-assistant-preuves">
            {preuves.map((preuve) => (
              <li key={preuve.cle}>
                {`${preuve.titre} · ${preuve.date ?? "sans date"} · ${
                  preuve.nature === "explicite" ? "date citée" : "date déduite, à confirmer"
                }`}
              </li>
            ))}
          </ul>
        </>
      )}

      {!canApply && (
        <p className="gantt-assistant-refus" role="alert">
          Le droit d'écriture manque sur ce projet : la proposition ne peut pas être appliquée.
        </p>
      )}

      <details className="gantt-assistant-technique">
        <summary>Empreinte et révision</summary>
        <p className="gantt-assistant-detail">
          {`${proposition.operations} opération(s) · révision ${proposition.revision} · empreinte ${proposition.empreinte.slice(0, 12)}`}
        </p>
        <p className="gantt-assistant-detail">{`Révision affichée : ${revisionVisible}`}</p>
      </details>

      <div className="gantt-assistant-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!appliquable}
          onClick={onAccepter}
        >
          Accepter et appliquer
        </button>
        <button
          type="button"
          className="button secondary sm"
          disabled={etat === "appliquee"}
          onClick={() => onRefuser("refus de l'opérateur")}
        >
          Refuser
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
