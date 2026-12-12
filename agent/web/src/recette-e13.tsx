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
import { ajouterOuvres, grandPlanning, jalonsMetierQuatorze, jalonsSansDate, petitPlanning } from "./lib/gantt/fixtures";
import type { EvenementVue } from "./lib/gantt/undo";
import type {
  Diff,
  Drapeaux,
  EtatProjet,
  Explication,
  Instantane,
  Lien,
  Operation,
  Projection,
  Tache,
} from "./lib/gantt/types";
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
// `theme=sombre` : capture en thème sombre (mêmes variables que workspace-shell dark).
const theme = params.get("theme");
const capacites: Drapeaux = {
  can_read: true,
  can_simulate: true,
  can_edit: true,
  can_view_costs: true,
  can_export: true,
  can_share: false,
};
let jeu: EtatProjet =
  planning === "jalons-metier" || planning === "jalons-metier-dates"
    ? jalonsMetierQuatorze(planning === "jalons-metier-dates")
    : planning === "grand"
    ? grandPlanning(Number(params.get("n") ?? 400), Number(params.get("l") ?? 0))
    : planning === "jalons"
      ? jalonsSansDate()
      : planning === "0753"
        ? petitPlanning()
        : petitPlanning();

/**
 * Moteur de recette minimal : applique les opérations B06 sur le jeu fictif,
 * dans la page, sans aucun appel réseau. Le journal des opérations reçues est
 * exposé sur `window.__recette` pour les scripts de recette hors dépôt.
 */
const journal = { simulations: [] as Operation[][], applications: [] as Operation[][] };
(window as unknown as { __recette: typeof journal }).__recette = journal;
/** Historique des applications publiées, pour simuler GET /gantt/undo. */
const historique: EvenementVue[] = [];
/** État avant chaque application, pour calculer les contre-opérations. */
const avantParId: Record<string, EtatProjet> = {};

/** Contre-opérations : restaurer l'état antérieur à partir de l'état courant. */
function contreOperations(avant: EtatProjet, courant: EtatProjet): Operation[] {
  const ops: Operation[] = [];
  const courants = new Map(courant.instantane.taches.map((t) => [t.cle, t]));
  for (const t of avant.instantane.taches) {
    const c = courants.get(t.cle);
    if (!c) {
      ops.push({
        type: "tache_creer",
        valeurs: { cle: t.cle, nom: t.nom, type: t.type, duree: t.duree, parent: t.parent, avancement: t.avancement, debut: t.debut },
      });
      continue;
    }
    const champs: Record<string, unknown> = { cle: t.cle };
    for (const champ of ["nom", "debut", "duree", "avancement"] as const) {
      if (c[champ] !== t[champ]) champs[champ] = t[champ];
    }
    if (Object.keys(champs).length > 1) ops.push({ type: "tache_modifier", valeurs: champs });
  }
  for (const t of courant.instantane.taches) {
    if (!avant.instantane.taches.some((a) => a.cle === t.cle)) {
      ops.push({ type: "tache_archiver", valeurs: { cles: [t.cle] } });
    }
  }
  for (const l of avant.instantane.liens) {
    if (!courant.instantane.liens.some((c) => c.predecesseur === l.predecesseur && c.successeur === l.successeur)) {
      ops.push({ type: "lien", valeurs: { action: "creer", ...l } });
    }
  }
  for (const l of courant.instantane.liens) {
    if (!avant.instantane.liens.some((a) => a.predecesseur === l.predecesseur && a.successeur === l.successeur)) {
      ops.push({ type: "lien", valeurs: { action: "supprimer", predecesseur: l.predecesseur, successeur: l.successeur } });
    }
  }
  return ops;
}

function projeterRecette(v: Tache): TacheProjeteeRecette {
  return {
    cle: v.cle,
    nom: v.nom,
    debut: v.debut,
    duree: v.duree,
    avancement: v.avancement,
    jalon: v.type === "jalon",
    fin_affichee:
      v.type === "jalon" || !v.debut ? v.debut : ajouterOuvres(v.debut, Math.max(v.duree - 1, 0)),
    contrainte: v.contrainte,
    cout_manuel: v.cout_manuel,
  };
}

type TacheProjeteeRecette = Projection["taches"][number];

/** Vrai si `vers` est atteignable depuis `de` en suivant les liens. */
function atteignable(liens: Lien[], de: string, vers: string): boolean {
  const suivante = new Map<string, string[]>();
  for (const l of liens) {
    const liste = suivante.get(l.predecesseur) ?? [];
    liste.push(l.successeur);
    suivante.set(l.predecesseur, liste);
  }
  const vus = new Set<string>();
  const pile = [de];
  while (pile.length > 0) {
    const courant = pile.pop() as string;
    if (courant === vers) return true;
    if (vus.has(courant)) continue;
    vus.add(courant);
    for (const s of suivante.get(courant) ?? []) pile.push(s);
  }
  return false;
}

