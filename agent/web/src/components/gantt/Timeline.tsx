/**
 * Chronologie du planning (GAN-E05).
 *
 * La chronologie ne calcule pas de date : elle place en jours civils les dates
 * que la table affiche déjà. Une barre par tâche, un losange par jalon, une
 * enveloppe pour un groupe, une ligne pour aujourd'hui, et les jours chômés
 * hachurés. Les en-têtes portent les années, les mois, les semaines civiles et
 * relatives, ou les jours selon le zoom.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Tache, TypeLien } from "../../lib/gantt/types";
import { libelleType } from "./DependenciesLayer";
import {
  LARGEUR_JOUR,
  ajouterJours,
  construireEchelle,
  joursEntre,
  jourCivilLocal,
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
  onSelection?: (cle: string, multiple?: boolean) => void;
  selectionSecondaire?: string | null;
  liaisonActive?: boolean;
  onOuvrir?: (cle: string) => void;
  onBasculer?: (cle: string) => void;
  /** Défilement horizontal contrôlé par le parent, en pixels. */
  defilement?: number;
  onDefilement?: (gauche: number) => void;
  /** Hauteur d'une ligne, alignée sur la table. */
  hauteurLigne?: number;
  /** Calque dessiné sur le corps, par exemple les dépendances. */
  calque?: (echelle: Echelle, lignes: { cle: string; index: number; debut: string | null; fin: string | null }[]) => ReactNode;
  /** Clic sur la grille d'une ligne sans date : place l'élément à cette date. */
  onPlacerAuClic?: (cle: string, date: string) => void;
  onPlacer?: (ligne: LigneTimeline) => void;
  largeurDisponible?: number;
  /** Plage tracée sur la grille vide : propose une tâche couvrant la période. */
  onCreerPlage?: (debut: string, fin: string) => void;
  /** Lien tiré d'un point de liaison d'une barre vers une autre barre. */
  onLierGeste?: (predecesseur: string, successeur: string, type: TypeLien) => void;
  /** Référence choisie : barre fantôme et écart affichés sur la même ligne. */
  reference?: Map<string, { debut: string | null; fin: string | null }>;
  /**
   * Dates avant aperçu : une silhouette discrète reste à la place d'origine
   * quand la barre proposée s'est déplacée, pour montrer l'écart.
   */
  datesInitiales?: Map<string, { debut: string | null; fin: string | null }>;
  /** Ligne désignée par le parent (ouverture depuis Projet) : repère visuel. */
  cleMiseEnAvant?: string | null;
  /** Tâches du chemin critique : ligne surlignée quand la case est cochée. */
  critiques?: Set<string>;
  /** Éléments tracés (jalon et ses prédécesseurs) : les autres sont atténués. */
  trace?: ReadonlySet<string>;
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
const libelleSemaine = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", timeZone: "UTC" });

