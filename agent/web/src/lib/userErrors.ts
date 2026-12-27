/* Messages d’erreur destinés aux utilisateurs.
   Les messages métier explicites restent affichés ; les erreurs techniques
   (réseau, HTTP, exceptions JavaScript) sont remplacées par une consigne
   compréhensible avec une action de récupération. */
const technical = [
  /^TypeError\b/i, /^ReferenceError\b/i, /^SyntaxError\b/i, /^RangeError\b/i,
  /^NetworkError\b/i, /^AbortError\b/i, /^TimeoutError\b/i,
  /failed to fetch/i, /load failed/i, /network request failed/i,
  /cannot read propert/i, /is not a function/i, /is not iterable/i,
  /unexpected token/i, /unexpected end of json/i, /json\.parse/i,
  /^http(?:\s+error)?\s*\d{3}\b/i, /^erreur\s+http\b/i,
  /<!doctype/i, /<html[\s>]/i,
];

/* Une panne réseau se reconnaît à son libellé, pas à la seule classe
   TypeError : « Cannot read properties » est un défaut interne, pas un
   serveur injoignable. */
const networkMessages = [
  /failed to fetch/i, /load failed/i, /network request failed/i,
  /^networkerror\b/i, /^timeouterror\b/i, /^aborterror\b/i,
  /networkerror when attempting/i,
];

const unauthorizedMessages = [
  /^http(?:\s+error)?\s*401\b/i, /^erreur\s+http\s+401\b/i,
  /^401\b/, /\b401\s+unauthorized\b/i, /^unauthorized\b/i,
];

const forbiddenMessages = [
  /^http(?:\s+error)?\s*403\b/i, /^erreur\s+http\s+403\b/i,
  /^403\b/, /\b403\s+forbidden\b/i, /^forbidden\b/i,
];

const unavailableMessages = [
  /^http(?:\s+error)?\s*503\b/i, /^erreur\s+http\s+503\b/i,
  /^503\b/, /\b503\s+(?:service unavailable|server error)\b/i,
  /^server error\b/i, /^service unavailable\b/i,
  /^internal server error\b/i,
];

function matches(patterns: RegExp[], value: string) {
  return patterns.some((pattern) => pattern.test(value));
}

export function isTechnicalMessage(value: string) {
  return matches(technical, value.trim());
}

function statusOf(error: unknown) {
  if (!error || typeof error !== 'object') return undefined;
  const value = (error as {status?: unknown; statusCode?: unknown}).status ?? (error as {statusCode?: unknown}).statusCode;
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function messageOf(error: unknown) {
  if (typeof error === 'string') return error.trim();
  if (error && typeof error === 'object' && 'message' in error && typeof (error as {message?: unknown}).message === 'string') {
    return (error as {message: string}).message.trim();
  }
  return '';
}

function isNetworkFailure(error: unknown, message: string) {
  if (matches(networkMessages, message)) return true;
  if (!error || typeof error !== 'object') return false;
  const name = (error as {name?: unknown}).name;
  const code = (error as {code?: unknown}).code;
  return name === 'NetworkError' || name === 'TimeoutError' || name === 'AbortError'
    || code === 'connection_error' || code === 'gateway_unavailable';
}

export function userError(error: unknown, fallback = 'L’action n’a pas pu aboutir. Réessayez.') {
  const status = statusOf(error);
  const message = messageOf(error);

  /* Un message rédigé pour la personne prime toujours, y compris quand le
     backend l’accompagne d’un statut 401, 403 ou 503. */
  const businessMessage = message
    && !isTechnicalMessage(message)
    && !matches(networkMessages, message)
    && !matches(unauthorizedMessages, message)
    && !matches(forbiddenMessages, message)
    && !matches(unavailableMessages, message);
  if (businessMessage) return message;

  if (status === 401 || matches(unauthorizedMessages, message)) {
    return 'Votre session a expiré. Reconnectez-vous, puis réessayez.';
  }
  if (status === 403 || matches(forbiddenMessages, message)) {
    return 'Votre accès ne permet pas cette action. Demandez les droits nécessaires.';
  }
  if (status === 503 || matches(unavailableMessages, message)) {
    return 'Le service est momentanément indisponible. Réessayez dans un instant.';
  }
  if (isNetworkFailure(error, message)) {
    return 'Le serveur ne répond pas. Vérifiez la connexion, puis réessayez.';
  }
  if (status === 404) return 'Cet élément n’est plus disponible. Actualisez la page, puis réessayez.';
  if (status === 409) return 'Cet élément a changé entre-temps. Actualisez, puis recommencez.';
  if (status === 429) return 'Trop de demandes en peu de temps. Patientez un instant, puis réessayez.';
  if (status && status >= 500) return 'Le service est momentanément indisponible. Réessayez dans un instant.';
  return fallback;
}
