'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), path = require('node:path');
const {JSDOM} = require('../agent/web/node_modules/jsdom');

const source = fs.readFileSync(path.join(__dirname, 'planning_local.js'), 'utf8');
const modele = fs.readFileSync(path.join(__dirname, 'planning_local.html'), 'utf8');

function charger() {
  const html = modele.replace(/__NONCE__/g, 'n').replace('__STYLE__', '')
    .replace('__SCRIPT__', source).replace('__BOOT__', '');
  const dom = new JSDOM(html, {runScripts: 'dangerously', url: 'http://127.0.0.1:17841/planning-local'});
  return {dom, document: dom.window.document, api: dom.window.kiaraPlanningLocal};
}

const REPONSE = {
  ouvert: true, version: 2, taches: 2, liens: 1, ordonnance: true,
  version_moteur: 'kiara-gantt/1', diagnostics: 0, modifie_dehors: false, liste_tronquee: false,
  liste: [
    {cle: '1', nom: 'Étude', type: 'tache', debut: '2027-02-15', duree: 2, fin: '2027-02-16'},
    {cle: '2', nom: 'Recette', type: 'tache', debut: '2027-02-17', duree: 3, fin: '2027-02-19'},
  ],
};

function espion(appels) {
  const notes = appels;
  return {
    liste: async () => ({plannings: [{nom: 'atelier.json', modifie: 1}]}),
    etat: async (nom) => ({ouvert: false, existe: true, lisible: true, nom}),
    creer: async (nom) => { notes.push(['creer', nom]); return {...REPONSE, version: 0, taches: 0, liste: []}; },
    ouvrir: async (nom) => { notes.push(['ouvrir', nom]); return REPONSE; },
    appliquer: async (nom, operations) => { notes.push(['appliquer', nom, operations]); return REPONSE; },
    simuler: async (nom, operations) => {
      notes.push(['simuler', nom, operations]);
      return {taches: [{cle: '1', debut: '2027-02-15', duree: 4, fin_affichee: '2027-02-18'}]};
    },
    enregistrer: async (nom, options) => { notes.push(['enregistrer', nom, options]); return REPONSE; },
    fermer: async (nom) => ({ouvert: false, nom}),
  };
}

const attendre = () => new Promise((resolve) => setTimeout(resolve, 0));
const toeplitzAucun = (appels) => assert.equal(appels.filter((entree) => entree[0] === 'appliquer').length, 0);
// Les objets rendus par jsdom viennent d'un autre realm : on compare leur forme.
const meme = (reel, attendu) => assert.equal(JSON.stringify(reel), JSON.stringify(attendu));

test('le planning local applique la palette du mode actif et suit sa réinitialisation', () => {
  const {dom, document, api} = charger();
  const {window} = dom;
  const key = 'kiara-appearance-colors';
  window.localStorage.setItem(key, JSON.stringify({light: {'--bg': '#e8eef7'}, dark: {'--bg': '#182630'}}));
  window.localStorage.setItem('fred-theme', 'dark');
  api.monter({document, api: espion([])});
  const root = document.documentElement;
  assert.equal(root.dataset.theme, 'dark');
  assert.equal(root.style.getPropertyValue('--bg'), '#182630');
  window.localStorage.setItem('fred-theme', 'light');
  window.dispatchEvent(new window.StorageEvent('storage', {key: 'fred-theme'}));
  assert.equal(root.style.getPropertyValue('--bg'), '#e8eef7');
  window.localStorage.setItem(key, JSON.stringify({light: {}, dark: {'--bg': '#182630'}}));
  window.dispatchEvent(new window.StorageEvent('storage', {key}));
  assert.equal(root.style.getPropertyValue('--bg'), '');
  window.localStorage.setItem('fred-theme', 'dark');
  window.dispatchEvent(new window.StorageEvent('storage', {key: 'fred-theme'}));
  assert.equal(root.style.getPropertyValue('--bg'), '#182630');
});

