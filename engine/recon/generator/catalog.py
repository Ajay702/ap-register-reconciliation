"""Fictional names, items and number formats used by the generator. No real companies."""
from decimal import Decimal as D

COUNTRY = {
    "RO": dict(currency="RON", rates=[D("21"), D("11")], fx=D("4.97"), source="ubl-ro", prefix="RO",
               receipt="NIR", po_ref_share=0.82),
    "PL": dict(currency="PLN", rates=[D("23"), D("8")], fx=D("4.25"), source="ksef-fa3", prefix="PL",
               receipt="PZ", po_ref_share=0.78),
    # myDATA has no buyer-order field, so GR invoices never carry the PO number.
    "GR": dict(currency="EUR", rates=[D("24"), D("13")], fx=D("1"), source="mydata", prefix="EL",
               receipt="ΔΠ", po_ref_share=0.0),
}

COMPANIES = {
    "RO": ("Carpatica Distribuție SRL", "Carpatica Logistic SRL"),
    "PL": ("Wisła Narzędzia Sp. z o.o.", "Wisła Serwis Sp. z o.o."),
    "GR": ("Αιγαίο Τρόφιμα Α.Ε.", "Αιγαίο Διανομές Ι.Κ.Ε."),
}

MONTHS = {
    10: {"RO": "octombrie", "PL": "październik", "GR": "Οκτώβριος"},
    11: {"RO": "noiembrie", "PL": "listopad", "GR": "Νοέμβριος"},
}

NAMES = {
    "RO": dict(
        roots=["Ștefănescu", "Bărbulescu", "Țurcanu", "Dobrogea", "Mureș", "Olteanu", "Siret", "Bucegi",
               "Argeș", "Prahova", "Vâlcea", "Brașoveanu", "Ionescu", "Timiș", "Codrea", "Râureni", "Sălcuța",
               "Moldoveanu", "Făgăraș", "Crișana"],
        acts=["Ambalaje", "Logistică", "Electro", "Papetărie", "Agro", "Tehnoplast", "Curățenie", "Distribuție",
              "Instalații", "Chimie", "Service", "Industrial", "Comerț", "Paza"],
        forms=["SRL", "S.R.L.", "SA"],
        pattern="{root} {act} {form}",
    ),
    "PL": dict(
        roots=["Łódź", "Kraków", "Gdańsk", "Wrocław", "Poznań", "Śląsk", "Mazowsze", "Pomorze", "Żywiec",
               "Kowalski", "Nowak", "Wiśniewski", "Zieliński", "Wójcik", "Kamiński", "Lewandowski", "Dąbrowski",
               "Szczęsny", "Bałtyk", "Warta"],
        acts=["Opakowania", "Transport", "Elektro", "Narzędzia", "Chemia", "Serwis", "Druk", "Stal", "Logistyka",
              "Hurtownia", "Czystość", "Ochrona", "Technika", "Handel"],
        forms=["Sp. z o.o.", "S.A.", "sp.j."],
        pattern="{act} {root} {form}",
    ),
    "GR": dict(
        roots=["Παπαδόπουλος", "Γεωργίου", "Νικολάου", "Ιωάννου", "Κωνσταντίνου", "Δημητρίου", "Αθηνά", "Όλυμπος",
               "Κρήτη", "Μακεδονία", "Πήλιο", "Θεσσαλία", "Βασιλείου", "Αλεξίου", "Ήπειρος", "Πελοπόννησος",
               "Σταυρίδης", "Χατζής", "Ζαφειρίου", "Μυλωνάς"],
        acts=["Συσκευασίες", "Μεταφορές", "Τρόφιμα", "Ηλεκτρολογικά", "Χαρτικά", "Καθαριστικά", "Ψυκτικά",
              "Εμπορική", "Τεχνική", "Φύλαξη", "Πληροφορική", "Διανομές", "Γαλακτοκομικά", "Ελαιουργία"],
        forms=["Α.Ε.", "Ε.Π.Ε.", "Ι.Κ.Ε."],
        pattern="{root} {act} {form}",
    ),
}

