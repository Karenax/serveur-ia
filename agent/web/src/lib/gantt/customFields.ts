/**
 * Propriétés personnalisées d'un planning (GAN-F05), côté client.
 *
 * Miroir des règles de `gantt/custom_fields.py` : la clé est l'identité
 * d'échange et ne bouge jamais, le libellé peut être renommé, une valeur est
 * convertie selon le type déclaré, une propriété archivée n'est plus proposée à
 * la saisie. Les montants et les dates ne sont pas devinés : une valeur
 * invalide est refusée en nommant la propriété.
 */

export type TypePropriete = "texte" | "nombre" | "date" | "booleen";

export type ProprietePerso = {
  cle: string;
  nom: string;
  type: TypePropriete;
  defaut: string | null;
  ordre: number;
  visible: boolean;
  archive: boolean;
};

export const TYPES_PROPRIETE: { valeur: TypePropriete; libelle: string }[] = [
  { valeur: "texte", libelle: "Texte" },
  { valeur: "nombre", libelle: "Nombre" },
  { valeur: "date", libelle: "Date" },
  { valeur: "booleen", libelle: "Oui ou non" },
];

const MOTIF_CLE = /^[A-Za-z0-9_-]{1,64}$/;

export const cleValide = (cle: string) => MOTIF_CLE.test(cle.trim());

export const cleProposee = (nom: string) =>
  nom
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 64);

export const trie = (proprietes: ProprietePerso[]) =>
  [...proprietes].sort((a, b) => a.ordre - b.ordre || a.cle.localeCompare(b.cle));

export const actives = (proprietes: ProprietePerso[]) => trie(proprietes).filter((valeur) => !valeur.archive);

export const visibles = (proprietes: ProprietePerso[]) =>
  actives(proprietes).filter((valeur) => valeur.visible);

/** Valeur canonique, ou message d'erreur en français. */
export function validerValeur(
  propriete: Pick<ProprietePerso, "cle" | "type">,
  valeur: string,
): { valeur: string } | { erreur: string } {
  const texte = valeur.trim();
  if (!texte) {
    return { erreur: `Saisissez une valeur pour ${propriete.cle}.` };
  }
  if (propriete.type === "texte") {
    if (texte.length > 500) return { erreur: "Le texte dépasse 500 caractères." };
    return { valeur: texte.replace(/\s+/g, " ") };
  }
  if (propriete.type === "nombre") {
    const essai = texte.replace(/[\s\u00a0\u202f]/g, "").replace(",", ".");
    if (!Number.isFinite(Number(essai))) {
      return { erreur: `${texte} n'est pas un nombre.` };
    }
    return { valeur: String(Math.round(Number(essai) * 1e6) / 1e6) };
  }
  if (propriete.type === "date") {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(texte)) {
      return { erreur: "Attendu une date au format AAAA-MM-JJ." };
    }
    const date = new Date(`${texte}T00:00:00Z`);
    if (Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== texte) {
      return { erreur: `${texte} n'est pas une date valide.` };
    }
    return { valeur: texte };
  }
  const bas = texte.toLowerCase();
  if (["true", "vrai", "1", "oui"].includes(bas)) return { valeur: "true" };
  if (["false", "faux", "0", "non"].includes(bas)) return { valeur: "false" };
  return { erreur: `${texte} n'est pas une réponse oui ou non.` };
}

/** Correspondance clé → libellé, stable malgré les renommages. */
export const conversionExport = (proprietes: ProprietePerso[]) =>
  Object.fromEntries(trie(proprietes).map((valeur) => [valeur.cle, valeur.nom]));

export function ajouter(
  proprietes: ProprietePerso[],
  nom: string,
  type: TypePropriete,
  cle?: string,
): { proprietes: ProprietePerso[] } | { erreur: string } {
  const libelle = nom.trim();
  if (!libelle) return { erreur: "Le libellé de la propriété est obligatoire." };
  const identifiant = (cle?.trim() || cleProposee(libelle)).slice(0, 64);
  if (!cleValide(identifiant)) {
    return { erreur: "La clé accepte lettres, chiffres, tiret et souligné, sans espace." };
  }
  if (proprietes.some((valeur) => valeur.cle === identifiant)) {
    return { erreur: `La clé ${identifiant} existe déjà.` };
  }
  const ordre = proprietes.length ? Math.max(...proprietes.map((valeur) => valeur.ordre)) + 1 : 0;
  return {
    proprietes: [
      ...proprietes,
      { cle: identifiant, nom: libelle, type, defaut: null, ordre, visible: true, archive: false },
    ],
  };
}

export function renommer(
  proprietes: ProprietePerso[],
  cle: string,
  nom: string,
): { proprietes: ProprietePerso[] } | { erreur: string } {
  if (!nom.trim()) return { erreur: "Le libellé de la propriété est obligatoire." };
  return {
    proprietes: proprietes.map((valeur) =>
      valeur.cle === cle ? { ...valeur, nom: nom.trim() } : valeur,
    ),
  };
}

export function deplacer(proprietes: ProprietePerso[], cle: string, pas: number) {
  const ordonnees = trie(proprietes);
  const rang = ordonnees.findIndex((valeur) => valeur.cle === cle);
  const cible = rang + pas;
  if (rang < 0 || cible < 0 || cible >= ordonnees.length) return proprietes;
  const copie = [...ordonnees];
  [copie[rang], copie[cible]] = [copie[cible], copie[rang]];
  return copie.map((valeur, indice) => ({ ...valeur, ordre: indice }));
}
