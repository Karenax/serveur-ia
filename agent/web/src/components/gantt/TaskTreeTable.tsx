/**
 * Table hiérarchique des tâches (GAN-E04).
 *
 * Elle affiche groupes, tâches et jalons dans l'ordre métier — l'ordre du
 * fichier et la hiérarchie — et ne trie que l'affichage : changer de tri ne
 * change jamais l'ordre transmis au moteur ni les opérations. Le repli et le
 * focus survivent à un rafraîchissement parce que chaque ligne est identifiée
 * par la clé de la tâche, jamais par son rang.
 */
import { useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import type { Projection, Tache } from "../../lib/gantt/types";

export type ColonneId = "titre" | "cle" | "debut" | "fin" | "duree" | "avancement" | "responsable" | "predecesseurs";

/** Ligne visible, telle que la chronologie doit l'afficher pour rester alignée. */
export type LigneVisible = {
  cle: string;
  nom: string;
  type: Tache["type"];
  niveau: number;
  debut: string | null;
  fin: string | null;
  avancement: number;
  enfants: number;
  replie: boolean;
};

type Colonne = { id: ColonneId; libelle: string; largeur: number; min: number; max: number };

const COLONNES: Colonne[] = [
  { id: "titre", libelle: "Tâche", largeur: 320, min: 180, max: 640 },
  { id: "cle", libelle: "Identifiant", largeur: 140, min: 80, max: 320 },
  { id: "debut", libelle: "Début", largeur: 110, min: 90, max: 200 },
  { id: "fin", libelle: "Fin", largeur: 110, min: 90, max: 200 },
  { id: "duree", libelle: "Durée", largeur: 90, min: 70, max: 160 },
  { id: "avancement", libelle: "Avancement", largeur: 120, min: 90, max: 220 },
  { id: "responsable", libelle: "Responsable", largeur: 180, min: 120, max: 320 },
  { id: "predecesseurs", libelle: "Prédécesseurs", largeur: 180, min: 125, max: 320 },
];

// En l'absence de date, la cellule Début/Fin reste vide : la ligne porte
// « À placer » dans la chronologie, jamais une date inventée.
const formatDate = (valeur: string | null | undefined, celluleVide = false) =>
  valeur ? valeur.split("-").reverse().join("/") : celluleVide ? "" : "—";

const typeLibelle = (type: Tache["type"]) =>
  type === "groupe" ? "Groupe" : type === "jalon" ? "Jalon" : "Tâche";

type Ligne = { tache: Tache; niveau: number; enfants: number; projetee?: Projection["taches"][number] };

function construireArbre(taches: Tache[], comparer?: (a: Tache, b: Tache) => number): Ligne[] {
  const connues = new Set(taches.map((tache) => tache.cle));
  const parParent = new Map<string | null, Tache[]>();
  for (const tache of taches) {
    const parent = tache.parent && connues.has(tache.parent) ? tache.parent : null;
    const liste = parParent.get(parent) ?? [];
    liste.push(tache);
    parParent.set(parent, liste);
  }
  const lignes: Ligne[] = [];
  const ajouter = (parent: string | null, niveau: number) => {
    const enfants = (parParent.get(parent) ?? [])
      .filter((valeur) => valeur.cle !== parent)
      .slice()
      .sort(comparer);
    for (const enfant of enfants) {
      const petits = (parParent.get(enfant.cle) ?? []).filter((valeur) => valeur.cle !== enfant.cle);
      lignes.push({ tache: enfant, niveau, enfants: petits.length });
      ajouter(enfant.cle, niveau + 1);
    }
  };
  ajouter(null, 0);
  return lignes;
}

function valeurDe(ligne: Ligne, colonne: ColonneId, responsables: Record<string, string>, predecesseurs: ReadonlyMap<string, string>): string {
  const tache = ligne.tache;
  switch (colonne) {
    case "titre":
      return tache.nom.toLocaleLowerCase("fr");
    case "cle":
      return tache.cle;
    case "debut":
      return tache.debut ?? "";
    case "fin":
      return ligne.projetee?.fin_affichee ?? "";
    case "duree":
      return String(tache.duree).padStart(6, "0");
    case "avancement":
      return String(tache.avancement).padStart(3, "0");
    case "responsable":
      return (responsables[tache.responsable ?? ""] ?? tache.responsable ?? "").toLocaleLowerCase("fr");
    case "predecesseurs":
      return predecesseurs.get(tache.cle) ?? "";
  }
}

type Props = {
  taches: Tache[];
  projection?: Projection["taches"];
  responsables?: Record<string, string>;
  selection?: string | null;
  onSelection?: (cle: string, multiple?: boolean) => void;
  selectionSecondaire?: string | null;
  liaisonActive?: boolean;
  liens?: readonly { predecesseur: string; successeur: string }[];
  nomsLiens?: ReadonlyMap<string, string>;
  reveler?: { cle: string } | null;
  /** Éléments révélés hors filtre : marqués pour expliquer leur présence. */
  reveles?: ReadonlySet<string>;
  /** Double-clic ou Entrée : ouvre le détail. */
  onOuvrir?: (cle: string) => void;
  lectureSeule?: boolean;
  /** Lignes réellement visibles, repli compris, pour la chronologie. */
  onLignesChange?: (lignes: LigneVisible[]) => void;
  /**
   * Mode « split » : la table occupe le volet gauche de la grille et c'est le
   * conteneur parent qui défile verticalement, pour rester alignée ligne à
   * ligne avec la chronologie. Le défilement propre est alors horizontal seul.
   */
  modeSplit?: boolean;
  /**
   * En mode split, le sélecteur de colonnes est remis au parent pour être
   * placé dans la barre de vue, hors de l'en-tête aligné avec l'axe.
   */
  onMenuColonnes?: (menu: ReactNode) => void;
  /**
   * Clés révélées temporairement : leurs ascendants sont ouverts pour que la
   * ligne existe, sans modifier durablement le repli choisi par la personne.
   */
  revelation?: ReadonlySet<string>;
  /**
   * Jalons et prédécesseurs expliqués : les lignes tracées restent lisibles,
   * les autres sont atténuées pendant la consultation.
   */
  trace?: ReadonlySet<string>;
};

export function TaskTreeTable({
  taches,
  projection = [],
  responsables = {},
  selection = null,
  onSelection,
  selectionSecondaire,
  liaisonActive = false,
  liens,
  nomsLiens,
  reveler,
  reveles,
  onOuvrir,
  lectureSeule = false,
  onLignesChange,
  modeSplit = false,
  onMenuColonnes,
  revelation,
  trace,
}: Props) {
  const [replies, setReplies] = useState<Set<string>>(() => new Set());
  const [tri, setTri] = useState<{ colonne: ColonneId; sens: "asc" | "desc" } | null>(null);
  // L'identifiant (UUID) reste disponible sur demande, jamais affiché par défaut.
  // Dans le diagramme, le nom reste visible et les dates peuvent être ajoutées depuis Colonnes.
  const [visibles, setVisibles] = useState<ColonneId[]>(() =>
    modeSplit
      ? ["titre"]
      : COLONNES.map((colonne) => colonne.id).filter((id) => id !== "cle"),
  );
  const [largeurs, setLargeurs] = useState<Record<ColonneId, number>>(
    () =>
      Object.fromEntries(
        COLONNES.map((colonne) => [
          colonne.id,
          modeSplit && (colonne.id === "titre" || colonne.id === "debut" || colonne.id === "fin")
            ? colonne.min
            : colonne.largeur,
        ]),
      ) as Record<ColonneId, number>,
  );
  const [focus, setFocus] = useState<string | null>(selection ?? taches[0]?.cle ?? null);
  const lignesRef = useRef<HTMLTableElement | null>(null);

  const projectionParCle = useMemo(
    () => new Map(projection.map((valeur) => [valeur.cle, valeur])),
    [projection],
  );
  const { predecesseurs, parElement } = useMemo(() => {
    const entrants = new Map<string, string[]>();
    const parElement = new Map<string, string[]>();
    const ajouter = (index: Map<string, string[]>, cle: string, texte: string) => {
      const deja = index.get(cle);
      if (deja) deja.push(texte);
      else index.set(cle, [texte]);
    };
    const nom = (cle: string) => nomsLiens?.get(cle) ?? "Élément du planning";
    for (const lien of liens ?? []) {
      const sens = `${nom(lien.predecesseur)} → ${nom(lien.successeur)}`;
      ajouter(parElement, lien.predecesseur, sens);
      ajouter(parElement, lien.successeur, sens);
      ajouter(entrants, lien.successeur, nom(lien.predecesseur));
    }
    return { predecesseurs: new Map([...entrants].map(([cle, valeurs]) => [cle, valeurs.join(", ")])), parElement };
  }, [liens, nomsLiens]);

  const lignesOrdonnees = useMemo(() => {
    const comparer = tri
      ? (a: Tache, b: Tache) => {
          const signe = tri.sens === "asc" ? 1 : -1;
          const valeurA = valeurDe({ tache: a, niveau: 0, enfants: 0, projetee: projectionParCle.get(a.cle) }, tri.colonne, responsables, predecesseurs);
          const valeurB = valeurDe({ tache: b, niveau: 0, enfants: 0, projetee: projectionParCle.get(b.cle) }, tri.colonne, responsables, predecesseurs);
          return valeurA.localeCompare(valeurB, "fr", { numeric: true }) * signe;
        }
      : undefined;
    return construireArbre(taches, comparer).map((ligne) => ({
      ...ligne,
      projetee: projectionParCle.get(ligne.tache.cle),
    }));
  }, [taches, projectionParCle, tri, responsables, predecesseurs]);

  /**
   * Révélation temporaire : les ascendants des éléments demandés sont ouverts
   * à l'affichage pour que leurs lignes existent, sans toucher au repli
   * mémorisé. Au retour, `replies` reprend seul et les groupes repliés se
   * retrouvent exactement comme avant.
   */
  const repliesAffiches = useMemo(() => {
    const cles = new Set(replies);
    const cibles = new Set(revelation ?? []);
    if (reveler?.cle) cibles.add(reveler.cle);
    if (!cibles.size) return cles;
    const parents = new Map(taches.map((tache) => [tache.cle, tache.parent]));
    for (const cle of cibles) {
      let parent = parents.get(cle) ?? null;
      const vus = new Set<string>();
      while (parent && !vus.has(parent)) {
        vus.add(parent);
        cles.delete(parent);
        parent = parents.get(parent) ?? null;
      }
    }
    return cles;
  }, [replies, revelation, reveler, taches]);

  const lignesAffichees = useMemo(() => {
    const sortie: Ligne[] = [];
    const cachees = new Set<string>();
    for (const ligne of lignesOrdonnees) {
      const parent = ligne.tache.parent;
      if (parent && cachees.has(parent)) {
        cachees.add(ligne.tache.cle);
        continue;
      }
      if (parent && repliesAffiches.has(parent)) {
        cachees.add(ligne.tache.cle);
        continue;
      }
      sortie.push(ligne);
    }
    return sortie;
  }, [lignesOrdonnees, repliesAffiches]);

  const colonnes = useMemo(
    () => COLONNES.filter((colonne) => visibles.includes(colonne.id)),
    [visibles],
  );

  useLayoutEffect(() => {
    onLignesChange?.(
      lignesAffichees.map((ligne) => ({
        cle: ligne.tache.cle,
        nom: ligne.tache.nom,
        type: ligne.tache.type,
        niveau: ligne.niveau,
        debut: ligne.tache.debut,
        fin: ligne.projetee?.fin_affichee ?? null,
        avancement: ligne.tache.avancement,
        enfants: ligne.enfants,
        replie: repliesAffiches.has(ligne.tache.cle),
      })),
    );
  }, [lignesAffichees, repliesAffiches, onLignesChange]);

  // Révélation : une fois les ascendants dépliés, la ligne existe. On l'amène
  // au centre du volet sans toucher au défilement horizontal ni à la sélection.
  useLayoutEffect(() => {
    if (!reveler) return;
    const ligne = [...(lignesRef.current?.querySelectorAll<HTMLTableRowElement>("tr[data-cle]") ?? [])]
      .find(element => element.dataset.cle === reveler.cle);
    if (!ligne) return;
    const volet = ligne.closest<HTMLElement>(".gantt-table-scroll");
    if (volet) {
      const hautLigne = ligne.offsetTop;
      if (hautLigne < volet.scrollTop || hautLigne + ligne.offsetHeight > volet.scrollTop + volet.clientHeight) {
        volet.scrollTop = Math.max(0, hautLigne - volet.clientHeight / 2 + ligne.offsetHeight / 2);
      }
    }
  }, [reveler, lignesAffichees]);

  const deplacerFocus = (index: number) => {
    const cible = lignesAffichees[index];
    if (!cible) return;
    setFocus(cible.tache.cle);
    // Le focus se déplace indépendamment de la sélection dans la grille principale.
    if (!modeSplit) onSelection?.(cible.tache.cle);
    const suivant = lignesRef.current?.querySelector<HTMLTableRowElement>(`tr[data-index="${index}"]`);
    suivant?.focus();
  };

  const basculer = (cle: string) =>
    setReplies((precedent) => {
      const suivant = new Set(precedent);
      if (suivant.has(cle)) suivant.delete(cle);
      else suivant.add(cle);
      return suivant;
    });

  function auClavier(event: KeyboardEvent<HTMLTableRowElement>, index: number, ligne: Ligne) {
    const { key } = event;
    if (key === "ArrowDown") {
      event.preventDefault();
      deplacerFocus(index + 1);
    } else if (key === "ArrowUp") {
      event.preventDefault();
      deplacerFocus(index - 1);
    } else if (key === "Home") {
      event.preventDefault();
      deplacerFocus(0);
    } else if (key === "End") {
      event.preventDefault();
      deplacerFocus(lignesAffichees.length - 1);
    } else if (key === "ArrowRight" && ligne.enfants > 0) {
      event.preventDefault();
      if (replies.has(ligne.tache.cle)) basculer(ligne.tache.cle);
      else deplacerFocus(index + 1);
    } else if (key === "ArrowLeft") {
      event.preventDefault();
      if (ligne.enfants > 0 && !replies.has(ligne.tache.cle)) basculer(ligne.tache.cle);
      else if (ligne.tache.parent) deplacerFocus(lignesAffichees.findIndex((valeur) => valeur.tache.cle === ligne.tache.parent));
    } else if (key === "Enter" || key === " ") {
      event.preventDefault();
      if (liaisonActive || key === " ") onSelection?.(ligne.tache.cle, event.ctrlKey || event.metaKey);
      else if (ligne.enfants > 0 && !event.altKey && !modeSplit) basculer(ligne.tache.cle);
      else onOuvrir?.(ligne.tache.cle);
    }
  }

  function ajusterLargeur(colonne: Colonne, delta: number) {
    const largeur = Math.min(colonne.max, Math.max(colonne.min, (largeurs[colonne.id] ?? colonne.largeur) + delta));
    setLargeurs((precedent) => ({ ...precedent, [colonne.id]: largeur }));
  }

  const ordreColonnes = (colonne: Colonne, delta: number) => {
    setVisibles((precedent) => {
      const suivant = precedent.filter((valeur) => valeur !== colonne.id);
      const position = precedent.indexOf(colonne.id) + delta;
      suivant.splice(Math.max(0, Math.min(suivant.length, position)), 0, colonne.id);
      return suivant;
    });
  };

  // Mémoïsé : le parent le réaffiche dans sa barre de vue sans boucle de rendu.
  const menuColonnes = useMemo(
    () => (
      <details className="gantt-columns">
        <summary>Colonnes</summary>
        <div className="gantt-columns-menu">
          {COLONNES.map((colonne) => (
            <label key={colonne.id}>
              <input
                type="checkbox"
                checked={visibles.includes(colonne.id)}
                disabled={colonne.id === "titre"}
                onChange={(event) => {
                  const afficher = event.currentTarget.checked;
                  setVisibles((precedent) =>
                    afficher
                      ? COLONNES.map((valeur) => valeur.id).filter(
                          (valeur) => precedent.includes(valeur) || valeur === colonne.id,
                        )
                      : precedent.filter((valeur) => valeur !== colonne.id),
                  );
                }}
              />
              {colonne.libelle}
            </label>
          ))}
        </div>
      </details>
    ),
    [visibles],
  );

  // En mode split, le sélecteur de colonnes est remis au parent (barre de vue)
  // pour ne pas masquer l'en-tête aligné avec l'axe de la chronologie.
  useLayoutEffect(() => {
    if (modeSplit) onMenuColonnes?.(menuColonnes);
  }, [modeSplit, menuColonnes, onMenuColonnes]);

  return (
    <div className={modeSplit ? "gantt-table-shell gantt-table-shell--split" : "gantt-table-shell"}>
      {!modeSplit && menuColonnes}
      <div
        className={
          modeSplit
            ? "planning-table-scroll gantt-table-scroll gantt-table-scroll--split"
            : "planning-table-scroll gantt-table-scroll"
        }
      >
        <table
          ref={lignesRef}
          className="data-table compact gantt-task-table"
          role="treegrid"
          aria-label="Tâches du planning"
          aria-rowcount={lignesAffichees.length}
          aria-multiselectable={modeSplit || undefined}
        >
          <caption className="sr-only">
            Tâches, groupes et jalons. Flèches pour parcourir, gauche et droite pour replier.
          </caption>
          <colgroup>
            {colonnes.map((colonne) => (
              <col key={colonne.id} style={{ width: `${largeurs[colonne.id]}px` }} />
            ))}
          </colgroup>
          <thead>
            <tr role="row">
              {colonnes.map((colonne) => (
                <th
                  key={colonne.id}
                  scope="col"
                  role="columnheader"
                  aria-sort={
                    tri?.colonne === colonne.id ? (tri.sens === "asc" ? "ascending" : "descending") : "none"
                  }
                >
                  <span className="gantt-th">
                    <button
                      type="button"
                      className="gantt-sort"
                      onClick={() =>
                        setTri((precedent) =>
                          precedent?.colonne !== colonne.id
                            ? { colonne: colonne.id, sens: "asc" }
                            : precedent.sens === "asc"
                              ? { colonne: colonne.id, sens: "desc" }
                              : null,
                        )
                      }
                      aria-label={`Trier par ${colonne.libelle}`}
                    >
                      {colonne.libelle}
                      {tri?.colonne === colonne.id ? (tri.sens === "asc" ? " ↑" : " ↓") : ""}
                    </button>
                    <span
                      role="separator"
                      aria-orientation="vertical"
                      aria-label={`Largeur de ${colonne.libelle}`}
                      aria-valuemin={colonne.min}
                      aria-valuemax={colonne.max}
                      aria-valuenow={largeurs[colonne.id]}
                      tabIndex={0}
                      className="gantt-resize"
                      onKeyDown={(event) => {
                        if (event.key === "ArrowLeft") {
                          event.preventDefault();
                          ajusterLargeur(colonne, -20);
                        } else if (event.key === "ArrowRight") {
                          event.preventDefault();
                          ajusterLargeur(colonne, 20);
                        }
                      }}
                      onPointerDown={(event) => {
                        const depart = event.clientX;
                        const initiale = largeurs[colonne.id];
                        const bouger = (mouvement: PointerEvent) => {
                          const largeur = Math.min(
                            colonne.max,
                            Math.max(colonne.min, initiale + mouvement.clientX - depart),
                          );
                          setLargeurs((precedent) => ({ ...precedent, [colonne.id]: largeur }));
                        };
                        const finir = () => {
                          window.removeEventListener("pointermove", bouger);
                          window.removeEventListener("pointerup", finir);
                        };
                        window.addEventListener("pointermove", bouger);
                        window.addEventListener("pointerup", finir);
                      }}
                    />
                  </span>
                  <span className="gantt-column-actions">
                    <button
                      type="button"
                      className="gantt-move"
                      aria-label={`Déplacer ${colonne.libelle} vers la gauche`}
                      onClick={() => ordreColonnes(colonne, -1)}
                    >
                      ‹
                    </button>
                    <button
                      type="button"
                      className="gantt-move"
                      aria-label={`Déplacer ${colonne.libelle} vers la droite`}
                      onClick={() => ordreColonnes(colonne, 1)}
                    >
                      ›
                    </button>
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {lignesAffichees.map((ligne, index) => {
              const { tache } = ligne;
              const replie = repliesAffiches.has(tache.cle);
              const rang = tache.cle === selectionSecondaire ? 2 : tache.cle === selection && (selectionSecondaire || liaisonActive) ? 1 : null;
              const relations = parElement.get(tache.cle);
              return (
                <tr
                  key={tache.cle}
                  role="row"
                  data-cle={tache.cle}
                  data-index={index}
                  data-niveau={ligne.niveau}
                  aria-level={ligne.niveau + 1}
                  aria-expanded={ligne.enfants ? !replie : undefined}
                  aria-selected={selection === tache.cle || selectionSecondaire === tache.cle}
                  tabIndex={focus === tache.cle ? 0 : -1}
                  className={[
                    "gantt-row",
                    `gantt-row-${tache.type}`,
                    selection === tache.cle ? "is-selected" : "",
                    selectionSecondaire === tache.cle ? "is-secondary" : "",
                    reveles?.has(tache.cle) ? "is-revele" : "",
                    trace?.size && !trace.has(tache.cle) ? "is-cause-muted" : "",
                    focus === tache.cle ? "is-focused" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  onFocus={() => setFocus(tache.cle)}
                  onClick={(event) => {
                    setFocus(tache.cle);
                    event.currentTarget.focus({ preventScroll: true });
                    onSelection?.(tache.cle, event.ctrlKey || event.metaKey);
                  }}
                  onDoubleClick={() => onOuvrir?.(tache.cle)}
                  onKeyDown={(event) => auClavier(event, index, ligne)}
                >
                  {colonnes.map((colonne) => {
                    if (colonne.id === "titre") {
                      return (
                        <th key={colonne.id} scope="row" role="gridcell" className="gantt-cell-titre">
                          {rang && <span className="gantt-pair-rank" aria-label={rang === 1 ? "Départ" : "Arrivée"}>{rang}</span>}
                          {!!relations?.length && <span className="gantt-line-link" title={relations.join("\n")} aria-label={`${relations.length} ${relations.length === 1 ? "lien" : "liens"}`}>↔</span>}
                          {reveles?.has(tache.cle) && (
                            <span className="gantt-revele-tag" title="Affiché temporairement hors filtre">hors filtre</span>
                          )}
                          <span style={{ paddingInlineStart: modeSplit ? `min(${ligne.niveau * 0.75}rem, 3rem)` : `${ligne.niveau * 1.1}rem` }}>
                            {ligne.enfants > 0 && (
                              <button
                                type="button"
                                className="gantt-toggle"
                                aria-expanded={!replie}
                                aria-label={`${replie ? "Déplier" : "Replier"} ${tache.nom}`}
                                onClick={(event) => {
                                  event.stopPropagation();
                                  basculer(tache.cle);
                                }}
                              >
                                {replie ? "▸" : "▾"}
                              </button>
                            )}
                            <span className="gantt-type">{typeLibelle(tache.type)}</span>
                            <span className="gantt-nom" title={modeSplit ? tache.nom : undefined}>{tache.nom}</span>
                          </span>
                        </th>
                      );
                    }
                    const valeur =
                      colonne.id === "cle"
                        ? tache.cle
                        : colonne.id === "debut"
                          ? formatDate(tache.debut, true)
                          : colonne.id === "fin"
                            ? formatDate(ligne.projetee?.fin_affichee, true)
                            : colonne.id === "duree"
                              ? tache.type !== "tache"
                                ? "—"
                                : `${tache.duree} j`
                              : colonne.id === "avancement"
                                ? tache.type === "groupe"
                                  ? "—"
                                  : `${tache.avancement} %`
                                : colonne.id === "predecesseurs" ? predecesseurs.get(tache.cle) ?? ""
                                  : responsables[tache.responsable ?? ""] ?? tache.responsable ?? "—";
                    return (
                      <td key={colonne.id} role="gridcell" className={`gantt-cell-${colonne.id}`}>
                        {valeur}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
        {!lectureSeule && lignesAffichees.length === 0 && (
          <p className="gantt-table-vide">Aucune tâche ne correspond à ce filtre.</p>
        )}
      </div>
    </div>
  );
}
