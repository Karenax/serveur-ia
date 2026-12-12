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
type VueDiagramme = { zoom: Zoom; largeurGauche: number };

const VUE_DIAGRAMME_VIDE: VueDiagramme = { zoom: "semaine", largeurGauche: 0 };

const vueDiagrammeValide = (valeur: unknown): valeur is VueDiagramme => {
  if (!valeur || typeof valeur !== "object") return false;
  const v = valeur as Record<string, unknown>;
  return (
    (v.zoom === "jour" || v.zoom === "semaine" || v.zoom === "mois" || v.zoom === "annee") &&
    typeof v.largeurGauche === "number" &&
    Number.isFinite(v.largeurGauche)
  );
};

/** Largeur par défaut du volet gauche : 360 à 420 px à 1280 × 720 (258 px de bandeau). */
const largeurGaucheDefaut = () => {
  const contenu = Math.max(320, window.innerWidth - 258);
  return Math.round(Math.min(420, Math.max(280, contenu * 0.36)));
};

function lireVue(projectId: string, operateur: string) {
  const stockage = stockageVue();
  return stockage
    ? chargerReglages(stockage, projectId, operateur, "diagramme-vue", VUE_DIAGRAMME_VIDE, vueDiagrammeValide)
    : { ...VUE_DIAGRAMME_VIDE };
}

export function useVueDiagramme(projectId: string, operateur: string) {
  const [vueDiagramme, setVueDiagramme] = useState(() => lireVue(projectId, operateur));
  const detacherSeparateur = useRef<(() => void) | null>(null);
  useEffect(() => {
    setVueDiagramme(lireVue(projectId, operateur));
    return () => { detacherSeparateur.current?.(); };
  }, [projectId, operateur]);
  const zoom = vueDiagramme.zoom;
  const largeurGauche = vueDiagramme.largeurGauche > 0 ? vueDiagramme.largeurGauche : largeurGaucheDefaut();
  const memoriserVue = (valeur: VueDiagramme) => {
    setVueDiagramme(valeur);
    const stockage = stockageVue();
    if (stockage) enregistrerReglages(stockage, projectId, operateur, "diagramme-vue", valeur);
  };
  const setZoom = (nouveau: Zoom) => memoriserVue({ zoom: nouveau, largeurGauche: vueDiagramme.largeurGauche });
  /** Séparateur réglable au pointeur ; les flèches gauche/droite l'ajustent au clavier. */
  function ajusterLargeurGauche(delta: number) {
    memoriserVue({
      zoom,
      largeurGauche: Math.round(Math.min(560, Math.max(260, largeurGauche + delta))),
    });
  }

  function commencerSeparateur(event: React.PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    detacherSeparateur.current?.();
    const depart = event.clientX;
    const initial = largeurGauche;
    let largeur = initial;
    const bouger = (mouvement: PointerEvent) => {
      largeur = Math.round(Math.min(560, Math.max(260, initial + mouvement.clientX - depart)));
      setVueDiagramme({ zoom, largeurGauche: largeur });
    };
    const detacher = () => {
      window.removeEventListener("pointermove", bouger);
      window.removeEventListener("pointerup", finir);
      window.removeEventListener("pointercancel", finir);
      detacherSeparateur.current = null;
    };
    const finir = () => {
      detacher();
      memoriserVue({ zoom, largeurGauche: largeur });
    };
    detacherSeparateur.current = detacher;
    window.addEventListener("pointermove", bouger);
    window.addEventListener("pointerup", finir);
    window.addEventListener("pointercancel", finir);
  }

  return { zoom, largeurGauche, setZoom, ajusterLargeurGauche, commencerSeparateur };
}
