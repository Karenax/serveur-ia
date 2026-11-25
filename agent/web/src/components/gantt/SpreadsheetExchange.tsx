/**
 * Échange tableur Excel (GAN-G02).
 *
 * L'écran distingue un vrai classeur d'un CSV renommé : mettre un `.csv` en
 * `.xlsx` ne produit pas un classeur, et le dire évite un import silencieux. Il
 * montre les colonnes exportées et les limites de compatibilité retenues côté
 * serveur (feuilles, lignes, caractères par cellule).
 */
import { useMemo, useState } from "react";
import type { Tache } from "../../lib/gantt/types";

type Props = {
  taches: Tache[];
  canEdit?: boolean;
  onPreparer: (lignes: Record<string, string>[], message: string) => void;
  onFermer: () => void;
};

const COLONNES = ["cle", "nom", "type", "debut", "duree", "avancement", "responsable"] as const;
const LIMITES = [
  "32 feuilles au plus",
  "100 000 lignes au plus",
  "32 767 caractères par cellule",
  "un CSV renommé en .xlsx est refusé",
];

export function SpreadsheetExchange({ taches, canEdit = true, onPreparer, onFermer }: Props) {
  const [feuille, setFeuille] = useState("Planning");

  const lignes = useMemo(
    () =>
      taches.map((tache) => ({
        cle: tache.cle,
        nom: tache.nom,
        type: tache.type,
        debut: tache.debut ?? "",
        duree: String(tache.duree),
        avancement: String(tache.avancement),
        responsable: tache.responsable ?? "",
      })),
    [taches],
  );

  return (
    <section className="gantt-tableur" aria-label="Échange tableur">
      <h4>Échange tableur Excel</h4>
      <p className="gantt-tableur-aide">
        Un classeur Excel est un fichier réel, pas un CSV avec une autre extension. Le serveur
        reconnaît la structure du classeur et refuse un CSV renommé.
      </p>

      <label>
        Nom de la feuille
        <input
          value={feuille}
          maxLength={31}
          disabled={!canEdit}
          onChange={(event) => setFeuille(event.target.value)}
        />
      </label>

      <p className="gantt-tableur-detail">
        Colonnes exportées : {COLONNES.join(", ")}. {taches.length} ligne(s) prête(s).
      </p>

      <ul className="gantt-tableur-limites">
        {LIMITES.map((limite) => (
          <li key={limite}>{limite}</li>
        ))}
      </ul>

      {taches.length === 0 && (
        <p className="gantt-tableur-vide">
          Aucune tâche à exporter : le classeur n'aurait qu'un en-tête.
        </p>
      )}

      <div className="gantt-tableur-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canEdit || taches.length === 0 || !feuille.trim()}
          onClick={() =>
            onPreparer(
              lignes,
              `Classeur « ${feuille.trim()} » préparé avec ${lignes.length} ligne(s) : les conversions et refus sont annoncés avant enregistrement.`,
            )
          }
        >
          Préparer le classeur
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
