/**
 * Dialogue d'export `.gan` (GAN-E11).
 *
 * L'export part d'une révision explicite et rend un fichier avec son nom, sa
 * taille, son empreinte, son profil et le nombre d'avertissements. Ce que le
 * format ne porte pas — coût manuel, devise, priorité — est dit dans le rapport
 * au lieu d'être inventé.
 */
import { safeDownloadName } from "../../lib/downloadName";
import { useState } from "react";
import { clientNatif, enregistrerNatif } from "../../lib/gantt/files";
import { ConflitRevision, ErreurGantt, exporterGan } from "../../lib/gantt/api";
import type { ExportGan, Instantane } from "../../lib/gantt/types";

type Props = {
  projectId: string;
  instantane: Instantane;
  revision: number;
  onFermer: () => void;
};

const octets = (valeur: number) =>
  valeur >= 1024 * 1024 ? `${(valeur / 1024 / 1024).toFixed(1)} Mo` : `${Math.max(1, Math.round(valeur / 1024))} Ko`;

export function GanExportDialog({ projectId, instantane, revision, onFermer }: Props) {
  const [profilChoisi, setProfilChoisi] = useState("3.3.3330");
  const [fichier, setFichier] = useState<ExportGan | null>(null);
  const [erreur, setErreur] = useState("");
  const [conflit, setConflit] = useState(false);
  const [chargement, setChargement] = useState(false);

  async function exporter() {
    setErreur("");
    setConflit(false);
    setFichier(null);
    setChargement(true);
    try {
      const resultat = await exporterGan(projectId, {
        instantane,
        expected_revision: revision,
        profil: profilChoisi,
      });
      setFichier(resultat);
    } catch (probleme) {
      if (probleme instanceof ConflitRevision) setConflit(true);
      else {
        setErreur(
          probleme instanceof ErreurGantt || probleme instanceof Error
            ? probleme.message
            : "L'export a échoué.",
        );
      }
    } finally {
      setChargement(false);
    }
  }

  async function enregistrer() {
    if (!fichier) return;
    setErreur("");
    try {
      await enregistrerNatif(fichier.nom, new Uint8Array(await fichier.contenu.arrayBuffer()));
    } catch (probleme) {
      setErreur(probleme instanceof Error ? probleme.message : "Le dialogue n’a pas abouti. Vous pouvez télécharger le fichier.");
    }
  }

  function telecharger() {
    if (!fichier) return;
    if (typeof URL.createObjectURL !== "function") {
      setErreur("Le téléchargement n'est pas disponible dans cet environnement.");
      return;
    }
    const url = URL.createObjectURL(fichier.contenu);
    const lien = document.createElement("a");
    lien.href = url;
    lien.download = safeDownloadName(fichier.nom, 'planning.gan');
    document.body.appendChild(lien);
    lien.click();
    lien.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="gantt-gan" aria-label="Exporter le planning">
      <h4>Exporter le planning</h4>
      <p className="gantt-gan-aide">
        Le fichier reprend la révision {revision}. Vous pourrez l'ouvrir dans GanttProject ou le
        réimporter dans Kiara.
      </p>

      <label>
        Profil du fichier
        <input
          value={profilChoisi}
          onChange={(event) => setProfilChoisi(event.target.value)}
          pattern="[0-9]+[.][0-9]+[.][0-9]+"
          aria-describedby="gantt-gan-profil-aide"
          disabled={chargement}
        />
      </label>
      <small id="gantt-gan-profil-aide">Profil GanttProject attendu par le partenaire, par exemple 3.3.3330.</small>

      {chargement && <p role="status">Préparation du fichier…</p>}
      {erreur && (
        <p className="gantt-gan-erreur" role="alert">
          {erreur}
        </p>
      )}
      {conflit && (
        <p className="gantt-gan-erreur" role="alert">
          Le planning a changé depuis l'ouverture. Rechargez la vue avant d'exporter.
        </p>
      )}

      {fichier && (
        <dl className="gantt-gan-resume">
          <div>
            <dt>Nom</dt>
            <dd>{fichier.nom}</dd>
          </div>
          <div>
            <dt>Révision</dt>
            <dd>{fichier.revision}</dd>
          </div>
          <div>
            <dt>Taille</dt>
            <dd>{octets(fichier.taille)}</dd>
          </div>
          <div>
            <dt>Profil</dt>
            <dd>{fichier.profil || profilChoisi}</dd>
          </div>
          <div>
            <dt>Empreinte</dt>
            <dd>
              <code>{fichier.empreinte.slice(0, 16)}…</code>
            </dd>
          </div>
          <div>
            <dt>Avertissements</dt>
            <dd>
              {fichier.avertissements === 0
                ? "Aucun"
                : `${fichier.avertissements} point(s) de compatibilité`}
            </dd>
          </div>
        </dl>
      )}

      {fichier && fichier.avertissements > 0 && (
        <p className="gantt-gan-note">
          Le format ne porte pas tous les champs Kiara. Le rapport de compatibilité les nomme sans
          les inventer.
        </p>
      )}

      <div className="gantt-gan-actions">
        <button type="button" className="button primary sm" disabled={chargement} onClick={() => void exporter()}>
          {fichier ? "Exporter à nouveau" : "Préparer l'export"}
        </button>
        {clientNatif() && (
          <button type="button" className="button secondary sm" disabled={!fichier} onClick={() => void enregistrer()}>
            Enregistrer sous
          </button>
        )}
        <button type="button" className="button primary sm" disabled={!fichier} onClick={telecharger}>
          Télécharger
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          Fermer
        </button>
      </div>
    </section>
  );
}
