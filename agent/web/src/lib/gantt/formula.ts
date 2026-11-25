/**
 * Formules des colonnes calculées (GAN-F06), côté client.
 *
 * Même grammaire que `gantt/calculated_fields.py` : nombres, champs documentés,
 * quatre opérations, parenthèses et six fonctions. Aucune chaîne n'est évaluée
 * comme du code : les jetons sont lus un par un et un refus nomme la position.
 * Le calcul reste sur la projection en lecture seule ; une donnée absente rend
 * `null` au lieu de zéro.
 */

export const CHAMPS = ["jours", "duree", "avancement", "charge", "cout", "cout_saisi"] as const;
export const FONCTIONS: Record<string, number> = {
  min: 2,
  max: 2,
  abs: 1,
  round: 2,
  plafond: 1,
  si: 3,
};
export const LONGUEUR_MAX = 500;

export type Jeton = { genre: string; valeur: string };

export class FormuleInvalide extends Error {}

const estChiffre = (caractere: string) => caractere >= "0" && caractere <= "9";
const estLettre = (caractere: string) => /[A-Za-z_]/.test(caractere);

export function jetons(expression: string): Jeton[] {
  if (!expression.trim()) throw new FormuleInvalide("formule : expression vide");
  if (expression.length > LONGUEUR_MAX) {
    throw new FormuleInvalide(`formule : plus de ${LONGUEUR_MAX} caractères`);
  }
  const sortie: Jeton[] = [];
  let position = 0;
  while (position < expression.length) {
    const caractere = expression[position];
    if (/\s/.test(caractere)) {
      position += 1;
      continue;
    }
    if ("+-*/(),".includes(caractere)) {
      sortie.push({ genre: caractere, valeur: caractere });
      position += 1;
      continue;
    }
    if (estChiffre(caractere)) {
      let fin = position;
      while (fin < expression.length && (estChiffre(expression[fin]) || expression[fin] === "." || expression[fin] === ",")) {
        fin += 1;
      }
      sortie.push({ genre: "nombre", valeur: expression.slice(position, fin).replace(",", ".") });
      position = fin;
      continue;
    }
    if (estLettre(caractere)) {
      let fin = position;
      while (fin < expression.length && /[A-Za-z0-9_.]/.test(expression[fin])) fin += 1;
      sortie.push({ genre: "ident", valeur: expression.slice(position, fin) });
      position = fin;
      continue;
    }
    throw new FormuleInvalide(
      `formule : caractère « ${caractere} » refusé à la position ${position + 1}`,
    );
  }
  return sortie;
}

type Arbre =
  | { genre: "nombre"; valeur: number }
  | { genre: "champ"; nom: string }
  | { genre: "neg"; valeur: Arbre }
  | { genre: "op"; operateur: string; gauche: Arbre; droite: Arbre }
  | { genre: "appel"; nom: string; arguments: Arbre[] };

class Analyseur {
  private rang = 0;
  private noeuds = 0;

  constructor(private readonly liste: Jeton[]) {}

  private pic(): Jeton | undefined {
    return this.liste[this.rang];
  }

  private compte() {
    this.noeuds += 1;
    if (this.noeuds > 200) throw new FormuleInvalide("formule : plus de 200 éléments");
  }

  private attendu(genre: string) {
    const jeton = this.pic();
    if (!jeton || jeton.genre !== genre) {
      throw new FormuleInvalide(
        `formule : « ${genre} » attendu, ${jeton ? `« ${jeton.valeur} »` : "fin de formule"} trouvé`,
      );
    }
    this.rang += 1;
  }

  expression(): Arbre {
    this.compte();
    let gauche = this.terme();
    while (this.pic() && (this.pic()!.genre === "+" || this.pic()!.genre === "-")) {
      const operateur = this.pic()!.genre;
      this.rang += 1;
      gauche = { genre: "op", operateur, gauche, droite: this.terme() };
    }
    return gauche;
  }

  private terme(): Arbre {
    this.compte();
    let gauche = this.facteur();
    while (this.pic() && (this.pic()!.genre === "*" || this.pic()!.genre === "/")) {
      const operateur = this.pic()!.genre;
      this.rang += 1;
      gauche = { genre: "op", operateur, gauche, droite: this.facteur() };
    }
    return gauche;
  }

  private facteur(): Arbre {
    this.compte();
    const jeton = this.pic();
    if (!jeton) throw new FormuleInvalide("formule : expression incomplète");
    if (jeton.genre === "-") {
      this.rang += 1;
      return { genre: "neg", valeur: this.facteur() };
    }
    if (jeton.genre === "nombre") {
      this.rang += 1;
      return { genre: "nombre", valeur: Number(jeton.valeur) };
    }
    if (jeton.genre === "(") {
      this.rang += 1;
      const interieur = this.expression();
      this.attendu(")");
      return interieur;
    }
    if (jeton.genre === "ident") {
      this.rang += 1;
      if (this.pic() && this.pic()!.genre === "(") return this.appel(jeton.valeur);
      return this.champ(jeton.valeur);
    }
    throw new FormuleInvalide(`formule : « ${jeton.valeur} » inattendu`);
  }

