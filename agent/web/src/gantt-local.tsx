import { safeDownloadName } from './lib/downloadName';
import { useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { GanttWorkspace } from "./components/gantt/GanttWorkspace";
import { useWorkspaceAppearance } from "./hooks/useWorkspaceAppearance";
import {
  creerPlanning, enregistrerPlanning, enregistrerPlanningSous, exporterPlanning,
  importerPlanning, listerPlannings, ouvrirPlanning, type PlanningListe,
} from "./lib/gantt/apiLocale";
import "./styles.css";
import "./styles/app.css";
import "./workspace-shell.css";
import "./project-gantt.css";
import "./gantt-local.css";

const titres = {
  ouvrir: "Ouvrir un planning",
  nouveau: "Nouveau planning",
  importer: "Importer un fichier .gan",
  copie: "Enregistrer sous",
  reprendre: "Revenir au fichier enregistré",
};
type Action = keyof typeof titres;

function transmettreApparence() {
  const choix = document.getElementById("gantt-local-preferences")?.textContent;
  try {
    const preferences = JSON.parse(choix ?? "{}");
    for (const [reglage, cle] of Object.entries({
      theme: "fred-theme", font: "fred-reading-font", font_size: "fred-reading-size",
      appearance_colors: "kiara-appearance-colors",
    })) {
      const valeur = preferences[reglage];
      if (valeur && localStorage.getItem(cle) === null) {
        localStorage.setItem(cle, typeof valeur === "string" ? valeur : JSON.stringify(valeur));
      }
    }
  } catch { /* Repli sur l’apparence de l’appareil. */ }
}

function PlanningLocal() {
  const apparence = useWorkspaceAppearance();
  const [nom, setNom] = useState("");
  const [revisionVue, setRevisionVue] = useState(0);
  const [documents, setDocuments] = useState<PlanningListe[]>([]);
  const [action, setAction] = useState<Action | null>(null);
  const [nomSaisi, setNomSaisi] = useState("");
  const [fichier, setFichier] = useState<File>();
  const [modifie, setModifie] = useState(false);
  const [brouillon, setBrouillon] = useState(false);
  const [occupe, setOccupe] = useState(false);
  const [erreur, setErreur] = useState("");
  const [rapport, setRapport] = useState<string[]>([]);
  const [avis, setAvis] = useState("");
  const boite = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (!modifie && !brouillon) return;
    const proteger = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", proteger);
    return () => window.removeEventListener("beforeunload", proteger);
  }, [modifie, brouillon]);

  useEffect(() => {
    if (!action) return;
    const dialogue = boite.current;
    if (dialogue && !dialogue.open) dialogue.showModal();
    return () => { if (dialogue?.open) dialogue.close(); };
  }, [action]);

  async function executer(operation: () => Promise<void>) {
    if (occupe) return;
    setOccupe(true);
    setErreur("");
    try { await operation(); }
    catch (probleme) {
      setErreur(probleme instanceof Error ? probleme.message : "Cette action n’a pas abouti.");
    } finally { setOccupe(false); }
  }

  function proposer(choix: Action) {
    setErreur("");
    setRapport([]);
    setAvis("");
    setFichier(undefined);
    setNomSaisi(choix === "copie" ? nom.replace(/\.(gan|json)$/i, "") + "-copie.json" : "");
    setAction(choix);
    if (choix === "ouvrir") {
      void executer(async () => {
        const liste = await listerPlannings();
        setDocuments(liste.plannings);
        setNomSaisi(liste.plannings[0]?.nom ?? "");
      });
    }
  }

  function confirmer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void executer(async () => {
      const saisi = nomSaisi.trim();
      const destination = action === "reprendre" ? nom : saisi;
      const result = action === "ouvrir" || action === "reprendre" ? await ouvrirPlanning(destination)
        : action === "nouveau" ? await creerPlanning(destination)
        : action === "copie" ? await enregistrerPlanningSous(nom, destination)
        : fichier ? await importerPlanning(fichier, destination) : null;
      if (!result) return;
      setNom(destination);
      setRevisionVue(v => v + 1);
      setModifie(false);
      setBrouillon(false);
      setRapport(result.rapport_gan);
      setAvis(action === "copie" ? "Copie enregistrée." : "Planning ouvert.");
      setAction(null);
    });
  }

  function enregistrer() {
    void executer(async () => {
      await enregistrerPlanning(nom);
      setModifie(false);
      setAvis("Planning enregistré.");
    });
  }

  function exporter() {
    void executer(async () => {
      const result = await exporterPlanning(nom);
      const url = URL.createObjectURL(result.blob);
      const lien = document.createElement("a");
      lien.href = url;
      lien.download = safeDownloadName(result.nom, 'planning.gan');
      lien.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      setRapport(result.rapport);
      setAvis("Export .gan prêt.");
    });
  }

  const choixInitial: Action[] = ["ouvrir", "nouveau", "importer"];
  const actionsFichier = <>
    {choixInitial.map(choix => (
      <button type="button" key={choix} role="menuitem" className="gantt-menu-item"
        disabled={occupe || brouillon || modifie} onClick={() => proposer(choix)}>{titres[choix]}</button>
    ))}
    <button type="button" role="menuitem" className="gantt-menu-item" disabled={occupe || brouillon || !modifie}
      onClick={enregistrer}>Enregistrer</button>
    <button type="button" role="menuitem" className="gantt-menu-item" disabled={occupe || brouillon}
      onClick={() => proposer("copie")}>{titres.copie}</button>
    <button type="button" role="menuitem" className="gantt-menu-item" disabled={occupe || brouillon}
      onClick={exporter}>Exporter un fichier .gan</button>
    {modifie && <button type="button" role="menuitem" className="gantt-menu-item" disabled={occupe || brouillon}
      onClick={() => proposer("reprendre")}>{titres.reprendre}</button>}
  </>;

  return (
    <main className="workspace-shell gantt-local-shell" data-workspace-theme={apparence.theme} style={apparence.style}>
      <header className="gantt-local-entete">
        <a href="/chat">Retour à Kiara</a>
        <strong>Planning hors ligne</strong>
        {nom && <span className="gantt-local-etat" role="status">
          {modifie ? "Modifications à enregistrer" : "Enregistré"}
        </span>}
      </header>
      {!action && erreur && <p className="gantt-local-retour" role="alert">{erreur}</p>}
      {avis && <p className="gantt-local-retour" role="status">{avis}</p>}
      {rapport.length > 0 && (
        <details className="gantt-local-retour">
          <summary>Compatibilité GanttProject</summary>
          <ul>{rapport.map((message, index) => <li key={index}>{message}</li>)}</ul>
        </details>
      )}
      {nom ? (
        <GanttWorkspace key={`${nom}:${revisionVue}`} projectId={nom} nomProjet={nom}
          onSaved={() => { setModifie(true); setAvis(""); }}
          local={{ actions: actionsFichier, onDraftChange: setBrouillon }} />
      ) : (
        <section className="gantt-local-accueil" aria-label="Choisir un fichier">
          <h1>Ouvrir un planning</h1>
          <p>Choisissez un planning enregistré sur ce poste ou importez une copie GanttProject.</p>
          <div className="gantt-local-actions">
            {choixInitial.map((choix, index) => (
              <button type="button" key={choix} className={`button ${index === 0 ? "primary" : "secondary"}`}
                onClick={() => proposer(choix)}>{titres[choix]}</button>
            ))}
          </div>
        </section>
      )}
      {action && (
        <dialog ref={boite} className="gantt-local-boite" aria-labelledby="gantt-local-titre"
          onCancel={event => { event.preventDefault(); if (!occupe) setAction(null); }}>
          <form onSubmit={confirmer}>
            <h2 id="gantt-local-titre">{titres[action]}</h2>
            {action === "ouvrir" ? (
              <label>Planning enregistré
                <select value={nomSaisi} onChange={event => setNomSaisi(event.target.value)} autoFocus required>
                  {!documents.length && <option value="">Aucun planning enregistré</option>}
                  {documents.map(({ nom }) => <option key={nom}>{nom}</option>)}
                </select>
              </label>
            ) : action !== "reprendre" && <>
              {action === "importer" && (
                <label>Fichier .gan
                  <input type="file" accept=".gan" autoFocus required onChange={event => {
                    const selection = event.target.files?.[0];
                    setFichier(selection);
                    setNomSaisi(selection?.name ?? "");
                  }} />
                </label>
              )}
              <label>{action === "importer" || action === "copie" ? "Nom de la copie" : "Nom du fichier"}
                <input value={nomSaisi} onChange={event => setNomSaisi(event.target.value)}
                  autoFocus={action !== "importer"} required placeholder={action === "importer" ? undefined : "Planning.json"} />
              </label>
            </>}
            {action === "reprendre" && <p>Les modifications depuis le dernier enregistrement seront abandonnées.</p>}
            {erreur && <p role="alert">{erreur}</p>}
            <div className="gantt-local-actions">
              <button type="submit" className="button primary" disabled={occupe || (!nomSaisi.trim() && action !== "reprendre")}>
                {action === "importer" ? "Importer la copie" : action === "copie" ? "Enregistrer la copie"
                  : action === "nouveau" ? "Créer le planning" : action === "reprendre" ? "Abandonner les modifications" : "Ouvrir"}
              </button>
              <button type="button" className="button secondary" disabled={occupe}
                onClick={() => { setErreur(""); setAction(null); }}>Annuler</button>
            </div>
          </form>
        </dialog>
      )}
    </main>
  );
}

transmettreApparence();
createRoot(document.getElementById("gantt-local-root")!).render(<PlanningLocal />);
