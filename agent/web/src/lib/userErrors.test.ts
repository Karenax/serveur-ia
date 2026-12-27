import { describe, expect, it } from 'vitest';
import { isTechnicalMessage, userError } from './userErrors';

const fallback = 'L’action n’a pas pu aboutir. Réessayez.';

describe('userError', () => {
  it('conserve un message métier explicite', () => {
    expect(userError(new Error('La note a changé depuis votre dernière lecture.')))
      .toBe('La note a changé depuis votre dernière lecture.');
  });

  it('remplace une erreur réseau technique', () => {
    const failure = Object.assign(new TypeError('Failed to fetch'), {status: 0});
    expect(userError(failure)).toBe('Le serveur ne répond pas. Vérifiez la connexion, puis réessayez.');
    expect(userError('Failed to fetch')).toBe('Le serveur ne répond pas. Vérifiez la connexion, puis réessayez.');
  });

  it('ne confond pas un défaut interne TypeError avec une panne réseau', () => {
    const failure = new TypeError("Cannot read properties of undefined (reading 'length')");
    expect(userError(failure)).toBe(fallback);
    expect(isTechnicalMessage(failure.message)).toBe(true);
  });

  it('traduit un refus d’accès HTTP', () => {
    expect(userError(Object.assign(new Error(''), {status: 403})))
      .toBe('Votre accès ne permet pas cette action. Demandez les droits nécessaires.');
    expect(userError('HTTP 403 Forbidden'))
      .toBe('Votre accès ne permet pas cette action. Demandez les droits nécessaires.');
  });

  it('distingue une session expirée d’un refus de droits', () => {
    expect(userError(Object.assign(new Error('Unauthorized'), {status: 401})))
      .toBe('Votre session a expiré. Reconnectez-vous, puis réessayez.');
    expect(userError('HTTP 401'))
      .toBe('Votre session a expiré. Reconnectez-vous, puis réessayez.');
  });

  it('traduit une indisponibilité du service', () => {
    expect(userError({status: 503})).toBe('Le service est momentanément indisponible. Réessayez dans un instant.');
    expect(userError('503 Service Unavailable')).toBe('Le service est momentanément indisponible. Réessayez dans un instant.');
    expect(userError('Server Error')).toBe('Le service est momentanément indisponible. Réessayez dans un instant.');
  });

  it('n’écrase pas un message métier accompagné d’un 503', () => {
    expect(userError({status: 503, message: 'La maintenance se termine à 14 h.'}))
      .toBe('La maintenance se termine à 14 h.');
  });

  it('ne laisse pas fuir une trace technique', () => {
    expect(userError('Unexpected token < in JSON at position 0')).toBe(fallback);
    expect(userError('<!DOCTYPE html><html><body>502</body></html>')).toBe(fallback);
  });

  it('reconnaît les messages techniques', () => {
    expect(isTechnicalMessage('TypeError: Cannot read properties of undefined')).toBe(true);
    expect(isTechnicalMessage('Le dossier choisi est déjà utilisé.')).toBe(false);
  });
});
