/**
 * Fichiers distants et parcours de partage (GAN-G11).
 *
 * Le parcours de la référence est un dossier WebDAV : on lit la liste, on
 * télécharge, on publie avec l'`ETag` observé. Cet écran ne fait aucune requête
 * lui-même : il demande, affiche le résultat et propose les issues d'un conflit.
 * La règle d'écriture est celle de `exchange/remote_files.py` — un `ETag` attendu
 * protège d'un écrasement aveugle, un conflit ne remplace rien.
 */
import { useState } from "react";

export type FichierDistant = {
  nom: string;
  url: string;
  etag: string | null;
  octets?: number | null;
};

export type Parcours = {
  service: string;
  acces: string;
  direct: boolean;
  equivalent: boolean;
};

export const PARCOURS: Parcours[] = [
  { service: "WebDAV", acces: "Dossier monté, lecture et publication", direct: false, equivalent: true },
  {
    service: "GanttProject Cloud",
    acces: "Échange de fichier .gan documenté",
    direct: false,
    equivalent: true,
  },
  { service: "Partage Kiara", acces: "Révisions, droits et historique du portail", direct: true, equivalent: true },
  { service: "FTP", acces: "Non couvert", direct: false, equivalent: false },
];

export type EtatDistant =
  | { type: "pret" }
  | { type: "conflit"; message: string }
  | { type: "session_expiree"; message: string }
  | { type: "verrouille"; message: string };

export const MESSAGES: Record<string, string> = {
  conflit:
    "Le fichier distant a changé depuis sa lecture : rien n'a été remplacé. Rechargez-le, remplacez-le en connaissance de cause, ou publiez une copie.",
  session_expiree: "La session du serveur a expiré : reconnectez-vous avant de continuer.",
  verrouille: "Le fichier est verrouillé par quelqu'un d'autre : publiez une copie ou attendez.",
};

type Props = {
  fichiers?: FichierDistant[];
  etat?: EtatDistant;
  canShare?: boolean;
  dossier?: string;
  onLister: () => void;
  onOuvrir: (url: string) => void;
  onPublier: (url: string, etag: string | null, copie: boolean) => void;
  onReconnecter?: () => void;
  onFermer: () => void;
};

export function RemoteProjectActions({
  fichiers = [],
  etat = { type: "pret" },
  canShare = true,
  dossier = "",
  onLister,
  onOuvrir,
  onPublier,
  onReconnecter,
  onFermer,
}: Props) {
  const [selection, setSelection] = useState<string | null>(null);
  const choisi = fichiers.find((fichier) => fichier.url === selection) ?? null;
  const message = etat.type === "pret" ? "" : etat.message;

  return (
    <section className="gantt-distant" aria-label="Fichiers distants">
      <h4>Fichiers distants</h4>
      <p className="gantt-distant-aide">
        Un dossier WebDAV se lit et se publie comme un dossier local. La publication porte la
        version observée : si le fichier a changé entre-temps, rien n'est remplacé et vous choisissez
        l'issue.
      </p>

      {dossier && <p className="gantt-distant-dossier">{dossier}</p>}

      <div className="gantt-distant-actions">
        <button type="button" className="button secondary sm" onClick={onLister}>
          Lister le dossier
        </button>
      </div>

      {fichiers.length === 0 ? (
        <p className="gantt-distant-vide">Aucun fichier distant connu pour le moment.</p>
      ) : (
        <ul className="gantt-distant-liste">
          {fichiers.map((fichier) => (
            <li key={fichier.url}>
              <label className="gantt-distant-case">
                <input
                  type="radio"
                  name="fichier-distant"
                  checked={selection === fichier.url}
                  onChange={() => setSelection(fichier.url)}
                />
                <span>{fichier.nom}</span>
                <span className="gantt-distant-detail">
                  {fichier.etag ? ` · version ${fichier.etag.replace(/"/g, "")}` : " · sans version"}
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}

      {message && (
        <p
          className={etat.type === "session_expiree" ? "gantt-distant-erreur" : "gantt-distant-avis"}
          role={etat.type === "session_expiree" ? "alert" : "status"}
        >
          {message}
        </p>
      )}

      {etat.type === "session_expiree" && onReconnecter && (
        <button type="button" className="button primary sm" onClick={onReconnecter}>
          Se reconnecter
        </button>
      )}

      <div className="gantt-distant-actions">
        <button
          type="button"
          className="button secondary sm"
          disabled={!choisi}
          onClick={() => choisi && onOuvrir(choisi.url)}
        >
          Lire le fichier
        </button>
        <button
          type="button"
          className="button primary sm"
          disabled={!choisi?.etag || !canShare || etat.type === "session_expiree"}
          onClick={() => choisi && onPublier(choisi.url, choisi.etag, false)}
        >
          Publier
        </button>
        <button
          type="button"
          className="button secondary sm"
          disabled={!canShare || etat.type === "session_expiree"}
          onClick={() => onPublier(choisi ? choisi.url : "", choisi ? choisi.etag : null, true)}
        >
          Publier une copie
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>

      <div className="gantt-distant-matrice">
        <p className="gantt-distant-titre">Parcours de partage</p>
        <table>
          <caption>Ce qui est direct, ce qui passe par un fichier</caption>
          <thead>
            <tr>
              <th scope="col">Service</th>
              <th scope="col">Accès</th>
              <th scope="col">Équivalent</th>
              <th scope="col">Direct vérifié</th>
            </tr>
          </thead>
          <tbody>
            {PARCOURS.map((ligne) => (
              <tr key={ligne.service}>
                <td>{ligne.service}</td>
                <td>{ligne.acces}</td>
                <td>{ligne.equivalent ? "oui" : "non"}</td>
                <td>{ligne.direct ? "oui" : "non"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