test('refuse une durée hors bornes et une tâche sans nom, sans rien appeler', () => {
  const {api} = charger();
  assert.throws(() => api.operationDuree('1', -1), /durée/);
  assert.throws(() => api.operationDuree('1', 2.5), /durée/);
  assert.throws(() => api.operationDuree('', 2), /Choisissez une tâche/);
  meme(api.operationDuree('1', 3), {type: 'tache_modifier', valeurs: {cle: '1', duree: 3}});
  assert.throws(() => api.operationAjout({cle: 't1', nom: '  ', duree: 1}), /nom/);
  meme(api.operationAjout({cle: 't1', nom: ' Étude ', duree: 2, debut: '2027-03-01'}),
    {type: 'tache_creer', valeurs: {cle: 't1', nom: 'Étude', duree: 2, debut: '2027-03-01'}});
  meme(api.operationAjout({cle: 't2', nom: 'Recette', duree: 1}).valeurs,
    {cle: 't2', nom: 'Recette', duree: 1});
});

test('dit l’état de la session et les alertes qui comptent', () => {
  const {api} = charger();
  assert.equal(api.resume(REPONSE).texte, '2 tâches · 1 lien · version 2');
  meme(api.alertes(REPONSE), []);
  const degrade = api.alertes({...REPONSE, ordonnance: false});
  assert.match(degrade[0], /liens ne sont pas appliqués/);
  const dehors = api.alertes({...REPONSE, modifie_dehors: true});
  assert.match(dehors[0], /changé en dehors de Kiara/);
  assert.match(api.alertes({...REPONSE, liste_tronquee: true})[0], /cinq cents/);
  assert.equal(api.resume({ouvert: false, lisible: false}).niveau, 'erreur');
  assert.equal(api.formaterDate('2027-02-15'), '15/02/2027');
  assert.equal(api.formaterDate(''), '—');
  assert.equal(api.formaterDuree(1), '1 jour');
  assert.equal(api.formaterDuree(3), '3 jours');
});

test('ouvre un planning et affiche ses tâches avec des dates lisibles', async () => {
  const {document, api} = charger();
  const appels = [];
  const ecran = api.monter({document, api: espion(appels)});
  await attendre();
  assert.equal(document.getElementById('plannings').value, 'atelier.json');
  assert.equal(document.getElementById('table-taches').hidden, true);

  document.getElementById('ouvrir').click();
  await attendre();
  meme(appels[0], ['ouvrir', 'atelier.json']);
  const lignes = [...document.querySelectorAll('#lignes-taches tr')];
  meme(lignes.map((ligne) => [...ligne.children].map((cellule) => cellule.textContent)),
    [['Étude', '15/02/2027', '2 jours', '16/02/2027'],
     ['Recette', '17/02/2027', '3 jours', '19/02/2027']]);
  assert.equal(document.getElementById('table-taches').hidden, false);
  assert.match(document.getElementById('etat-session').textContent, /2 tâches · 1 lien/);
  assert.equal([...document.querySelectorAll('#tache option')].length, 2);
  assert.equal(ecran.etat.nom, 'atelier.json');
});

test('ajoute une tâche avec une clé libre et prévient qu’il faut enregistrer', async () => {
  const {document, api} = charger();
  const appels = [];
  const ecran = api.monter({document, api: espion(appels)});
  await attendre();
  document.getElementById('ouvrir').click();
  await attendre();
  document.getElementById('nouvelle-tache').value = 'Livraison';
  document.getElementById('nouvelle-duree').value = '1';
  document.getElementById('ajouter').click();
  await attendre();
  const appel = appels.find((entree) => entree[0] === 'appliquer');
  assert.equal(appel[2][0].type, 'tache_creer');
  assert.equal(appel[2][0].valeurs.nom, 'Livraison');
  assert.equal(appel[2][0].valeurs.cle, 't1');
  assert.equal(appel[2][0].valeurs.debut, undefined);
  assert.equal(document.getElementById('nouvelle-tache').value, '');
  assert.match(document.getElementById('message').textContent, /Enregistrez/);
  assert.ok(ecran);
});

