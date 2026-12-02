/* Écran du planning hors ligne (GAN-G13).
 *
 * Le calcul, l'écriture atomique et la détection d'une modification externe
 * restent au relais (`gantt_routes.py`). Ici, seulement : composer les opérations,
 * appeler les routes locales et dire à la personne ce qui s'est passé.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.kiaraPlanningLocal = api;
})(globalThis, function () {
  'use strict';

  const ROUTE = '/client/gantt/local/';
  const DUREE_MAX = 3650;

  function formaterRefus(charge) {
    const message = charge && charge.error && charge.error.message;
    return typeof message === 'string' && message.trim()
      ? message.trim()
      : "Cette action n'a pas abouti. Réessayez.";
  }

  function formaterDate(iso) {
    const texte = typeof iso === 'string' ? iso.trim() : '';
    const trouve = /^(\d{4})-(\d{2})-(\d{2})$/.exec(texte);
    return trouve ? `${trouve[3]}/${trouve[2]}/${trouve[1]}` : (texte || '—');
  }

  function formaterDuree(jours) {
    const duree = Number(jours);
    if (!Number.isFinite(duree)) return '—';
    return duree === 1 ? '1 jour' : `${duree} jours`;
  }

  function operationDuree(cle, jours) {
    if (!cle) throw new Error('Choisissez une tâche avant de changer sa durée.');
    const duree = Number(jours);
    if (!Number.isInteger(duree) || duree < 0 || duree > DUREE_MAX)
      throw new Error(`Indiquez une durée entre 0 et ${DUREE_MAX} jours ouvrés.`);
    return { type: 'tache_modifier', valeurs: { cle: String(cle), duree } };
  }

  function operationAjout(valeurs) {
    const nom = String((valeurs && valeurs.nom) || '').trim();
    if (!nom) throw new Error('Indiquez le nom de la tâche à ajouter.');
    if (nom.length > 120) throw new Error('Le nom de la tâche est trop long.');
    const duree = Number(valeurs.duree);
    if (!Number.isInteger(duree) || duree < 0 || duree > DUREE_MAX)
      throw new Error(`Indiquez une durée entre 0 et ${DUREE_MAX} jours ouvrés.`);
    const cle = String((valeurs && valeurs.cle) || '').trim();
    if (!cle) throw new Error("La tâche n'a pas pu être nommée.");
    const debut = String((valeurs && valeurs.debut) || '').trim();
    const tache = { cle, nom, duree };
    if (debut) tache.debut = debut;
    return { type: 'tache_creer', valeurs: tache };
  }

  function operationLien(predecesseur, successeur) {
    if (!predecesseur || !successeur) throw new Error('Choisissez la tâche qui précède et celle qui suit.');
    if (String(predecesseur) === String(successeur)) throw new Error('Une tâche ne peut pas se précéder elle-même.');
    return { type: 'lien_creer', valeurs: { predecesseur: String(predecesseur),
      successeur: String(successeur), type: 2, decalage: 0, fermete: 'forte' } };
  }

  function operationSuppression(cle) {
    if (!cle) throw new Error('Choisissez la tâche à supprimer.');
    return { type: 'tache_supprimer', valeurs: { cle: String(cle) } };
  }

  function resume(recap) {
    if (!recap || typeof recap !== 'object') return { texte: '', niveau: 'info' };
    if (recap.ouvert !== true) {
      if (recap.lisible === false)
        return { texte: "Ce planning est illisible : il a été conservé tel quel, et une copie de secours est proposée.", niveau: 'erreur' };
      return { texte: "Ce planning n'est pas encore ouvert.", niveau: 'info' };
    }
    const taches = Number(recap.taches) || 0;
    const liens = Number(recap.liens) || 0;
    const morceaux = [taches + (taches === 1 ? ' tâche' : ' tâches'),
                      liens + (liens === 1 ? ' lien' : ' liens'),
                      'version ' + (Number(recap.version) || 0)];
    return { texte: morceaux.join(' · '), niveau: 'info' };
  }

  function alertes(recap) {
    const messages = [];
    if (recap && recap.ouvert === true) {
      if (recap.ordonnance !== true)
        messages.push("Dates calculées à partir des durées saisies : les liens ne sont pas appliqués hors ligne.");
      if (recap.modifie_dehors === true)
        messages.push("Le fichier a changé en dehors de Kiara. Cochez « Écraser » pour l'enregistrer quand même.");
      if (Array.isArray(recap.rapport_gan)) messages.push(...recap.rapport_gan);
      if (recap.liste_tronquee === true)
        messages.push('Seules les cinq cents premières tâches sont affichées.');
    }
    return messages;
  }

  function transport(fetchImpl, base) {
    const prefixe = base || ROUTE;
    async function envoyer(action, methode, corps) {
      const reponse = await fetchImpl(prefixe + action, {
        method: methode,
        credentials: 'same-origin',
        headers: corps ? { 'Content-Type': 'application/json' } : undefined,
        body: corps ? JSON.stringify(corps) : undefined,
      });
      let charge = null;
      try { charge = await reponse.json(); } catch (erreur) { charge = null; }
      if (!reponse.ok) throw new Error(formaterRefus(charge));
      return charge || {};
    }
    return {
      liste: () => envoyer('liste', 'GET'),
      etat: (nom) => envoyer('etat?nom=' + encodeURIComponent(nom), 'GET'),
      creer: (nom) => envoyer('creer', 'POST', { nom }),
      ouvrir: (nom) => envoyer('ouvrir', 'POST', { nom }),
      appliquer: (nom, operations) => envoyer('appliquer', 'POST', { nom, operations }),
      simuler: (nom, operations) => envoyer('simuler', 'POST', { nom, operations }),
      enregistrer: (nom, options) => envoyer('enregistrer', 'POST', Object.assign({ nom }, options)),
      fermer: (nom) => envoyer('fermer', 'POST', { nom }),
      ouvrirCopieGan: (nom, contenu) => envoyer('ouvrir-copie-gan', 'POST', { nom, contenu }),
      exporterGan: (nom) => envoyer('exporter-gan', 'POST', { nom }),
      enregistrerSous: (nom, nouveau) => envoyer('enregistrer-sous', 'POST', { nom, nouveau }),
    };
  }

  function appliquerApparence(document) {
    const view = document.defaultView;
    if (!view) return;
    const root = document.documentElement;
    const roles = ['bg', 'sidebar', 'panel', 'raised', 'hover', 'text', 'muted', 'green',
      'green-tint', 'selection', 'line', 'danger', 'gold', 'scrollbar'];
    const rafraichir = () => {
      let theme, colors = {};
      try {
        theme = view.localStorage.getItem('fred-theme') || view.localStorage.getItem('agent-ui-theme');
        const saved = JSON.parse(view.localStorage.getItem('kiara-appearance-colors') || '{}');
        if (saved && typeof saved === 'object' && !Array.isArray(saved)) colors = saved;
      } catch { /* Keep the default theme if storage is unavailable. */ }
      root.dataset.theme = theme === 'dark' || (theme === 'system' && view.matchMedia?.('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
      const palette = ('light' in colors || 'dark' in colors) ? colors[root.dataset.theme] || {} : colors;
      for (const role of roles) {
        const property = '--' + role;
        const color = palette[property];
        if (typeof color === 'string' && /^#[0-9a-f]{6}$/i.test(color)) root.style.setProperty(property, color);
        else root.style.removeProperty(property);
      }
    };
    rafraichir();
    view.addEventListener('storage', event => {
      if (event.key === null || ['fred-theme', 'agent-ui-theme', 'kiara-appearance-colors'].includes(event.key)) rafraichir();
    });
    view.matchMedia?.('(prefers-color-scheme: dark)').addEventListener('change', rafraichir);
  }

  function monter(options) {
    appliquerApparence(options.document);
    const doc = options.document;
    const api = options.api || transport(options.fetch || globalThis.fetch);
    const element = (id) => doc.getElementById(id);
    const champs = {
      plannings: element('plannings'), nouveau: element('nouveau'), ouvrir: element('ouvrir'),
      creer: element('creer'), taches: element('lignes-taches'), table: element('table-taches'),
      vide: element('vide'), tronquee: element('liste-tronquee'), tache: element('tache'),
      duree: element('duree'), apercu: element('apercu'), appliquer: element('appliquer'),
      apercuDates: element('apercu-dates'), nouvelleTache: element('nouvelle-tache'),
      nouvelleDuree: element('nouvelle-duree'), nouveauDebut: element('nouveau-debut'),
      ajouter: element('ajouter'), copie: element('copie'), ecraser: element('ecraser'),
      supprimer: element('supprimer'), predecesseur: element('predecesseur'),
      successeur: element('successeur'), relier: element('relier'),
      messageLien: element('message-lien'),
      enregistrer: element('enregistrer'), message: element('message'),
      copieNom: element('nom-copie'), enregistrerSous: element('enregistrer-sous'),
      fichierGan: element('fichier-gan'), exporterGan: element('exporter-gan'),
      etat: element('etat-session'),
    };
    const etat = { nom: '', recap: null, compteur: 0 };

    function dire(cible, texte, niveau) {
      if (!cible) return;
      cible.textContent = texte || '';
      if (niveau && niveau !== 'info') cible.dataset.niveau = niveau;
      else if (cible.dataset) delete cible.dataset.niveau;
    }

    function afficher(recap) {
      etat.recap = recap || null;
      const lignes = (recap && recap.liste) || [];
      if (champs.taches) champs.taches.textContent = '';
      if (champs.table) champs.table.hidden = lignes.length === 0;
      if (champs.vide) champs.vide.hidden = lignes.length > 0;
      if (champs.tronquee) champs.tronquee.hidden = !(recap && recap.liste_tronquee);
      lignes.forEach((tache) => {
        const ligne = doc.createElement('tr');
        const nom = doc.createElement('td');
        nom.textContent = tache.nom || tache.cle || '';
        nom.dataset.type = tache.type || 'tache';
        const debut = doc.createElement('td');
        debut.textContent = formaterDate(tache.debut);
        const duree = doc.createElement('td');
        duree.textContent = formaterDuree(tache.duree);
        const fin = doc.createElement('td');
        fin.textContent = formaterDate(tache.fin);
        ligne.append(nom, debut, duree, fin);
        champs.taches.append(ligne);
      });
      if (champs.tache) {
        const choix = champs.tache;
        const retenu = choix.value;
        choix.textContent = '';
        lignes.forEach((tache) => {
          const option = doc.createElement('option');
          option.value = String(tache.cle);
          option.textContent = tache.nom || tache.cle || '';
          choix.append(option);
        });
        if (lignes.some((tache) => String(tache.cle) === retenu)) choix.value = retenu;
        if (champs.duree && lignes.length) {
          const choisie = lignes.find((tache) => String(tache.cle) === choix.value) || lignes[0];
          champs.duree.value = String(choisie.duree ?? 0);
        }
      }
      for (const [cible, voisin] of [[champs.predecesseur, 0], [champs.successeur, 1]]) {
        if (!cible) continue;
        const retenu = cible.value;
        cible.textContent = '';
        lignes.forEach((tache) => {
          const option = doc.createElement('option');
          option.value = String(tache.cle);
          option.textContent = tache.nom || tache.cle || '';
          cible.append(option);
        });
        if (lignes.some((tache) => String(tache.cle) === retenu)) cible.value = retenu;
        else if (lignes[voisin]) cible.value = String(lignes[voisin].cle);
      }
      const cortege = resume(recap);
      dire(champs.etat, cortege.texte, cortege.niveau);
      alertes(recap).forEach((texte, rang) => {
        if (rang === 0) dire(champs.etat, [cortege.texte, texte].filter(Boolean).join(' — '), 'alerte');
      });
    }

    async function lister() {
      try {
        const charge = await api.liste();
        const plannings = (charge && charge.plannings) || [];
        if (!champs.plannings) return plannings;
        champs.plannings.textContent = '';
        if (!plannings.length) {
          const option = doc.createElement('option');
          option.value = '';
          option.textContent = "Aucun planning pour l'instant";
          champs.plannings.append(option);
        }
        plannings.forEach((item) => {
          const option = doc.createElement('option');
          option.value = item.nom;
          option.textContent = item.nom;
          champs.plannings.append(option);
        });
        return plannings;
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
        return [];
      }
    }

    async function ouvrir(nom) {
      const choisi = String(nom || (champs.plannings && champs.plannings.value) || '').trim();
      if (!choisi) return dire(champs.message, 'Choisissez un planning à ouvrir.', 'erreur');
      try {
        const recap = await api.ouvrir(choisi);
        etat.nom = choisi;
        afficher(recap);
        dire(champs.message, 'Planning ouvert. Les modifications restent en mémoire jusqu’à l’enregistrement.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    async function creer(nom) {
      const saisi = String(nom || (champs.nouveau && champs.nouveau.value) || '').trim();
      if (!saisi) return dire(champs.message, 'Donnez un nom au nouveau planning.', 'erreur');
      const choisi = /\.(gan|json)$/i.test(saisi) ? saisi : saisi + '.gan';
      try {
        const recap = await api.creer(choisi);
        etat.nom = choisi;
        if (champs.nouveau) champs.nouveau.value = '';
        afficher(recap);
        await lister();
        if (champs.plannings) champs.plannings.value = choisi;
        dire(champs.message, 'Planning créé. Ajoutez une première tâche.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    function cleLibre() {
      const prises = new Set(((etat.recap && etat.recap.liste) || []).map((tache) => String(tache.cle)));
      let rang = etat.compteur;
      let cle = '';
      do { rang += 1; cle = 't' + rang; } while (prises.has(cle));
      etat.compteur = rang;
      return cle;
    }

    async function ajouter() {
      if (!etat.nom) return dire(champs.message, 'Ouvrez un planning avant d’ajouter une tâche.', 'erreur');
      let operation;
      try {
        operation = operationAjout({
          cle: cleLibre(),
          nom: champs.nouvelleTache && champs.nouvelleTache.value,
          duree: champs.nouvelleDuree && champs.nouvelleDuree.value,
          debut: champs.nouveauDebut && champs.nouveauDebut.value,
        });
      } catch (erreur) {
        return dire(champs.message, erreur.message, 'erreur');
      }
      try {
        const recap = await api.appliquer(etat.nom, [operation]);
        afficher(recap);
        if (champs.nouvelleTache) champs.nouvelleTache.value = '';
        if (champs.nouveauDebut) champs.nouveauDebut.value = '';
        dire(champs.message, 'Tâche ajoutée. Enregistrez pour la garder.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    function operationChoisie() {
      return operationDuree(champs.tache && champs.tache.value, champs.duree && champs.duree.value);
    }

    async function simuler() {
      if (!etat.nom) return dire(champs.apercuDates, 'Ouvrez un planning d’abord.', 'erreur');
      let operation;
      try { operation = operationChoisie(); }
      catch (erreur) { return dire(champs.apercuDates, erreur.message, 'erreur'); }
      try {
        const apercu = await api.simuler(etat.nom, [operation]);
        const tache = ((apercu && apercu.taches) || [])
          .find((ligne) => String(ligne.cle) === String(operation.valeurs.cle));
        if (!tache) return dire(champs.apercuDates, 'Aucune date proposée pour cette tâche.', 'alerte');
        dire(champs.apercuDates,
          'Dates proposées : début ' + formaterDate(tache.debut) + ', fin ' + formaterDate(tache.fin_affichee) + '.',
          'info');
      } catch (erreur) {
        dire(champs.apercuDates, erreur.message, 'erreur');
      }
    }

    async function appliquer() {
      if (!etat.nom) return dire(champs.apercuDates, 'Ouvrez un planning d’abord.', 'erreur');
      let operation;
      try { operation = operationChoisie(); }
      catch (erreur) { return dire(champs.apercuDates, erreur.message, 'erreur'); }
      try {
        const recap = await api.appliquer(etat.nom, [operation]);
        afficher(recap);
        dire(champs.apercuDates, 'Durée appliquée en mémoire. Enregistrez pour la garder.', 'info');
      } catch (erreur) {
        dire(champs.apercuDates, erreur.message, 'erreur');
      }
    }

    async function relier() {
      if (!etat.nom) return dire(champs.messageLien, 'Ouvrez un planning d’abord.', 'erreur');
      let operation;
      try { operation = operationLien(champs.predecesseur && champs.predecesseur.value,
                                     champs.successeur && champs.successeur.value); }
      catch (erreur) { return dire(champs.messageLien, erreur.message, 'erreur'); }
      try {
        const recap = await api.appliquer(etat.nom, [operation]);
        afficher(recap);
        dire(champs.messageLien, 'Lien ajouté. Enregistrez pour le garder.', 'info');
      } catch (erreur) {
        dire(champs.messageLien, erreur.message, 'erreur');
      }
    }

    async function supprimer() {
      if (!etat.nom) return dire(champs.apercuDates, 'Ouvrez un planning d’abord.', 'erreur');
      let operation;
      try { operation = operationSuppression(champs.tache && champs.tache.value); }
      catch (erreur) { return dire(champs.apercuDates, erreur.message, 'erreur'); }
      const nom = champs.tache && champs.tache.options[champs.tache.selectedIndex]
        ? champs.tache.options[champs.tache.selectedIndex].textContent : '';
      const confirmer = options.confirmer || globalThis.confirm;
      if (typeof confirmer === 'function' && !confirmer('Supprimer la tâche « ' + nom + ' » ?')) return;
      try {
        const recap = await api.appliquer(etat.nom, [operation]);
        afficher(recap);
        dire(champs.apercuDates, 'Tâche supprimée en mémoire. Enregistrez pour le confirmer.', 'alerte');
      } catch (erreur) {
        dire(champs.apercuDates, erreur.message, 'erreur');
      }
    }

    async function enregistrer() {
      if (!etat.nom) return dire(champs.message, 'Ouvrez un planning avant de l’enregistrer.', 'erreur');
      try {
        const recap = await api.enregistrer(etat.nom, {
          garder_copie: !!(champs.copie && champs.copie.checked),
          ecraser: !!(champs.ecraser && champs.ecraser.checked),
        });
        afficher(recap);
        await lister();
        if (champs.plannings) champs.plannings.value = etat.nom;
        dire(champs.message, 'Planning enregistré.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    async function ouvrirCopieGan(fichier) {
      if (fichier.size > 8 * 1024 * 1024) return dire(champs.message, 'Le fichier dépasse 8 Mio.', 'erreur');
      try {
        const octets = new Uint8Array(await fichier.arrayBuffer());
        const morceaux = [];
        for (let index = 0; index < octets.length; index += 16384) {
          morceaux.push(String.fromCharCode(...octets.subarray(index, index + 16384)));
        }
        const nom = fichier.name.normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/[^\w .-]/g, '_');
        const recap = await api.ouvrirCopieGan(nom, btoa(morceaux.join('')));
        etat.nom = nom;
        afficher(recap);
        await lister();
        if (champs.plannings) champs.plannings.value = nom;
        dire(champs.message, 'La copie locale est ouverte.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    async function exporterGan() {
      if (!etat.nom) return dire(champs.message, 'Ouvrez un planning pour en télécharger une copie.', 'erreur');
      try {
        const resultat = await api.exporterGan(etat.nom);
        const octets = Uint8Array.from(atob(resultat.contenu), caractère => caractère.charCodeAt(0));
        const url = URL.createObjectURL(new Blob([octets], { type: 'application/x-ganttproject' }));
        const lien = doc.createElement('a');
        lien.href = url;
        lien.download = String(resultat.fichier || '').split(/[\\/]/).pop().replace(/[\x00-\x1f\x7f<>:"|?*\u202a-\u202e\u2066-\u2069]/g,'_')
          .trim().replace(/[. ]+$/,'').replace(/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?=\.|$)/i,'_$1') || 'planning.gan';
        lien.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        dire(champs.message, ['Copie .gan prête à transférer.', ...(resultat.rapport || [])].join(' '), 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    async function enregistrerSous() {
      if (!etat.nom) return dire(champs.message, 'Ouvrez un planning pour en enregistrer une copie.', 'erreur');
      const saisi = String(champs.copieNom?.value || '').trim();
      if (!saisi) return dire(champs.message, 'Indiquez le nom de la copie.', 'erreur');
      const nouveau = /\.(gan|json)$/i.test(saisi) ? saisi : saisi + '.gan';
      try {
        const recap = await api.enregistrerSous(etat.nom, nouveau);
        etat.nom = nouveau;
        champs.copieNom.value = '';
        afficher(recap);
        await lister();
        if (champs.plannings) champs.plannings.value = nouveau;
        dire(champs.message, 'Copie enregistrée.', 'info');
      } catch (erreur) {
        dire(champs.message, erreur.message, 'erreur');
      }
    }

    function brancher(cible, geste) {
      if (cible) cible.addEventListener('click', (evenement) => {
        if (evenement && evenement.preventDefault) evenement.preventDefault();
        geste();
      });
    }
    brancher(champs.ouvrir, () => ouvrir());
    brancher(champs.creer, () => creer());
    brancher(champs.ajouter, () => ajouter());
    brancher(champs.apercu, () => simuler());
    brancher(champs.appliquer, () => appliquer());
    brancher(champs.enregistrer, () => enregistrer());
    brancher(champs.enregistrerSous, () => enregistrerSous());
    brancher(champs.exporterGan, () => exporterGan());
    champs.fichierGan?.addEventListener('change', () => {
      const fichier = champs.fichierGan.files?.[0];
      champs.fichierGan.value = '';
      if (fichier) ouvrirCopieGan(fichier);
    });
    brancher(champs.relier, () => relier());
    brancher(champs.supprimer, () => supprimer());
    if (champs.tache) champs.tache.addEventListener('change', () => {
      const lignes = (etat.recap && etat.recap.liste) || [];
      const choisie = lignes.find((tache) => String(tache.cle) === String(champs.tache.value));
      if (choisie && champs.duree) champs.duree.value = String(choisie.duree ?? 0);
    });

    lister();
    return { etat, afficher, lister, ouvrir, creer, ajouter, simuler, appliquer, relier,
             supprimer, enregistrer, champs };
  }

  return { ROUTE, formaterRefus, formaterDate, formaterDuree, operationDuree, operationAjout,
           operationLien, operationSuppression, resume, alertes, transport, monter };
});
