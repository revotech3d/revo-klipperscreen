import importlib.util, pathlib
spec = importlib.util.spec_from_file_location("lg", pathlib.Path(__file__).parents[1] / "ks_includes/revo_home_logic.py")
lg = importlib.util.module_from_spec(spec); spec.loader.exec_module(lg)

ST = {"raport": {"id": "R-20261219-0004", "plik": "uchwyt.gcode", "drukuje": False, "stan": "complete", "sztuk": 4},
      "mission_ust": {"oceny": ["powierzchnia", "nieznane", "wymiary"]}}


def test_odbior_czeka_po_wydruku():
    o = lg.odbior_czeka(ST)
    assert o == {"id": "R-20261219-0004", "plik": "uchwyt", "sztuk": 4, "oceny": ["powierzchnia", "wymiary"], "udany": True}


def test_bez_okna_w_trakcie_bez_raportu_i_po_odlozeniu():
    assert lg.odbior_czeka({**ST, "raport": {**ST["raport"], "drukuje": True}}) is None
    assert lg.odbior_czeka({"raport": None}) is None
    assert lg.odbior_czeka(ST, {"R-20261219-0004"}) is None


def test_odbior_body():
    assert lg.odbior_body(3, -1, {"powierzchnia": 4, "kolor": 9, "x": 3}) == {"dobre": 3, "wadliwe": 0, "oceny": {"powierzchnia": 4}}
