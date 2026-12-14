# Revo OS – „O systemie”: wersja Revo OS i składników, identyfikator maszyny, sieć, aktualizacja dla operatora.
import logging
import socket
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from ks_includes import revo_agent_client as agent
from ks_includes.screen_panel import ScreenPanel
from ks_includes.widgets.revo_home import orionize
from ks_includes.widgets.revo_home import _lbl


def ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        a = s.getsockname()[0]
        s.close()
        return a
    except OSError:
        return "brak sieci"


class Panel(ScreenPanel):
    def __init__(self, screen, title, **kwargs):
        super().__init__(screen, title or "O systemie")
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.box.get_style_context().add_class("revo_home")
        self.content.add(self.box)
        self.box.pack_start(_lbl("Wczytywanie…", "revo_info"), False, False, 0)
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        code, st = agent.call("/status", timeout=12)
        GLib.idle_add(self.render, st if code == 200 else {})

    def render(self, st):
        for c in self.box.get_children():
            self.box.remove(c)
        s = st.get("system") or {}
        self.box.pack_start(_lbl("REVO OS", "revo_tile_title", 0.5), False, False, 10)
        self.box.pack_start(_lbl(s.get("revo_os", "?"), "revo_big", 0.5), False, False, 0)
        self.box.pack_start(_lbl(f"line {s.get('linia', '?')}", "revo_info", 0.5), False, False, 0)
        g = Gtk.Grid(column_spacing=16, row_spacing=10)
        rows = [("Maszyna", st.get("machine_id", "?")), ("Makra i konfiguracja", s.get("makra", "?")), ("Ekran", s.get("ekran", "?")),
                ("Agent Revo", s.get("agent", "?")), ("Oprogramowanie sterujące", s.get("firmware", "?")),
                ("Biblioteka", s.get("tresci") or "–"), ("Adres w sieci", ip())]
        for i, (k, v) in enumerate(rows):
            g.attach(_lbl(k.upper(), "revo_tile_title"), 0, i, 1, 1)
            g.attach(_lbl(str(v), "revo_tile_value_small"), 1, i, 1, 1)
        g.set_halign(Gtk.Align.CENTER)
        self.box.pack_start(g, False, False, 20)
        d = st.get("diagnostyka") or {}
        if d.get("kontrole"):
            lab = {"ok": "OK", "uwaga": "ATTENTION", "blad": "NEEDS SERVICE"}.get(d.get("wynik"), "")
            self.box.pack_start(_lbl(f"SELF-DIAGNOSTICS · {lab}", "revo_tile_title", 0.5), False, False, 4)
            bad = [c for c in d["kontrole"] if c.get("stan") != "ok"]
            txt = "\n".join(f"• {c['nazwa']}: {c.get('wartosc') or c['stan']}" for c in bad) or f"All {len(d['kontrole'])} checks OK."
            w = _lbl(txt, "revo_warn" if bad else "revo_info", 0.5)
            w.set_line_wrap(True)
            self.box.pack_start(w, False, False, 8)
        # Aktualizacja dla operatora: sprawdź, potem po potwierdzeniu pełna aktualizacja (bez resetów repozytoriów).
        self.upd_info = _lbl("", "revo_info", 0.5)
        self.upd_info.set_line_wrap(True)
        self.upd_btn = Gtk.Button(label="CHECK FOR UPDATES")
        self.upd_btn.get_style_context().add_class("revo_print")
        self.upd_btn.connect("clicked", self.on_update)
        self.pending = None
        self.box.pack_start(self.upd_btn, False, False, 6)
        self.box.pack_start(self.upd_info, False, False, 0)
        t = _lbl("Aktualizacje przychodzą wyłącznie z serwerów Revotech. Pomoc: biuro@revo3d.pl · +48 512 960 411", "revo_test_desc", 0.5)
        t.set_line_wrap(True)
        self.box.pack_start(t, False, False, 0)
        orionize(self.box, skip=(self.upd_btn,))
        self.box.show_all()
        return False

    def _busy(self):
        return self._printer.state in ("printing", "paused") or self._screen.state.updating

    def on_update(self, *args):
        if self._busy():
            self.upd_info.set_text("Updates are possible when the machine is not printing.")
            return
        if self.pending:
            lb = _lbl(f"Install the Revo OS update now? ({len(self.pending)} parts: {', '.join(self.pending)}). "
                      "The machine restarts its services; do not switch it off until the screen comes back.",
                      "revo_splash_text", 0.5)
            lb.set_line_wrap(True)
            buttons = [{"name": "Update", "response": Gtk.ResponseType.OK, "style": "dialog-primary"},
                       {"name": "Cancel", "response": Gtk.ResponseType.CANCEL, "style": "dialog-secondary"}]
            self._gtk.Dialog("Revo OS update", buttons, lb, self._update_resp)
            return
        self.upd_btn.set_sensitive(False)
        self.upd_info.set_text("Checking for updates…")
        self._screen._ws.send_method("machine.update.refresh", callback=self._checked)

    def _checked(self, response, method, params):
        self.upd_btn.set_sensitive(True)
        info = ((response or {}).get("result") or {}).get("version_info") or {}
        self.pending = [n for n, i in info.items() if n != "system" and (
            i.get("package_count", 0) > 0 or (i.get("version") and i.get("remote_version") and i["version"] != i["remote_version"]))]
        if (info.get("system") or {}).get("package_count", 0) > 0:
            self.pending.append("system")
        if self.pending:
            self.upd_btn.set_label(f"UPDATE REVO OS ({len(self.pending)})")
            self.upd_info.set_text("A new version is available from Revotech.")
        else:
            self.upd_btn.set_label("CHECK FOR UPDATES")
            self.upd_info.set_text("Revo OS is up to date.")
        return False

    def _update_resp(self, dialog, resp):
        self._gtk.remove_dialog(dialog)
        if resp != Gtk.ResponseType.OK or self._busy():
            return
        logging.info("Operator update: machine.update.full")
        self._screen.base_panel.show_update_dialog()
        self._screen._ws.send_method("machine.update.full")
