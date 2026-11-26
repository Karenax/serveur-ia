/**
 * Assistant d'import `.gan` (GAN-E11).
 *
 * Le fichier part au serveur, qui le lit et le rapproche ; l'écran ne devine
 * rien. L'utilisateur choisit le mode, voit le projet et la version lus, les
 * compteurs, les constats et les rapprochements, puis sélectionne ce qu'il
 * applique. Le condensat d'aperçu vient ensuite de la simulation commune : cet
 * assistant prépare les opérations, il n'écrit jamais lui-même.
 */
import { useEffect, useRef, useState } from "react";
import { ErreurGantt, apercuImport } from "../../lib/gantt/api";
import { choisirFichierNatif, clientNatif } from "../../lib/gantt/files";
import type { ApercuImport, ModeImport, Operation } from "../../lib/gantt/types";

const MODES: { id: ModeImport; libelle: string; aide: string }[] = [
  { id: "fusion", libelle: "Complet", aide: "Créer les tâches manquantes et mettre à jour les existantes." },
  { id: "dates_seules", libelle: "Dates seules", aide: "Ne reprendre que les dates, sans créer ni renommer." },
  { id: "nouveau", libelle: "Nouveau planning", aide: "Importer le fichier comme un planning neuf." },
  { id: "sous_planning", libelle: "Sous-planning", aide: "Importer sous le groupe sélectionné." },
];

type Props = {
  projectId: string;
  revision: number;
  canEdit: boolean;
  parent?: string;
  transfert?: string;
  fichierInitial?: File;
  onOperations: (operations: Operation[], mode: ModeImport, apercu: ApercuImport) => void;
  onFermer: () => void;
};

const octets = (valeur: number) =>
  valeur >= 1024 * 1024 ? `${(valeur / 1024 / 1024).toFixed(1)} Mo` : `${Math.max(1, Math.round(valeur / 1024))} Ko`;

