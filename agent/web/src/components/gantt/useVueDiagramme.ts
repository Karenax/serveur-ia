import { useEffect, useRef, useState } from "react";
import type { Zoom } from "../../lib/gantt/timeScale";
import { chargerReglages, enregistrerReglages } from "../../lib/gantt/viewPreferences";

export const stockageVue = (): Pick<Storage, "getItem" | "setItem"> | null => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
};

/** Préférences d'affichage de l'espace Gantt, mémorisées par projet et opérateur. */
type VueDiagramme = { zoom: Zoom; largeurGauche: number; detailComplet: boolean };

const VUE_DIAGRAMME_VIDE: VueDiagramme = { zoom: "semaine", largeurGauche: 0, detailComplet: false };

// Les versions antérieures ne connaissaient pas `detailComplet` : la relecture
// complète les champs absents par leur défaut et garde le zoom et la largeur.
const vueDiagrammeValide = (valeur: unknown): valeur is VueDiagramme => {
  if (!valeur || typeof valeur !== "object") return false;
  const v = valeur as Record<string, unknown>;
  return (
    (v.zoom === "jour" || v.zoom === "semaine" || v.zoom === "mois" || v.zoom === "annee") &&
    typeof v.largeurGauche === "number" &&
    Number.isFinite(v.largeurGauche)
  );
};

export const LARGEUR_LISTE_MIN = 200;
const LARGEUR_LISTE_MAX = 560;
const LARGEUR_LISTE_DEFAUT = 260;

function lireVue(projectId: string, operateur: string) {
  const stockage = stockageVue();
  return stockage
    ? chargerReglages(stockage, projectId, operateur, "diagramme-vue", VUE_DIAGRAMME_VIDE, vueDiagrammeValide)
    : { ...VUE_DIAGRAMME_VIDE };
}

export function useVueDiagramme(projectId: string, operateur: string, largeurDiagramme: number) {
  const [vueDiagramme, setVueDiagramme] = useState(() => lireVue(projectId, operateur));
  const detacherSeparateur = useRef<(() => void) | null>(null);
  useEffect(() => {
    setVueDiagramme(lireVue(projectId, operateur));
    return () => { detacherSeparateur.current?.(); };
  }, [projectId, operateur]);
  const zoom = vueDiagramme.zoom;
  const detailComplet = vueDiagramme.detailComplet;
  const largeurGaucheMax = largeurDiagramme > 0
    ? Math.max(LARGEUR_LISTE_MIN, Math.min(LARGEUR_LISTE_MAX, Math.floor(largeurDiagramme * 0.48)))
    : LARGEUR_LISTE_MAX;
  const bornerLargeur = (largeur: number) =>
    Math.round(Math.min(largeurGaucheMax, Math.max(LARGEUR_LISTE_MIN, largeur)));
  const largeurGauche = bornerLargeur(vueDiagramme.largeurGauche || LARGEUR_LISTE_DEFAUT);
  const memoriserVue = (valeur: VueDiagramme) => {
    setVueDiagramme(valeur);
    const stockage = stockageVue();
    if (stockage) enregistrerReglages(stockage, projectId, operateur, "diagramme-vue", valeur);
  };
  const setZoom = (nouveau: Zoom) => memoriserVue({ zoom: nouveau, largeurGauche: vueDiagramme.largeurGauche, detailComplet });
  const setDetailComplet = (actif: boolean) => memoriserVue({ zoom, largeurGauche: vueDiagramme.largeurGauche, detailComplet: actif });
  /** Séparateur réglable au pointeur ; les flèches gauche/droite l'ajustent au clavier. */
  function ajusterLargeurGauche(delta: number) {
    memoriserVue({
      zoom,
      largeurGauche: bornerLargeur(largeurGauche + delta),
      detailComplet,
    });
  }

  function commencerSeparateur(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.focus({ preventScroll: true });
    detacherSeparateur.current?.();
    const depart = event.clientX;
    const initial = largeurGauche;
    let largeur = initial;
    const bouger = (mouvement: PointerEvent) => {
      largeur = bornerLargeur(initial + mouvement.clientX - depart);
      setVueDiagramme({ zoom, largeurGauche: largeur, detailComplet });
    };
    const detacher = () => {
      window.removeEventListener("pointermove", bouger);
      window.removeEventListener("pointerup", finir);
      window.removeEventListener("pointercancel", finir);
      detacherSeparateur.current = null;
    };
    const finir = () => {
      detacher();
      memoriserVue({ zoom, largeurGauche: largeur, detailComplet });
    };
    detacherSeparateur.current = detacher;
    window.addEventListener("pointermove", bouger);
    window.addEventListener("pointerup", finir);
    window.addEventListener("pointercancel", finir);
  }

  return {
    zoom,
    detailComplet,
    largeurGauche,
    largeurGaucheMax,
    setZoom,
    setDetailComplet,
    ajusterLargeurGauche,
    commencerSeparateur,
  };
}
