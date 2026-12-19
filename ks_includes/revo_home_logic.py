# Revo OS – dane ekranu głównego (bez GTK, testowalne)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _deg(v):
    v = _num(v)
    return "–" if v is None else f"{v:.0f}°"


def cfg(printer, key, default=None):
    v = printer.get_stat("gcode_macro _REVO_CFG", key)
    return default if v in (None, {}, "") else v


def light_pin(printer):
    return cfg(printer, "light_pin", "")


def view(printer, hours=None):
    ps = printer.get_stat("print_stats", "state") or "standby"
    klipper = printer.state
    if klipper in ("error", "shutdown"):
        state, cls = "BŁĄD", "revo_err"
    elif ps == "printing" or klipper == "printing":
        state, cls = "DRUKUJE", "revo_warn"
    elif ps == "paused" or klipper == "paused":
        state, cls = "PAUZA", "revo_warn"
    else:
        ext_t = _num(printer.get_stat("extruder", "target")) or 0
        bed_t = _num(printer.get_stat("heater_bed", "target")) or 0
        state, cls = ("NAGRZEWA", "revo_warn") if (ext_t or bed_t) else ("GOTOWA", "revo_ok")

    vars_ = printer.get_stat("save_variables", "variables") or {}
    d = _num(vars_.get("revo_nozzle_diameter"))
    nozzle_size = f"Ø{d:g}" if d else "Ø?"

    ext = printer.get_stat("extruder") or {}
    nozzle_temp = _deg(ext.get("temperature"))
    if (_num(ext.get("target")) or 0) > 0:
        nozzle_temp += f" → {_num(ext.get('target')):.0f}°"
    bed = printer.get_stat("heater_bed") or {}
    bed_temp = _deg(bed.get("temperature"))
    if (_num(bed.get("target")) or 0) > 0:
        bed_temp += f"→{_num(bed.get('target')):.0f}"

    chamber = cfg(printer, "chamber", "temperature_sensor chamber")
    chamber_temp = _deg((printer.get_stat(chamber) or {}).get("temperature"))

    pin = light_pin(printer)
    light_on = bool(pin) and (_num(printer.get_stat(f"output_pin {pin}", "value")) or 0) > 0
    light = ("Wł." if light_on else "Wył.") if pin else "brak"

    info = "System OK" if cls != "revo_err" else "Sprawdź komunikat"
    if hours is not None:
        info += f" · {hours:.0f} h pracy"
    return {"state": state, "state_class": cls, "info": info, "nozzle_size": nozzle_size,
            "nozzle_temp": nozzle_temp, "bed_temp": bed_temp, "chamber_temp": chamber_temp,
            "light": light, "light_on": light_on}


# --- [r]evo Mission: odbiór części po wydruku (agent: GET /status → raport, POST /raporty/<id>/odbior) ---
OCENY = {"powierzchnia": "Powierzchnia", "wymiary": "Wymiary", "wytrzymalosc": "Wytrzymałość",
         "warstwy": "Łączenie warstw", "detale": "Detale", "kolor": "Kolor"}


def odbior_czeka(st, pominiete=()):
    """Raport zakończonego wydruku, który czeka na potwierdzenie odbioru – albo None.
    Okno pokazuje się raz na wydruk: odłożone („Później”) wraca dopiero po kolejnym wydruku."""
    r = (st or {}).get("raport") or {}
    if not r.get("id") or r.get("drukuje") or not r.get("stan") or r["id"] in pominiete:
        return None
    oceny = [k for k in ((st.get("mission_ust") or {}).get("oceny") or []) if k in OCENY]
    return {"id": r["id"], "plik": str(r.get("plik") or "").rsplit(".gcode", 1)[0], "sztuk": max(1, int(r.get("sztuk") or 1)),
            "oceny": oceny, "udany": r.get("stan") == "complete"}


def odbior_body(dobre, wadliwe, oceny):
    """Treść POST dla agenta: liczby nie mniejsze od zera, oceny tylko 1–5 z katalogu."""
    return {"dobre": max(0, int(dobre)), "wadliwe": max(0, int(wadliwe)),
            "oceny": {k: int(v) for k, v in (oceny or {}).items() if k in OCENY and 1 <= int(v) <= 5}}
