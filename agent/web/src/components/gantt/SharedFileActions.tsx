/**
 * Ouverture et enregistrement d'un fichier local (GAN-G10).
 *
 * Le client bureau ouvre un `.gan` sur le disque, un partage réseau autorisé ou un
 * disque cloud monté. Cet écran dit d'où vient le fichier, s'il a changé depuis
 * l'ouverture et si l'écriture est permise ; il ne décide rien seul : les
 * commandes du client (`client-tauri/src/gantt_files.rs`) appliquent la même
 * règle, et un refus y garde le même nom qu'ici.
 */
import { useState } from "react";

export type EmplacementFichier = "local" | "reseau" | "cloud";

export type FichierLocal = {
  nom: string;
  chemin: string;
  empreinte: string;
  emplacement: EmplacementFichier;
  modifieDepuis?: boolean;
  lectureSeule?: boolean;
};

export const LIBELLES_EMPLACEMENT: Record<EmplacementFichier, string> = {
  local: "Dossier local",
  reseau: "Partage réseau",
  cloud: "Disque cloud",
};

/** Emplacement déduit du chemin, comme le fait le module Rust. */
export function emplacementDe(chemin: string): EmplacementFichier {
  const texte = chemin.toLowerCase();
  if (texte.startsWith("\\\\") || texte.startsWith("//")) return "reseau";
  if (["onedrive", "dropbox", "google drive", "icloud", "nextcloud"].some((n) => texte.includes(n)))
    return "cloud";
  return "local";
}

export type MotifRefus = "lecture_seule" | "fichier_modifie" | "pont_indisponible";

export const MOTIFS: Record<MotifRefus, string> = {
  lecture_seule:
    "Ce fichier ou ce dossier n'autorise pas l'écriture : choisissez un autre emplacement.",
  fichier_modifie:
    "Le fichier a changé depuis son ouverture : enregistrez une copie ou confirmez le remplacement.",
  pont_indisponible:
    "Le client bureau n'est pas joint dans cette fenêtre : l'ouverture reste sans effet.",
};

type Props = {
  fichier?: FichierLocal | null;
  recents?: FichierLocal[];
  canWrite?: boolean;
  pontDisponible?: boolean;
  onOuvrir: (chemin: string) => void;
  onEnregistrer: (mode: "ecraser" | "copie") => void;
  onFermer?: () => void;
};

export function SharedFileActions({
  fichier = null,
  recents = [],
  canWrite = true,
  pontDisponible = false,
  onOuvrir,
  onEnregistrer,
  onFermer,
}: Props) {
  const [forcer, setForcer] = useState(false);
  const [avis, setAvis] = useState("");

  const autorise = canWrite && !fichier?.lectureSeule;
  const modifie = Boolean(fichier?.modifieDepuis);
  const remplacer = autorise && (!modifie || forcer);

  const motif = !autorise
    ? MOTIFS.lecture_seule
    : modifie && !forcer
      ? MOTIFS.fichier_modifie
      : "";

  return (
    <section className="gantt-fichiers" aria-label="Fichier du planning">
      <h4>Fichier du planning</h4>
      <p className="gantt-fichiers-aide">
        Un planning s'ouvre et s'enregistre là où il se trouve : dossier local, partage réseau
        autorisé ou disque cloud monté. Une écriture ne remplace le fichier qu'après copie et
        vérification, jamais en aveugle.
      </p>

      {!pontDisponible && (
        <p className="gantt-fichiers-avis" role="status">
          {MOTIFS.pont_indisponible}
        </p>
      )}

      {fichier ? (
        <div className="gantt-fichiers-courant">
          <p className="gantt-fichiers-nom">{fichier.nom}</p>
          <dl className="gantt-fichiers-detail">
            <dt>Emplacement</dt>
            <dd>{LIBELLES_EMPLACEMENT[fichier.emplacement]}</dd>
            <dt>Chemin</dt>
            <dd className="gantt-fichiers-chemin">{fichier.chemin}</dd>
            <dt>Depuis l'ouverture</dt>
            <dd>{modifie ? "modifié hors Kiara" : "inchangé"}</dd>
            <dt>Écriture</dt>
            <dd>{autorise ? "autorisée" : "refusée par le système"}</dd>
          </dl>
        </div>
      ) : (
        <p className="gantt-fichiers-vide">Aucun fichier ouvert.</p>
      )}

      {modifie && (
        <label className="gantt-fichiers-case">
          <input type="checkbox" checked={forcer} onChange={(event) => setForcer(event.target.checked)} />
          Remplacer le fichier modifié hors Kiara
        </label>
      )}

      {motif && (
        <p className="gantt-fichiers-refus" role="alert">
          {motif}
        </p>
      )}

      <div className="gantt-fichiers-actions">
        <button
          type="button"
          className="button primary sm"
          disabled={!fichier || !remplacer}
          onClick={() => {
            setAvis("Enregistrement demandé : le client écrit puis relit le fichier.");
            onEnregistrer("ecraser");
          }}
        >
          Enregistrer
        </button>
        <button
          type="button"
          className="button secondary sm"
          disabled={!fichier || !autorise}
          onClick={() => {
            setAvis("Copie demandée : l'original reste récupérable.");
            onEnregistrer("copie");
          }}
        >
          Enregistrer une copie
        </button>
        {onFermer && (
          <button type="button" className="button secondary sm" onClick={onFermer}>
            Fermer
          </button>
        )}
      </div>

      {avis && <p className="gantt-fichiers-avis">{avis}</p>}

      <div className="gantt-fichiers-recents">
        <p className="gantt-fichiers-titre">Ouvrir récemment</p>
        {recents.length === 0 ? (
          <p className="gantt-fichiers-vide">Aucun fichier récent.</p>
        ) : (
          <ul className="gantt-fichiers-liste">
            {recents.map((recent) => (
              <li key={recent.chemin}>
                <button type="button" className="lien-bouton" onClick={() => onOuvrir(recent.chemin)}>
                  {recent.nom}
                </button>
                <span className="gantt-fichiers-detail-inline">
                  {" "}
                  · {LIBELLES_EMPLACEMENT[emplacementDe(recent.chemin)]}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
