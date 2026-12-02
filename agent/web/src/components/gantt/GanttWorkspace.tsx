/**
 * Vue Diagramme du planning (GAN-E03).
 *
 * Le composant est monté une seule fois par projet actif. Il lit l'état et les
 * capacités du serveur, annule la requête précédente au changement de projet et
 * laisse les cartes suivantes ajouter la table hiérarchique (E04), la
 * chronologie (E05) et l'édition (E07). Rien n'est écrit ici : la vue est en
 * lecture, et le dit quand les droits ne permettent pas d'éditer.
 */
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type UIEvent } from "react";
import { ErreurGantt, lireAnnulation, lireDrapeaux, lireEtat, lireFichierDistant, listerFichiersDistants,
  publierFichierDistant, telechargerRapport } from "../../lib/gantt/api";
import type { Drapeaux, EtatProjet } from "../../lib/gantt/types";
import { LoadingState } from "../Ui";
import { WorkspaceViewBoundary } from "../WorkspaceViewBoundary";
import { retryableLazy } from "../../lib/retryableLazy";
import { TaskTreeTable, type LigneVisible } from "./TaskTreeTable";
import { Timeline } from "./Timeline";
import { DependenciesLayer, cleLien } from "./DependenciesLayer";
import { DependencyEditor } from "./DependencyEditor";
import { TaskEditor, type ChampsTache, type IntentionTache } from "./TaskEditor";
import { GanttFocusButton } from "./GanttFocus";
import { planningLocal } from "../../lib/gantt/apiLocale";
import "../../gantt-focus.css";
import { PlanPreview } from "./PlanPreview";
import { TaskTreeActions } from "./TaskTreeActions";
import { ViewOptions } from "./ViewOptions";
import { GanImportWizard } from "./GanImportWizard";
import { GanExportDialog } from "./GanExportDialog";
import { ResourceEditor } from "./ResourceEditor";
import { AssignmentEditor } from "./AssignmentEditor";
import { ResourceTimeline } from "./ResourceTimeline";
import { TaskCosts } from "./TaskCosts";
import { CustomColumns } from "./CustomColumns";
import { FormulaEditor, type ColonneFormule } from "./FormulaEditor";
import { BaselineOverlay } from "./BaselineOverlay";
import { PertGraph } from "./PertGraph";
import { CriticalPathView } from "./CriticalPathView";
import { CalendarEditor } from "./CalendarEditor";
import { ChartSettings, REGLAGES_VIDES, reglagesValides, type ReglagesDiagramme } from "./ChartSettings";
import { PlanningHistory } from "./PlanningHistory";
import { FormatExchange, type FormatEchange } from "./FormatExchange";
import { CalendarImport } from "./CalendarImport";
import { RemoteProjectActions, type EtatDistant, type FichierDistant } from "./RemoteProjectActions";
import { AssistantPlanReview, type EtatRevue } from "./AssistantPlanReview";
import type { EvenementVue } from "../../lib/gantt/undo";
import { finReference, type BaselineVue } from "../../lib/gantt/baseline";
import { planningApi, type Baseline } from "../../lib/projectPlanning";
import { cheminCritique } from "../../lib/gantt/criticalPath";
import { calculerCharge, joursDeLaTache } from "../../lib/gantt/resourceLoad";
import { calculerCouts } from "../../lib/gantt/taskCosts";
import { cleValide, TYPES_PROPRIETE, type ProprietePerso } from "../../lib/gantt/customFields";
import {
  FILTRE_VIDE,
  SECTION_DIAGRAMME,
  SECTION_FORMULES,
  SECTION_REFERENCES,
  chargerColonnesCalculees,
  chargerReferences,
  chargerReglages,
  chargerVue,
  cleReglages,
  enregistrerColonnesCalculees,
  enregistrerReferences,
  enregistrerReglages,
  enregistrerVue,
  filtrerTaches,
  sansAccents,
  type Filtre,
  type ReferencesMemorisees,
} from "../../lib/gantt/viewPreferences";
import { useGestesTimeline } from "./TimelineInteractions";
import {
  ConflitRevision,
  appliquer,
  approuverProposition,
  refuserProposition,
  revoirProposition,
  simuler,
} from "../../lib/gantt/api";
import {
  propositionDepuisRevue,
  recuDepuisUrl,
  type PropositionAssistant,
} from "../../lib/gantt/assistantProposition";
import {
  LARGEUR_JOUR,
  ajouterJours,
  bornesDesTaches,
  construireEchelle,
  joursEntre,
  periodeParDefaut,
  positionDate,
  type Zoom,
} from "../../lib/gantt/timeScale";
import { finOuvree, joursOuvres } from "../../lib/gantt/calendar";
import type { ChampsRessource, Lien, Operation, ReponseSimulation, Tache, TypeLien } from "../../lib/gantt/types";

const formatDate = (valeur: string | null | undefined) =>
  valeur ? valeur.split("-").reverse().join("/") : "—";

const messageErreur = (erreur: unknown) =>
  erreur instanceof ErreurGantt || erreur instanceof Error
    ? erreur.message
    : "Le planning est injoignable.";

type Props = {
  projectId: string;
  /** Faux quand l'onglet Planification n'est pas visible : aucune requête. */
  active?: boolean;
  /** Numéro de révision connu du parent, pour forcer une relecture après écriture. */
  revision?: number;
  /** Identifiant d'opérateur pour mémoriser la vue, fourni par le parent. */
  operateur?: string;
  onSaved?: () => void;
  onOpenBaselines?: () => void;
  onOpenHistory?: () => void;
  local?: { actions: ReactNode; onDraftChange?: (enCours: boolean) => void };
  nomProjet?: string;
};

