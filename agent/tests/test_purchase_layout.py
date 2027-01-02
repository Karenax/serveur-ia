"""Commandes anglaises et bordereaux au texte éclaté : colonnes reconstituées.

Les pages sont synthétiques (aucun document ni donnée réelle) : une page factice
rend le texte courant champ par champ et le texte « layout » aligné par colonnes,
comme le fait pypdf sur une commande PURCHASE ORDER.
"""
from backend.app.services.cdc_extraction import (
    _is_structured_document,
    _layout_lines,
    _pdf_page_text,
)

PURCHASE_ORDER_PLAIN = "\n".join([
    "PURCHASE ORDER",
    "Po number: PO-5512",
    "Supplier: Fictive Metals",
    "Item",
    "Steel bracket",
    "10",
    "2.50",
    "25.00",
    "Each",
    "Work Specifications",
    "Total net value excluding tax: 25.00 EUR",
])

PURCHASE_ORDER_LAYOUT = "\n".join([
    "PURCHASE ORDER                                          PO-5512",
    "Item   Description              Qty   Each    Amount",
    "1      Steel bracket            10    2.50    25.00",
    "Work Specifications",
    "Total net value excluding tax                  25.00 EUR",
])


class _FakePage:
    """Page minimale : le mode « layout » est fourni par le test."""

    def __init__(self, plain, layout=None, fail_layout=False, empty_layout=False):
        self.plain = plain
        self.layout = layout
        self.fail_layout = fail_layout
        self.empty_layout = empty_layout
        self.modes = []

    def extract_text(self, extraction_mode="text"):
        self.modes.append(extraction_mode)
        if extraction_mode != "layout":
            return self.plain
        if self.fail_layout:
            raise RuntimeError("mode layout indisponible")
        return "" if self.empty_layout else self.layout


def _assert_purchase_order_layout(text):
    lines = text.splitlines()
    assert "PURCHASE ORDER\tPO-5512" in lines
    # Chaque valeur éclatée retrouve sa colonne, chiffres intacts.
    assert "Item\tDescription\tQty\tEach\tAmount" in lines
    assert "1\tSteel bracket\t10\t2.50\t25.00" in lines
    # Toutes les lignes du layout sont conservées, sans en-tête reconnu.
    assert "Work Specifications" in lines
    assert "Total net value excluding tax\t25.00 EUR" in lines


def test_purchase_order_is_relu_en_layout_meme_sans_entete_reconnu():
    page = _FakePage(PURCHASE_ORDER_PLAIN, PURCHASE_ORDER_LAYOUT)
    text = _pdf_page_text(page)
    assert page.modes == ["text", "layout"]
    _assert_purchase_order_layout(text)


def test_chaque_marqueur_de_commande_declenche_le_layout():
    for marker in ("PURCHASE ORDER", "Po number: PO-1", "Total net value excluding tax"):
        plain = f"{marker}\nItem\nSteel bracket\n10\n2.50"
        page = _FakePage(plain, "Item   Description   Qty\n1   Steel bracket   10")
        assert _is_structured_document(plain)
        assert "1\tSteel bracket\t10" in _pdf_page_text(page)


def test_lignes_each_et_work_specifications_suffisent():
    plain = "\n".join(["Order sheet", "Each", "10", "Work Specifications", "Pack in pairs"])
    page = _FakePage(plain, "Each   10\nWork Specifications   Pack in pairs")
    assert _is_structured_document(plain)
    text = _pdf_page_text(page)
    assert "Each\t10" in text
    assert "Work Specifications\tPack in pairs" in text


def test_bordereau_francais_sans_entete_est_relu_en_layout():
    for marker in ("BON DE LIVRAISON B-102", "Reste à livrer", "Livraison n° 88"):
        plain = "\n".join([marker, "P2", "Ecrou M8", "4", "CMD-4471"])
        page = _FakePage(plain, "P2   Ecrou M8      4   CMD-4471")
        assert _is_structured_document(plain)
        assert "P2\tEcrou M8\t4\tCMD-4471" in _pdf_page_text(page)


def test_texte_courant_sans_marqueur_reste_inchange():
    plain = "\n".join([
        "NOTE FICTIVE",
        "Chaque each article est vérifié avant expédition.",
        "Le poste de travail reçoit la commande client 4471.",
    ])
    page = _FakePage(plain, "NOTE FICTIVE")
    assert not _is_structured_document(plain)
    assert _pdf_page_text(page) == plain
    assert page.modes == ["text"]  # le mode layout n'est pas demandé


def test_libelles_isoles_ne_declenchent_pas_le_layout():
    # « each » ou « purchase » seuls, ou une prose commerciale : faux positifs exclus.
    for plain in ("Each item is checked.", "Please purchase this reference.",
                  "Bon à livrer après contrôle."):
        assert not _is_structured_document(plain)


def test_nombres_jamais_scindes_par_les_blancs():
    layout = "Total net value excluding tax\n   1   250,00   EUR"
    assert _layout_lines(layout).splitlines()[1] == "1 250,00\tEUR"


def test_layout_indisponible_ou_vide_conserve_le_texte_courant():
    assert _pdf_page_text(_FakePage(PURCHASE_ORDER_PLAIN, fail_layout=True)) == PURCHASE_ORDER_PLAIN
    assert _pdf_page_text(_FakePage(PURCHASE_ORDER_PLAIN, empty_layout=True)) == PURCHASE_ORDER_PLAIN


def test_entete_reconnu_garde_le_regroupement_par_colonnes():
    columns = (0, 10, 46, 54, 72)

    def place(values):
        line = ""
        for column, value in zip(columns, values):
            if value:
                line = line.ljust(column) + value
        return line

    plain = "Poste Article Qté Reste à livrer Commande\nP1 Vis M8 12 CMD-4471"
    layout = "\n".join([
        place(("Poste", "Article", "Qté", "Reste à livrer", "Commande")),
        place(("P1", "Vis M8", "12", "", "CMD-4471")),
    ])
    text = _pdf_page_text(_FakePage(plain, layout))
    assert "Poste\tArticle\tQté\tReste à livrer\tCommande" in text.splitlines()
    assert "P1\tVis M8\t12\t\tCMD-4471" in text.splitlines()
