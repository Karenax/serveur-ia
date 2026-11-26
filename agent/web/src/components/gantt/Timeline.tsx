/**
 * Chronologie du planning (GAN-E05).
 *
 * La chronologie ne calcule pas de date : elle place en jours civils les dates
 * que la table affiche déjà. Une barre par tâche, un losange par jalon, une
 * enveloppe pour un groupe, une ligne pour aujourd'hui, et les jours chômés
 * hachurés. Les en-têtes portent les années, les mois, les semaines civiles et
 * relatives, ou les jours selon le zoom.
 */
import { useEffect, useMemo, useRef, type ReactNode } from "react";
import type { Tache } from "../../lib/gantt/types";
import {
  LARGEUR_JOUR,
  construireEchelle,
  joursEntre,
  positionDate,
  type Echelle,
  type Zoom,
} from "../../lib/gantt/timeScale";

export type LigneTimeline = {
  cle: string;
  nom: string;
  type: Tache["type"];
  niveau: number;
  debut: string | null;
  fin: string | null;
  avancement: number;
  enfants?: number;
  replie?: boolean;
};

type Props = {
  lignes: LigneTimeline[];
  debut: string;
  fin: string;
  zoom?: Zoom;
  aujourdhui?: string;
  joursChomes?: Set<string>;
  selection?: string | null;
  onSelection?: (cle: string) => void;
  onBasculer?: (cle: string) => void;
  /** Défilement horizontal contrôlé par le parent, en pixels. */
  defilement?: number;
  onDefilement?: (gauche: number) => void;
  /** Hauteur d'une ligne, alignée sur la table. */
  hauteurLigne?: number;
  /** Calque dessiné sur le corps, par exemple les dépendances. */
  calque?: (echelle: Echelle, lignes: { cle: string; index: number; debut: string | null; fin: string | null }[]) => ReactNode;
  /** Gestes de déplacement et de redimensionnement, fournis par le parent. */
  gestes?: {
    /** Bornes affichées pendant le geste : début et fin déplacés ensemble. */
    projection: (ligne: LigneTimeline) => { debut: string | null; fin: string | null };
    commencer: (cle: string, mode: "deplacer" | "redimensionner", abscisse: number) => void;
    bouger: (abscisse: number) => void;
    terminer: () => void;
    annuler: () => void;
    enCours: string | null;
  };
};

const format = (date: string) => date.split("-").reverse().slice(0, 2).join("/");