const stockageVue = (): Pick<Storage, "getItem" | "setItem"> | null => {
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

const ZOOMS: { id: Zoom; libelle: string }[] = [
  { id: "jour", libelle: "Jour" },
  { id: "semaine", libelle: "Semaine" },
  { id: "mois", libelle: "Mois" },
  { id: "annee", libelle: "Année" },
];

/** Largeur par défaut du volet gauche : 360 à 420 px à 1280 × 720 (258 px de bandeau). */
const largeurGaucheDefaut = () => {
  const contenu = Math.max(320, window.innerWidth - 258);
  return Math.round(Math.min(420, Math.max(280, contenu * 0.36)));
};

/** Hauteur de la ligne partagée tableau / chronologie, en pixels. */
const HAUTEUR_LIGNE = 34;

/** Hauteur d'une ligne d'en-tête de l'axe, en pixels. */
const HAUTEUR_ENTETE_LIGNE = 22;

const ChartExport = retryableLazy(
  () => import("./ChartExport").then(module => ({ default: module.ChartExport })),
  () => import("./ChartExport?kiara-retry=1").then(module => ({ default: (module as unknown as typeof import("./ChartExport")).ChartExport })));
const HtmlReportOptions = retryableLazy(
  () => import("./HtmlReportOptions").then(module => ({ default: module.HtmlReportOptions })),
  () => import("./HtmlReportOptions?kiara-retry=1").then(module => ({ default: (module as unknown as typeof import("./HtmlReportOptions")).HtmlReportOptions })));
const PdfReportOptions = retryableLazy(
  () => import("./PdfReportOptions").then(module => ({ default: module.PdfReportOptions })),
  () => import("./PdfReportOptions?kiara-retry=1").then(module => ({ default: (module as unknown as typeof import("./PdfReportOptions")).PdfReportOptions })));

export function GanttWorkspace({ projectId, active = true, revision, operateur: operateurInitial = "local",
  onSaved, onOpenBaselines, onOpenHistory, local, nomProjet }: Props) {
  const horsLigne = !!local;
  const lirePlanning = horsLigne ? planningLocal.lireEtat : lireEtat;
  const lireDroits = horsLigne ? planningLocal.lireDrapeaux : lireDrapeaux;
  const simulerPlanning = horsLigne ? planningLocal.simuler : simuler;
  const appliquerPlanning = horsLigne ? planningLocal.appliquer : appliquer;
  const lireRetour = horsLigne ? planningLocal.lireAnnulation : lireAnnulation;
  const [modeConcentre, setModeConcentre] = useState(horsLigne);
  const [etat, setEtat] = useState<EtatProjet | null>(null);
  const [operateur, setOperateur] = useState(operateurInitial);
  const [drapeaux, setDrapeaux] = useState<Drapeaux | null>(null);
  const [erreur, setErreur] = useState("");
  const exportCourant = useRef<AbortController | null>(null);
  const [chargement, setChargement] = useState(false);
  const [essai, setEssai] = useState(0);
  const [selection, setSelection] = useState<string | null>(null);
  const [lignesVisibles, setLignesVisibles] = useState<LigneVisible[]>([]);
  const [vueDiagramme, setVueDiagramme] = useState<VueDiagramme>(() => {
    const stockage = stockageVue();
    return stockage
      ? chargerReglages(stockage, projectId, operateurInitial, "diagramme-vue", VUE_DIAGRAMME_VIDE, vueDiagrammeValide)
      : { ...VUE_DIAGRAMME_VIDE };
  });
  const zoom = vueDiagramme.zoom;
  const largeurGauche = vueDiagramme.largeurGauche > 0 ? vueDiagramme.largeurGauche : largeurGaucheDefaut();
  const [defilement, setDefilement] = useState(0);
  const [menuOuvert, setMenuOuvert] = useState<"fichier" | "vue" | "ajouter" | null>(null);
  const barreCommandes = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!menuOuvert) return;
    const menu = barreCommandes.current?.querySelector(".gantt-menu:has([aria-expanded=true])");
    menu?.querySelector<HTMLElement>("[role=menuitem]:not(:disabled)")?.focus();
    const fermer = (event: PointerEvent) => {
      if (event.target instanceof Node && !menu?.contains(event.target)) setMenuOuvert(null);
    };
    document.addEventListener("pointerdown", fermer);
    return () => document.removeEventListener("pointerdown", fermer);
  }, [menuOuvert]);
  const [placement, setPlacement] = useState<Pick<Tache, "cle" | "nom"> | null>(null);
  const [detailsCritiques, setDetailsCritiques] = useState(false);
  const [menuColonnes, setMenuColonnes] = useState<ReactNode>(null);
  const recevoirMenuColonnes = useCallback((menu: ReactNode) => setMenuColonnes(menu), []);
  const voletGauche = useRef<HTMLDivElement | null>(null);
  const boutonCreation = useRef<HTMLButtonElement | null>(null);
  const voletDroite = useRef<HTMLDivElement | null>(null);
  const [largeurCalendrier, setLargeurCalendrier] = useState(0);
  const enSynchro = useRef(false);
  const memoriserVue = (valeur: VueDiagramme) => {
    setVueDiagramme(valeur);
    const stockage = stockageVue();
    if (stockage) enregistrerReglages(stockage, projectId, operateur, "diagramme-vue", valeur);
  };
  const setZoom = (nouveau: Zoom) => memoriserVue({ zoom: nouveau, largeurGauche: vueDiagramme.largeurGauche });
  const [liens, setLiens] = useState<Lien[]>([]);
  const [tachesLocales, setTachesLocales] = useState<Tache[]>([]);
  const [editionTache, setEditionTache] = useState<{ tache?: Tache; typeInitial?: Tache["type"] } | null>(null);
  const [editionLien, setEditionLien] = useState<{ lien?: Lien; defaut?: { predecesseur?: string; successeur?: string } } | null>(null);
  const [avis, setAvis] = useState("");
  const [apercu, setApercu] = useState<ReponseSimulation | null>(null);
  const [operationsEnAttente, setOperationsEnAttente] = useState<Operation[]>([]);
  const apercuEnCours = operationsEnAttente.length > 0;
  const editionBloquee = apercuEnCours || !!editionTache || !!editionLien || !!placement;
  const [annulationDe, setAnnulationDe] = useState<string>();
  const [apercuChargement, setApercuChargement] = useState(false);
  const [apercuErreur, setApercuErreur] = useState<string | null>(null);
  const [conflit, setConflit] = useState(false);
  /**
   * Brouillon d'aperçu : chaque simulation est identifiée par une demande liée
   * au projet et à la révision de base ; une réponse qui n'est plus la demande
   * courante (changement de projet, nouveau geste) est ignorée. `requestId`
   * reste stable pendant tout le brouillon pour rendre le rejeu idempotent.
   */
  const demandeApercu = useRef<{ id: string; projectId: string; revision: number } | null>(null);
  const controleurApercu = useRef<AbortController | null>(null);
  const [requestId, setRequestId] = useState<string | null>(null);
  const [declencheur, setDeclencheur] = useState<HTMLElement | null>(null);
  const appliquerEnCours = useRef(false);
  const [importOuvert, setImportOuvert] = useState(false);
  const [exportOuvert, setExportOuvert] = useState(false);
  const [ressourcesOuvertes, setRessourcesOuvertes] = useState(false);
  const [affectationsOuvertes, setAffectationsOuvertes] = useState(false);
  const [chargeOuverte, setChargeOuverte] = useState(false);
  const [coutsOuverts, setCoutsOuverts] = useState(false);
  const [colonnesOuvertes, setColonnesOuvertes] = useState(false);
  const [proprietes, setProprietes] = useState<ProprietePerso[]>([]);
  const [formulesOuvertes, setFormulesOuvertes] = useState(false);
  const colonnesMemorisees = (): ColonneFormule[] => {
    const stockage = stockageVue();
    return stockage ? chargerColonnesCalculees(stockage, projectId, operateur) : [];
  };
  const [colonnesCalculees, setColonnesCalculees] = useState<ColonneFormule[]>(colonnesMemorisees);
  const [referencesOuvertes, setReferencesOuvertes] = useState(false);
  const [referencesServeur, setReferencesServeur] = useState<Baseline[]>([]);
  const [referenceServeur, setReferenceServeur] = useState<BaselineVue | null>(null);
  const [referencesVersion, setReferencesVersion] = useState(0);
  const [referencesErreur, setReferencesErreur] = useState("");
  const [referencesChargement, setReferencesChargement] = useState(false);
  const [referenceFigeeEnCours, setReferenceFigeeEnCours] = useState(false);
  const referencesMemorisees = (): ReferencesMemorisees => {
    const stockage = stockageVue();
    return stockage
      ? chargerReferences(stockage, projectId, operateur)
      : { choisie: "", references: [] };
  };
  const [references, setReferences] = useState<ReferencesMemorisees>(referencesMemorisees);
  /** Mémorise le choix et préserve les anciennes références locales. */
  const memoriserReferences = (valeurs: ReferencesMemorisees) => {
    setReferences(valeurs);
    const stockage = stockageVue();
    if (stockage) enregistrerReferences(stockage, projectId, operateur, valeurs);
  };
  useEffect(() => {
    setReferencesServeur([]);
    setReferenceServeur(null);
    setReferencesErreur("");
    setReferenceFigeeEnCours(false);
    setReferencesOuvertes(false);
  }, [projectId]);

  useEffect(() => {
    if (!active || !referencesOuvertes || horsLigne) return;
    const controleur = new AbortController();
    setReferencesChargement(true);
    setReferencesErreur("");
    async function lireReferences() {
      const resultat: Baseline[] = [];
      for (let offset = 0; ; ) {
        const page = await planningApi.baselines(projectId, offset, controleur.signal);
        resultat.push(...page.items);
        offset += page.items.length;
        if (!page.items.length || offset >= page.total) return resultat;
      }
    }
    void lireReferences()
      .then(resultat => { if (!controleur.signal.aborted) setReferencesServeur(resultat); })
      .catch(probleme => { if (!controleur.signal.aborted) setReferencesErreur(messageErreur(probleme)); })
      .finally(() => { if (!controleur.signal.aborted) setReferencesChargement(false); });
    return () => controleur.abort();
  }, [active, projectId, referencesOuvertes, referencesVersion, horsLigne]);

  const choixServeur = referencesServeur.find(({ id }) => id === references.choisie)
    ?? (references.references.some(({ cle }) => cle === references.choisie) ? undefined : referencesServeur[0]);
  const idReference = choixServeur?.id;
  useEffect(() => {
    if (!active || !referencesOuvertes || !idReference || horsLigne) return;
    const controleur = new AbortController();
    void planningApi.baselineDates(projectId, idReference, controleur.signal)
      .then(({ baseline, dates }) => {
        if (!controleur.signal.aborted) {
          setReferenceServeur({ cle: baseline.id, nom: baseline.label, date: baseline.created_at.slice(0, 10), taches: dates });
        }
      })
      .catch(probleme => { if (!controleur.signal.aborted) setReferencesErreur(messageErreur(probleme)); });
    return () => controleur.abort();
  }, [active, projectId, referencesOuvertes, idReference, referencesVersion, horsLigne]);

  const referenceActive = idReference
    ? (referenceServeur?.cle === idReference ? referenceServeur : null)
    : references.references.find(({ cle }) => cle === references.choisie) ?? references.references[0] ?? null;
  const referencesDisponibles = referencesServeur.map(({ id, label, created_at }) =>
    referenceServeur?.cle === id ? referenceServeur : { cle: id, nom: label, date: created_at.slice(0, 10), taches: [] });
  const referencesProposees = [
    ...referencesDisponibles,
    ...references.references.map(reference => ({ ...reference, nom: `${reference.nom} · locale` })),
  ];
  const [pertOuvert, setPertOuvert] = useState(false);
  const [calendrierOuvert, setCalendrierOuvert] = useState(false);
  const [reglagesOuverts, setReglagesOuverts] = useState(false);
  const reglagesEnregistres = (): ReglagesDiagramme => {
    const stockage = stockageVue();
    return stockage
      ? chargerReglages(
          stockage,
          projectId,
          operateur,
          SECTION_DIAGRAMME,
          REGLAGES_VIDES,
          reglagesValides,
        )
      : { ...REGLAGES_VIDES };
  };
  const [reglages, setReglages] = useState<ReglagesDiagramme>(reglagesEnregistres);
  const [historiqueOuvert, setHistoriqueOuvert] = useState(false);
  const [historique, setHistorique] = useState<EvenementVue[]>([]);
  useEffect(() => { setHistorique([]); }, [projectId]);
  const [echange, setEchange] = useState<FormatEchange | null>(null);
  const [icalOuvert, setIcalOuvert] = useState(false);
  const [imagesOuvert, setImagesOuvert] = useState(false);
  const [htmlOuvert, setHtmlOuvert] = useState(false);
  const [pdfOuvert, setPdfOuvert] = useState(false);
  const [distantOuvert, setDistantOuvert] = useState(false);
  const [fichiersDistants, setFichiersDistants] = useState<FichierDistant[]>([]);
  const [etatDistant, setEtatDistant] = useState<EtatDistant>({ type: "pret" });
  const [fichierDistant, setFichierDistant] = useState<File>();
  const distantCourant = useRef<AbortController | null>(null);
  const [transfertOuvert, setTransfertOuvert] = useState(false);
  const [assistantOuvert, setAssistantOuvert] = useState(false);
  const [proposition, setProposition] = useState<PropositionAssistant | null>(null);
  const [etatProposition, setEtatProposition] = useState<EtatRevue>("a_revoir");
  const fichierBloque = editionBloquee || ressourcesOuvertes || affectationsOuvertes ||
    calendrierOuvert || colonnesOuvertes || formulesOuvertes || reglagesOuverts || !!echange ||
    icalOuvert || importOuvert || transfertOuvert;
  const signalerEdition = local?.onDraftChange;
  useEffect(() => {
    signalerEdition?.(fichierBloque);
    return () => signalerEdition?.(false);
  }, [signalerEdition, fichierBloque]);
  const [filtre, setFiltre] = useState<Filtre>(() => {
    const stockage = stockageVue();
    return stockage ? chargerVue(stockage, projectId, operateur) : { ...FILTRE_VIDE };
  });
  const monte = useRef(true);

  useEffect(() => {
    monte.current = true;
    return () => {
      monte.current = false;
    };
  }, []);

  useEffect(() => {
    const stockage = stockageVue();
    setFiltre(stockage ? chargerVue(stockage, projectId, operateur) : { ...FILTRE_VIDE });
    setVueDiagramme(
      stockage
        ? chargerReglages(stockage, projectId, operateur, "diagramme-vue", VUE_DIAGRAMME_VIDE, vueDiagrammeValide)
        : { ...VUE_DIAGRAMME_VIDE },
    );
    setReglages(reglagesEnregistres());
    setColonnesCalculees(colonnesMemorisees());
    setReferences(referencesMemorisees());
    try {
      const brut = stockage?.getItem(cleReglages(projectId, operateur, "colonnes-personnalisees"));
      const colonnes: unknown = brut ? JSON.parse(brut) : [];
      setProprietes(Array.isArray(colonnes) ? colonnes.filter((item): item is ProprietePerso =>
        item && typeof item.cle === "string" && cleValide(item.cle) && typeof item.nom === "string" &&
        TYPES_PROPRIETE.some(({ valeur }) => valeur === item.type) &&
        Number.isInteger(item.ordre) && typeof item.visible === "boolean" && typeof item.archive === "boolean",
      ) : []);
    } catch {
      setProprietes([]);
    }
  }, [projectId, operateur]);

  // Une proposition arrive par un lien du chat : le reçu seul, relu par le serveur.
  useEffect(() => {
    if (!active || horsLigne) return;
    const recu = recuDepuisUrl(window.location.search);
    if (!recu) return;
    const controleur = new AbortController();
    revoirProposition(projectId, recu, { signal: controleur.signal })
      .then((revue) => {
        if (revue.refus) {
          setAvis(`Proposition refusée : ${revue.refus.message}`);
          return;
        }
        setProposition(propositionDepuisRevue(revue));
        setEtatProposition(revue.perimee ? "perimee" : "a_revoir");
        setAssistantOuvert(true);
      })
      .catch((erreur) => {
        if (erreur instanceof Error && erreur.name === "AbortError") return;
        setAvis(messageErreur(erreur));
      });
    return () => controleur.abort();
  }, [projectId, active, horsLigne]);

  useEffect(() => {
    if (!active) return;
    const controleur = new AbortController();
    // Changement de projet ou relecture : les réponses d'aperçu en vol sont abandonnées.
    controleurApercu.current?.abort();
    demandeApercu.current = null;
    setRequestId(null);
    setEtat(null);
    setDrapeaux(null);
    setSelection(null);
    setLignesVisibles([]);
    setPlacement(null);
    setLiens([]);
    setTachesLocales([]);
    setEditionTache(null);
    setEditionLien(null);
    setRessourcesOuvertes(false);
    setAffectationsOuvertes(false);
    setChargeOuverte(false);
    setCoutsOuverts(false);
    setColonnesOuvertes(false);
    setFormulesOuvertes(false);
    setColonnesCalculees(colonnesMemorisees());
    setCalendrierOuvert(false);
    setReglagesOuverts(false);
    setHistoriqueOuvert(false);
    setEchange(null);
    setIcalOuvert(false);
    setImagesOuvert(false);
    setHtmlOuvert(false);
    setPdfOuvert(false);
    setDistantOuvert(false);
    setFichiersDistants([]);
    setFichierDistant(undefined);
    setEtatDistant({ type: "pret" });
    setTransfertOuvert(false);
    setAssistantOuvert(false);
    setImportOuvert(false);
    setExportOuvert(false);
    setApercu(null);
    setOperationsEnAttente([]);
    setApercuChargement(false);
    setApercuErreur(null);
    setConflit(false);
    setErreur("");
    setChargement(true);
    Promise.all([
      lirePlanning(projectId, { signal: controleur.signal }),
      lireDroits(projectId, { signal: controleur.signal }),
    ])
      .then(([nouvelEtat, capacites]) => {
        if (controleur.signal.aborted) return;
        setOperateur(nouvelEtat.operateur ?? operateurInitial);
        setEtat(nouvelEtat);
        setDrapeaux(capacites);
        setLiens(nouvelEtat.instantane.liens);
        setTachesLocales(nouvelEtat.instantane.taches);
        const cible = new URLSearchParams(window.location.search).get("tache");
        if (cible && nouvelEtat.instantane.taches.some((valeur) => valeur.cle === cible)) {
          setSelection(cible);
        }
      })
      .catch((probleme: unknown) => {
        if (controleur.signal.aborted) return;
        setErreur(messageErreur(probleme));
      })
      .finally(() => {
        if (!controleur.signal.aborted && monte.current) setChargement(false);
      });
    return () => {
      controleur.abort();
      exportCourant.current?.abort();
      distantCourant.current?.abort();
    };
  }, [projectId, active, essai, revision, lirePlanning, lireDroits]);

  useEffect(() => {
    setPertOuvert(false);
    setDetailsCritiques(false);
  }, [projectId]);

  const taches = useMemo(() => tachesLocales.slice().sort((a, b) =>
    (a.ordre ?? Number.MAX_SAFE_INTEGER) - (b.ordre ?? Number.MAX_SAFE_INTEGER)), [tachesLocales]);
  const projectionVue = apercu?.projection ?? etat?.projection;
  const analyseCritique = apercu ? apercu.chemin_critique : etat?.chemin_critique;
  const tachesVue = useMemo(() => {
    if (!projectionVue) return taches;
    const parCle = new Map(projectionVue.taches.map((tache) => [tache.cle, tache]));
    const source = apercu?.taches ?? taches;
    return source
      .filter((tache) => !apercu || parCle.has(tache.cle))
      .map((tache) => {
        const calculee = parCle.get(tache.cle);
        return calculee ? { ...tache, ...calculee } : tache;
      })
      .sort((a,b) => (a.ordre ?? Number.MAX_SAFE_INTEGER) - (b.ordre ?? Number.MAX_SAFE_INTEGER));
  }, [taches, projectionVue, apercu]);
  const liensVue = apercu?.projection.liens ?? liens;
  const responsables = useMemo(
    () =>
      Object.fromEntries(
        (etat?.instantane.ressources ?? []).map((ressource) => [ressource.cle, ressource.nom]),
      ),
    [etat],
  );

  const debut = useMemo(() => {
    const dates = tachesVue.map((tache) => tache.debut).filter((valeur): valeur is string => !!valeur);
    return dates.length ? dates.sort()[0] : etat?.instantane.projet.debut_reference ?? null;
  }, [tachesVue, etat]);

  const fin = useMemo(() => {
    const dates = etat?.projection.taches
      .map((tache) => tache.fin_affichee)
      .filter((valeur): valeur is string => !!valeur) ?? [];
    return dates.length ? dates.sort()[dates.length - 1] : null;
  }, [etat]);

  const tachesAffichees = useMemo(
    () =>
      etat
        ? filtrerTaches(tachesVue, projectionVue?.taches ?? [], filtre, {
            aujourdhui: new Date().toISOString().slice(0, 10),
            critiques: analyseCritique?.critiques,
          })
        : [],
    [tachesVue, etat, projectionVue, filtre, analyseCritique],
  );
  const tacheSelectionnee = tachesAffichees.find(tache => tache.cle === selection);
  const sansDate = tachesVue.filter(tache => tache.type !== "groupe" && !tache.debut);

  const suggestion = useMemo(() => {
    const recherche = sansAccents(filtre.recherche.trim());
    if (!recherche || tachesAffichees.length) return null;
    const trouvee = taches.find((valeur) => sansAccents(valeur.nom).includes(recherche));
    return trouvee ? { cle: trouvee.cle, nom: trouvee.nom } : null;
  }, [filtre, taches, tachesAffichees]);

  const aujourdhuiIso = new Date().toISOString().slice(0, 10);

  /**
   * Période de l'axe : les bornes des tâches affichées quand il y en a, sinon
   * celles de toutes les tâches (un filtre sans résultat garde une période
   * utile), sinon six semaines à partir de la semaine courante — l'axe couvre
   * alors un projet sans date sans attribuer de date à quiconque.
   */
  const bornesAffichage = useMemo(() => {
    if (!etat) return periodeParDefaut(aujourdhuiIso);
    const parCle = new Map(projectionVue?.taches.map((tache) => [tache.cle, tache]));
    const bornesDe = (liste: Tache[]) =>
      bornesDesTaches(
        liste.map((tache) => ({ debut: tache.debut, fin: parCle.get(tache.cle)?.fin_affichee ?? null })),
      );
    return bornesDe(tachesAffichees) ?? bornesDe(tachesVue) ?? periodeParDefaut(aujourdhuiIso);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [etat, projectionVue, tachesVue, tachesAffichees]);

  const joursChomes = useMemo(
    () => new Set(projectionVue?.calendrier.feries ?? []),
    [projectionVue],
  );

  const largeurVoletDroite = () =>
    voletDroite.current?.querySelector<HTMLElement>(".gantt-timeline-scroll")?.clientWidth ?? 800;

  const panneauVisible = !!etat;
  useEffect(() => {
    const scroller = voletDroite.current?.querySelector<HTMLElement>(".gantt-timeline-scroll");
    if (!scroller) return;
    const mesurer = () => setLargeurCalendrier(scroller.clientWidth);
    mesurer();
    if (typeof ResizeObserver === "undefined") return;
    const observation = new ResizeObserver(mesurer);
    observation.observe(scroller);
    return () => observation.disconnect();
  }, [panneauVisible]);

  const echelleCourante = (zoomCourant: Zoom) =>
    construireEchelle({
      debut: bornesAffichage.debut,
      fin: bornesAffichage.fin,
      zoom: zoomCourant,
      aujourdhui: aujourdhuiIso,
      joursChomes,
      largeurDisponible: largeurCalendrier,
    });
  const echelleVue = useMemo(() => construireEchelle({
    ...bornesAffichage, zoom, aujourdhui: aujourdhuiIso, joursChomes, largeurDisponible: largeurCalendrier,
  }), [bornesAffichage, zoom, aujourdhuiIso, joursChomes, largeurCalendrier]);

  /** Change le zoom en gardant la date de la sélection (ou le début de période) au centre. */
  function changerZoom(nouveau: Zoom) {
    // Un zoom pendant un geste annule le geste en cours.
    gestes.annuler();
    const cible = taches.find((tache) => tache.cle === selection && tache.debut)?.debut ?? bornesAffichage.debut;
    const echelle = echelleCourante(nouveau);
    setZoom(nouveau);
    setDefilement(Math.max(0, positionDate(echelle, cible) - largeurVoletDroite() / 2));
  }

  function allerAujourdhui() {
    const echelle = echelleCourante(zoom);
    setDefilement(Math.max(0, positionDate(echelle, aujourdhuiIso) - largeurVoletDroite() / 2));
  }

  /** Cadre la période utile dans le volet calendrier, au zoom le plus détaillé qui tient. */
  function ajusterVue() {
    gestes.annuler();
    const jours = joursEntre(bornesAffichage.debut, bornesAffichage.fin) + 1 + 14;
    const dispo = largeurVoletDroite();
    const tiennent = ZOOMS.filter((z) => jours * LARGEUR_JOUR[z.id] <= dispo)
      .sort((a, b) => LARGEUR_JOUR[b.id] - LARGEUR_JOUR[a.id]);
    const nouveau = (tiennent[0]?.id ?? "annee") as Zoom;
    setZoom(nouveau);
    const echelle = echelleCourante(nouveau);
    setDefilement(Math.max(0, positionDate(echelle, bornesAffichage.debut)));
  }

  /** Les deux volets défilent verticalement ensemble, ligne pour ligne. */
  function synchroniserVolets(event: UIEvent<HTMLDivElement>) {
    const source = event.target as HTMLElement;
    if (!source.classList.contains("gantt-table-scroll") && !source.classList.contains("gantt-timeline-scroll")) return;
    if (enSynchro.current) return;
    enSynchro.current = true;
    const panneau = source.closest(".gantt-volet");
    const autre = panneau?.classList.contains("gantt-volet-gauche") ? voletDroite.current : voletGauche.current;
    const cible = autre?.querySelector<HTMLElement>(".gantt-timeline-scroll, .gantt-table-scroll");
    if (cible && cible !== source) cible.scrollTop = source.scrollTop;
    window.requestAnimationFrame(() => {
      enSynchro.current = false;
    });
  }

  /** Séparateur réglable au pointeur ; les flèches gauche/droite l'ajustent au clavier. */
  function ajusterLargeurGauche(delta: number) {
    memoriserVue({
      zoom,
      largeurGauche: Math.round(Math.min(560, Math.max(260, largeurGauche + delta))),
    });
  }

  function commencerSeparateur(event: React.PointerEvent<HTMLDivElement>) {
    event.preventDefault();
    const depart = event.clientX;
    const initial = largeurGauche;
    const bouger = (mouvement: PointerEvent) => {
      setVueDiagramme((valeur) => ({
        ...valeur,
        largeurGauche: Math.round(Math.min(560, Math.max(260, initial + mouvement.clientX - depart))),
      }));
    };
    const finir = () => {
      window.removeEventListener("pointermove", bouger);
      window.removeEventListener("pointerup", finir);
      setVueDiagramme((valeur) => {
        memoriserVue(valeur);
        return valeur;
      });
    };
    window.addEventListener("pointermove", bouger);
    window.addEventListener("pointerup", finir);
  }

  const lectureSeule = !!drapeaux && !drapeaux.can_edit;

  const referenceCourante = useMemo(() => referenceActive
    ? new Map(referenceActive.taches.map(tache => [tache.cle, { debut: tache.debut, fin: finReference(tache) }]))
    : undefined, [referenceActive]);

  /** Chemin critique serveur, sinon calcul local de secours. */
  const critiques = useMemo(() => {
    if (analyseCritique) return new Set(analyseCritique.critiques);
    return new Set(cheminCritique(tachesVue, liensVue).critiques);
  }, [analyseCritique, tachesVue, liensVue]);

  /** Lien sélectionné (clé « pred->succ ») pour les commandes de la barre de vue. */
  const lienSelectionne = useMemo(
    () => liens.find((lien) => cleLien(lien) === selection) ?? null,
    [liens, selection],
  );

  /** Clic sur la grille d'une ligne sans date : placer à cette date (voie métier). */
  function placerAuClic(cle: string, date: string, retour?: HTMLElement | null) {
    if (lectureSeule) return;
    setSelection(cle);
    void lancerApercu([{ type: "tache_modifier", valeurs: { cle, debut: date } }], etat, undefined, retour);
  }

  /** Plage tracée sur la grille vide : créer une tâche couvrant la période. */
  function creerPlage(debut: string, fin: string) {
    if (lectureSeule || !etat) return;
    const duree = Math.max(1, joursOuvres(etat.instantane.calendrier, debut, fin).length);
    const parentGroupe = taches.find((tache) => tache.cle === selection && tache.type === "groupe")?.cle ?? null;
    void lancerApercu([{
      type: "tache_creer",
      valeurs: {
        cle: crypto.randomUUID(), nom: "Nouvelle tâche", type: "tache", parent: parentGroupe,
        debut, duree, avancement: 0, contrainte: null, priorite: "normale", responsable: null,
      },
    }]);
  }

  /** Lien tiré entre deux barres : type déduit des points de liaison utilisés. */
  function lierGeste(predecesseur: string, successeur: string, type: TypeLien) {
    if (lectureSeule) return;
    void lancerApercu([{
      type: "lien",
      valeurs: { action: "creer", predecesseur, successeur, type, decalage: 0, fermete: "forte" },
    }]);
  }

  const lignesFormules = useMemo(() => {
    if (!etat) return [];
    const couts = drapeaux?.can_view_costs
      ? calculerCouts({
          taches: etat.instantane.taches,
          projection: etat.projection.taches,
          affectations: etat.instantane.affectations,
          ressources: etat.instantane.ressources,
          calendrier: etat.instantane.calendrier,
          devise: etat.instantane.projet.devise,
        })
      : null;
    return etat.projection.taches.map((tache) => {
      const affectationsDeLaTache = etat.instantane.affectations.filter(
        (valeur) => valeur.tache === tache.cle,
      );
      return {
        libelle: tache.nom,
        valeurs: {
          jours: joursDeLaTache(tache, etat.instantane.calendrier).length,
          duree: tache.duree,
          avancement: tache.avancement,
          charge: affectationsDeLaTache.reduce((somme, valeur) => somme + valeur.charge, 0),
          cout: couts?.lignes.find((ligne) => ligne.cle === tache.cle)?.retenu ?? null,
          cout_saisi: tache.cout_manuel,
        },
      };
    });
  }, [etat, drapeaux]);

  async function lancerApercu(operations: Operation[], base = etat, annulation?: string, retour?: HTMLElement | null, reprendre = false) {
    if (!base || lectureSeule) return;
    if (demandeApercu.current && !reprendre) return;
    // Le focus est rendu au déclencheur quand l'aperçu ou l'éditeur se ferme.
    setDeclencheur(retour ?? (document.activeElement instanceof HTMLElement ? document.activeElement : null));
    controleurApercu.current?.abort();
    const controleur = new AbortController();
    controleurApercu.current = controleur;
    const demande = { id: crypto.randomUUID(), projectId, revision: base.revision };
    demandeApercu.current = demande;
    setRequestId(crypto.randomUUID());
    setOperationsEnAttente(operations);
    setAnnulationDe(annulation);
    setAvis("");
    setApercu(null);
    setApercuErreur(null);
    setConflit(false);
    setApercuChargement(true);
    try {
      const reponse = await simulerPlanning(
        projectId,
        {
          instantane: base.instantane,
          operations,
          expected_revision: base.revision,
        },
        { signal: controleur.signal },
      );
      // Réponse périmée (autre demande, autre projet) : jamais affichée.
      if (!monte.current || demandeApercu.current?.id !== demande.id) return;
      setApercu(reponse);
    } catch (probleme) {
      if (!monte.current || demandeApercu.current?.id !== demande.id) return;
      if (probleme instanceof Error && probleme.name === "AbortError") return;
      if (probleme instanceof ConflitRevision) setConflit(true);
      else setApercuErreur(messageErreur(probleme));
    } finally {
      if (monte.current && demandeApercu.current?.id === demande.id) setApercuChargement(false);
    }
  }

  async function appliquerApercu() {
    if (!etat || !apercu || lectureSeule || apercuChargement || conflit) return;
    // Réponse périmée : aucune application. Double clic neutralisé.
    if (apercu.revision !== etat.revision) {
      setConflit(true);
      return;
    }
    if (appliquerEnCours.current) return;
    appliquerEnCours.current = true;
    setApercuChargement(true);
    setApercuErreur(null);
    try {
      await appliquerPlanning(projectId, {
        instantane: etat.instantane,
        operations: operationsEnAttente,
        // Même identifiant pour toute la tentative : le rejeu est idempotent.
        request_id: requestId ?? `gantt-${crypto.randomUUID()}`,
        expected_revision: etat.revision,
        expected_preview_sha256: apercu.preview_sha256,
        engine_version: apercu.engine_version,
        ...(annulationDe ? { annulation_de: annulationDe } : {}),
      });
      if (!monte.current) return;
      setHistorique((precedent) => [
        {
          identifiant: `ecriture-${(etat?.revision ?? 0) + 1}-${precedent.length + 1}`,
          acteur: operateur,
          horodatage: new Date().toISOString(),
          revision: etat.revision,
          operations: operationsEnAttente,
          causalite: null,
          annule: null,
        },
        ...precedent,
      ]);
      demandeApercu.current = null;
      setApercu(null);
      setOperationsEnAttente([]);
      setConflit(false);
      setRequestId(null);
      setAvis(horsLigne ? "Modification appliquée." : "Planning enregistré.");
      setEssai((valeur) => valeur + 1);
      onSaved?.();
    } catch (probleme) {
      if (!monte.current) return;
      if (probleme instanceof ConflitRevision) setConflit(true);
      else setApercuErreur(messageErreur(probleme));
    } finally {
      appliquerEnCours.current = false;
      if (monte.current) setApercuChargement(false);
    }
  }

  const gestes = useGestesTimeline({
    largeurJour: echelleVue.largeurJour,
    taches,
    onOperations: (operations) => {
      void lancerApercu(operations);
    },
  });

  /** Ouvre un éditeur en mémorisant le déclencheur : Échap/fermeture lui rend le focus. */
  function ouvrirEditionTache(init: { tache?: Tache; typeInitial?: Tache["type"] }) {
    if (editionBloquee) return;
    setDeclencheur(document.activeElement instanceof HTMLElement ? document.activeElement : null);
    if (init.tache) setSelection(init.tache.cle);
    setEditionTache(init);
  }
  function choisirLigne(cle: string | null) {
    if (!editionTache && !editionLien && !placement) setSelection(cle);
  }
  function fermerEditionTache() {
    setEditionTache(null);
    requestAnimationFrame(() => declencheur?.focus({ preventScroll: true }));
    setDeclencheur(null);
  }
  function ouvrirEditionLien(init: { lien?: Lien; defaut?: { predecesseur?: string; successeur?: string } }) {
    if (editionBloquee) return;
    setDeclencheur(document.activeElement instanceof HTMLElement ? document.activeElement : null);
    setEditionLien(init);
  }
  function fermerEditionLien() {
    setEditionLien(null);
    requestAnimationFrame(() => declencheur?.focus({ preventScroll: true }));
    setDeclencheur(null);
  }

  function appliquerTache(champs: ChampsTache, intention: IntentionTache, base?: Tache) {
    const contrainte =
      champs.constraint_code !== null && champs.constraint_date
        ? { code: champs.constraint_code, date: champs.constraint_date }
        : null;
    if (lectureSeule) return;
    const valeurs = {
      nom: champs.title,
      duree: intention === "jalon" ? 0 : champs.duration_days,
      debut: champs.start_date,
      ...(champs.progress === undefined ? {} : { avancement: champs.progress }),
      contrainte,
      priorite: champs.priority,
      responsable: champs.responsible_id,
    };
    if (intention === "creer" || intention === "dupliquer") {
      const parentSelectionne = taches.find(tache => tache.cle === selection &&
          (tache.type === "groupe" || taches.some(enfant => enfant.parent === selection)));
      const typeCree: Tache["type"] = champs.type ?? (base?.type === "jalon" ? "jalon" : "tache");
      void lancerApercu([{ type: "tache_creer", valeurs: {
        ...valeurs,
        duree: typeCree === "tache" ? valeurs.duree : 0,
        cle: crypto.randomUUID(),
        parent: base ? base.parent : parentSelectionne?.cle ?? null,
        nom: intention === "dupliquer" ? `${champs.title} (copie)` : champs.title,
        type: typeCree,
      } }], etat, undefined, declencheur);
    } else if (base) {
      const modifier = { ...valeurs, type: intention === "jalon" ? "jalon" : base.type };
      const champsModifies = Object.fromEntries(
        Object.entries(modifier).filter(([champ, valeur]) =>
          JSON.stringify(base[champ as keyof Tache]) !== JSON.stringify(valeur)),
      );
      if (Object.keys(champsModifies).length) {
        void lancerApercu([{ type: "tache_modifier", valeurs: { cle: base.cle, ...champsModifies } }], etat, undefined, declencheur);
      }
    }
    setEditionTache(null);
  }

  async function exporterRapport(format: string, options: Record<string, unknown>) {
    if (!etat || !drapeaux?.can_export || exportCourant.current) return;
    const controleur = new AbortController();
    exportCourant.current = controleur;
    setAvis("Le rapport est en cours de génération.");
    try {
      const avertissements = await telechargerRapport(projectId, etat, format, options, controleur.signal);
      if (!controleur.signal.aborted) {
        setAvis(["Le téléchargement du rapport a démarré.", ...avertissements].join(" "));
      }
    } catch (probleme) {
      if (!controleur.signal.aborted) setAvis(messageErreur(probleme));
    } finally {
      exportCourant.current = null;
    }
  }

  async function actionDistante(action: (signal: AbortSignal) => Promise<void>) {
    if (!drapeaux?.can_share || distantCourant.current) return;
    const controleur = new AbortController();
    distantCourant.current = controleur;
    setEtatDistant({ type: "pret" });
    try {
      await action(controleur.signal);
    } catch (probleme) {
      if (controleur.signal.aborted) return;
      const message = messageErreur(probleme);
      if (probleme instanceof ErreurGantt && probleme.statut === 409) {
        setFichiersDistants(fichiers => fichiers.map(fichier => ({ ...fichier, etag: null })));
        setEtatDistant({ type: "conflit", message });
      } else if (probleme instanceof ErreurGantt && probleme.statut === 423) {
        setEtatDistant({ type: "verrouille", message });
      } else {
        setAvis(message);
      }
    } finally {
      distantCourant.current = null;
    }
  }

  async function figerReference() {
    if (!etat || lectureSeule || referenceFigeeEnCours) return;
    if (horsLigne) {
      const cle = crypto.randomUUID();
      const date = new Date();
      const reference: BaselineVue = {
        cle, date: date.toISOString().slice(0, 10),
        nom: `Planning du ${new Intl.DateTimeFormat("fr-FR").format(date)}`,
        taches: etat.projection.taches.map(tache => ({
          cle: tache.cle, nom: tache.nom, debut: tache.debut, fin: tache.fin_affichee, duree: tache.duree,
        })),
      };
      memoriserReferences({ choisie: cle, references: [reference, ...references.references].slice(0, 20) });
      setAvis("Référence enregistrée sur ce poste.");
      return;
    }
    setReferenceFigeeEnCours(true);
    setReferencesErreur("");
    try {
      const label = `Planning du ${new Intl.DateTimeFormat("fr-FR").format(new Date())}`;
      const reference = await planningApi.createBaseline(projectId, etat.revision, "review", label);
      if (!monte.current) return;
      memoriserReferences({ ...references, choisie: reference.id });
      const nouvelEtat = await lireEtat(projectId);
      if (!monte.current) return;
      setEtat(nouvelEtat);
      setTachesLocales(nouvelEtat.instantane.taches);
      setLiens(nouvelEtat.instantane.liens);
      setReferencesVersion(version => version + 1);
      setAvis("Référence de projet enregistrée.");
      onSaved?.();
    } catch (probleme) {
      if (monte.current) setReferencesErreur(messageErreur(probleme));
    } finally {
      if (monte.current) setReferenceFigeeEnCours(false);
    }
  }

  async function annulerDerniereModification() {
    if (!etat || lectureSeule) return;
    try {
      const annulation = await lireRetour(projectId);
      if (!monte.current) return;
      if (annulation.revision !== etat.revision) {
        setAvis("Le planning a changé. Rechargez-le pour vérifier la dernière modification.");
        return;
      }
      await lancerApercu(annulation.operations, etat, annulation.id);
    } catch (probleme) {
      if (monte.current) setAvis(messageErreur(probleme));
    }
  }

  function naviguerMenu(event: KeyboardEvent<HTMLDivElement>) {
    if (!menuOuvert || !["ArrowDown", "ArrowUp", "Home", "End", "Escape", "Tab"].includes(event.key)) return;
    const menu = event.currentTarget.querySelector(".gantt-menu:has([aria-expanded=true])");
    const declenchement = menu?.querySelector<HTMLElement>("[aria-expanded=true]");
    const options = Array.from(menu?.querySelectorAll<HTMLElement>("[role=menuitem]:not(:disabled)") ?? []);
    const index = options.indexOf(document.activeElement as HTMLElement);
    if (event.key === "Escape" || event.key === "Tab") {
      if (event.key === "Escape") event.preventDefault();
      declenchement?.focus();
      setMenuOuvert(null);
      return;
    }
    if (!options.length) return;
    event.preventDefault();
    const prochain = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1
      : event.key === "ArrowDown" ? (index + 1) % options.length
        : (index > 0 ? index - 1 : options.length - 1);
    options[prochain].focus();
  }

  function appliquerRessource(champs: ChampsRessource) {
    const verbe =
      champs.action === "supprimer"
        ? "Retrait de la ressource"
        : champs.action === "creer"
          ? `Création de ${champs.name ?? "la ressource"}`
          : `Modification de ${champs.name ?? "la ressource"}`;
    setAvis(`${verbe} : vérifiez le plan proposé avant de l'appliquer.`);
    const cle = champs.resource_id ?? crypto.randomUUID();
    const valeurs: Operation["valeurs"] = { action: champs.action, cle };
    if (champs.action !== "supprimer") {
      Object.assign(valeurs, {
        nom: champs.name, role: champs.role, courriel: champs.contacts, telephone: champs.phone,
        absences: champs.absences, active: champs.active,
      });
      if (drapeaux?.can_view_costs) valeurs.taux = champs.rates;
    }
    void lancerApercu([{ type: "ressource", valeurs }]);
  }

  return (
    <section
      className="gantt-workspace planning-panel"
      aria-label="Diagramme du planning"
      data-project={projectId}
      data-revision={etat?.revision}
      data-gantt-focus={active && modeConcentre ? "true" : undefined}
      onKeyDown={(event) => {
        if (event.key === "Escape" && !event.defaultPrevented && !event.isPropagationStopped() &&
          modeConcentre && !editionBloquee && !menuOuvert) {
          setModeConcentre(false);
          event.currentTarget.querySelector<HTMLButtonElement>(".gantt-focus-button")?.focus();
        }
      }}
    >
      <header className="gantt-head">
        <div className="gantt-head-titre">
          <h2>Planning{modeConcentre && nomProjet ? ` · ${nomProjet}` : ""}</h2>
          <div className="gantt-summary gantt-head-resume">
            <p className="gantt-summary-dates">
              {debut && <span>Début <strong>{formatDate(debut)}</strong></span>}
              {fin && !apercu && <span>Fin prévue <strong>{formatDate(fin)}</strong></span>}
              {!!sansDate.length && <span><strong>{sansDate.length}</strong> {sansDate.every(tache => tache.type === "jalon")
                ? sansDate.length === 1 ? "jalon à dater" : "jalons à dater"
                : sansDate.length === 1 ? "élément à dater" : "éléments à dater"}</span>}
            </p>
          </div>
        </div>

        {etat && (
          <div ref={barreCommandes} className="gantt-toolbar" role="group" aria-label="Commandes du planning" onKeyDown={naviguerMenu}>
            {!lectureSeule && (
              <>
                <button
                  type="button"
                  ref={boutonCreation}
                  className="button primary sm"
                  disabled={editionBloquee}
                  onClick={() => ouvrirEditionTache({ typeInitial: "tache" })}
                >
                  Créer une tâche
                </button>
                <div className="gantt-menu gantt-menu-ajouter">
                  <button
                    type="button"
                    className="button secondary sm"
                    aria-haspopup="menu"
                    aria-expanded={menuOuvert === "ajouter"}
                    aria-label="Ajouter un jalon ou un groupe"
                    disabled={editionBloquee}
                    onClick={() => setMenuOuvert(menuOuvert === "ajouter" ? null : "ajouter")}
                  >
                    Jalon ou groupe ▾
                  </button>
                  {menuOuvert === "ajouter" && (
                    <div className="gantt-menu-pop" role="menu" aria-label="Ajouter un élément">
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); ouvrirEditionTache({ typeInitial: "jalon" }); }}>
                        Ajouter un jalon
                      </button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); ouvrirEditionTache({ typeInitial: "groupe" }); }}>
                        Ajouter un groupe
                      </button>
                    </div>
                  )}
                </div>
              </>
            )}
            {!lectureSeule && (
              <button type="button" className="button secondary sm" disabled={editionBloquee || !tacheSelectionnee}
                onClick={() => { if (tacheSelectionnee) ouvrirEditionTache({ tache: tacheSelectionnee }); }}>
                Modifier
              </button>
            )}
            {!lectureSeule && taches.length >= 2 && (
              <button
                type="button"
                className="button secondary sm"
                disabled={editionBloquee}
                onClick={() => ouvrirEditionLien({ defaut: { predecesseur: tacheSelectionnee?.cle } })}
              >
                Relier deux tâches
              </button>
            )}
            {!lectureSeule && etat.annulation_disponible && (
              <button type="button" className="button secondary sm" disabled={editionBloquee}
                onClick={() => void annulerDerniereModification()}>
                Annuler la dernière modification
              </button>
            )}
            <div className="gantt-menu gantt-toolbar-fichier">
              <button
                type="button"
                className="button secondary sm"
                aria-haspopup="menu"
                aria-expanded={menuOuvert === "fichier"}
                onClick={() => setMenuOuvert(menuOuvert === "fichier" ? null : "fichier")}
              >
                Fichier ▾
              </button>
              {menuOuvert === "fichier" && local && (
                <div className="gantt-menu-pop" role="menu" aria-label="Fichier"
                  onClick={(event) => {
                    if ((event.target as HTMLElement).closest('[role="menuitem"]:not(:disabled)')) setMenuOuvert(null);
                  }}>
                  {local.actions}
                </div>
              )}
              {menuOuvert === "fichier" && !local && (
                <div className="gantt-menu-pop" role="menu" aria-label="Fichier">
                  {!lectureSeule && !fichierBloque && (
                    <button
                      type="button"
                      role="menuitem"
                      className="gantt-menu-item"
                      onClick={() => { setMenuOuvert(null); setFichierDistant(undefined); setTransfertOuvert(false); setImportOuvert(true); }}
                    >
                      Importer un fichier .gan
                    </button>
                  )}
                  {drapeaux?.can_export && (
                    <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setExportOuvert(true); }}>
                      Exporter un fichier .gan
                    </button>
                  )}
                  {drapeaux?.can_export && (
                    <>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setImagesOuvert(true); }}>Images</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setHtmlOuvert(true); }}>Rapport HTML</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setPdfOuvert(true); }}>Rapport PDF</button>
                    </>
                  )}
                  {!lectureSeule && !fichierBloque && (
                    <>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setEchange("csv"); }}>CSV</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setEchange("xlsx"); }}>Tableur</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setEchange("mspdi"); }}>Microsoft Project</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setIcalOuvert(true); }}>iCalendar</button>
                      <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setFichierDistant(undefined); setImportOuvert(false); setTransfertOuvert(true); }}>
                        Transfert local
                      </button>
                    </>
                  )}
                  {drapeaux?.can_share && !lectureSeule && !fichierBloque && (
                    <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setDistantOuvert(true); }}>
                      Fichiers distants
                    </button>
                  )}
                  {document.body.dataset.kiaraDesktop === "true" && !fichierBloque && (
                    <a className="gantt-menu-item" role="menuitem" href="/planning-local" onClick={() => setMenuOuvert(null)}>
                      Travailler hors ligne
                    </a>
                  )}
                </div>
              )}
            </div>
            <div className="gantt-menu">
              <button
                type="button"
                className="button secondary sm"
                aria-haspopup="menu"
                aria-expanded={menuOuvert === "vue"}
                onClick={() => setMenuOuvert(menuOuvert === "vue" ? null : "vue")}
              >
                Vue ▾
              </button>
              {menuOuvert === "vue" && (
                <div className="gantt-menu-pop" role="menu" aria-label="Options de vue">
                  {!lectureSeule && <>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setRessourcesOuvertes(true); }}>Ressources</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setChargeOuverte(true); }}>Charge</button>
                  {drapeaux?.can_view_costs && (
                    <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setCoutsOuverts(true); }}>Coûts</button>
                  )}
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setColonnesOuvertes(true); }}>Colonnes</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setFormulesOuvertes(true); }}>Formules</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setPertOuvert(true); setDetailsCritiques(true); }}>Analyse du chemin critique et PERT</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setCalendrierOuvert(true); }}>Calendrier</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setReglagesOuverts(true); }}>Réglages</button>
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); if (onOpenHistory) onOpenHistory(); else setHistoriqueOuvert(true); }}>Historique</button>
                  {tacheSelectionnee && !editionBloquee && (
                    <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setAffectationsOuvertes(true); }}>Affectations</button>
                  )}
                  </>}
                  <button type="button" role="menuitem" className="gantt-menu-item" onClick={() => { setMenuOuvert(null); setReferencesOuvertes(true); }}>Références</button>
                  {!horsLigne && <button type="button" role="menuitem" className="gantt-menu-item"
                    onClick={() => { setMenuOuvert(null); setAssistantOuvert(valeur => !valeur); }}>
                    {assistantOuvert ? "Fermer les suggestions" : "Suggestions de planification"}
                  </button>}
                  <button type="button" role="menuitem" className="gantt-menu-item" disabled={fichierBloque}
                    onClick={() => { setMenuOuvert(null); setEssai(valeur => valeur + 1); if (!horsLigne) onSaved?.(); }}>
                    Recharger le planning
                  </button>
                </div>
              )}
            </div>
            <GanttFocusButton actif={modeConcentre} onChange={setModeConcentre} />
          </div>
        )}
      </header>

      {lectureSeule && (
        <p className="gantt-readonly" role="status">
          Consultation seule : le planning ne peut pas être modifié.
        </p>
      )}

      {erreur && (
        <div className="gantt-error" role="alert">
          <p>{erreur}</p>
          <button type="button" className="button secondary sm" onClick={() => setEssai((valeur) => valeur + 1)}>
            Réessayer
          </button>
        </div>
      )}

      {chargement && !etat && !erreur && <LoadingState label="Chargement du planning" />}

      {etat && (
        <div className="gantt-viewbar">
          <div role="group" aria-label="Zoom de la chronologie" className="gantt-zooms">
            {ZOOMS.map((valeur) => (
              <button
                key={valeur.id}
                type="button"
                className={zoom === valeur.id ? "active" : ""}
                aria-pressed={zoom === valeur.id}
                onClick={() => changerZoom(valeur.id)}
              >
                {valeur.libelle}
              </button>
            ))}
          </div>
          <button type="button" className="button secondary sm" onClick={allerAujourdhui}>
            Aujourd'hui
          </button>
          <button type="button" className="button secondary sm" onClick={ajusterVue}>
            Ajuster l’échelle
          </button>
          {taches.length > 0 && (
            <div className="gantt-outils">
              <details className="gantt-outil">
                <summary>Filtres{Object.keys(filtre).some((cle) => filtre[cle as keyof Filtre] !== FILTRE_VIDE[cle as keyof Filtre]) ? " actifs" : ""}</summary>
                <div className="gantt-outil-panneau">
                  <ViewOptions
                  filtre={filtre}
                  onChange={(valeur) => {
                    setFiltre(valeur);
                    const stockage = stockageVue();
                    if (stockage) enregistrerVue(stockage, projectId, operateur, valeur);
                  }}
                  responsables={(etat.instantane.ressources ?? []).map((ressource) => ({
                    cle: ressource.cle,
                    nom: ressource.nom,
                  }))}
                  total={taches.length}
                  affichees={tachesAffichees.length}
                  suggestion={suggestion}
                  critiques={[...critiques]}
                  onApprocher={(cle) => {
                    setFiltre({ ...FILTRE_VIDE });
                    setSelection(cle);
                  }}
                  />
                </div>
              </details>
              {menuColonnes}
              {!lectureSeule && tacheSelectionnee && !editionBloquee && (
                <details className="gantt-outil">
                  <summary>Structure</summary>
                  <div className="gantt-outil-panneau">
                    <TaskTreeActions
                      archivage
                      nouvelleCle={() => crypto.randomUUID()}
                      taches={taches}
                      liens={liens}
                      selection={selection ? [selection] : []}
                      lectureSeule={lectureSeule}
                      onTaches={(modifiees) => {
                        const operations: Operation[] = modifiees.flatMap(tache => {
                          const actuelle = taches.find(valeur => valeur.cle === tache.cle);
                          if (tache.type === "jalon" || !actuelle || actuelle.parent === tache.parent) return [];
                          return [{ type: "tache_deplacer", valeurs: { cle: tache.cle, parent: tache.parent } }];
                        });
                        const ordre = modifiees.filter(tache => tache.type !== "jalon").map(tache => tache.cle);
                        const courant = taches.filter(tache => tache.type !== "jalon").map(tache => tache.cle);
                        if (ordre.some((cle, index) => cle !== courant[index])) {
                          operations.push({ type: "tache_ordonner", valeurs: { ordre } });
                        }
                        if (operations.length) void lancerApercu(operations);
                      }}
                      onOperations={(operations, message) => {
                        setAvis(message);
                        void lancerApercu(operations);
                      }}
                      onRetirer={(cles) => void lancerApercu([{ type: "tache_archiver", valeurs: { cles } }])}
                    />
                  </div>
                </details>
              )}
            </div>
          )}
          <div className="gantt-viewbar-options">
            {lienSelectionne && !lectureSeule && !editionBloquee && (
              <>
                <span className="gantt-lien-selection" role="status">
                  Lien {taches.find((t) => t.cle === lienSelectionne.predecesseur)?.nom ?? lienSelectionne.predecesseur}
                  {" → "}
                  {taches.find((t) => t.cle === lienSelectionne.successeur)?.nom ?? lienSelectionne.successeur}
                </span>
                <button
                  type="button"
                  className="button secondary sm"
                  onClick={() => ouvrirEditionLien({ lien: lienSelectionne })}
                >
                  Modifier le lien
                </button>
                <button
                  type="button"
                  className="button secondary sm"
                  onClick={() =>
                    void lancerApercu([{
                      type: "lien",
                      valeurs: { action: "supprimer", predecesseur: lienSelectionne.predecesseur, successeur: lienSelectionne.successeur },
                    }])
                  }
                >
                  Retirer le lien
                </button>
              </>
            )}
            {debut && <>
            <label>
              <input
                type="checkbox"
                checked={referencesOuvertes}
                onChange={(event) => setReferencesOuvertes(event.target.checked)}
              />
              Référence
            </label>
            <label>
              <input
                type="checkbox"
                checked={pertOuvert}
                onChange={(event) => {
                  setPertOuvert(event.target.checked);
                  if (!event.target.checked) setDetailsCritiques(false);
                }}
              />
              Chemin critique
            </label>
            </>}
          </div>
        </div>
      )}

      {placement && !lectureSeule && (
        <form
          className="gantt-placement"
          aria-label={`Placer ${placement.nom}`}
          onSubmit={(event) => {
            event.preventDefault();
            const date = new FormData(event.currentTarget).get("debut");
            if (typeof date !== "string" || !date) return;
            placerAuClic(placement.cle, date, declencheur);
            setPlacement(null);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              setPlacement(null);
              requestAnimationFrame(() => declencheur?.focus({ preventScroll: true }));
            }
          }}
        >
          <strong>{placement.nom}</strong>
          <label>Date <input name="debut" type="date" required autoFocus /></label>
          <button type="button" className="button secondary sm" onClick={() => {
            setPlacement(null);
            requestAnimationFrame(() => declencheur?.focus({ preventScroll: true }));
          }}>Annuler</button>
          <button type="submit" className="button primary sm">Prévisualiser</button>
        </form>
      )}
      {(apercu || apercuChargement || apercuErreur || conflit) && (
        <PlanPreview
          simulation={apercu}
          chargement={apercuChargement}
          erreur={apercuErreur}
          conflit={conflit}
          taches={taches.map((tache) => ({ cle: tache.cle, nom: tache.nom }))}
          perime={!!apercu && !!etat && apercu.revision !== etat.revision}
          finProjetAvant={fin}
          projectionAvant={etat?.projection.taches}
          compact
          onAppliquer={() => {
            void appliquerApercu();
          }}
          onAnnuler={() => {
            controleurApercu.current?.abort();
            demandeApercu.current = null;
            setApercuChargement(false);
            setApercu(null);
            setOperationsEnAttente([]);
            setApercuErreur(null);
            setConflit(false);
            requestAnimationFrame(() => {
              if (declencheur?.isConnected && !declencheur.matches("input, select")) {
                declencheur.focus({ preventScroll: true });
                return;
              }
              const ligne = [...(voletDroite.current?.querySelectorAll<HTMLElement>(".gantt-timeline-ligne") ?? [])]
                .find(element => element.dataset.cle === selection);
              const cible = ligne?.querySelector<HTMLElement>(".gantt-placer") ?? boutonCreation.current;
              cible?.focus({ preventScroll: true });
            });
          }}
          onActualiser={() => {
            if (annulationDe) {
              setAvis("Le planning a changé. Vérifiez les modifications qui peuvent encore être annulées.");
              setEssai(valeur => valeur + 1);
              demandeApercu.current = null;
              setOperationsEnAttente([]);
              setApercu(null);
              setConflit(false);
              return;
            }
            void lirePlanning(projectId).then((nouvelEtat) => {
              if (!monte.current) return;
              setEtat(nouvelEtat);
              setTachesLocales(nouvelEtat.instantane.taches);
              setLiens(nouvelEtat.instantane.liens);
              void lancerApercu(operationsEnAttente, nouvelEtat, undefined, declencheur, true);
            }).catch((probleme) => setApercuErreur(messageErreur(probleme)));
          }}
        />
      )}

      {etat && avis && (
        <p className="gantt-avis" role="status">
          {avis}
        </p>
      )}

      {editionLien && (
        <DependencyEditor
          taches={taches.map((tache) => ({ cle: tache.cle, nom: tache.nom }))}
          liens={liens}
          lien={editionLien.lien ?? null}
          defaut={editionLien.defaut}
          onValider={(candidat) => {
            const existant = editionLien.lien;
            const operations: Operation[] = existant ? [{ type: "lien", valeurs: {
              action: "supprimer", predecesseur: existant.predecesseur, successeur: existant.successeur,
            } }] : [];
            operations.push({ type: "lien", valeurs: { action: "creer", ...candidat } });
            fermerEditionLien();
            void lancerApercu(operations, etat, undefined, declencheur);
          }}
          onSupprimer={(cible) => {
            fermerEditionLien();
            void lancerApercu([{ type: "lien", valeurs: {
              action: "supprimer", predecesseur: cible.predecesseur, successeur: cible.successeur,
            } }]);
          }}
          onFermer={fermerEditionLien}
        />
      )}

      {etat && (
        <div className="gantt-edition-grid">
          <div
            className="gantt-board"
            style={
              {
                "--gantt-gauche": `${largeurGauche}px`,
                "--gantt-ligne": `${HAUTEUR_LIGNE}px`,
                "--gantt-head-hauteur": `${(zoom === "jour" ? 3 : zoom === "mois" ? 2 : 1) * HAUTEUR_ENTETE_LIGNE}px`,
              } as CSSProperties
            }
          >
            <div
              className="gantt-volet gantt-volet-gauche"
              ref={voletGauche}
              onScrollCapture={synchroniserVolets}
            >
                {tachesVue.length > 0 ? (
                <TaskTreeTable
                  taches={tachesAffichees}
                  projection={projectionVue?.taches}
                  responsables={responsables}
                  selection={selection}
                  onSelection={choisirLigne}
                  onOuvrir={(cle) => {
                    const trouvee = taches.find((valeur) => valeur.cle === cle);
                    if (trouvee) ouvrirEditionTache({ tache: trouvee });
                  }}
                  lectureSeule={lectureSeule}
                  onLignesChange={setLignesVisibles}
                  modeSplit
                  onMenuColonnes={recevoirMenuColonnes}
                />
              ) : (
                <div className="gantt-empty">
                  <p>Ce planning ne contient encore aucune tâche.</p>
                  {!lectureSeule && (
                    <p>Créez une tâche ou importez un planning GanttProject depuis le menu Fichier.</p>
                  )}
                </div>
              )}
            </div>
            <div
              className="gantt-separateur"
              role="separator"
              aria-orientation="vertical"
              aria-label="Largeur de l'arborescence"
              aria-valuemin={260}
              aria-valuemax={560}
              aria-valuenow={largeurGauche}
              tabIndex={0}
              onKeyDown={(event) => {
                if (event.key === "ArrowLeft") { event.preventDefault(); ajusterLargeurGauche(-20); }
                else if (event.key === "ArrowRight") { event.preventDefault(); ajusterLargeurGauche(20); }
              }}
              onPointerDown={commencerSeparateur}
            />
            <div
              className="gantt-volet gantt-volet-droite"
              ref={voletDroite}
              onScrollCapture={synchroniserVolets}
            >
              <Timeline
                lignes={tachesVue.length ? lignesVisibles : []}
                largeurDisponible={largeurCalendrier}
                reference={referencesOuvertes ? referenceCourante : undefined}
                critiques={pertOuvert ? critiques : undefined}
                onPlacerAuClic={lectureSeule || editionBloquee ? undefined : placerAuClic}
                onPlacer={lectureSeule || editionBloquee ? undefined : (ligne) => {
                  setDeclencheur(document.activeElement instanceof HTMLElement ? document.activeElement : null);
                  setSelection(ligne.cle);
                  setPlacement(ligne);
                }}
                onCreerPlage={lectureSeule || editionBloquee ? undefined : creerPlage}
                onLierGeste={lectureSeule || editionBloquee ? undefined : lierGeste}
                debut={bornesAffichage.debut}
                fin={bornesAffichage.fin}
                zoom={zoom}
                joursChomes={joursChomes}
                selection={selection}
                onSelection={choisirLigne}
                defilement={defilement}
                onDefilement={setDefilement}
                hauteurLigne={HAUTEUR_LIGNE}
                gestes={lectureSeule || editionBloquee ? undefined : {
                  projection: (ligne) => {
                    const geste = gestes.projection;
                    if (!geste || geste.cle !== ligne.cle) return { debut: ligne.debut, fin: ligne.fin };
                    if (geste.mode === "deplacer") {
                      return {
                        debut: ligne.debut ? ajouterJours(ligne.debut, geste.deltaJours) : ligne.debut,
                        fin: ligne.fin ? ajouterJours(ligne.fin, geste.deltaJours) : ligne.fin,
                      };
                    }
                    // Redimensionnement : la fin candidate suit la durée ouvrée sur
                    // le calendrier du projet, comme la projection serveur.
                    const tache = taches.find((valeur) => valeur.cle === ligne.cle);
                    const duree = Math.max(0, (tache?.duree ?? 0) + geste.deltaJours);
                    const calendrier = etat.instantane.calendrier;
                    return {
                      debut: ligne.debut,
                      fin: ligne.debut ? finOuvree(calendrier, ligne.debut, duree) : null,
                    };
                  },
                  commencer: gestes.commencer,
                  bouger: gestes.bouger,
                  terminer: gestes.terminer,
                  annuler: gestes.annuler,
                  enCours: gestes.projection?.cle ?? null,
                }}
                calque={(echelle, lignes) => (
                  <DependenciesLayer
                    echelle={echelle}
                    lignes={lignes}
                    liens={liensVue}
                    selection={selection}
                    onSelection={setSelection}
                    hauteurLigne={HAUTEUR_LIGNE}
                  />
                )}
              />
            </div>
          </div>
        {editionTache && (
          <aside className="gantt-task-inspector" aria-label="Fiche de tâche">
            <TaskEditor
              tache={editionTache.tache ?? null}
              typeInitial={editionTache.typeInitial ?? "tache"}
              parent={
                editionTache.tache?.parent
                  ? {
                      cle: editionTache.tache.parent,
                      nom: taches.find((valeur) => valeur.cle === editionTache.tache?.parent)?.nom ?? "",
                    }
                  : taches.find((valeur) => valeur.cle === selection && valeur.type === "groupe") ?? null
              }
              responsables={(etat?.instantane.ressources ?? []).map((ressource) => ({
                cle: ressource.cle,
                nom: ressource.nom,
              }))}
              onValider={(champs, intention) => appliquerTache(champs, intention, editionTache.tache)}
              onFermer={fermerEditionTache}
              lectureSeule={lectureSeule}
            />
          </aside>
        )}
        </div>
      )}

      {ressourcesOuvertes && etat && (
        <ResourceEditor
          ressources={etat.instantane.ressources}
          absences={etat.instantane.absences}
          canEdit={!lectureSeule}
          canViewCosts={!!drapeaux?.can_view_costs}
          onValider={(champs) => {
            appliquerRessource(champs);
            if (champs.action === "supprimer") setRessourcesOuvertes(false);
          }}
          onFermer={() => setRessourcesOuvertes(false)}
        />
      )}

      {affectationsOuvertes && etat && selection && (
        <AssignmentEditor
          tache={{
            cle: selection,
            nom: taches.find((valeur) => valeur.cle === selection)?.nom ?? selection,
            responsable: taches.find((valeur) => valeur.cle === selection)?.responsable ?? null,
          }}
          affectations={etat.instantane.affectations}
          ressources={etat.instantane.ressources}
          canEdit={!lectureSeule}
          onOperations={(operations, message) => {
            setAvis(message);
            void lancerApercu(operations.map(({ type, valeurs }) => {
              const { task_id, resource_id, load_percent, responsible, ...autres } = valeurs;
              return { type, valeurs: { ...autres, tache: task_id, ressource: resource_id,
                charge: load_percent, responsable: responsible } };
            }));
          }}
          onFermer={() => setAffectationsOuvertes(false)}
        />
      )}

      {chargeOuverte && etat && (
        <ResourceTimeline
          taches={etat.projection.taches}
          affectations={etat.instantane.affectations}
          ressources={etat.instantane.ressources}
          absences={etat.instantane.absences}
          calendrier={etat.instantane.calendrier}
          echelle={echelleVue}
          onOuvrirTache={(cle) => {
            setSelection(cle);
            setChargeOuverte(false);
          }}
        />
      )}

      {coutsOuverts && etat && (
        <TaskCosts
          taches={etat.instantane.taches}
          projection={etat.projection.taches}
          affectations={etat.instantane.affectations}
          ressources={etat.instantane.ressources}
          calendrier={etat.instantane.calendrier}
          devise={etat.instantane.projet.devise}
          canViewCosts={!!drapeaux?.can_view_costs}
        />
      )}

      {colonnesOuvertes && (
        <CustomColumns
          proprietes={proprietes}
          canEdit={!lectureSeule}
          onValider={(nouvelles) => {
            setProprietes(nouvelles);
            try {
              stockageVue()?.setItem(cleReglages(projectId, operateur, "colonnes-personnalisees"), JSON.stringify(nouvelles));
            } catch {
              setAvis("Les colonnes sont actives pour cette session. Le navigateur a refusé de les mémoriser.");
              return;
            }
            setAvis(
              nouvelles.length === 1
                ? "1 propriété personnalisée retenue pour cet écran."
                : `${nouvelles.length} propriétés personnalisées retenues pour cet écran.`,
            );
          }}
          onFermer={() => setColonnesOuvertes(false)}
        />
      )}

      {formulesOuvertes && etat && (
        <FormulaEditor
          lignes={lignesFormules}
          colonnes={colonnesCalculees}
          canViewCosts={!!drapeaux?.can_view_costs}
          onValider={(nouvelles) => {
            setColonnesCalculees(nouvelles);
            const stockage = stockageVue();
            if (stockage) enregistrerColonnesCalculees(stockage, projectId, operateur, nouvelles);
            setAvis(
              nouvelles.length === 0
                ? "Aucune colonne calculée : les colonnes de base restent seules affichées."
                : nouvelles.length === 1
                  ? "1 colonne calculée retenue et mémorisée pour ce projet."
                  : `${nouvelles.length} colonnes calculées retenues et mémorisées pour ce projet.`,
            );
          }}
          onFermer={() => setFormulesOuvertes(false)}
        />
      )}

      {referencesOuvertes && etat && (
        <BaselineOverlay
          baselines={referencesProposees}
          choisie={idReference ?? referenceActive?.cle}
          onChoisir={(cle) => {
            setReferencesErreur("");
            memoriserReferences({ ...references, choisie: cle });
          }}
          taches={projectionVue?.taches ?? []}
          observations={tachesVue}
          chargement={referencesChargement || (!!idReference && !referenceActive && !referencesErreur)}
          erreur={referencesErreur}
          onOuvrirTache={(cle) => {
            setSelection(cle);
          }}
          onFiger={!lectureSeule && !apercu && !referenceFigeeEnCours ? () => void figerReference() : undefined}
          onGerer={onOpenBaselines}
          onFermer={() => setReferencesOuvertes(false)}
        />
      )}

      {pertOuvert && detailsCritiques && (
        <>
          <CriticalPathView
            analyse={analyseCritique}
            taches={tachesVue}
            liens={liensVue}
            selection={selection}
            onSelection={setSelection}
          />
          <PertGraph
            taches={taches}
            liens={liens}
            selection={selection}
            onSelection={setSelection}
            onOuvrirTache={(cle) => {
              setSelection(cle);
              setPertOuvert(false);
            }}
          />
        </>
      )}

      {calendrierOuvert && etat && (
        <CalendarEditor
          calendrier={etat.instantane.calendrier}
          debutProjet={debut}
          finProjet={fin}
          canEdit={!lectureSeule}
          onValider={(calendrier) => {
            const ordre = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"] as const;
            setAvis("Calendrier modifié : vérifiez le décalage proposé avant de l'appliquer.");
            void lancerApercu([
              {
                type: "calendrier",
                valeurs: {
                  semaine: ordre.map((jour) => !!calendrier.semaine[jour]),
                  feries: [...calendrier.feries],
                },
              },
            ]);
          }}
          onFermer={() => setCalendrierOuvert(false)}
        />
      )}

      {reglagesOuverts && (
        <ChartSettings
          reglages={reglages}
          canEdit={!lectureSeule}
          onValider={(valeurs) => {
            setReglages(valeurs);
            const stockage = stockageVue();
            if (stockage) {
              enregistrerReglages(stockage, projectId, operateur, SECTION_DIAGRAMME, valeurs);
            }
            setAvis("Réglages d'affichage mémorisés pour ce projet.");
          }}
          onFermer={() => setReglagesOuverts(false)}
        />
      )}

      {historiqueOuvert && etat && (
        <PlanningHistory
          evenements={historique}
          revision={etat.revision}
          instantane={{
            taches: etat.instantane.taches.map((tache) => ({ cle: tache.cle })),
            affectations: etat.instantane.affectations.map((valeur) => ({
              tache: valeur.tache,
              ressource: valeur.ressource,
            })),
          }}
          canEdit={!lectureSeule}
          onOperations={(operations, message) => {
            setAvis(message);
            void lancerApercu(operations);
          }}
          onFermer={() => setHistoriqueOuvert(false)}
        />
      )}

      {echange && etat && (
        <FormatExchange
          key={echange}
          format={echange}
          projectId={projectId}
          canImport={!lectureSeule}
          canExport={!!drapeaux?.can_export}
          onValider={(operations) => {
            setEchange(null);
            void lancerApercu(operations);
          }}
          onExporter={() => void exporterRapport(echange, {})}
          onFermer={() => setEchange(null)}
        />
      )}

      {icalOuvert && (
        <CalendarImport
          joursExistants={etat?.instantane.calendrier.feries ?? []}
          canEdit={!lectureSeule}
          onRetenir={(jours) => {
            if (!etat) return;
            const calendrier = etat.instantane.calendrier;
            const ordre = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"] as const;
            setIcalOuvert(false);
            void lancerApercu([{ type: "calendrier", valeurs: {
              semaine: ordre.map(jour => calendrier.semaine[jour]),
              feries: [...new Set([...calendrier.feries, ...jours])].sort(),
            } }]);
          }}
          onFermer={() => setIcalOuvert(false)}
        />
      )}

      {imagesOuvert && etat && (
        <WorkspaceViewBoundary><Suspense fallback={<LoadingState/>}><ChartExport
          taches={etat.projection.taches}
          groupesCharge={calculerCharge({
            taches: etat.projection.taches,
            affectations: etat.instantane.affectations,
            ressources: etat.instantane.ressources,
            absences: etat.instantane.absences,
            calendrier: etat.instantane.calendrier,
            granularite: "jour",
          })}
          titre={etat.instantane.projet.nom}
          revision={etat.revision}
          canExport={!!drapeaux?.can_export}
          onPreparer={({ format, ...image }) => void exporterRapport(format, { image })}
          onFermer={() => setImagesOuvert(false)}
        /></Suspense></WorkspaceViewBoundary>
      )}

      {htmlOuvert && etat && (
        <WorkspaceViewBoundary><Suspense fallback={<LoadingState/>}><HtmlReportOptions
          revision={etat.revision}
          titre={etat.instantane.projet.nom}
          canExport={!!drapeaux?.can_export}
          onPreparer={(html) => void exporterRapport("html", { html })}
          onFermer={() => setHtmlOuvert(false)}
        /></Suspense></WorkspaceViewBoundary>
      )}

      {pdfOuvert && etat && (
        <WorkspaceViewBoundary><Suspense fallback={<LoadingState/>}><PdfReportOptions
          revision={etat.revision}
          titre={etat.instantane.projet.nom}
          canExport={!!drapeaux?.can_export}
          onPreparer={(pdf) => void exporterRapport("pdf", { pdf })}
          onFermer={() => setPdfOuvert(false)}
        /></Suspense></WorkspaceViewBoundary>
      )}

      {distantOuvert && (
        <RemoteProjectActions
          fichiers={fichiersDistants}
          etat={etatDistant}
          canShare={!!drapeaux?.can_share && !lectureSeule}
          onLister={() => void actionDistante(async signal => {
            const { fichiers } = await listerFichiersDistants(projectId, signal);
            if (!signal.aborted) setFichiersDistants(fichiers);
          })}
          onOuvrir={(nom) => void actionDistante(async signal => {
            const { fichier, etag } = await lireFichierDistant(projectId, nom, signal);
            if (signal.aborted) return;
            setFichiersDistants(fichiers => fichiers.map(valeur => valeur.nom === nom ? { ...valeur, etag } : valeur));
            setFichierDistant(fichier);
            setTransfertOuvert(false);
            setImportOuvert(true);
          })}
          onPublier={(nom, etag, copie) => void actionDistante(async signal => {
            if (!etat) return;
            const publication = await publierFichierDistant(projectId, etat.revision, nom, etag, copie, signal);
            if (signal.aborted) return;
            setAvis([`« ${publication.nom} » est publié.`, ...publication.avertissements].join(" "));
            const { fichiers } = await listerFichiersDistants(projectId, signal);
            if (!signal.aborted) setFichiersDistants(fichiers);
          })}
          onFermer={() => {
            distantCourant.current?.abort();
            setDistantOuvert(false);
          }}
        />
      )}

      {assistantOuvert && (
        <AssistantPlanReview
          proposition={proposition}
          etat={etatProposition}
          revisionVisible={etat?.revision ?? 0}
          canApply={!lectureSeule}
          onAccepter={() => {
            if (!proposition) {
              setAvis("Aucune proposition ouverte : rien n'est appliqué.");
              return;
            }
            approuverProposition(projectId, proposition.recu)
              .then((issue) => {
                setEtatProposition("appliquee");
                setAvis(
                  issue.rejoue
                    ? "Cette proposition avait déjà été appliquée : rien n'a été réécrit."
                    : `Proposition appliquée : le planning passe en révision ${issue.revision}.`,
                );
                setEssai((valeur) => valeur + 1);
              })
              .catch((erreur) => {
                if (erreur instanceof ConflitRevision) setEtatProposition("perimee");
                setAvis(messageErreur(erreur));
              });
          }}
          onRefuser={(motif) => {
            if (!proposition) {
              setAvis("Aucune proposition ouverte : rien à refuser.");
              return;
            }
            refuserProposition(projectId, proposition.recu, motif)
              .then(() => {
                setEtatProposition("refusee");
                setAvis("Proposition refusée : le planning n'a pas changé.");
              })
              .catch((erreur) => setAvis(messageErreur(erreur)));
          }}
          onOuvrirTache={(cle) => {
            setSelection(cle);
            setAssistantOuvert(false);
          }}
          onFermer={() => setAssistantOuvert(false)}
        />
      )}

      {(importOuvert || transfertOuvert) && (
        <GanImportWizard
          key={transfertOuvert ? "transfert" : "import"}
          transfert={transfertOuvert ? etat?.instantane : undefined}
          fichierInitial={fichierDistant}
          projectId={projectId}
          revision={etat?.revision ?? 0}
          canEdit={!lectureSeule}
          parent={taches.find(tache => tache.cle === selection && tache.type === "groupe")?.cle}
          onOperations={(operations) => {
            setImportOuvert(false);
            setTransfertOuvert(false);
            void lancerApercu(operations);
          }}
          onFermer={() => { setImportOuvert(false); setTransfertOuvert(false); }}
        />
      )}

      {exportOuvert && etat && (
        <GanExportDialog
          projectId={projectId}
          instantane={etat.instantane}
          revision={etat.revision}
          onFermer={() => setExportOuvert(false)}
        />
      )}


    </section>
  );
}
