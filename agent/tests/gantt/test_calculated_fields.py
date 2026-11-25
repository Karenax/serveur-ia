"""Tests des colonnes calculées (GAN-F06)."""
import pytest

from backend.app.services.gantt import calculated_fields
from backend.app.services.gantt.calculated_fields import ColonneCalculee
from backend.app.services.gantt.domain import ContratInvalide


def valeur(expression, contexte):
    return calculated_fields.evaluer(calculated_fields.compiler(expression), contexte)


def test_les_quatre_operations_respectent_les_priorites():
    assert valeur("2 + 3 * 4", {}) == 14
    assert valeur("(2 + 3) * 4", {}) == 20
    assert valeur("10 / 4", {}) == 2.5
    assert valeur("-3 + 1", {}) == -2


def test_les_champs_de_la_projection_sont_lus():
    contexte = {"jours": 5, "duree": 5, "charge": "50", "cout": 1200.5, "avancement": 30}
    assert valeur("jours * charge / 100", contexte) == 2.5
    assert valeur("cout / jours", contexte) == 240.1
    assert valeur("prop.lot", {"prop.lot": 7}) == 7


def test_une_valeur_vide_ne_devient_pas_zero():
    assert valeur("jours + duree", {"jours": 3}) is None
    assert valeur("jours + duree", {"jours": 3, "duree": "beaucoup"}) is None


def test_les_fonctions_documentees_sont_acceptees():
    assert valeur("min(3, 5)", {}) == 3
    assert valeur("max(3, 5)", {}) == 5
    assert valeur("abs(0 - 4)", {}) == 4
    assert valeur("round(10 / 3, 2)", {}) == 3.33
    assert valeur("plafond(2.1)", {}) == 3
    assert valeur("si(jours, 1, 2)", {"jours": 0}) == 2
    assert valeur("si(jours, 1, 2)", {"jours": 4}) == 1


def test_une_division_par_zero_est_un_diagnostic():
    with pytest.raises(ContratInvalide) as refus:
        valeur("jours / duree", {"jours": 3, "duree": 0})
    assert "division par zéro" in str(refus.value)


def test_un_champ_inconnu_est_refuse_a_la_compilation():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.compiler("budget * 2")
    assert "budget" in str(refus.value)


def test_une_fonction_inconnue_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.compiler("exec(1)")
    assert "exec" in str(refus.value)


def test_une_fonction_appelee_avec_le_mauvais_nombre_d_arguments_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.compiler("min(1)")
    assert "min" in str(refus.value)


def test_une_expression_incomplete_est_refusee():
    with pytest.raises(ContratInvalide):
        calculated_fields.compiler("2 +")
    with pytest.raises(ContratInvalide):
        calculated_fields.compiler("(2 + 3")


def test_un_caractere_refuse_est_localise():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.compiler("jours ; duree")
    assert "position" in str(refus.value)


def test_une_expression_trop_longue_est_refusee():
    with pytest.raises(ContratInvalide):
        calculated_fields.compiler("1+" * 300 + "1")


def test_les_champs_lus_sont_connus():
    arbre = calculated_fields.compiler("jours + prop.lot")
    assert calculated_fields.champs(arbre) == {"jours", "prop.lot"}


def test_les_colonnes_se_calculent_dans_l_ordre_des_dependances():
    colonnes = [
        ColonneCalculee("total", "col.base * 2"),
        ColonneCalculee("base", "jours * 10"),
    ]
    lignes, ordre = calculated_fields.evaluer_colonnes(colonnes, [{"jours": 3}, {"jours": 4}])
    assert ordre == ("base", "total")
    assert [ligne["col.total"] for ligne in lignes] == [60, 80]


def test_un_cycle_entre_colonnes_est_nomme():
    colonnes = [
        ColonneCalculee("a", "col.b + 1"),
        ColonneCalculee("b", "col.a + 1"),
    ]
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.evaluer_colonnes(colonnes, [{"jours": 1}])
    assert "cycle" in str(refus.value)


def test_une_colonne_qui_se_lit_elle_meme_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.evaluer_colonnes([ColonneCalculee("a", "col.a + 1")], [{"jours": 1}])
    assert "elle-même" in str(refus.value)


def test_une_colonne_inconnue_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        calculated_fields.evaluer_colonnes([ColonneCalculee("a", "col.zzz + 1")], [{"jours": 1}])
    assert "zzz" in str(refus.value)


def test_une_expression_trop_profonde_est_bornee():
    with pytest.raises(ContratInvalide):
        calculated_fields.compiler("(" * 400 + "1" + ")" * 400)