/** Applique les opérations sur une copie de l'état ; rend le diff ou une erreur 422. */
function appliquerOperations(
  ops: Operation[],
  source: EtatProjet,
): { etat: EtatProjet; diff: Diff } | { erreur: string } {
  const taches = source.instantane.taches.map((t) => ({ ...t }));
  const liens = source.instantane.liens.map((l) => ({ ...l }));
  const nomDe = new Map(taches.map((t) => [t.cle, t.nom]));
  const changements: Explication[] = [];
  const ajoutees: string[] = [];
  const retirees: string[] = [];
  for (const op of ops) {
    const v = op.valeurs;
    const cle = typeof v.cle === "string" ? v.cle : null;
    const t = cle ? taches.find((x) => x.cle === cle) : undefined;
    switch (op.type) {
      case "tache_modifier": {
        if (!t) return { erreur: `Tâche inconnue : ${cle ?? "?"}` };
        for (const champ of ["nom", "debut", "duree", "avancement"] as const) {
          if (v[champ] !== undefined && t[champ] !== v[champ]) {
            changements.push({
              tache: t.cle, champ, cause: "saisie", reference: null,
              avant: String(t[champ] ?? ""), apres: String(v[champ] ?? ""),
              message: `${champ === "debut" ? "Date de début" : champ} modifiée.`,
            });
            (t as unknown as Record<string, unknown>)[champ] = v[champ];
          }
        }
        break;
      }
      case "tache_creer": {
        const nouvelle: Tache = {
          cle: String(v.cle),
          nom: String(v.nom ?? "Nouvelle tâche"),
          type: (v.type as Tache["type"]) ?? "tache",
          duree: Number(v.duree ?? 1),
          parent: (v.parent as string | null) ?? null,
          contrainte: null,
          avancement: Number(v.avancement ?? 0),
          priorite: (v.priorite as string) ?? "normale",
          responsable: (v.responsable as string | null) ?? null,
          debut: (v.debut as string | null) ?? null,
          debut_observe: null,
          fin_observee: null,
          cout_manuel: null,
        };
        taches.push(nouvelle);
        ajoutees.push(nouvelle.cle);
        changements.push({
          tache: nouvelle.cle, champ: "creation", cause: "saisie", reference: null,
          avant: null, apres: nouvelle.cle, message: `${nouvelle.nom} ajoutée.`,
        });
        break;
      }
      case "tache_deplacer": {
        if (!t) return { erreur: `Tâche inconnue : ${cle ?? "?"}` };
        const apres = (v.parent as string | null) ?? null;
        changements.push({
          tache: t.cle, champ: "parent", cause: "saisie", reference: t.parent,
          avant: t.parent, apres, message: "Tâche déplacée dans l'arborescence.",
        });
        t.parent = apres;
        break;
      }
      case "tache_ordonner": {
        const ordre = Array.isArray(v.ordre) ? (v.ordre as string[]) : [];
        taches.sort((a, b) => {
          const ia = ordre.indexOf(a.cle);
          const ib = ordre.indexOf(b.cle);
          return (ia < 0 ? Number.MAX_SAFE_INTEGER : ia) - (ib < 0 ? Number.MAX_SAFE_INTEGER : ib);
        });
        changements.push({
          tache: "*", champ: "ordre", cause: "saisie", reference: null,
          avant: null, apres: null, message: "Ordre des tâches mis à jour.",
        });
        break;
      }
      case "tache_archiver": {
        const cles = Array.isArray(v.cles) ? (v.cles as string[]) : [];
        for (const c of cles) {
          const i = taches.findIndex((x) => x.cle === c);
          if (i >= 0) {
            retirees.push(c);
            taches.splice(i, 1);
          }
        }
        break;
      }
      case "lien": {
        const action = v.action ?? "creer";
        const pred = String(v.predecesseur ?? "");
        const succ = String(v.successeur ?? "");
        if (action === "creer") {
          const hypothese: Lien = {
            predecesseur: pred, successeur: succ, type: 2, decalage: 0, fermete: "forte",
          };
          if (atteignable([...liens, hypothese], succ, pred)) {
            return { erreur: `Ce lien créerait un cycle : ${pred} vers ${succ}.` };
          }
          liens.push({
            predecesseur: pred, successeur: succ,
            type: (v.type as Lien["type"]) ?? 2,
            decalage: Number(v.decalage ?? 0),
            fermete: (v.fermete as Lien["fermete"]) ?? "forte",
          });
          changements.push({
            tache: succ, champ: "lien", cause: "lien", reference: pred,
            avant: null, apres: `${nomDe.get(pred) ?? pred} vers ${nomDe.get(succ) ?? succ}`,
            message: "Lien créé.",
          });
        } else if (action === "supprimer") {
          const i = liens.findIndex((l) => l.predecesseur === pred && l.successeur === succ);
          if (i >= 0) liens.splice(i, 1);
          changements.push({
            tache: succ, champ: "lien", cause: "lien", reference: pred,
            avant: "présent", apres: null, message: "Lien retiré.",
          });
        }
        break;
      }
      default:
        changements.push({
          tache: cle ?? "*", champ: op.type, cause: "saisie", reference: null,
          avant: null, apres: null, message: `Opération ${op.type} reçue.`,
        });
    }
  }
  const instantane: Instantane = { ...source.instantane, taches, liens };
  const projection: Projection = {
    ...source.projection,
    taches: taches.map(projeterRecette),
    liens,
  };
  return { etat: { ...source, instantane, projection }, diff: { changements, ajoutees, retirees, tronque: false } };
}