export function Timeline({
  lignes,
  debut,
  fin,
  zoom = "semaine",
  aujourdhui,
  joursChomes,
  selection = null,
  onSelection,
  onBasculer,
  defilement,
  onDefilement,
  hauteurLigne = 34,
  calque,
  gestes,
}: Props) {
  const corps = useRef<HTMLDivElement | null>(null);
  const aujourdhuiIso = aujourdhui ?? new Date().toISOString().slice(0, 10);

  const echelle = useMemo(
    () => construireEchelle({ debut, fin, zoom, aujourdhui: aujourdhuiIso, joursChomes }),
    [debut, fin, zoom, aujourdhuiIso, joursChomes],
  );

  useEffect(() => {
    if (defilement === undefined) return;
    if (corps.current) corps.current.scrollLeft = defilement;
  }, [defilement]);

  const largeur = echelle.totalJours * echelle.largeurJour;
  const aujourdhuiDansEchelle =
    joursEntre(echelle.debut, aujourdhuiIso) >= 0 && joursEntre(aujourdhuiIso, echelle.fin) >= 0;
  const positionAujourdhui = positionDate(echelle, aujourdhuiIso);

  const lignesEnTete: string[] =
    zoom === "jour"
      ? ["annees", "mois", "jours"]
      : zoom === "semaine"
        ? ["annees", "mois", "semaines"]
        : zoom === "mois"
          ? ["annees", "mois"]
          : ["annees"];

  return (
    <section className="gantt-timeline" aria-label="Chronologie du planning">
      <div
        className="gantt-timeline-scroll"
        ref={corps}
        onScroll={(event) => onDefilement?.(event.currentTarget.scrollLeft)}
      >
        <div className="gantt-timeline-contenu" style={{ width: `${largeur}px` }}>
          <div className="gantt-timeline-entetes" role="presentation">
            {lignesEnTete.includes("annees") && (
              <div className="gantt-entete gantt-entete-annees">
                {echelle.annees.map((annee) => (
                  <span
                    key={annee.cle}
                    className="gantt-entete-cellule"
                    style={{ width: `${annee.jours * echelle.largeurJour}px` }}
                  >
                    {annee.annee}
                  </span>
                ))}
              </div>
            )}
            {lignesEnTete.includes("mois") && (
              <div className="gantt-entete gantt-entete-mois">
                {echelle.mois.map((mois) => (
                  <span
                    key={mois.cle}
                    className="gantt-entete-cellule"
                    style={{ width: `${mois.jours * echelle.largeurJour}px` }}
                    title={mois.libelle}
                  >
                    {echelle.largeurJour >= 10 ? mois.libelle : mois.libelle.slice(0, 4)}
                  </span>
                ))}
              </div>
            )}
            {lignesEnTete.includes("semaines") && (
              <div className="gantt-entete gantt-entete-semaines">
                {echelle.semaines.map((semaine) => (
                  <span
                    key={semaine.cle}
                    className="gantt-entete-cellule"
                    style={{ width: `${semaine.jours * echelle.largeurJour}px` }}
                    title={`Semaine ${semaine.numero} · semaine ${semaine.relative} du projet`}
                  >
                    S{semaine.numero}
                    <small>P{semaine.relative}</small>
                  </span>
                ))}
              </div>
            )}
            {lignesEnTete.includes("jours") && (
              <div className="gantt-entete gantt-entete-jours">
                {echelle.jours.map((jour) => (
                  <span
                    key={jour.date}
                    className={[
                      "gantt-entete-cellule",
                      "gantt-jour",
                      jour.ouvrable ? "" : "gantt-jour-chome",
                      joursChomes?.has(jour.date) ? "gantt-jour-ferie" : "",
                      jour.aujourdhui ? "gantt-jour-aujourdhui" : "",
                    ]
                      .filter(Boolean)
                      .join(" ")}
                    style={{ width: `${echelle.largeurJour}px` }}
                    title={joursChomes?.has(jour.date) ? `${format(jour.date)} · jour férié` : undefined}
                    aria-label={`${format(jour.date)}${joursChomes?.has(jour.date) ? " férié" : jour.ouvrable ? "" : " chômé"}`}
                  >
                    {new Date(`${jour.date}T00:00:00Z`).getUTCDate()}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="gantt-timeline-corps">
            {echelle.jours.some((jour) => !jour.ouvrable) && (
              <div className="gantt-timeline-chomes" aria-hidden="true">
                {echelle.jours
                  .filter((jour) => !jour.ouvrable)
                  .map((jour) => (
                    <span
                      key={jour.date}
                      className="gantt-chome"
                      style={{
                        left: `${positionDate(echelle, jour.date)}px`,
                        width: `${echelle.largeurJour}px`,
                      }}
                    />
                  ))}
              </div>
            )}

            {calque && (
              <div className="gantt-timeline-calque" aria-hidden={false}>
                {calque(
                  echelle,
                  lignes.map((ligne, index) => ({
                    cle: ligne.cle,
                    index,
                    debut: ligne.debut,
                    fin: ligne.fin,
                  })),
                )}
              </div>
            )}

            {aujourdhuiDansEchelle && (
              <div
                className="gantt-timeline-aujourdhui"
                style={{ left: `${positionAujourdhui}px` }}
                aria-hidden="true"
              />
            )}

            {lignes.map((ligne) => {
              const selectionnee = selection === ligne.cle;
              // La barre couvre les jours civils du début à la fin affichée
              // incluse : la fin vient de la projection (jours ouvrés déjà
              // traduits en calendrier), jamais d'un calcul calendaire sur la
              // seule durée. Pendant un geste, le parent fournit les deux
              // bornes déplacées.
              const vue = gestes?.projection(ligne);
              const debutLigne = vue ? vue.debut : ligne.debut;
              const finLigne = vue ? vue.fin : ligne.fin;
              const deplacable = !!gestes && ligne.type !== "groupe";
              return (
                <div
                  key={ligne.cle}
                  role="row"
                  aria-level={ligne.niveau + 1}
                  aria-selected={selectionnee}
                  data-cle={ligne.cle}
                  className={[
                    "gantt-timeline-ligne",
                    selectionnee ? "is-selected" : "",
                    gestes?.enCours === ligne.cle ? "is-geste" : "",
                    `gantt-timeline-${ligne.type}`,
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  style={{ height: `${hauteurLigne}px` }}
                  onClick={() => onSelection?.(ligne.cle)}
                  onKeyDown={(event) => {
                    if (event.key === "Escape" && gestes?.enCours) {
                      event.preventDefault();
                      gestes.annuler();
                    }
                  }}
                >
                  {debutLigne && finLigne ? (
                    <span
                      className="gantt-barre"
                      style={{
                        left: `${positionDate(echelle, debutLigne)}px`,
                        width: `${Math.max(
                          echelle.largeurJour,
                          (joursEntre(debutLigne, finLigne) + 1) * echelle.largeurJour,
                        )}px`,
                      }}
                      title={`${ligne.nom} · ${format(debutLigne)} → ${format(finLigne)}${
                        ligne.type === "groupe" ? "" : ` · ${ligne.avancement} %`
                      }`}
                      aria-label={`${ligne.nom}, du ${format(debutLigne)} au ${format(finLigne)}${
                        ligne.type === "jalon"
                          ? ", jalon"
                          : ligne.type === "groupe"
                            ? ", groupe"
                            : `, avancement ${ligne.avancement} pour cent`
                      }`}
                      onPointerDown={(event) => {
                        if (!deplacable) return;
                        event.preventDefault();
                        event.currentTarget.setPointerCapture?.(event.pointerId);
                        gestes.commencer(ligne.cle, "deplacer", event.clientX);
                      }}
                      onPointerMove={(event) => gestes?.bouger(event.clientX)}
                      onPointerUp={() => gestes?.terminer()}
                    >
                      {ligne.type === "tache" && ligne.avancement > 0 && (
                        <span
                          className="gantt-barre-avancement"
                          style={{ width: `${Math.min(100, Math.max(0, ligne.avancement))}%` }}
                        />
                      )}
                      {deplacable && (
                        <span
                          className="gantt-barre-poignee"
                          role="separator"
                          aria-orientation="vertical"
                          aria-label={`Allonger ou raccourcir ${ligne.nom}`}
                          onPointerDown={(event) => {
                            event.preventDefault();
                            event.stopPropagation();
                            gestes.commencer(ligne.cle, "redimensionner", event.clientX);
                          }}
                        />
                      )}
                    </span>
                  ) : (
                    <span className="gantt-barre-absente" aria-label={`${ligne.nom}, à placer`}>
                      À placer
                    </span>
                  )}
                  {ligne.enfants && onBasculer ? (
                    <button
                      type="button"
                      className="gantt-timeline-toggle"
                      aria-label={`${ligne.replie ? "Déplier" : "Replier"} ${ligne.nom}`}
                      aria-expanded={!ligne.replie}
                      onClick={(event) => {
                        event.stopPropagation();
                        onBasculer?.(ligne.cle);
                      }}
                    >
                      {ligne.replie ? "+" : "−"}
                    </button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}

/** Largeur d'une journée au zoom courant, utile au parent pour ses calculs. */
export const largeurJour = (zoom: Zoom) => LARGEUR_JOUR[zoom];
