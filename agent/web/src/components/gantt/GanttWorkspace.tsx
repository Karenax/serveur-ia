/**
 * Vue Diagramme du planning (GAN-E03).
 *
 * Le composant est monté une seule fois par projet actif. Il lit l'état et les
 * capacités du serveur, annule la requête précédente au changement de projet et
 * laisse les cartes suivantes ajouter la table hiérarchique (E04), la
 * chronologie (E05) et l'édition (E07). Rien n'est écrit ici : la vue est en
 * lecture, et le dit quand les droits ne permettent pas d'éditer.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ErreurGantt, lireAnnulation, lireDrapeaux, lireEtat, lireFichierDistant, listerFichiersDistants,
  publierFichierDistant, telechargerRapport } from "../../lib/gantt/api";
import type { Drapeaux, EtatProjet } from "../../lib/gantt/types";
import { LoadingState } from "../Ui";
import { TaskTreeTable, type LigneVisible } from "./TaskTreeTable";
import { Timeline } from "./Timeline";
import { DependenciesLayer } from "./DependenciesLayer";
import { DependencyEditor } from "./DependencyEditor";
import { TaskEditor, type ChampsTache, type IntentionTache } from "./TaskEditor";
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
import { ChartExport } from "./ChartExport";
import { HtmlReportOptions } from "./HtmlReportOptions";
import { PdfReportOptions } from "./PdfReportOptions";
import { RemoteProjectActions, type EtatDistant, type FichierDistant } from "./RemoteProjectActions";
import { AssistantPlanReview, type EtatRevue } from "./AssistantPlanReview";
import type { EvenementVue } from "../../lib/gantt/undo";
import type { BaselineVue } from "../../lib/gantt/baseline";
import { calculerCharge, joursDeLaTache } from "../../lib/gantt/resourceLoad";
import { calculerCouts } from "../../lib/gantt/taskCosts";
import { cleValide, TYPES_PROPRIETE, type ProprietePerso } from "../../lib/gantt/customFields";
import {
  FILTRE_VIDE,
  MAX_REFERENCES,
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
import { LARGEUR_JOUR } from "../../lib/gantt/timeScale";
import type { ChampsRessource, Lien, Operation, ReponseSimulation, Tache } from "../../lib/gantt/types";
import { bornesDesTaches, type Zoom } from "../../lib/gantt/timeScale";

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
};

const stockageVue = (): Pick<Storage, "getItem" | "setItem"> | null => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
};

export function GanttWorkspace({ projectId, active = true, revision, operateur: operateurInitial = "local",
  onSaved, onOpenBaselines, onOpenHistory }: Props) {
  const [etat, setEtat] = useState<EtatProjet | null>(null);
  const [operateur, setOperateur] = useState(operateurInitial);
  const [drapeaux, setDrapeaux] = useState<Drapeaux | null>(null);
  const [erreur, setErreur] = useState("");
  const exportCourant = useRef<AbortController | null>(null);
  const [chargement, setChargement] = useState(false);
  const [essai, setEssai] = useState(0);
  const [selection, setSelection] = useState<string | null>(null);
  const [lignesVisibles, setLignesVisibles] = useState<LigneVisible[]>([]);
  const [zoom, setZoom] = useState<Zoom>("semaine");
  const [liens, setLiens] = useState<Lien[]>([]);
  const [tachesLocales, setTachesLocales] = useState<Tache[]>([]);
  const [editionTache, setEditionTache] = useState<{ tache?: Tache } | null>(null);
  const [editionLien, setEditionLien] = useState<{ lien?: Lien; defaut?: { predecesseur?: string; successeur?: string } } | null>(null);
  const [avis, setAvis] = useState("");
  const [apercu, setApercu] = useState<ReponseSimulation | null>(null);
  const [operationsEnAttente, setOperationsEnAttente] = useState<Operation[]>([]);
  const [annulationDe, setAnnulationDe] = useState<string>();
  const [apercuChargement, setApercuChargement] = useState(false);
  const [apercuErreur, setApercuErreur] = useState<string | null>(null);
  const [conflit, setConflit] = useState(false);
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
  const referencesMemorisees = (): ReferencesMemorisees => {
    const stockage = stockageVue();
    return stockage
      ? chargerReferences(stockage, projectId, operateur)
      : { choisie: "", references: [] };
  };
  const [references, setReferences] = useState<ReferencesMemorisees>(referencesMemorisees);
  /** Une référence figée ou choisie s'écrit tout de suite : rien n'attend le serveur. */
  const memoriserReferences = (valeurs: ReferencesMemorisees) => {
    setReferences(valeurs);
    const stockage = stockageVue();
    if (stockage) enregistrerReferences(stockage, projectId, operateur, valeurs);
  };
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
    if (!active) return;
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
  }, [projectId, active]);

  useEffect(() => {
    if (!active) return;
    const controleur = new AbortController();
    setEtat(null);
    setDrapeaux(null);
    setSelection(null);
    setLignesVisibles([]);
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
    setReferencesOuvertes(false);
    setReferences(referencesMemorisees());
    setPertOuvert(false);
    setCalendrierOuvert(false);
    setReglagesOuverts(false);
    setHistoriqueOuvert(false);
    setHistorique([]);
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
    setApercuErreur(null);
    setConflit(false);
    setErreur("");
    setChargement(true);
    Promise.all([
      lireEtat(projectId, { signal: controleur.signal }),
      lireDrapeaux(projectId, { signal: controleur.signal }),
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
  }, [projectId, active, essai, revision]);

  const taches = useMemo(() => tachesLocales.slice().sort((a, b) =>
    (a.ordre ?? Number.MAX_SAFE_INTEGER) - (b.ordre ?? Number.MAX_SAFE_INTEGER)), [tachesLocales]);
  const responsables = useMemo(
    () =>
      Object.fromEntries(
        (etat?.instantane.ressources ?? []).map((ressource) => [ressource.cle, ressource.nom]),
      ),
    [etat],
  );

  const debut = useMemo(() => {
    const dates = taches.map((tache) => tache.debut).filter((valeur): valeur is string => !!valeur);
    return dates.length ? dates.sort()[0] : etat?.instantane.projet.debut_reference ?? null;
  }, [taches, etat]);

  const fin = useMemo(() => {
    const dates = etat?.projection.taches
      .map((tache) => tache.fin_affichee)
      .filter((valeur): valeur is string => !!valeur) ?? [];
    return dates.length ? dates.sort()[dates.length - 1] : null;
  }, [etat]);

  const tachesAffichees = useMemo(
    () =>
      etat
        ? filtrerTaches(taches, etat.projection.taches, filtre, {
            aujourdhui: new Date().toISOString().slice(0, 10),
            critiques: etat.chemin_critique?.critiques,
          })
        : [],
    [taches, etat, filtre],
  );

  const suggestion = useMemo(() => {
    const recherche = sansAccents(filtre.recherche.trim());
    if (!recherche || tachesAffichees.length) return null;
    const trouvee = taches.find((valeur) => sansAccents(valeur.nom).includes(recherche));
    return trouvee ? { cle: trouvee.cle, nom: trouvee.nom } : null;
  }, [filtre, taches, tachesAffichees]);

  const bornes = useMemo(
    () => bornesDesTaches(lignesVisibles.map((ligne) => ({ debut: ligne.debut, fin: ligne.fin }))),
    [lignesVisibles],
  );
  const joursChomes = useMemo(
    () => new Set(etat?.instantane.calendrier.feries ?? []),
    [etat],
  );

  const lectureSeule = !!drapeaux && !drapeaux.can_edit;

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

  async function lancerApercu(operations: Operation[], base = etat, annulation?: string) {
    if (!base || lectureSeule) return;
    setOperationsEnAttente(operations);
    setAnnulationDe(annulation);
    setApercu(null);
    setApercuErreur(null);
    setConflit(false);
    setApercuChargement(true);
    try {
      const reponse = await simuler(projectId, {
        instantane: base.instantane,
        operations,
        expected_revision: base.revision,
      });
      if (!monte.current) return;
      setApercu(reponse);
    } catch (probleme) {
      if (!monte.current) return;
      if (probleme instanceof ConflitRevision) setConflit(true);
      else setApercuErreur(messageErreur(probleme));
    } finally {
      if (monte.current) setApercuChargement(false);
    }
  }

  async function appliquerApercu() {
    if (!etat || !apercu || lectureSeule || apercuChargement || conflit) return;
    setApercuChargement(true);
    setApercuErreur(null);
    try {
      await appliquer(projectId, {
        instantane: etat.instantane,
        operations: operationsEnAttente,
        request_id: `gantt-${crypto.randomUUID()}`,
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
      setApercu(null);
      setOperationsEnAttente([]);
      setConflit(false);
      setAvis("Planning enregistré.");
      setEssai((valeur) => valeur + 1);
      onSaved?.();
    } catch (probleme) {
      if (!monte.current) return;
      if (probleme instanceof ConflitRevision) setConflit(true);
      else setApercuErreur(messageErreur(probleme));
    } finally {
      if (monte.current) setApercuChargement(false);
    }
  }

  const gestes = useGestesTimeline({
    largeurJour: LARGEUR_JOUR[zoom],
    taches,
    onOperations: (operations) => {
      void lancerApercu(operations);
    },
  });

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
      void lancerApercu([{ type: "tache_creer", valeurs: {
        ...valeurs,
        cle: crypto.randomUUID(),
        parent: base ? base.parent : parentSelectionne?.cle ?? null,
        nom: intention === "dupliquer" ? `${champs.title} (copie)` : champs.title,
        type: base?.type === "jalon" ? "jalon" : "tache",
      } }]);
    } else if (base) {
      const modifier = { ...valeurs, type: intention === "jalon" ? "jalon" : base.type };
      const champsModifies = Object.fromEntries(
        Object.entries(modifier).filter(([champ, valeur]) =>
          JSON.stringify(base[champ as keyof Tache]) !== JSON.stringify(valeur)),
      );
      if (Object.keys(champsModifies).length) {
        void lancerApercu([{ type: "tache_modifier", valeurs: { cle: base.cle, ...champsModifies } }]);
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

  async function annulerDerniereModification() {
    if (!etat || lectureSeule) return;
    try {
      const annulation = await lireAnnulation(projectId);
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
    >
      <div className="gantt-summary">
        <p className="gantt-summary-dates">
          <span>Début <strong>{formatDate(debut)}</strong></span>
          <span>Fin prévisionnelle <strong>{formatDate(fin)}</strong></span>
          <span>Révision <strong>{etat?.revision ?? "—"}</strong></span>
        </p>
        <p className="gantt-summary-count">
          {taches.length
            ? `${taches.length} ${taches.length === 1 ? "tâche" : "tâches"} et jalons dans ce planning.`
            : "Aucune tâche dans ce planning."}
        </p>
      </div>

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

      {etat && taches.length === 0 && (
        <div className="gantt-empty">
          <p>Ce planning ne contient encore aucune tâche.</p>
          <p>Les dates se recalculent à mesure que les tâches sont ajoutées.</p>
        </div>
      )}

      {etat && taches.length > 0 && (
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
          onApprocher={(cle) => {
            setFiltre({ ...FILTRE_VIDE });
            setSelection(cle);
          }}
        />
      )}

      {etat && tachesAffichees.length > 0 && (
        <TaskTreeTable
          taches={tachesAffichees}
          projection={etat.projection.taches}
          responsables={responsables}
          selection={selection}
          onSelection={setSelection}
          onOuvrir={(cle) => {
            const trouvee = taches.find((valeur) => valeur.cle === cle);
            if (trouvee) setEditionTache({ tache: trouvee });
          }}
          lectureSeule={lectureSeule}
          onLignesChange={setLignesVisibles}
        />
      )}

      {etat && avis && (
        <p className="gantt-avis" role="status">
          {avis}
        </p>
      )}

      {etat && (!lectureSeule || drapeaux?.can_export) && (
        <div className="gantt-actions">
          {!lectureSeule && (
            <button type="button" className="button secondary sm" onClick={() => setEditionTache({})}>
              Créer une tâche
            </button>
          )}
          {!lectureSeule && taches.length >= 2 && (
            <button type="button" className="button secondary sm" onClick={() => setEditionLien({})}>
              Relier deux tâches
            </button>
          )}
          {!lectureSeule && (
            <button type="button" className="button secondary sm" onClick={() => { setFichierDistant(undefined); setTransfertOuvert(false); setImportOuvert(true); }}>
              Importer un fichier .gan
            </button>
          )}
          {drapeaux?.can_export && (
            <button type="button" className="button secondary sm" onClick={() => setExportOuvert(true)}>
              Exporter un fichier .gan
            </button>
          )}
          {drapeaux?.can_export && (
            <>
              <button type="button" className="button secondary sm" onClick={() => setImagesOuvert((valeur) => !valeur)}>
                Images
              </button>
              <button type="button" className="button secondary sm" onClick={() => setHtmlOuvert((valeur) => !valeur)}>
                Rapport HTML
              </button>
              <button type="button" className="button secondary sm" onClick={() => setPdfOuvert((valeur) => !valeur)}>
                Rapport PDF
              </button>
            </>
          )}
        </div>
      )}

      {etat && !lectureSeule && (
        <div className="gantt-actions">
          <button type="button" className="button secondary sm" onClick={() => setRessourcesOuvertes(true)}>
            Ressources
          </button>
          <button type="button" className="button secondary sm" onClick={() => setChargeOuverte((valeur) => !valeur)}>
            Charge
          </button>
          {drapeaux?.can_view_costs && (
            <button type="button" className="button secondary sm" onClick={() => setCoutsOuverts((valeur) => !valeur)}>
              Coûts
            </button>
          )}
          <button type="button" className="button secondary sm" onClick={() => setColonnesOuvertes((valeur) => !valeur)}>
            Colonnes
          </button>
          <button type="button" className="button secondary sm" onClick={() => setFormulesOuvertes((valeur) => !valeur)}>
            Formules
          </button>
          <button type="button" className="button secondary sm" onClick={onOpenBaselines ?? (() => setReferencesOuvertes((valeur) => !valeur))}>
            Références
          </button>
          <button type="button" className="button secondary sm" onClick={() => setPertOuvert((valeur) => !valeur)}>
            PERT
          </button>
          <button type="button" className="button secondary sm" onClick={() => setCalendrierOuvert((valeur) => !valeur)}>
            Calendrier
          </button>
          <button type="button" className="button secondary sm" onClick={() => setReglagesOuverts((valeur) => !valeur)}>
            Réglages
          </button>
          <button type="button" className="button secondary sm" onClick={onOpenHistory ?? (() => setHistoriqueOuvert((valeur) => !valeur))}>
            Historique
          </button>
          {etat.annulation_disponible && (
            <button type="button" className="button secondary sm" onClick={() => void annulerDerniereModification()}>
              Annuler la dernière modification
            </button>
          )}
          <button type="button" className="button secondary sm" onClick={() => setEchange(valeur => valeur === "csv" ? null : "csv")}>
            CSV
          </button>
          <button type="button" className="button secondary sm" onClick={() => setEchange(valeur => valeur === "xlsx" ? null : "xlsx")}>
            Tableur
          </button>
          <button type="button" className="button secondary sm" onClick={() => setEchange(valeur => valeur === "mspdi" ? null : "mspdi")}>
            Microsoft Project
          </button>
          <button type="button" className="button secondary sm" onClick={() => setIcalOuvert((valeur) => !valeur)}>
            iCalendar
          </button>
          {document.body.dataset.kiaraDesktop === "true" && (
            <a className="button secondary sm" href="/planning-local">Travailler hors ligne</a>
          )}
          {drapeaux?.can_share && (
            <button type="button" className="button secondary sm" onClick={() => setDistantOuvert(true)}>
              Fichiers distants
            </button>
          )}
          <button type="button" className="button secondary sm" onClick={() => { setFichierDistant(undefined); setImportOuvert(false); setTransfertOuvert(true); }}>
            Transfert local
          </button>
          <button type="button" className="button secondary sm" onClick={() => setAssistantOuvert((valeur) => !valeur)}>
            Assistant
          </button>
          {selection && (
            <button type="button" className="button secondary sm" onClick={() => setAffectationsOuvertes(true)}>
              Affectations
            </button>
          )}
        </div>
      )}

      {etat && taches.length > 0 && (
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
          baselines={references.references}
          choisie={references.choisie}
          onChoisir={(cle) =>
            memoriserReferences({ choisie: cle, references: references.references })
          }
          taches={etat.projection.taches}
          onOuvrirTache={(cle) => {
            setSelection(cle);
            setReferencesOuvertes(false);
          }}
          onFiger={() => {
            let numero = references.references.length + 1;
            while (references.references.some((valeur) => valeur.cle === `ref-${numero}`)) {
              numero += 1;
            }
            const cle = `ref-${numero}`;
            const snapshot: BaselineVue = {
              cle,
              nom: `Référence ${numero}`,
              date: new Date().toISOString().slice(0, 10),
              taches: etat.projection.taches.map((tache) => ({
                cle: tache.cle,
                nom: tache.nom,
                debut: tache.debut,
                duree: tache.duree,
              })),
            };
            memoriserReferences({
              choisie: cle,
              references: [snapshot, ...references.references].slice(0, MAX_REFERENCES),
            });
            setAvis(
              "Référence figée dans ce navigateur, pour ce projet et ce compte. Le serveur ne conserve pas encore les baselines.",
            );
          }}
          onFermer={() => setReferencesOuvertes(false)}
        />
      )}

      {pertOuvert && (
        <>
          <CriticalPathView
            analyse={etat?.chemin_critique}
            taches={taches}
            liens={liens}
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
        <ChartExport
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
        />
      )}

      {htmlOuvert && etat && (
        <HtmlReportOptions
          revision={etat.revision}
          titre={etat.instantane.projet.nom}
          canExport={!!drapeaux?.can_export}
          onPreparer={(html) => void exporterRapport("html", { html })}
          onFermer={() => setHtmlOuvert(false)}
        />
      )}

      {pdfOuvert && etat && (
        <PdfReportOptions
          revision={etat.revision}
          titre={etat.instantane.projet.nom}
          canExport={!!drapeaux?.can_export}
          onPreparer={(pdf) => void exporterRapport("pdf", { pdf })}
          onFermer={() => setPdfOuvert(false)}
        />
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
          transfert={transfertOuvert ? etat?.instantane.projet.nom : undefined}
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

      {editionTache && (
        <TaskEditor
          tache={editionTache.tache ?? null}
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
          onFermer={() => setEditionTache(null)}
          lectureSeule={lectureSeule}
        />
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
            setEditionLien(null);
            void lancerApercu(operations);
          }}
          onSupprimer={(cible) => {
            setEditionLien(null);
            void lancerApercu([{ type: "lien", valeurs: {
              action: "supprimer", predecesseur: cible.predecesseur, successeur: cible.successeur,
            } }]);
          }}
          onFermer={() => setEditionLien(null)}
        />
      )}

      {etat && bornes && lignesVisibles.length > 0 && (
        <Timeline
          lignes={lignesVisibles}
          debut={bornes.debut}
          fin={bornes.fin}
          zoom={zoom}
          joursChomes={joursChomes}
          selection={selection}
          onSelection={setSelection}
          onZoom={setZoom}
          gestes={{
            projection: (ligne) => {
              const tache = taches.find((valeur) => valeur.cle === ligne.cle);
              if (!tache) return { debut: ligne.debut, duree: 0 };
              return gestes.projectionDe(tache);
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
              liens={liens}
              selection={selection}
              onSelection={setSelection}
            />
          )}
        />
      )}

      {(apercu || apercuChargement || apercuErreur || conflit) && (
        <PlanPreview
          simulation={apercu}
          chargement={apercuChargement}
          erreur={apercuErreur}
          conflit={conflit}
          taches={taches.map((tache) => ({ cle: tache.cle, nom: tache.nom }))}
          onAppliquer={() => {
            void appliquerApercu();
          }}
          onAnnuler={() => {
            setApercu(null);
            setOperationsEnAttente([]);
            setApercuErreur(null);
            setConflit(false);
          }}
          onActualiser={() => {
            if (annulationDe) {
              setAvis("Le planning a changé. Vérifiez les modifications qui peuvent encore être annulées.");
              setEssai(valeur => valeur + 1);
              return;
            }
            void lireEtat(projectId).then((nouvelEtat) => {
              if (!monte.current) return;
              setEtat(nouvelEtat);
              setTachesLocales(nouvelEtat.instantane.taches);
              setLiens(nouvelEtat.instantane.liens);
              void lancerApercu(operationsEnAttente, nouvelEtat);
            }).catch((probleme) => setApercuErreur(messageErreur(probleme)));
          }}
        />
      )}

      {etat && (
        <p className="gantt-footnote">
          <button
            type="button"
            className="button secondary sm"
            onClick={() => {
              setEssai((valeur) => valeur + 1);
              onSaved?.();
            }}
          >
            Recharger le planning
          </button>
        </p>
      )}
    </section>
  );
}
