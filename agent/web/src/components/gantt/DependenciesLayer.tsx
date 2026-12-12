/**
 * Calque des dépendances (GAN-E06).
 *
 * Le calque se superpose à la chronologie et relie les barres par des arêtes
 * orientées du prédécesseur vers le successeur. Une arête dont une extrémité est
 * repliée n'est pas dessinée : elle est comptée, et l'écran peut le dire, plutôt
 * que de tracer une flèche vers une ligne absente.
 */
import { memo } from "react";
import type { Lien, TypeLien } from "../../lib/gantt/types";
import { positionDate, type Echelle } from "../../lib/gantt/timeScale";

export type LigneLien = {
  cle: string;
  /** Rang de la ligne dans la table visible, pour l'ordonnée. */
  index: number;
  debut: string | null;
  fin: string | null;
};

type Props = {
  echelle: Echelle;
  lignes: LigneLien[];
  liens: Lien[];
  hauteurLigne?: number;
  selection?: string | null;
  onSelection?: (cle: string) => void;
  onOuvrir?: (lien: Lien, declencheur?: HTMLElement) => void;
  noms?: ReadonlyMap<string, string>;
  lignesFiltrees?: ReadonlySet<string>;
  dates?: ReadonlyMap<string, string | null>;
  liensProposes?: ReadonlySet<string>;
};

const LIBELLES: Record<TypeLien, string> = {
  1: "Début-début",
  2: "Fin-début",
  3: "Fin-fin",
  4: "Début-fin",
};

export const libelleType = (type: TypeLien) => LIBELLES[type] ?? "Fin-début";

/** Clé stable d'un lien, dans le même ordre que le serveur. */
export const cleLien = (lien: Pick<Lien, "predecesseur" | "successeur">) =>
  `${lien.predecesseur}->${lien.successeur}`;

function extremes(
  lien: Lien,
  lignes: Map<string, LigneLien>,
  echelle: Echelle,
  hauteur: number,
): { x1: number; y1: number; x2: number; y2: number } | null {
  const source = lignes.get(lien.predecesseur);
  const cible = lignes.get(lien.successeur);
  if (!source || !cible) return null;
  const debutSource = source.debut;
  const finSource = source.fin ?? source.debut;
  const debutCible = cible.debut;
  const finCible = cible.fin ?? cible.debut;
  if (!debutSource || !finSource || !debutCible || !finCible) return null;
  const largeurJour = echelle.largeurJour;
  const x1 =
    lien.type === 1 || lien.type === 4
      ? positionDate(echelle, debutSource)
      : positionDate(echelle, finSource) + largeurJour;
  const x2 =
    lien.type === 3 || lien.type === 4
      ? positionDate(echelle, finCible) + largeurJour
      : positionDate(echelle, debutCible);
  return {
    x1,
    y1: source.index * hauteur + hauteur / 2,
    x2,
    y2: cible.index * hauteur + hauteur / 2,
  };
}

/**
 * Chemin en trois segments : sortie horizontale, descente verticale, entrée
 * horizontale. Le sens est donné par la flèche, jamais par la seule couleur.
 */
function chemin(x1: number, y1: number, x2: number, y2: number): string {
  const sortie = x1 + 10;
  const entree = Math.max(sortie + 6, x2 - 6);
  return `M ${x1} ${y1} H ${sortie} V ${y2} H ${entree}`;
}

export const DependenciesLayer = memo(function DependenciesLayer({
  echelle,
  lignes,
  liens,
  hauteurLigne = 32,
  selection = null,
  onSelection,
  onOuvrir,
  noms,
  lignesFiltrees,
  dates,
  liensProposes,
}: Props) {
  const index = new Map(lignes.map((ligne) => [ligne.cle, ligne]));
  const visibles = liens
    .map((lien) => ({ lien, points: extremes(lien, index, echelle, hauteurLigne) }))
    .filter((valeur): valeur is { lien: Lien; points: NonNullable<ReturnType<typeof extremes>> } => !!valeur.points);
  const clesVisibles = new Set(visibles.map(({ lien }) => cleLien(lien)));
  const raisons = new Map<string, number>();
  for (const lien of liens) {
    if (clesVisibles.has(cleLien(lien))) continue;
    const extremites = [lien.predecesseur, lien.successeur];
    const raison = extremites.some(cle => dates?.has(cle) && !dates.get(cle)) ? "sans date"
      : extremites.some(cle => index.has(cle) && !index.get(cle)?.debut) ? "sans date"
      : extremites.some(cle => lignesFiltrees?.has(cle)) ? "avec un élément filtré" : "dans un groupe replié";
    raisons.set(raison, (raisons.get(raison) ?? 0) + 1);
  }

  return (
    <div className="gantt-dependances">
      <svg
        className="gantt-dependances-calque"
        role="group"
        aria-label="Dépendances entre tâches"
        width={echelle.totalJours * echelle.largeurJour}
        height={lignes.length * hauteurLigne}
      >
        <defs>
          {(["1", "2", "3", "4"] as const).map((type) => (
            <marker
              key={type}
              id={`gantt-fleche-${type}`}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" className={`gantt-fleche gantt-fleche-${type}`} />
            </marker>
          ))}
        </defs>
        {visibles.map(({ lien, points }) => {
          const cle = cleLien(lien);
          return (
            <g
              key={`${cle}-${lien.type}`}
              className={[
                "gantt-arete",
                `gantt-arete-${lien.type}`,
                lien.fermete === "souple" ? "gantt-arete-souple" : "",
                selection === cle ? "is-selected" : "",
                liensProposes?.has(cle) ? "is-proposed" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              onClick={() => onSelection?.(cle)}
              onDoubleClick={() => onOuvrir?.(lien)}
            >
              <title>
                {`${noms?.get(lien.predecesseur) ?? "Prédécesseur"} → ${noms?.get(lien.successeur) ?? "Successeur"} · ${libelleType(lien.type)}${
                  lien.decalage ? ` · décalage ${lien.decalage} j` : ""
                }${lien.fermete === "souple" ? " · souple" : ""}`}
              </title>
              <path className="gantt-arete-cible" d={chemin(points.x1, points.y1, points.x2, points.y2)} />
              <path
                d={chemin(points.x1, points.y1, points.x2, points.y2)}
                markerEnd={`url(#gantt-fleche-${lien.type})`}
                className="gantt-arete-trait"
              />
            </g>
          );
        })}
      </svg>
      {raisons.size > 0 && (
        <p className="gantt-dependances-note" role="status">
          {[...raisons].map(([raison, nombre]) => `${nombre} ${nombre === 1 ? "lien" : "liens"} ${raison}`).join(" · ")}. Consultez les propriétés des éléments concernés.
        </p>
      )}
    </div>
  );
});