  private champ(nom: string): Arbre {
    if ((CHAMPS as readonly string[]).includes(nom)) return { genre: "champ", nom };
    if (nom.startsWith("prop.") && nom.length > 5) return { genre: "champ", nom };
    if (nom.startsWith("col.") && nom.length > 4) return { genre: "champ", nom };
    throw new FormuleInvalide(`formule : champ « ${nom} » inconnu`);
  }

  private appel(nom: string): Arbre {
    if (!(nom in FONCTIONS)) throw new FormuleInvalide(`formule : fonction « ${nom} » inconnue`);
    this.attendu("(");
    const args = [this.expression()];
    while (this.pic() && this.pic()!.genre === ",") {
      this.rang += 1;
      args.push(this.expression());
    }
    this.attendu(")");
    if (args.length !== FONCTIONS[nom]) {
      throw new FormuleInvalide(
        `formule : ${nom} attend ${FONCTIONS[nom]} argument(s), ${args.length} reçu(s)`,
      );
    }
    return { genre: "appel", nom, arguments: args };
  }

  termine() {
    return this.pic() === undefined;
  }

  reste() {
    return this.pic();
  }
}

export function compiler(expression: string): Arbre {
  const analyseur = new Analyseur(jetons(expression));
  const arbre = analyseur.expression();
  if (!analyseur.termine()) {
    throw new FormuleInvalide(`formule : « ${analyseur.reste()!.valeur} » en trop`);
  }
  return arbre;
}

export function champs(arbre: Arbre): Set<string> {
  if (arbre.genre === "nombre") return new Set();
  if (arbre.genre === "champ") return new Set([arbre.nom]);
  if (arbre.genre === "neg") return champs(arbre.valeur);
  if (arbre.genre === "op") return new Set([...champs(arbre.gauche), ...champs(arbre.droite)]);
  const sortie = new Set<string>();
  for (const argument of arbre.arguments) for (const nom of champs(argument)) sortie.add(nom);
  return sortie;
}

const enNombre = (valeur: unknown): number | null => {
  if (typeof valeur === "number" && Number.isFinite(valeur)) return valeur;
  if (typeof valeur === "string" && valeur.trim()) {
    const essai = Number(valeur.replace(",", "."));
    return Number.isFinite(essai) ? essai : null;
  }
  return null;
};

export function evaluer(arbre: Arbre, contexte: Record<string, unknown>): number | null {
  switch (arbre.genre) {
    case "nombre":
      return arbre.valeur;
    case "champ":
      return enNombre(contexte[arbre.nom]);
    case "neg": {
      const valeur = evaluer(arbre.valeur, contexte);
      return valeur === null ? null : -valeur;
    }
    case "op": {
      const gauche = evaluer(arbre.gauche, contexte);
      const droite = evaluer(arbre.droite, contexte);
      if (gauche === null || droite === null) return null;
      if (arbre.operateur === "+") return gauche + droite;
      if (arbre.operateur === "-") return gauche - droite;
      if (arbre.operateur === "*") return gauche * droite;
      if (droite === 0) throw new FormuleInvalide("formule : division par zéro");
      return gauche / droite;
    }
    case "appel": {
      const valeurs = arbre.arguments.map((argument) => evaluer(argument, contexte));
      if (arbre.nom === "si") {
        const [condition, vrai, faux] = valeurs;
        if (condition === null) return null;
        return condition ? vrai : faux;
      }
      if (valeurs.some((valeur) => valeur === null)) return null;
      const nombres = valeurs as number[];
      if (arbre.nom === "min") return Math.min(...nombres);
      if (arbre.nom === "max") return Math.max(...nombres);
      if (arbre.nom === "abs") return Math.abs(nombres[0]);
      if (arbre.nom === "plafond") return Math.ceil(nombres[0]);
      const decimales = Math.trunc(nombres[1]);
      if (decimales < 0 || decimales > 6) {
        throw new FormuleInvalide("formule : round attend 0 à 6 décimales");
      }
      return Number(nombres[0].toFixed(decimales));
    }
  }
}

/** Ordre de calcul, ou cycle nommé. */
export function ordonner(references: Record<string, Set<string>>): string[] {
  const restantes = new Map(Object.entries(references));
  const ordre: string[] = [];
  while (restantes.size > 0) {
    const pretes = [...restantes.entries()]
      .filter(([cle, deps]) => [...deps].every((dep) => dep === cle || !restantes.has(dep)))
      .map(([cle]) => cle)
      .sort();
    if (pretes.length === 0) {
      throw new FormuleInvalide(`formule : cycle entre colonnes ${[...restantes.keys()].sort()}`);
    }
    for (const cle of pretes) {
      ordre.push(cle);
      restantes.delete(cle);
    }
  }
  return ordre;
}