export function GanImportWizard({ projectId, revision, canEdit, parent, transfert, fichierInitial, onOperations, onFermer }: Props) {
  const fichier = useRef<HTMLInputElement | null>(null);
  const [mode, setMode] = useState<ModeImport>("fusion");
  const [apercu, setApercu] = useState<ApercuImport | null>(null);
  const [selection, setSelection] = useState<number[]>([]);
  const [erreur, setErreur] = useState("");
  const [chargement, setChargement] = useState(false);
  const controleur = useRef<AbortController | null>(null);

  async function lire(fichierChoisi: File) {
    controleur.current?.abort();
    const action = new AbortController();
    controleur.current = action;
    setErreur("");
    setApercu(null);
    setChargement(true);
    try {
      const resultat = await apercuImport(projectId, fichierChoisi, mode, { parent, signal: action.signal });
      if (action.signal.aborted) return;
      if (resultat.revision !== undefined && resultat.revision !== revision) {
        setErreur("Le planning a changé. Rechargez-le avant d’importer le fichier.");
        return;
      }
      setApercu(resultat);
      setSelection(resultat.operations.map((_, index) => index));
    } catch (probleme) {
      if (action.signal.aborted) return;
      setErreur(
        probleme instanceof ErreurGantt || probleme instanceof Error
          ? probleme.message
          : "Le fichier n'a pas pu être lu.",
      );
    } finally {
      if (!action.signal.aborted) setChargement(false);
    }
  }

  useEffect(() => {
    if (fichierInitial) void lire(fichierInitial);
    return () => controleur.current?.abort();
  }, [fichierInitial]);

  async function choisirSurLePoste() {
    try {
      const resultat = await choisirFichierNatif();
      if (!resultat?.contenu?.length) return;
      await lire(new File([Uint8Array.from(resultat.contenu)], resultat.nom, { type: resultat.type }));
    } catch (probleme) {
      setErreur(probleme instanceof Error ? probleme.message : String(probleme));
    }
  }

  const retenues = apercu?.operations.filter((_, index) => selection.includes(index)) ?? [];

  return (
    <section className="gantt-gan" aria-label={transfert ? "Rattacher un planning local" : "Importer un fichier GanttProject"}>
      <h4>{transfert ? "Rattacher un planning local" : "Importer un fichier GanttProject"}</h4>
      <p className="gantt-gan-aide">
        {transfert ? `Choisissez la copie .gan téléchargée hors ligne pour la rattacher à « ${transfert} ».` :
          "Le fichier est lu par Kiara. Rien n'est enregistré avant votre confirmation."}
      </p>

      {clientNatif() && (
        <button type="button" className="button secondary sm" disabled={chargement || !canEdit}
          onClick={() => void choisirSurLePoste()}>
          Choisir un fichier .gan
        </button>
      )}
      <label>
        Fichier .gan
        <input
          ref={fichier}
          type="file"
          accept=".gan,application/x-ganttproject"
          disabled={chargement || !canEdit}
          onChange={(event) => {
            const choisi = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (choisi) void lire(choisi);
          }}
        />
      </label>

      <fieldset className="gantt-gan-modes">
        <legend>Mode d'import</legend>
        {MODES.map((valeur) => (
          <label key={valeur.id}>
            <input
              type="radio"
              name="gantt-mode-import"
              value={valeur.id}
              checked={mode === valeur.id}
              disabled={chargement || (valeur.id === "sous_planning" && !parent)}
              onChange={() => {
                setMode(valeur.id);
                setApercu(null);
                setErreur("");
              }}
            />
            {valeur.libelle}
            <small>{valeur.aide}</small>
          </label>
        ))}
      </fieldset>

      {chargement && <p role="status">Lecture du fichier…</p>}
      {erreur && (
        <p className="gantt-gan-erreur" role="alert">
          {erreur}
        </p>
      )}

      {apercu && (
        <>
          <dl className="gantt-gan-resume">
            <div>
              <dt>Taille</dt>
              <dd>{octets(apercu.taille)}</dd>
            </div>
            <div>
              <dt>Empreinte</dt>
              <dd>
                <code>{apercu.empreinte.slice(0, 16)}…</code>
              </dd>
            </div>
            <div>
              <dt>Mode</dt>
              <dd>{MODES.find((valeur) => valeur.id === apercu.mode)?.libelle ?? apercu.mode}</dd>
            </div>
            {Object.entries(apercu.cardinalites).map(([cle, valeur]) => (
              <div key={cle}>
                <dt>{cle}</dt>
                <dd>{valeur}</dd>
              </div>
            ))}
          </dl>

          {apercu.rapport.length > 0 && (
            <ul className="gantt-gan-rapport">
              {apercu.rapport.map((ligne) => (
                <li key={ligne}>{ligne}</li>
              ))}
            </ul>
          )}

          {apercu.proposition.suppressions.length > 0 && (
            <p className="gantt-gan-decision" role="status">
              Les tâches absentes du fichier sont conservées dans le projet.
            </p>
          )}
          {apercu.proposition.doublons.length > 0 && (
            <p className="gantt-gan-decision" role="alert">
              Corrigez les identifiants en double dans le fichier avant de continuer.
            </p>
          )}

          {apercu.proposition.correspondances.length > 0 && (
            <div className="planning-table-scroll">
              <table className="data-table compact gantt-gan-table">
                <caption className="sr-only">Rapprochements du fichier</caption>
                <thead>
                  <tr>
                    <th scope="col">Élément du fichier</th>
                    <th scope="col">Action</th>
                    <th scope="col">Cible dans Kiara</th>
                  </tr>
                </thead>
                <tbody>
                  {apercu.proposition.correspondances.map((valeur, index) => (
                    <tr key={`${valeur.genre}-${valeur.cle ?? valeur.nom}-${index}`}>
                      <th scope="row">{valeur.nom}</th>
                      <td>{valeur.action}</td>
                      <td>{valeur.cle ?? valeur.raison ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {apercu.operations.length > 0 && (
            <fieldset className="gantt-gan-operations">
              <legend>
                {apercu.operations.length} opération(s) proposée(s), {retenues.length} retenue(s)
              </legend>
              {apercu.operations.map((operation, index) => (
                <label key={`${operation.type}-${index}`}>
                  <input
                    type="checkbox"
                    checked={selection.includes(index)}
                    onChange={(event) =>
                      setSelection((precedent) =>
                        event.target.checked
                          ? [...precedent, index]
                          : precedent.filter((valeur) => valeur !== index),
                      )
                    }
                  />
                  {operation.type}
                  <small>{JSON.stringify(operation.valeurs).slice(0, 120)}</small>
                </label>
              ))}
            </fieldset>
          )}

          {apercu.constats.length > 0 && (
            <ul className="gantt-gan-constats">
              {apercu.constats.map((constat, index) => (
                <li key={`${constat.code}-${index}`}>{constat.message}</li>
              ))}
            </ul>
          )}

          <div className="gantt-gan-actions">
            <button
              type="button"
              className="button primary sm"
              disabled={!canEdit || !retenues.length || apercu.proposition.doublons.length > 0}
              onClick={() => onOperations(retenues, mode, apercu)}
            >
              Continuer avec {retenues.length} opération(s)
            </button>
            <button type="button" className="button secondary sm" onClick={() => setApercu(null)}>
              Choisir un autre fichier
            </button>
            <button type="button" className="button secondary sm" onClick={onFermer}>
              Fermer
            </button>
          </div>
        </>
      )}

      {!apercu && !chargement && (
        <p className="gantt-gan-note">
          Révision du planning lue : {revision}. Un fichier d'une autre racine est refusé avec son motif.
        </p>
      )}
    </section>
  );
}
