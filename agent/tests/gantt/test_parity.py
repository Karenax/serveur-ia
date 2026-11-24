"""Parité mesurée avec la référence sur le corpus A05 (GAN-C15)."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / 'reference'))

import comparaison  # noqa: E402
import projection  # noqa: E402

from backend.app.services.gantt.domain import (Calendrier, Contrainte, Instantane, JOURS, Lien,  # noqa: E402
                                               Projet, Tache)
from backend.app.services.gantt.scheduler import calculer  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'gantt' / 'scheduling'

#: Scénarios dont la règle est exacte : la projection du moteur doit rendre les
#: mêmes dates que le fichier réécrit par la référence.
EXACTS = (
    'm10-lag-negatif', 'm11-jour-ferie', 'm13-chaine-3', 'm15-sf', 'm16-ferie-mois1',
    'm17-ferie-mois0', 'm18-sf-inverse', 'm19-ss', 'm2-fs-base', 'm22-samedi-travaille',
    'm23-ordre-a', 'm23-ordre-b', 'm24-contrainte-0', 'm25-contrainte-1',
    'm26-contrainte-2', 'm27-contrainte-3', 'm27-isole-c0-tard', 'm28-isole-c1-tard',
    'm29-isole-c2-tard', 'm3-fs-weekend', 'm30-isole-c3-tard', 'm31-isole-c0-tot',
    'm32-isole-c1-tot', 'm33-isole-c2-tot', 'm34-isole-c3-tot', 'm4-fs-plancher',
    'm5-fs-lag3', 'm6-fs-jalon', 'm8-ff', 'm9-jalon-pred',
)

#: Divergences connues, avec leur chemin exact : m7 (lien élastique, la référence
#: l'ignore une fois sur deux, mesuré en A05) et m20 (groupe prédécesseur, la
#: référence compte une durée de groupe différente).
DIVERGENCES = {
    'm7-fs-rubber': ('taches/9b92327d15bd454a89e58b1939ba47de/debut',
                     'taches/9b92327d15bd454a89e58b1939ba47de/fin_affichee'),
    'm20-groupe-pred': ('taches/bbbb1111cccc2222dddd3333eeee4444/debut',
                        'taches/bbbb1111cccc2222dddd3333eeee4444/fin_affichee',
                        'taches/c10c3bab5937412c829c2fdd4bcb062a/duree',
                        'taches/c10c3bab5937412c829c2fdd4bcb062a/fin_affichee'),
}

CLASSES_DATES = ('date', 'date_derivee', 'duree', 'dependance')


def instantane_depuis_projection(projete: dict) -> Instantane:
    semaine = tuple(bool(projete['calendrier']['semaine'][jour]) for jour in JOURS)
    calendrier = Calendrier(semaine, tuple(projete['calendrier'].get('feries') or ()))
    taches = []
    for tache in projete['taches']:
        contrainte = tache.get('contrainte')
        taches.append(Tache(
            tache['cle'], tache['nom'], type='jalon' if tache['jalon'] else 'tache',
            duree=tache['duree'], debut=tache.get('debut'),
            contrainte=Contrainte(contrainte['date'], contrainte['code']) if contrainte else None,
            avancement=tache.get('avancement') or 0,
            cout_manuel=tache.get('cout_manuel')))
    liens = [Lien(lien['predecesseur'], lien['successeur'], type=lien['type'],
                  decalage=lien.get('decalage') or 0,
                  fermete=lien.get('fermete') or 'forte')
             for lien in projete['liens']]
    return Instantane(projet=Projet('corpus', 'Corpus A05'), calendrier=calendrier,
                      taches=tuple(taches), liens=tuple(liens))


def ecarts_dates(scenario: str) -> list[str]:
    entree = projection.depuis_gan(FIXTURES / f'{scenario}-entree.gan')
    sortie = projection.depuis_gan(FIXTURES / f'{scenario}-sortie.gan')
    plan = calculer(instantane_depuis_projection(entree))
    ecarts = comparaison.comparer(plan.vers_projection('kiara'), sortie, identite='cle')
    return sorted(ecart['chemin'] for ecart in ecarts if ecart.get('classe') in CLASSES_DATES)


@pytest.mark.parametrize('scenario', EXACTS)
def test_regle_exacte_rend_les_memes_dates(scenario):
    assert ecarts_dates(scenario) == []


def test_le_corpus_exact_est_complet():
    entrees = {chemin.name[: -len('-entree.gan')] for chemin in FIXTURES.glob('*-entree.gan')}
    sorties = {chemin.name[: -len('-sortie.gan')] for chemin in FIXTURES.glob('*-sortie.gan')}
    connus = set(EXACTS) | set(DIVERGENCES) | {'m12-cycle'}
    assert connus <= entrees & sorties
    assert entrees & sorties == connus


@pytest.mark.parametrize('scenario', sorted(DIVERGENCES))
def test_divergences_connues_restent_limitees(scenario):
    assert ecarts_dates(scenario) == sorted(DIVERGENCES[scenario])


def test_le_cycle_est_refuse_plutot_que_date():
    entree = projection.depuis_gan(FIXTURES / 'm12-cycle-entree.gan')
    with pytest.raises(Exception) as erreur:
        calculer(instantane_depuis_projection(entree))
    assert 'cycle' in str(erreur.value)
