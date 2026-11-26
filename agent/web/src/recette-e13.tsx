/**
 * Page de capture de la recette E13, hors application livrée.
 *
 * Elle monte l'éditeur Gantt seul, sur le planning fictif de `fixtures.ts`, pour
 * prendre les captures aux trois résolutions demandées par la recette. Les
 * réponses du serveur sont simulées dans `fetch` : aucune requête ne sort, aucune
 * donnée réelle n'est lue. La page n'est pas une entrée de construction — Vite
 * ne construit que `index.html` — et son usage est décrit dans
 * `agent/docs/gantt/recette-editeur.md`.
 */
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { GanttWorkspace } from "./components/gantt/GanttWorkspace";
import { grandPlanning, jalonsSansDate, petitPlanning } from "./lib/gantt/fixtures";
import type { Drapeaux, EtatProjet } from "./lib/gantt/types";
import "./styles.css";
// Comme l'application : la feuille du portail porte les utilitaires (.sr-only),
// sans quoi une légende de tableau prévue invisible s'afficherait à l'écran.
import "./styles/app.css";
import "./project-gantt.css";

const params = new URLSearchParams(window.location.search);
// `planning=jalons` : huit jalons sans date (refonte éditeur, lot 0).
// `planning=0753` : copie de l'état du pilote 0753, copiée depuis l'espace de
// recette de Fred (`recette-0753-etat.json`, empreinte sha256 consignée dans le
// bilan de recette) ; le fichier d'origine reste hors dépôt.
// `planning=grand` : 400 tâches. Défaut : petit planning.
const planning = params.get("planning");
const capacites: Drapeaux = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};
let jeu: EtatProjet =
  planning === "grand" ? grandPlanning() : planning === "jalons" ? jalonsSansDate() : petitPlanning();

/** Répond aux deux routes de l'éditeur avec les jeux fictifs, refuse le reste. */
const vraiFetch = window.fetch.bind(window);
window.fetch = async (entree, init) => {
  const url = typeof entree === "string" ? entree : entree instanceof URL ? entree.href : entree.url;
  const chemin = new URL(url, window.location.origin).pathname;
  if (chemin.endsWith("/gantt/state")) return json(jeu as EtatProjet);
  if (chemin.endsWith("/gantt/flags")) return json(capacites);
  return vraiFetch(entree, init);
};

function json(charge: unknown): Response {
  return new Response(JSON.stringify(charge), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

/** Relève les mesures de la recette dans l'attribut `data-mesures` du corps. */
function mesurer() {
  const racine = document.documentElement;
  const tableau = document.querySelector(".planning-table-scroll");
  const chronologie = document.querySelector(".gantt-timeline");
  const mesures = {
    largeur: window.innerWidth,
    hauteur: window.innerHeight,
    largeurPage: racine.scrollWidth,
    hauteurPage: racine.scrollHeight,
    debordementHorizontal: racine.scrollWidth > window.innerWidth,
    debordementVertical: racine.scrollHeight > window.innerHeight,
    tableauVisible: Boolean(tableau),
    hauteurTableau: tableau ? Math.round(tableau.getBoundingClientRect().height) : 0,
    chronologieVisible: Boolean(chronologie),
    lignesTableau: document.querySelectorAll('[aria-label="Tâches du planning"] tbody tr').length,
  };
  document.body.dataset.mesures = JSON.stringify(mesures);
}

async function demarrer() {
  if (planning === "0753") {
    jeu = (await (await vraiFetch("/recette-0753-etat.json")).json()) as EtatProjet;
  }
  const projet: { id: string; nom: string } = { id: "capture-e13", nom: jeu.instantane.projet.nom };
  createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Colonne latérale laissée neutre : la capture porte sur l'éditeur, à sa
        largeur réelle d'écran (258 px réservés au bandeau de l'application). */}
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "258px 1fr",
        minHeight: "100vh",
        alignItems: "start",
      }}
    >
      <div
        aria-hidden="true"
        style={{ background: "var(--navy, #10233f)", minHeight: "100vh" }}
      />
      <main className="content">
        {/* Titre de page : la capture et l'audit de l'arbre accessible doivent voir
            le même point d'entrée qu'une page réelle, pas un fragment orphelin. */}
        <h1 className="sr-only">Planning du projet</h1>
        <GanttWorkspace projectId={projet.id} operateur="capture" />
      </main>
    </div>
  </StrictMode>,
  );

  window.setTimeout(mesurer, 2500);
}

void demarrer();
