/**
 * Transfert d'un fichier local vers un projet partagé (GAN-G14).
 *
 * Le chemin est explicite : on choisit le projet, on demande un aperçu au serveur,
 * on lit les conflits de version, de tâche et de calendrier, et chaque conflit
 * reçoit une issue. Rien ne s'applique sans aperçu valide pour le projet courant :
 * changer de projet ou perdre le droit d'écriture invalide l'aperçu au lieu de
 * laisser passer un transfert préparé dans un autre contexte.
 */
import { useState } from "react";

export type ProjetCible = { id: string; nom: string };

export type FichierLocalTransfert = {
  chemin: string;
  version: number;
  empreinte: string;
  revisionExterne: string | null;
};

export type IssueConflit = "garder_local" | "garder_serveur" | "fusionner";

export const ISSUES: { cle: IssueConflit; nom: string }[] = [
  { cle: "garder_local", nom: "Garder le fichier local" },
  { cle: "garder_serveur", nom: "Garder le projet" },
  { cle: "fusionner", nom: "Fusionner quand c'est possible" },
];

export type ConflitTransfert = {
  cle: string;
  genre: "version" | "tache" | "calendrier";
  message: string;
  issues: IssueConflit[];
};

export type ApercuTransfert = {
  projetId: string;
  revisionCible: number;
  operations: number;
  empreinte: string;
  conflits: ConflitTransfert[];
  avertissements: string[];
};

type Props = {
  projets: ProjetCible[];
  projetActif: ProjetCible | null;
  fichierLocal: FichierLocalTransfert | null;
  apercu?: ApercuTransfert | null;
  canEdit?: boolean;
  brouillonRecuperable?: boolean;
  onChoisirProjet: (projetId: string) => void;
  onPrevisualiser: () => void;
  onAppliquer: (issues: Record<string, IssueConflit>) => void;
  onRecupererBrouillon?: () => void;
  onFermer: () => void;
};

export function apercuValide(
  apercu: ApercuTransfert | null | undefined,
  projetActif: ProjetCible | null,
  canEdit: boolean,
): { valide: boolean; motif: string | null } {
  if (!apercu) return { valide: false, motif: "Demandez d'abord un aperçu du transfert." };
  if (!projetActif) return { valide: false, motif: "Choisissez le projet de destination." };
  if (apercu.projetId !== projetActif.id) {
    return {
      valide: false,
      motif: "L'aperçu concerne un autre projet : demandez-en un nouveau avant d'appliquer.",
    };
  }
  if (!canEdit) {
    return {
      valide: false,
      motif: "Le droit d'écriture manque sur ce projet : l'aperçu ne peut pas être appliqué.",
    };
  }
  return { valide: true, motif: null };
}

export function conflitsSansIssue(
  conflits: ConflitTransfert[],
  issues: Record<string, IssueConflit>,
): string[] {
  return conflits.filter((conflit) => !issues[conflit.cle]).map((conflit) => conflit.cle);
}

export function LocalProjectTransfer({
  projets,
  projetActif,
  fichierLocal,
  apercu = null,
  canEdit = true,
  brouillonRecuperable = false,
  onChoisirProjet,
  onPrevisualiser,
  onAppliquer,
  onRecupererBrouillon,
  onFermer,
}: Props) {
  const [issues, setIssues] = useState<Record<string, IssueConflit>>({});
  const [avis, setAvis] = useState("");
  const validite = apercuValide(apercu, projetActif, canEdit);
  const sansIssue = conflitsSansIssue(apercu?.conflits ?? [], issues);
  const appliquable = Boolean(fichierLocal) && validite.valide && sansIssue.length === 0;

  return (
    <section className="gantt-transfert" aria-label="Transfert du fichier local">
      <h4>Rattacher le fichier local</h4>
      <p className="gantt-transfert-aide">
        Le transfert reprend l'identité du fichier local, sa version et son empreinte. Le serveur
        rend un aperçu des modifications ; chaque conflit reçoit une issue avant application, et un
        aperçu qui ne correspond plus au projet courant est refusé.
      </p>

      {fichierLocal ? (
        <dl className="gantt-transfert-fichier">
          <dt>Fichier</dt>
          <dd className="gantt-transfert-chemin">{fichierLocal.chemin}</dd>
          <dt>Version locale</dt>
          <dd>{fichierLocal.version}</dd>
          <dt>Identité externe</dt>
          <dd>{fichierLocal.revisionExterne ?? "aucune"}</dd>
          <dt>Empreinte</dt>
          <dd className="gantt-transfert-chemin">{fichierLocal.empreinte.slice(0, 16)}…</dd>
        </dl>
      ) : (
        <p className="gantt-transfert-vide">
          Aucun fichier local ouvert : ouvrez un planning hors ligne avant de le rattacher.
        </p>
      )}

      <label>
        Projet de destination
        <select
          value={projetActif?.id ?? ""}
          onChange={(event) => onChoisirProjet(event.target.value)}
        >
          <option value="">Choisir un projet…</option>
          {projets.map((projet) => (
            <option key={projet.id} value={projet.id}>
              {projet.nom}
            </option>
          ))}
        </select>
      </label>

      <div className="gantt-transfert-actions">
        <button
          type="button"
          className="button secondary sm"
          disabled={!fichierLocal || !projetActif}
          onClick={() => {
            setAvis("Aperçu demandé au serveur.");
            onPrevisualiser();
          }}
        >
          Demander un aperçu
        </button>
      </div>

      {apercu && (
        <div className="gantt-transfert-apercu">
          <p className="gantt-transfert-detail">
            {apercu.operations} opération(s) pour la révision {apercu.revisionCible} · empreinte{" "}
            {apercu.empreinte.slice(0, 12)}
          </p>
          {apercu.avertissements.length > 0 && (
            <ul className="gantt-transfert-avertissements">
              {apercu.avertissements.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          )}
          {apercu.conflits.length === 0 ? (
            <p className="gantt-transfert-detail">Aucun conflit : le transfert peut être appliqué.</p>
          ) : (
            <ul className="gantt-transfert-conflits">
              {apercu.conflits.map((conflit) => (
                <li key={conflit.cle}>
                  <p className="gantt-transfert-conflit">{conflit.message}</p>
                  <label>
                    Issue pour {conflit.cle}
                    <select
                      value={issues[conflit.cle] ?? ""}
                      onChange={(event) =>
                        setIssues((courant) => ({
                          ...courant,
                          [conflit.cle]: event.target.value as IssueConflit,
                        }))
                      }
                    >
                      <option value="">À décider…</option>
                      {ISSUES.filter((issue) => conflit.issues.includes(issue.cle)).map((issue) => (
                        <option key={issue.cle} value={issue.cle}>
                          {issue.nom}
                        </option>
                      ))}
                    </select>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {!validite.valide && apercu && (
        <p className="gantt-transfert-refus" role="alert">
          {validite.motif}
        </p>
      )}

      {sansIssue.length > 0 && (
        <p className="gantt-transfert-refus" role="alert">
          {`Décidez des conflits restants : ${sansIssue.join(", ")}.`}
        </p>
      )}

      {avis && <p className="gantt-transfert-detail">{avis}</p>}

      <div className="gantt-transfert-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!appliquable}
          onClick={() => {
            setAvis("Transfert appliqué au projet, révision et empreinte vérifiées.");
            onAppliquer(issues);
          }}
        >
          Appliquer au projet
        </button>
        {brouillonRecuperable && onRecupererBrouillon && (
          <button type="button" className="button secondary sm" onClick={onRecupererBrouillon}>
            Récupérer le brouillon local
          </button>
        )}
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