export function Timeline({
  lignes,
  debut,
  fin,
  zoom = "semaine",
  aujourdhui,
  joursChomes,
  selection = null,
  onSelection,
  selectionSecondaire,
  liaisonActive = false,
  onOuvrir,
  onBasculer,
  defilement,
  onDefilement,
  hauteurLigne = 34,
  calque,
  gestes,
  onPlacerAuClic,
  onPlacer,
  largeurDisponible,
  onCreerPlage,
  onLierGeste,
  reference,
  critiques,
  datesInitiales,
  cleMiseEnAvant,
  trace,
}: Props) {
  const corps = useRef<HTMLDivElement | null>(null);
  const aujourdhuiIso = aujourdhui ?? jourCivilLocal();
  /** Plage tracée à la souris sur la grille vide (création). */
  const [plage, setPlage] = useState<{ x0: number; x1: number } | null>(null);
  /** Lien en cours de tracé depuis un point de liaison. */
  const annulerLien = useRef<(() => void) | null>(null);
  useEffect(() => () => annulerLien.current?.(), []);
  const [lienEnCours, setLienEnCours] = useState<{
    source: string; bout: "debut" | "fin"; x: number; y: number; nomCible?: string; type?: TypeLien;
  } | null>(null);
  const plageRef = useRef<{ x0: number; x1: number; capture: boolean } | null>(null);
  /** Vrai quand la dernière interaction était un tracé de plage (pas un clic). */
  const plageTraceeRef = useRef(false);

  const echelle = useMemo(
    () => construireEchelle({ debut, fin, zoom, aujourdhui: aujourdhuiIso, joursChomes, largeurDisponible }),
    [debut, fin, zoom, aujourdhuiIso, joursChomes, largeurDisponible],
  );

  useEffect(() => {
    const defileur = corps.current;
    if (defileur && defilement !== undefined && defileur.scrollLeft !== defilement) {
      defileur.scrollLeft = defilement;
    }
  }, [defilement]);

  const largeur = echelle.totalJours * echelle.largeurJour;
  const lignesCalque = useMemo(() => lignes.map(({ cle, debut, fin }, index) => ({ cle, index, debut, fin })), [lignes]);
  const joursNonOuvres = useMemo(() => echelle.jours.filter((jour) => !jour.ouvrable).map((jour) => (
    <span key={jour.date} className="gantt-chome" style={{
      left: positionDate(echelle, jour.date), width: echelle.largeurJour,
    }} />
  )), [echelle]);
  const aujourdhuiDansEchelle =
    joursEntre(echelle.debut, aujourdhuiIso) >= 0 && joursEntre(aujourdhuiIso, echelle.fin) >= 0;
  const positionAujourdhui = positionDate(echelle, aujourdhuiIso);

  /** Abscisse en pixels dans le contenu (défilement compris) → date civile. */
  const dateDepuisX = (clientX: number): string => {
    const rect = corps.current?.getBoundingClientRect();
    const x = (rect ? clientX - rect.left : 0) + (corps.current?.scrollLeft ?? 0);
    const jour = Math.max(0, Math.min(echelle.totalJours - 1, Math.floor(x / echelle.largeurJour)));
    return ajouterJours(echelle.debut, jour);
  };
  const xDepuisDate = (date: string) => positionDate(echelle, date);

  const SEUIL_PX = 5;

  function commencerPlage(event: React.PointerEvent<HTMLDivElement>) {
    if (!onCreerPlage || event.button !== 0) return;
    if ((event.target as HTMLElement).closest(".gantt-barre")) return;
    const rect = corps.current?.getBoundingClientRect();
    const x = (rect ? event.clientX - rect.left : 0) + (corps.current?.scrollLeft ?? 0);
    plageRef.current = { x0: x, x1: x, capture: false };
    setPlage({ x0: x, x1: x });
    // Pas de capture immédiate : un simple clic doit rester un clic sur la ligne.
  }

  function bougerPlage(event: React.PointerEvent<HTMLDivElement>) {
    if (!plageRef.current) return;
    const rect = corps.current?.getBoundingClientRect();
    const x = (rect ? event.clientX - rect.left : 0) + (corps.current?.scrollLeft ?? 0);
    // Capture au-delà du seuil : le geste devient un tracé de plage, plus un clic.
    if (!plageRef.current.capture && Math.abs(x - plageRef.current.x0) >= SEUIL_PX) {
      (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
      plageRef.current.capture = true;
    }
    plageRef.current = { ...plageRef.current, x1: x };
    setPlage({ x0: plageRef.current.x0, x1: x });
    // Défilement assisté aux bords pendant le tracé.
    if (corps.current && rect) {
      if (event.clientX < rect.left + 24) corps.current.scrollLeft -= echelle.largeurJour;
      else if (event.clientX > rect.right - 24) corps.current.scrollLeft += echelle.largeurJour;
    }
  }

  function terminerPlage(event: React.PointerEvent<HTMLDivElement>) {
    const trace = plageRef.current;
    plageRef.current = null;
    setPlage(null);
    if (!trace || !onCreerPlage) return;
    const x0 = Math.min(trace.x0, trace.x1);
    const x1 = Math.max(trace.x0, trace.x1);
    if (x1 - x0 < echelle.largeurJour) return; // simple clic : rien à créer
    plageTraceeRef.current = true;
    const debut = ajouterJours(echelle.debut, Math.max(0, Math.floor(x0 / echelle.largeurJour)));
    const fin = ajouterJours(echelle.debut, Math.min(echelle.totalJours - 1, Math.floor(x1 / echelle.largeurJour)));
    if (fin >= debut) onCreerPlage(debut, fin);
    void event;
  }

  function commencerLien(cle: string, bout: "debut" | "fin", event: React.PointerEvent) {
    if (!onLierGeste || liaisonActive || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const origine = { x: event.clientX, y: event.clientY };
    const deplace = (mouvement: PointerEvent) => Math.hypot(mouvement.clientX - origine.x, mouvement.clientY - origine.y) >= 5;
    const trouverCible = (mouvement: PointerEvent) => {
      const element = (mouvement.target as HTMLElement | null)?.closest?.(".gantt-timeline-ligne") ??
        document.elementFromPoint?.(mouvement.clientX, mouvement.clientY)?.closest(".gantt-timeline-ligne");
      const ligne = lignes.find(valeur => valeur.cle === (element as HTMLElement | null)?.dataset.cle);
      if (!ligne || ligne.cle === cle || ligne.type === "groupe") return null;
      const barre = element?.querySelector(".gantt-barre")?.getBoundingClientRect();
      const termine = !!barre && mouvement.clientX > barre.left + barre.width / 2;
      const type: TypeLien = bout === "fin" ? termine ? 3 : 2 : termine ? 4 : 1;
      return { ligne, type };
    };
    const bouger = (mouvement: PointerEvent) => {
      const r = corps.current?.getBoundingClientRect();
      const mx = (r ? mouvement.clientX - r.left : 0) + (corps.current?.scrollLeft ?? 0);
      const ligne = (mouvement.target as HTMLElement | null)?.closest?.(".gantt-timeline-ligne") as HTMLElement | null;
      const my = ligne ? ligne.offsetTop + hauteurLigne / 2 : (r ? mouvement.clientY - r.top : 0);
      if (deplace(mouvement)) {
        const cible = trouverCible(mouvement);
        setLienEnCours({ source: cle, bout, x: mx, y: my, nomCible: cible?.ligne.nom, type: cible?.type });
      }
    };
    const nettoyer = () => {
      window.removeEventListener("pointermove", bouger);
      window.removeEventListener("pointerup", finir);
      window.removeEventListener("pointercancel", nettoyer);
      window.removeEventListener("keydown", echapper, true);
      annulerLien.current = null;
      setLienEnCours(null);
    };
    const echapper = (touche: KeyboardEvent) => {
      if (touche.key === "Escape") { touche.stopPropagation(); nettoyer(); }
    };
    const finir = (mouvement: PointerEvent) => {
      nettoyer();
      if (!deplace(mouvement)) return;
      const cible = trouverCible(mouvement);
      if (cible) onLierGeste(cle, cible.ligne.cle, cible.type);
    };
    window.addEventListener("pointermove", bouger);
    window.addEventListener("pointerup", finir);
    window.addEventListener("pointercancel", nettoyer);
    window.addEventListener("keydown", echapper, true);
    annulerLien.current = nettoyer;
  }

  const lignesEnTete: string[] =
    zoom === "jour"
      ? ["annees", "mois", "jours"]
      : zoom === "semaine"
        ? ["semaines"]
        : zoom === "mois"
          ? ["annees", "mois"]
          : ["annees"];

  return (
    <section className="gantt-timeline" aria-label="Chronologie du planning">
      <div
        className="gantt-timeline-scroll"
        ref={corps}
        tabIndex={0}
        role="group"
        aria-label="Défilement de la chronologie"
        onKeyDown={(event) => {
          if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
          if (event.target !== event.currentTarget || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
          event.preventDefault();
          const sens = event.key === "ArrowLeft" ? -1 : 1;
          event.currentTarget.scrollLeft += sens * Math.max(40, echelle.largeurJour);
        }}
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
                    {libelleSemaine.format(new Date(semaine.debut))}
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

          <div
            className="gantt-timeline-corps"
            onPointerDown={onCreerPlage && !liaisonActive ? commencerPlage : undefined}
            onPointerMove={(event) => {
              if (plageRef.current) bougerPlage(event);
              else gestes?.bouger(event.clientX);
            }}
            onPointerUp={terminerPlage}
            onClick={(event) => {
              // Clic simple sur la grille d'une ligne sans date : placer à cette date.
              if (plageTraceeRef.current) {
                plageTraceeRef.current = false;
                return;
              }
              if (!onPlacerAuClic) return;
              const depuisCible = (event.target as HTMLElement).closest(".gantt-timeline-ligne");
              const ligneEl =
                depuisCible ??
                (document
                  .elementFromPoint?.(event.clientX, event.clientY)
                  ?.closest(".gantt-timeline-ligne") as HTMLElement | null);
              const cle = ligneEl?.getAttribute("data-cle");
              const ligne = lignes.find((l) => l.cle === cle);
              if (!liaisonActive && !event.ctrlKey && !event.metaKey && ligne && !ligne.debut) onPlacerAuClic(ligne.cle, dateDepuisX(event.clientX));
            }}
          >
            {plage && (
              <div
                className="gantt-plage"
                aria-hidden="true"
                style={{
                  left: `${Math.min(plage.x0, plage.x1)}px`,
                  width: `${Math.max(1, Math.abs(plage.x1 - plage.x0))}px`,
                }}
              />
            )}
            {lienEnCours && (() => {
              const source = lignes.find((l) => l.cle === lienEnCours.source);
              const x0 = lienEnCours.bout === "debut"
                ? xDepuisDate(source?.debut ?? echelle.debut)
                : xDepuisDate(source?.fin ?? source?.debut ?? echelle.debut) + echelle.largeurJour;
              return (
                <svg
                  aria-hidden="true"
                  style={{ position: "absolute", inset: 0, width: `${largeur}px`, height: `${lignes.length * hauteurLigne}px`, overflow: "visible", pointerEvents: "none", zIndex: 4 }}
                >
                  <path
                    className="gantt-lien-apercu"
                    d={`M ${x0} ${lignes.findIndex(ligne => ligne.cle === lienEnCours.source) * hauteurLigne + hauteurLigne / 2} H ${lienEnCours.x + 8} V ${lienEnCours.y} H ${lienEnCours.x}`}
                  />
                  {lienEnCours.nomCible && lienEnCours.type && (
                    <text className="gantt-lien-cible-texte" x={Math.max(3, lienEnCours.x + 12)} y={Math.max(13, lienEnCours.y - 7)}>
                      {lienEnCours.nomCible} · {libelleType(lienEnCours.type)}
                    </text>
                  )}
                </svg>
              );
            })()}
            {joursNonOuvres.length > 0 && (
              <div className="gantt-timeline-chomes" aria-hidden="true">
                {joursNonOuvres}
              </div>
            )}

            {calque && (
              <div className="gantt-timeline-calque" aria-hidden={false}>
                {calque(echelle, lignesCalque)}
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
              const deplacable = !!gestes && !liaisonActive && ligne.type !== "groupe";
              const secondaire = ligne.cle === selectionSecondaire;
              const critique = critiques?.has(ligne.cle) ?? false;
              const refLigne = reference?.get(ligne.cle);
              const initiale = datesInitiales?.get(ligne.cle);
              // Silhouette des dates d'origine : seulement quand l'aperçu déplace
              // ou allonge la barre ; une tâche inchangée n'a pas de doublon.
              const deplacee = !!initiale?.debut &&
                (initiale.debut !== debutLigne || (initiale.fin ?? null) !== (finLigne ?? null));
              // Écart en jours civils entre la référence et la date affichée (aperçu compris).
              const ecartJours =
                reference && refLigne?.debut && debutLigne
                  ? joursEntre(refLigne.debut, debutLigne)
                  : null;
              return (
                <div
                  key={ligne.cle}
                  role="row"
                  aria-level={ligne.niveau + 1}
                  aria-selected={selectionnee || secondaire}
                  data-cle={ligne.cle}
                  className={[
                    "gantt-timeline-ligne",
                    selectionnee ? "is-selected" : "",
                    secondaire ? "is-secondary" : "",
                    cleMiseEnAvant === ligne.cle ? "is-focus" : "",
                    gestes?.enCours === ligne.cle ? "is-geste" : "",
                    critique ? "is-critique" : "",
                    trace?.size && !trace.has(ligne.cle) ? "is-cause-muted" : "",
                    `gantt-timeline-${ligne.type}`,
                  ]
                    .filter(Boolean)
                    .join(" ")}
                  style={{ height: `${hauteurLigne}px` }}
                  onClick={(event) => onSelection?.(ligne.cle, event.ctrlKey || event.metaKey)}
                  onDoubleClick={(event) => { if (!liaisonActive && !event.defaultPrevented) onOuvrir?.(ligne.cle); }}
                  onKeyDown={(event) => {
                    if (event.key === "Escape" && gestes?.enCours) {
                      event.preventDefault();
                      gestes.annuler();
                    }
                  }}
                >
                  {gestes?.enCours === ligne.cle && debutLigne && finLigne && (
                    <span className="gantt-geste-date" aria-hidden="true">
                      {format(debutLigne)} → {format(finLigne)}
                    </span>
                  )}
                  {deplacee && initiale?.debut && (
                    <span
                      className="gantt-barre-initiale"
                      aria-hidden="true"
                      style={{
                        left: `${positionDate(echelle, initiale.debut)}px`,
                        width: `${Math.max(
                          echelle.largeurJour,
                          (joursEntre(initiale.debut, initiale.fin ?? initiale.debut) + 1) * echelle.largeurJour,
                        )}px`,
                      }}
                      title={`Dates initiales : ${format(initiale.debut)} → ${format(initiale.fin ?? initiale.debut)}`}
                    />
                  )}
                  {refLigne?.debut && refLigne.fin && (
                    <span
                      className="gantt-barre-reference"
                      aria-hidden="true"
                      style={{
                        left: `${positionDate(echelle, refLigne.debut)}px`,
                        width: `${Math.max(
                          echelle.largeurJour,
                          (joursEntre(refLigne.debut, refLigne.fin) + 1) * echelle.largeurJour,
                        )}px`,
                      }}
                    />
                  )}
                  {reference && (
                    <span
                      className={
                        ecartJours === null
                          ? "gantt-ecart gantt-ecart-hors"
                          : ecartJours === 0
                            ? "gantt-ecart gantt-ecart-ok"
                            : "gantt-ecart gantt-ecart-decale"
                      }
                    >
                      {!refLigne
                        ? "hors référence"
                        : ecartJours === null
                          ? "sans date"
                          : ecartJours === 0
                            ? "à l'heure"
                            : `${ecartJours > 0 ? "+" : ""}${ecartJours} j`}
                    </span>
                  )}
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
                        if (!deplacable || event.ctrlKey || event.metaKey || event.button !== 0) return;
                        event.preventDefault();
                        event.currentTarget.setPointerCapture?.(event.pointerId);
                        gestes.commencer(ligne.cle, "deplacer", event.clientX);
                      }}
                      onPointerCancel={() => gestes?.annuler()}
                      onPointerUp={() => gestes?.terminer()}
                    >
                      {onLierGeste && !liaisonActive && ligne.type !== "groupe" && (
                        <>
                          <button
                            type="button"
                            tabIndex={-1}
                            className="gantt-barre-lien"
                            data-bout="debut"
                            aria-label={`Point de liaison début de ${ligne.nom}`}
                            onPointerDown={(event) => commencerLien(ligne.cle, "debut", event)}
                            onClick={(event) => event.stopPropagation()}
                          />
                          <button
                            type="button"
                            tabIndex={-1}
                            className="gantt-barre-lien"
                            data-bout="fin"
                            aria-label={`Point de liaison fin de ${ligne.nom}`}
                            onPointerDown={(event) => commencerLien(ligne.cle, "fin", event)}
                            onClick={(event) => event.stopPropagation()}
                          />
                        </>
                      )}
                      {ligne.type === "tache" && ligne.avancement > 0 && (
                        <span
                          className="gantt-barre-avancement"
                          style={{ width: `${Math.min(100, Math.max(0, ligne.avancement))}%` }}
                        />
                      )}
                      {deplacable && ligne.type === "tache" && (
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
                  ) : onPlacer ? (
                    <button type="button" className="gantt-barre-absente gantt-placer"
                      aria-label={`Placer ${ligne.nom}`}
                      onPointerDown={(event) => event.stopPropagation()}
                      onClick={(event) => { event.stopPropagation(); if (liaisonActive || event.ctrlKey || event.metaKey) onSelection?.(ligne.cle, event.ctrlKey || event.metaKey); else onPlacer(ligne); }}>
                      Placer
                    </button>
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
