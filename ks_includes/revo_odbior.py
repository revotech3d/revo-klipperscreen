# Revo OS – [r]evo Mission: okno odbioru części po wydruku na ekranie maszyny.
# Agent trzyma raport zakończonego wydruku, dopóki operator nie potwierdzi odbioru (GET /status → "raport").
# Okno pyta, ile sztuk jest dobrych i wadliwych, i – jeśli kierownik włączył – o ocenę 1–5 wybranych parametrów.
# Potwierdzenie zwalnia stół dla kolejki (agent: stol_wolny). „Później” odkłada okno do następnego wydruku;
# odbiór można też potwierdzić w Revo Panel.
import logging
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from ks_includes import revo_agent_client as agent
from ks_includes import revo_home_logic as logic

CO_ILE_S = 10


def _lbl(text, cls, xalign=0.0):
    lb = Gtk.Label(label=text, xalign=xalign)
    lb.get_style_context().add_class(cls)
    lb.set_line_wrap(True)
    return lb


class Odbior:
    def __init__(self, screen):
        self.screen = screen
        self.pominiete = set()
        self.dialog = None
        self.busy = False
        self.o = None
        self.ile = {}
        self.oceny = {}
        self.przyciski = {}
        self._blokada = False
        GLib.timeout_add_seconds(CO_ILE_S, self._tick)

    def _tick(self):
        if self.dialog is None and not self.busy:
            self.busy = True

            def run():
                try:
                    code, st = agent.call("/status", timeout=1)
                    o = logic.odbior_czeka(st, self.pominiete) if code == 200 else None
                    if o:
                        GLib.idle_add(self._show, o)
                finally:
                    self.busy = False
            threading.Thread(target=run, daemon=True).start()
        return True

    def _licznik(self, key, title):
        row = Gtk.Box(spacing=12)
        row.pack_start(_lbl(title, "revo_tile_value_small"), True, True, 0)
        val = _lbl(str(self.ile[key]), "revo_tile_value", 0.5)
        val.set_size_request(90, -1)

        def zmien(_b, d):
            self.ile[key] = max(0, self.ile[key] + d)
            val.set_label(str(self.ile[key]))
        for d, txt in ((-1, "−"), (1, "+")):
            b = Gtk.Button(label=txt)
            b.set_size_request(80, 60)
            b.connect("clicked", zmien, d)
            if d < 0:
                row.pack_start(b, False, False, 0)
                row.pack_start(val, False, False, 0)
            else:
                row.pack_start(b, False, False, 0)
        return row

    def _ocena(self, key):
        row = Gtk.Box(spacing=8)
        row.pack_start(_lbl(logic.OCENY[key], "revo_tile_value_small"), True, True, 0)
        self.przyciski[key] = []
        for n in range(1, 6):
            b = Gtk.ToggleButton(label=str(n))
            b.get_style_context().add_class("revo_rate")
            b.set_size_request(60, 56)
            b.connect("toggled", self._oceniono, key, n)
            self.przyciski[key].append(b)
            row.pack_start(b, False, False, 0)
        return row

    def _oceniono(self, b, key, n):
        if self._blokada:
            return
        self._blokada = True
        if b.get_active():
            self.oceny[key] = n
            for i, x in enumerate(self.przyciski[key], 1):
                x.set_active(i == n)
        elif self.oceny.get(key) == n:   # drugie dotknięcie tej samej oceny ją kasuje
            del self.oceny[key]
        self._blokada = False

    def _show(self, o):
        if self.dialog is not None:
            return False
        self.o, self.oceny, self.przyciski, self._blokada = o, {}, {}, False
        self.ile = {"dobre": o["sztuk"] if o["udany"] else 0, "wadliwe": 0 if o["udany"] else o["sztuk"]}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.get_style_context().add_class("revo_home")
        box.pack_start(_lbl("ODBIÓR CZĘŚCI", "revo_state", 0.5), False, False, 4)
        box.pack_start(_lbl(o["plik"], "revo_info", 0.5), False, False, 0)
        box.pack_start(_lbl("Zdejmij części ze stołu i potwierdź, ile jest dobrych.", "revo_splash_text", 0.0), False, False, 4)
        box.pack_start(self._licznik("dobre", "DOBRE"), False, False, 0)
        box.pack_start(self._licznik("wadliwe", "WADLIWE"), False, False, 0)
        if o["oceny"]:
            box.pack_start(_lbl("OCENA 1–5 · NIEOBOWIĄZKOWA", "revo_info"), False, False, 8)
            for k in o["oceny"]:
                box.pack_start(self._ocena(k), False, False, 0)
        scroll = self.screen.gtk.ScrolledWindow()
        scroll.add(box)
        buttons = [{"name": "Później", "response": Gtk.ResponseType.CANCEL, "style": "dialog-secondary"},
                   {"name": "Potwierdź odbiór", "response": Gtk.ResponseType.OK, "style": "dialog-primary"}]
        self.dialog = self.screen.gtk.Dialog("Odbiór części", buttons, scroll, self._resp)
        return False

    def _resp(self, dialog, resp):
        o = self.o
        self.screen.gtk.remove_dialog(dialog)
        self.dialog = None
        if resp != Gtk.ResponseType.OK:
            self.pominiete.add(o["id"])
            return
        body = logic.odbior_body(self.ile["dobre"], self.ile["wadliwe"], self.oceny)

        def run():
            code, r = agent.call(f"/raporty/{o['id']}/odbior", body)
            if code != 200 or not r.get("ok"):
                logging.warning(f"Odbiór {o['id']}: {r}")
                GLib.idle_add(self.screen.show_popup_message, r.get("message") or "Odbiór nie został zapisany", 2)
            else:
                GLib.idle_add(self.screen.show_popup_message, "Odbiór zapisany – stół wolny", 1)
        threading.Thread(target=run, daemon=True).start()
