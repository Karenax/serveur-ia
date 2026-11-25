/**
 * Échange Microsoft Project (GAN-G03).
 *
 * Le format retenu est MSPDI (`.xml`). Les formats binaires `.mpp` et `.mpx`
 * sont refusés en le disant : les lire demanderait une bibliothèque propriétaire
 * que Kiara n'embarque pas. L'écran annonce les conversions — durées à huit
 * heures par jour — et les champs que MSPDI ne porte pas.
 */
import { useState } from "react";
import type { Tache } from "../../lib/gantt/types";

type Props = {
  taches: Tache[];
  canEdit?: boolean;
  onPreparer: (message: string) => void;
  onFermer: () => void;
};

const CONVERSIONS = [
  "durées converties à huit heures par jour (PT40H0M0S pour cinq jours)",
  "jalons écrits comme jalons, sans durée",
  "liens écrits dans le bloc PredecessorLink",
];

const NON_REPRESENTES = [
  "propriétés personnalisées",
  "versions de référence",
  "indisponibilités et absences",
  "taux par profil",
];

export function MsProjectExchange({ taches, canEdit = true, onPreparer, onFermer }: Props) {
  const [format, setFormat] = useState("mspdi");

  return (
    <section className="gantt-msproject" aria-label="Échange Microsoft Project">
      <h4>Échange Microsoft Project</h4>
      <p className="gantt-msproject-aide">
        MSPDI est le XML publié par Microsoft Project : il est lisible et réexportable. Les
        formats binaires ne sont pas décodés par Kiara, et le refus est explicite.
      </p>

      <label>
        Format
        <select value={format} disabled={!canEdit} onChange={(event) => setFormat(event.target.value)}>
          <option value="mspdi">MSPDI (.xml)</option>
          <option value="mpp">MPP (.mpp)</option>
          <option value="mpx">MPX (.mpx)</option>
        </select>
      </label>

      {format !== "mspdi" ? (
        <p className="gantt-msproject-refus" role="alert">
          Format {format === "mpp" ? "MPP" : "MPX"} binaire non pris en charge : seul MSPDI est lu
          et écrit. Exportez depuis Microsoft Project au format XML, puis importez ce fichier.
        </p>
      ) : (
        <>
          <p className="gantt-msproject-detail">
            {taches.length} tâche(s) à convertir. Conversions annoncées :
          </p>
          <ul className="gantt-msproject-liste">
            {CONVERSIONS.map((valeur) => (
              <li key={valeur}>{valeur}</li>
            ))}
          </ul>
          <p className="gantt-msproject-detail">
            Champs conservés côté Kiara mais absents du fichier :
          </p>
          <ul className="gantt-msproject-liste">
            {NON_REPRESENTES.map((valeur) => (
              <li key={valeur}>{valeur}</li>
            ))}
          </ul>
        </>
      )}

      <div className="gantt-msproject-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!canEdit || format !== "mspdi" || taches.length === 0}
          onClick={() =>
            onPreparer(
              `MSPDI préparé pour ${taches.length} tâche(s) : durées converties à huit heures par jour, liens et jalons écrits.`,
            )
          }
        >
          Préparer le fichier MSPDI
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