# (description, price low, price high, VAT rate index: 0 standard, 1 reduced)
ITEMS = {
    "RO": [("Cutie carton 40x30x20", 2.1, 6.5, 0), ("Folie stretch 23 µm, rolă", 28, 55, 0),
           ("Palet EUR reparat", 35, 60, 0), ("Hârtie A4 80 g, top", 19, 28, 0), ("Bandă adezivă 48 mm", 4, 9, 0),
           ("Detergent industrial 5 L", 38, 75, 0), ("Mănuși nitril, cutie 100", 22, 40, 0),
           ("Cablu electric 3x2,5 mm, m", 4.5, 8, 0), ("Bec LED 12 W", 7, 15, 0), ("Ulei hidraulic 20 L", 180, 260, 0),
           ("Apă plată 0,5 L, bax 12", 14, 22, 1), ("Cafea boabe 1 kg", 65, 110, 1), ("Zahăr 1 kg", 4.5, 7, 1),
           ("Etichete termice 100x150, rolă", 18, 30, 0), ("Saci menajeri 120 L, rolă", 9, 16, 0),
           ("Filtru aer camion", 140, 260, 0), ("Anvelopă 315/70 R22,5", 1300, 2100, 0),
           ("Toner imprimantă", 180, 420, 0)],
    "PL": [("Karton klapowy 40x30x20", 1.8, 5.5, 0), ("Folia stretch 23 µm, rolka", 25, 48, 0),
           ("Paleta EUR używana", 30, 55, 0), ("Papier A4 80 g, ryza", 17, 26, 0), ("Taśma pakowa 48 mm", 3.5, 8, 0),
           ("Wiertło HSS 8 mm", 9, 18, 0), ("Rękawice nitrylowe, op. 100", 19, 35, 0),
           ("Kabel YDY 3x2,5, mb", 4, 7.5, 0), ("Żarówka LED 12 W", 6, 13, 0), ("Olej hydrauliczny 20 l", 170, 240, 0),
           ("Woda mineralna 0,5 l, zgrzewka", 9, 15, 1), ("Kawa ziarnista 1 kg", 55, 95, 1),
           ("Klucz nasadowy 1/2, zestaw", 120, 260, 0), ("Śruba M8x40, op. 100", 14, 24, 0),
           ("Szlifierka kątowa 125 mm", 190, 380, 0), ("Etykiety termiczne 100x150, rolka", 15, 26, 0),
           ("Toner do drukarki", 160, 380, 0)],
    "GR": [("Χαρτοκιβώτιο 40x30x20", 0.45, 1.3, 0), ("Μεμβράνη stretch 23 µm, ρολό", 6, 11, 0),
           ("Παλέτα EUR μεταχειρισμένη", 7, 13, 0), ("Χαρτί A4 80 g, δεσμίδα", 3.8, 5.8, 0),
           ("Ταινία συσκευασίας 48 mm", 0.9, 1.9, 0), ("Γάντια νιτριλίου, κουτί 100", 4.5, 8.5, 0),
           ("Απορρυπαντικό βιομηχανικό 5 L", 8, 16, 0), ("Ελαιόλαδο έξτρα παρθένο 5 L", 32, 48, 1),
           ("Αλεύρι σκληρό 25 kg", 14, 22, 1), ("Ζάχαρη 1 kg", 0.9, 1.4, 1), ("Φέτα ΠΟΠ 2 kg", 16, 24, 1),
           ("Ετικέτες θερμικές 100x150, ρολό", 3.5, 6.5, 0), ("Λαμπτήρας LED 12 W", 1.6, 3.2, 0),
           ("Φίλτρο αέρα φορτηγού", 32, 58, 0), ("Γιαούρτι στραγγιστό 1 kg", 3.2, 5.2, 1),
           ("Καφές espresso 1 kg", 14, 24, 1)],
}

# Services billed without a PO. {a}/{b} are period days, {mm} the month number, {mon} its name.
SERVICES = {
    "RO": [("Servicii curățenie {a}–{b}.{mm}.2026", "weekly", 450, 900),
           ("Abonament mentenanță IT {mon} 2026", "monthly", 1200, 3500),
           ("Pază și monitorizare {mon} 2026", "monthly", 2500, 6000),
           ("Transport marfă cursa {a}.{mm}.2026", "trip", 600, 1800)],
    "PL": [("Usługa sprzątania {a}–{b}.{mm}.2026", "weekly", 380, 800),
           ("Abonament serwis IT, {mon} 2026", "monthly", 1000, 3000),
           ("Ochrona obiektu, {mon} 2026", "monthly", 2200, 5200),
           ("Transport towaru, kurs {a}.{mm}.2026", "trip", 500, 1500)],
    "GR": [("Υπηρεσίες καθαρισμού {a}–{b}/{mm}/2026", "weekly", 90, 180),
           ("Συνδρομή υποστήριξης IT, {mon} 2026", "monthly", 250, 700),
           ("Φύλαξη εγκαταστάσεων, {mon} 2026", "monthly", 500, 1200),
           ("Μεταφορά εμπορευμάτων, δρομολόγιο {a}/{mm}/2026", "trip", 120, 380)],
}

QTYS = [5, 6, 10, 12, 20, 24, 25, 30, 40, 48, 50, 60, 80, 100, 120, 150, 200]

# Typed Greek->Latin spellings found in ledgers differ from ELOT (χ->h, υ->i, η->h ...).
LEDGER_GR = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψωάέήίόύώϊ",
                     ["a", "b", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "ks", "o", "p", "r", "s",
                      "s", "t", "i", "f", "h", "ps", "o", "a", "e", "i", "i", "o", "i", "o", "i"]))