test('simule puis applique la durée choisie, sans enregistrer', async () => {
  const {document, api} = charger();
  const appels = [];
  api.monter({document, api: espion(appels)});
  await attendre();
  document.getElementById('ouvrir').click();
  await attendre();
  document.getElementById('duree').value = '4';
  document.getElementById('apercu').click();
  await attendre();
  meme(appels.at(-1), ['simuler', 'atelier.json',
    [{type: 'tache_modifier', valeurs: {cle: '1', duree: 4}}]]);
  assert.match(document.getElementById('apercu-dates').textContent, /début 15\/02\/2027, fin 18\/02\/2027/);
  document.getElementById('appliquer').click();
  await attendre();
  assert.equal(appels.at(-1)[0], 'appliquer');
  assert.match(document.getElementById('apercu-dates').textContent, /appliquée en mémoire/);
});

test('enregistre avec les options cochées et rouvert la liste', async () => {
  const {document, api} = charger();
  const appels = [];
  api.monter({document, api: espion(appels)});
  await attendre();
  document.getElementById('ouvrir').click();
  await attendre();
  document.getElementById('copie').checked = false;
  document.getElementById('ecraser').checked = true;
  document.getElementById('enregistrer').click();
  await attendre();
  meme(appels.find((entree) => entree[0] === 'enregistrer'),
    ['enregistrer', 'atelier.json', {garder_copie: false, ecraser: true}]);
  assert.match(document.getElementById('message').textContent, /Planning enregistré/);
});

test('une erreur du relais est affichée telle quelle et ne vide pas l’écran', async () => {
  const {document, api} = charger();
  const panne = espion([]);
  panne.enregistrer = async () => { throw new Error('Le fichier a changé en dehors de Kiara.'); };
  api.monter({document, api: panne});
  await attendre();
  document.getElementById('ouvrir').click();
  await attendre();
  document.getElementById('enregistrer').click();
  await attendre();
  const message = document.getElementById('message');
  assert.match(message.textContent, /changé en dehors de Kiara/);
  assert.equal(message.dataset.niveau, 'erreur');
  assert.equal(document.querySelectorAll('#lignes-taches tr').length, 2);
});

test('les champs ont un libellé et les boutons un type explicite', () => {
  const {document} = charger();
  for (const identifiant of ['plannings', 'nouveau', 'nouvelle-tache', 'nouvelle-duree',
    'nouveau-debut', 'tache', 'duree', 'predecesseur', 'successeur', 'copie', 'ecraser']) {
    const champ = document.getElementById(identifiant);
    const libelle = document.querySelector(`label[for="${identifiant}"]`);
    const enveloppe = champ.closest('label');
    assert.ok(libelle || enveloppe, identifiant);
  }
  assert.ok([...document.querySelectorAll('button')].every((bouton) => bouton.type === 'button'));
  assert.equal(document.querySelectorAll('table#table-taches th[scope="col"]').length, 4);
});

test('relie deux tâches et refuse une tâche qui se précède elle-même', async () => {
  const {document, api} = charger();
  const appels = [];
  api.monter({document, api: espion(appels)});
  await attendre();
  assert.throws(() => api.operationLien('1', '1'), /ne peut pas se précéder/);
  toeplitzAucun(appels);
  document.getElementById('ouvrir').click();
  await attendre();
  assert.equal(document.getElementById('predecesseur').value, '1');
  assert.equal(document.getElementById('successeur').value, '2');
  document.getElementById('relier').click();
  await attendre();
  const appel = appels.find((entree) => entree[0] === 'appliquer');
  meme(appel[2], [{type: 'lien_creer', valeurs: {predecesseur: '1', successeur: '2',
    type: 2, decalage: 0, fermete: 'forte'}}]);
  assert.match(document.getElementById('message-lien').textContent, /Lien ajouté/);
});

test('supprime la tâche choisie après confirmation, et renonce sans confirmation', async () => {
  const {document, api} = charger();
  const appels = [];
  let reponse = false;
  api.monter({document, api: espion(appels), confirmer: () => reponse});
  await attendre();
  document.getElementById('ouvrir').click();
  await attendre();
  document.getElementById('supprimer').click();
  await attendre();
  assert.equal(appels.some((entree) => entree[0] === 'appliquer'), false);
  reponse = true;
  document.getElementById('supprimer').click();
  await attendre();
  const appel = appels.find((entree) => entree[0] === 'appliquer');
  meme(appel[2], [{type: 'tache_supprimer', valeurs: {cle: '1'}}]);
  assert.match(document.getElementById('apercu-dates').textContent, /supprimée en mémoire/);
});
