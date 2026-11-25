"""Tests des colonnes et propriétés personnalisées (GAN-F05)."""
import pytest

from backend.app.services.gantt import custom_fields
from backend.app.services.gantt.domain import ContratInvalide


def configuration():
    return custom_fields.lire({"proprietes": [
        {"cle": "lot", "nom": "Lot", "type": "texte", "ordre": 0},
        {"cle": "budget", "nom": "Budget", "type": "nombre", "defaut": "1 000,5", "ordre": 1},
        {"cle": "livraison", "nom": "Livraison", "type": "date", "ordre": 2},
        {"cle": "valide", "nom": "Validé", "type": "booleen", "defaut": "non", "ordre": 3},
    ]})


def test_les_quatre_types_sont_acceptes_et_ordonnes():
    config = configuration()
    assert [valeur.cle for valeur in config.actives()] == ["lot", "budget", "livraison", "valide"]
    assert config.vers_dict()["proprietes"][1]["type"] == "nombre"


def test_une_valeur_est_convertie_selon_son_type():
    config = configuration()
    valeurs = custom_fields.valeurs(config, {
        "lot": "  Cadrage   fonctionnel ",
        "budget": "1 234,50",
        "livraison": "2027-02-19",
        "valide": "oui",
    })
    assert valeurs == {"lot": "Cadrage fonctionnel", "budget": "1234.5",
                       "livraison": "2027-02-19", "valide": "true"}


def test_une_valeur_absente_prend_le_defaut_ou_reste_vide():
    config = configuration()
    assert custom_fields.valeurs(config, {"lot": "A"}) == {
        "lot": "A", "budget": "1000.5", "valide": "false"}
    # Une propriété sans défaut reste absente : le champ n'est pas encore rempli.
    assert custom_fields.valeurs(config, {}) == {"budget": "1000.5", "valide": "false"}


def test_une_valeur_invalide_nomme_la_propriete():
    config = configuration()
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.valeurs(config, {"lot": "A", "budget": "beaucoup", "livraison": "2027-02-19"})
    assert "budget" in str(refus.value)


def test_un_booléen_refuse_une_valeur_ambigue():
    config = configuration()
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.valeurs(config, {"lot": "A", "livraison": "2027-02-19", "valide": "peut-être"})
    assert "valide" in str(refus.value)


def test_une_valeur_inconnue_est_refusee():
    config = configuration()
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.valeurs(config, {"prix": "10"})
    assert "prix" in str(refus.value)


def test_renommer_garde_la_cle_d_echange():
    config = configuration()
    renommee = custom_fields.renommer(config, "budget", "Budget prévisionnel")
    assert renommee.par_cle("budget").nom == "Budget prévisionnel"
    assert custom_fields.conversion_export(renommee)["budget"] == "Budget prévisionnel"
    assert config.par_cle("budget").nom == "Budget"


def test_archiver_retire_de_la_saisie_sans_perdre_la_valeur():
    config = configuration()
    archivee = custom_fields.archiver(config, "livraison")
    assert [valeur.cle for valeur in archivee.actives()] == ["lot", "budget", "valide"]
    assert custom_fields.valeurs(archivee, {"lot": "A", "livraison": "2027-02-19"})["livraison"] == "2027-02-19"


def test_une_cle_en_double_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.lire({"proprietes": [
            {"cle": "lot", "nom": "Lot"}, {"cle": "lot", "nom": "Autre"}]})
    assert "double" in str(refus.value)


def test_un_type_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.lire({"proprietes": [{"cle": "lot", "nom": "Lot", "type": "couleur"}]})
    assert "couleur" in str(refus.value)


def test_un_defaut_incompatible_est_refuse_a_la_lecture():
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.lire({"proprietes": [
            {"cle": "budget", "nom": "Budget", "type": "nombre", "defaut": "cher"}]})
    assert "budget" in str(refus.value)


def test_ordonner_change_le_rang_sans_changer_les_cles():
    config = configuration()
    ordonnee = custom_fields.ordonner(config, {"valide": 0, "lot": 3})
    assert [valeur.cle for valeur in ordonnee.actives()] == ["valide", "budget", "livraison", "lot"]


def test_ordonner_refuse_une_propriete_inconnue():
    with pytest.raises(ContratInvalide) as refus:
        custom_fields.ordonner(configuration(), {"inconnue": 0})
    assert "inconnue" in str(refus.value)


def test_la_visibilite_est_independante_de_l_archivage():
    config = custom_fields.lire({"proprietes": [
        {"cle": "lot", "nom": "Lot", "visible": False},
        {"cle": "budget", "nom": "Budget", "archive": True},
    ]})
    assert [valeur.cle for valeur in config.visibles()] == []
    assert [valeur.cle for valeur in config.actives()] == ["lot"]


def test_une_configuration_vide_ne_produit_aucune_valeur():
    assert custom_fields.valeurs(custom_fields.Configuration(), {}) == {}