function reponseErreur(message: string): Response {
  return new Response(JSON.stringify({ detail: message }), {
    status: 422,
    headers: { "Content-Type": "application/json" },
  });
}

/** Répond aux routes de l'éditeur avec les jeux fictifs, refuse le reste. */
const vraiFetch = window.fetch.bind(window);
window.fetch = async (entree, init) => {
  const url = typeof entree === "string" ? entree : entree instanceof URL ? entree.href : entree.url;
  const chemin = new URL(url, window.location.origin).pathname;
  if (chemin.endsWith("/api/v1/session")) return json({ token: "recette-e13" });
  if (chemin.endsWith("/gantt/state")) return json({ ...jeu, annulation_disponible: true } as EtatProjet);
  if (chemin.endsWith("/gantt/flags")) return json(capacites);
  if (chemin.endsWith("/gantt/simulate")) {
    const corps = JSON.parse(String(init?.body ?? "{}")) as { operations?: Operation[] };
    const ops = corps.operations ?? [];
    journal.simulations.push(ops);
    const resultat = appliquerOperations(ops, jeu);
    if ("erreur" in resultat) return reponseErreur(resultat.erreur);
    const n = journal.simulations.length;
    return json({
      revision: jeu.revision,
      engine_version: jeu.engine_version,
      preview_sha256: `${n.toString(16).padStart(8, "0")}${"0".repeat(56)}`,
      projection: resultat.etat.projection,
      taches: resultat.etat.instantane.taches,
      diff: resultat.diff,
      diagnostics: [],
      alertes: [],
      preview_token: `recette-${n}`,
      taches_impactees: resultat.diff.changements.map((c) => c.tache),
    });
  }
  if (chemin.endsWith("/gantt/apply")) {
    const corps = JSON.parse(String(init?.body ?? "{}")) as {
      operations?: Operation[];
      request_id?: string;
      annulation_de?: string;
    };
    const ops = corps.operations ?? [];
    journal.applications.push(ops);
    const resultat = appliquerOperations(ops, jeu);
    if ("erreur" in resultat) return reponseErreur(resultat.erreur);
    if (corps.annulation_de) {
      const evenement = historique.find((e) => e.identifiant === corps.annulation_de);
      if (evenement) evenement.annule = new Date().toISOString();
    } else {
      const identifiant = `evt-${historique.length + 1}`;
      avantParId[identifiant] = jeu;
      historique.push({
        identifiant,
        acteur: "capture",
        horodatage: new Date().toISOString(),
        revision: jeu.revision,
        operations: ops,
      });
    }
    jeu = { ...resultat.etat, revision: jeu.revision + 1 };
    return json({
      revision: jeu.revision,
      engine_version: jeu.engine_version,
      changes: resultat.diff,
      request_id: corps.request_id ?? `recette-${journal.applications.length}`,
    });
  }
  if (chemin.endsWith("/gantt/undo")) {
    const dernier = [...historique].reverse().find((e) => !e.annule);
    if (!dernier) {
      return new Response(JSON.stringify({ detail: "Aucune modification publiée à annuler." }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      });
    }
    const avant = avantParId[dernier.identifiant] ?? jeu;
    return json({ id: dernier.identifiant, revision: jeu.revision, operations: contreOperations(avant, jeu) });
  }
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
  const sombre = theme === "sombre";
  createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Colonne latérale laissée neutre : la capture porte sur l'éditeur, à sa
        largeur réelle d'écran (258 px réservés au bandeau de l'application).
        theme=sombre : mêmes variables que .workspace-shell[data-workspace-theme=dark]. */}
    {sombre && (
      <style>{`.capture-sombre{--ink:#e5edf2;--muted:#a6b6c2;--line:#33424e;--paper:#1b2933;--bg:#14212b;--text:#e5edf2;--surface:#1b2933;--surface-muted:#22323e;--surface-hover:#28453e;--border:#33424e;--background:#14212b;--primary:#68d3bf;--accent:#68d3bf;--accent-soft:rgba(104,211,191,.16);--danger:#ff9399;--state-information:#68d3bf;--state-danger:#ff9399;--state-success:#4fd18b;--selection:rgba(104,211,191,.22);color-scheme:dark;background:var(--bg);color:var(--text);}
.capture-sombre .data-table th{background:var(--surface-muted);color:var(--muted);border-color:var(--border);}
.capture-sombre .data-table td{border-color:var(--border);}`}</style>
    )}
    <div
      className={sombre ? "capture-sombre" : undefined}
      data-workspace-theme={sombre ? "dark" : "light"}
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
