/**
 * Colonnes et propriétés personnalisées (GAN-F05).
 *
 * L'écran tient la configuration : clé stable, libellé renommable, type, ordre,
 * visibilité et archivage. Un aperçu valide une valeur selon le type choisi et
 * refuse une saisie douteuse en nommant la propriété. La correspondance
 * d'échange est affichée à part, pour montrer que le renommage ne change pas la
 * clé utilisée à l'import et à l'export.
 *
 * Limite assumée : le contrat B06 ne transporte pas encore cette configuration ;
 * elle reste locale à l'écran et le texte le dit.
 */
import { useMemo, useRef, useState } from "react";
import {
  TYPES_PROPRIETE,
  actives,
  ajouter,
  conversionExport,
  deplacer,
  renommer,
  trie,
  validerValeur,
  type ProprietePerso,
  type TypePropriete,
} from "../../lib/gantt/customFields";

type Props = {
  proprietes: ProprietePerso[];
  canEdit?: boolean;
  onValider: (proprietes: ProprietePerso[]) => void;
  onFermer: () => void;
  libelleFermeture?: string;
};

export function CustomColumns({ proprietes, canEdit = true, onValider, onFermer, libelleFermeture = "Fermer" }: Props) {
  const [locales, setLocales] = useState<ProprietePerso[]>(() => trie(proprietes));
  const [nom, setNom] = useState("");
  const [type, setType] = useState<TypePropriete>("texte");
  const [cle, setCle] = useState("");
  const [erreur, setErreur] = useState("");
  const [apercu, setApercu] = useState<{ cle: string; valeur: string }>({ cle: "", valeur: "" });
  const [apercuErreur, setApercuErreur] = useState("");
  const nomRef = useRef<HTMLInputElement | null>(null);

  const mapping = useMemo(() => conversionExport(locales), [locales]);
  const proprieteApercu = locales.find((valeur) => valeur.cle === apercu.cle) ?? null;

  function ajouterPropriete() {
    const resultat = ajouter(locales, nom, type, cle);
    if ("erreur" in resultat) {
      setErreur(resultat.erreur);
      nomRef.current?.focus();
      return;
    }
    setErreur("");
    setLocales(trie(resultat.proprietes));
    setNom("");
    setCle("");
    setType("texte");
  }

  function basculer(cleCible: string, champ: "visible" | "archive") {
    setLocales((precedente) =>
      precedente.map((valeur) =>
        valeur.cle === cleCible ? { ...valeur, [champ]: !valeur[champ] } : valeur,
      ),
    );
  }

  function validerApercu() {
    if (!proprieteApercu) {
      setApercuErreur("Choisissez une propriété pour vérifier une valeur.");
      return;
    }
    const resultat = validerValeur(proprieteApercu, apercu.valeur);
    setApercuErreur("erreur" in resultat ? resultat.erreur : "");
  }

  return (
    <section className="gantt-colonnes" aria-label="Colonnes personnalisées">
      <h4>Colonnes personnalisées</h4>
      <p className="gantt-colonnes-aide">
        La clé identifie la propriété à l'import et à l'export ; le libellé peut changer sans
        casser les fichiers déjà échangés. Une propriété archivée garde ses valeurs acquises.
      </p>
      <p className="gantt-colonnes-limite">
        Cette configuration reste locale à l'écran : le contrat d'échange ne l'enregistre pas
        encore.
      </p>

      {locales.length === 0 ? (
        <p className="gantt-colonnes-vide">Aucune propriété personnalisée pour ce planning.</p>
      ) : (
        <table className="gantt-colonnes-table">
          <caption>Propriétés, ordre et visibilité</caption>
          <thead>
            <tr>
              <th scope="col">Libellé</th>
              <th scope="col">Clé d'échange</th>
              <th scope="col">Type</th>
              <th scope="col">Visible</th>
              <th scope="col">Archivée</th>
              <th scope="col">Ordre</th>
            </tr>
          </thead>
          <tbody>
            {trie(locales).map((propriete, rang) => (
              <tr key={propriete.cle}>
                <th scope="row">
                  <input
                    aria-label={`Libellé de ${propriete.cle}`}
                    value={propriete.nom}
                    maxLength={120}
                    disabled={!canEdit}
                    onChange={(event) => {
                      const resultat = renommer(locales, propriete.cle, event.target.value);
                      if ("proprietes" in resultat) setLocales(resultat.proprietes);
                    }}
                  />
                </th>
                <td>
                  <code>{propriete.cle}</code>
                </td>
                <td>{TYPES_PROPRIETE.find((valeur) => valeur.valeur === propriete.type)?.libelle}</td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Visible ${propriete.cle}`}
                    checked={propriete.visible}
                    disabled={!canEdit}
                    onChange={() => basculer(propriete.cle, "visible")}
                  />
                </td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Archivée ${propriete.cle}`}
                    checked={propriete.archive}
                    disabled={!canEdit}
                    onChange={() => basculer(propriete.cle, "archive")}
                  />
                </td>
                <td className="gantt-colonnes-ordre">
                  <button
                    type="button"
                    className="button secondary sm"
                    aria-label={`Monter ${propriete.cle}`}
                    disabled={!canEdit || rang === 0}
                    onClick={() => setLocales(deplacer(locales, propriete.cle, -1))}
                  >
                    Monter
                  </button>
                  <button
                    type="button"
                    className="button secondary sm"
                    aria-label={`Descendre ${propriete.cle}`}
                    disabled={!canEdit || rang === trie(locales).length - 1}
                    onClick={() => setLocales(deplacer(locales, propriete.cle, 1))}
                  >
                    Descendre
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <fieldset className="gantt-colonnes-ajout">
        <legend>Ajouter une propriété</legend>
        <label>
          Libellé
          <input
            ref={nomRef}
            value={nom}
            maxLength={120}
            disabled={!canEdit}
            onChange={(event) => setNom(event.target.value)}
          />
        </label>
        <label>
          Type
          <select value={type} disabled={!canEdit} onChange={(event) => setType(event.target.value as TypePropriete)}>
            {TYPES_PROPRIETE.map((valeur) => (
              <option key={valeur.valeur} value={valeur.valeur}>
                {valeur.libelle}
              </option>
            ))}
          </select>
        </label>
        <label>
          Clé d'échange, facultative
          <input value={cle} maxLength={64} disabled={!canEdit} onChange={(event) => setCle(event.target.value)} />
        </label>
        <button type="button" className="button secondary sm" disabled={!canEdit} onClick={ajouterPropriete}>
          Ajouter
        </button>
      </fieldset>

      {erreur && (
        <p className="gantt-colonnes-erreur" role="alert">
          {erreur}
        </p>
      )}

      <fieldset className="gantt-colonnes-apercu">
        <legend>Vérifier une valeur</legend>
        <label>
          Propriété
          <select value={apercu.cle} onChange={(event) => setApercu({ ...apercu, cle: event.target.value })}>
            <option value="">Choisir une propriété</option>
            {actives(locales).map((propriete) => (
              <option key={propriete.cle} value={propriete.cle}>
                {propriete.nom}
              </option>
            ))}
          </select>
        </label>
        <label>
          Valeur
          <input
            value={apercu.valeur}
            onChange={(event) => setApercu({ ...apercu, valeur: event.target.value })}
          />
        </label>
        <button type="button" className="button secondary sm" onClick={validerApercu}>
          Vérifier
        </button>
        {apercuErreur ? (
          <p className="gantt-colonnes-erreur" role="alert">
            {apercuErreur}
          </p>
        ) : (
          proprieteApercu && <p className="gantt-colonnes-note">Valeur acceptée pour ce type.</p>
        )}
      </fieldset>

      <p className="gantt-colonnes-note">
        Correspondance d'export : {Object.entries(mapping).map(([cleCible, libelle]) => `${cleCible} → ${libelle}`).join(" · ") || "aucune propriété"}
      </p>

      <div className="gantt-colonnes-actions">
        <button type="button" className="button primary sm" disabled={!canEdit} onClick={() => onValider(trie(locales))}>
          Enregistrer la configuration
        </button>
        <button type="button" className="button secondary sm" onClick={onFermer}>
          {libelleFermeture}
        </button>
      </div>
    </section>
  );
}
