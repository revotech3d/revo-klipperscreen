# -*- coding: utf-8 -*-
import logging
import threading
import os

import gi

gi.require_version("Gtk", "3.0")
from math import pi, sqrt, trunc
from statistics import median
from time import time

from gi.repository import GLib, Gtk, Pango

from ks_includes.KlippyGtk import find_widget
from ks_includes.screen_panel import ScreenPanel


class Panel(ScreenPanel):
    def __init__(self, screen, title):
        title = title or _("Job Status")
        super().__init__(screen, title)
        self.thumb_dialog = None
        self.grid = Gtk.Grid(column_homogeneous=True)
        self.pos_z = 0.0
        self.extrusion = 100
        self.speed_factor = 1.0
        self.speed = 100
        self.req_speed = 0
        self.oheight = 0.0
        self.current_extruder = None
        self.fila_section = pi * ((1.75 / 2) ** 2)
        self.filename_label = {"complete": "Filename"}
        self.filename = ""
        self.prev_pos = None
        self.prev_gpos = None
        self.can_close = False
        self.flow_timeout = None
        self.animation_timeout = None
        self.state_timeout = None
        self.file_metadata = self.fans = {}
        self.state = "standby"
        self.timeleft_type = "auto"
        self.progress = 0.0
        self.zoffset = 0.0
        self.flowrate = 0.0
        self.vel = 0.0
        self.flowstore = []
        self.mm = _("mm")
        self.mms = _("mm/s")
        self.mms2 = _("mm/s²")
        self.mms3 = _("mm³/s")
        self.status_grid = None
        self.move_grid = None
        self.time_grid = None
        self.extrusion_grid = None
        self.idex = False

        data = [
            "pos_x",
            "pos_y",
            "pos_z",
            "time_left",
            "duration",
            "slicer_time",
            "file_time",
            "filament_time",
            "est_time",
            "speed_factor",
            "req_speed",
            "max_accel",
            "extrude_factor",
            "zoffset",
            "zoffset",
            "filament_used",
            "filament_total",
            "advance",
            "layer",
            "total_layers",
            "height",
            "flowrate",
        ]

        for item in data:
            self.labels[item] = Gtk.Label(label="-", hexpand=True, vexpand=True)

        self.labels["left"] = Gtk.Label(_("Left:"))
        self.labels["elapsed"] = Gtk.Label(_("Elapsed:"))
        self.labels["total"] = Gtk.Label(_("Total:"))
        self.labels["slicer"] = Gtk.Label(_("Slicer:"))
        self.labels["file_tlbl"] = Gtk.Label(_("File:"))
        self.labels["fila_tlbl"] = Gtk.Label(_("Filament:"))
        self.labels["speed_lbl"] = Gtk.Label(_("Speed:"))
        self.labels["accel_lbl"] = Gtk.Label(_("Acceleration:"))
        self.labels["flow"] = Gtk.Label(_("Flow:"))
        self.labels["zoffset_lbl"] = Gtk.Label(_("Z offset:"))
        self.labels["fila_used_lbl"] = Gtk.Label(_("Filament used:"))
        self.labels["fila_total_lbl"] = Gtk.Label(_("Filament total:"))
        self.labels["pa_lbl"] = Gtk.Label(_("Pressure Advance:"))
        self.labels["flowrate_lbl"] = Gtk.Label(_("Flowrate:"))
        self.labels["height_lbl"] = Gtk.Label(_("Height:"))
        self.labels["layer_lbl"] = Gtk.Label(_("Layer:"))

        for fan in self._printer.get_fans():
            # fan_types = ["controller_fan", "fan_generic", "heater_fan"]
            if fan == "fan":
                name = " "
            elif fan.startswith("fan_generic"):
                name = " ".join(fan.split(" ")[1:])[:1].upper() + ":"
                if name.startswith("_"):
                    continue
            else:
                continue
            self.fans[fan] = {"name": name, "speed": "-"}

        self.labels["file"] = Gtk.Label(label="Filename", hexpand=True)
        self.labels["file"].get_style_context().add_class("printing-filename")
        self.labels["lcdmessage"] = Gtk.Label(no_show_all=True)
        self.labels["lcdmessage"].get_style_context().add_class("printing-status")

        for label in self.labels:
            self.labels[label].set_halign(Gtk.Align.START)
            self.labels[label].set_ellipsize(Pango.EllipsizeMode.END)

        fi_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER)
        fi_box.add(self.labels["file"])
        fi_box.add(self.labels["lcdmessage"])
        self.grid.attach(fi_box, 1, 0, 3, 1)

        self.labels["darea"] = Gtk.DrawingArea()
        self.labels["darea"].connect("draw", self.on_draw)

        box = Gtk.Box(halign=Gtk.Align.CENTER)
        self.labels["progress_text"] = Gtk.Label(label="0%")
        self.labels["progress_text"].get_style_context().add_class("printing-progress-text")
        box.add(self.labels["progress_text"])

        overlay = Gtk.Overlay(hexpand=True)
        overlay.set_size_request(*(self._gtk.font_size * 5,) * 2)
        overlay.add(self.labels["darea"])
        overlay.add_overlay(box)
        self.grid.attach(overlay, 0, 0, 1, 1)

        self.labels["thumbnail"] = self._gtk.Button("file")
        self.labels["thumbnail"].set_hexpand(False)
        self.labels["thumbnail"].get_style_context().add_class("printing-thumbnail")
        self.labels["thumbnail"].connect("clicked", self.show_fullscreen_thumbnail)
        self.labels["info_grid"] = Gtk.Grid()
        self.labels["info_grid"].attach(self.labels["thumbnail"], 0, 0, 1, 1)
        self.current_extruder = self._printer.get_stat("toolhead", "extruder")
        if self.current_extruder:
            diameter = float(
                self._printer.get_config_section(self.current_extruder)["filament_diameter"]
            )
            self.fila_section = pi * ((diameter / 2) ** 2)

        self.buttons = {}
        self.create_buttons()
        self.buttons["button_grid"] = Gtk.Grid(
            row_homogeneous=True, column_homogeneous=True, vexpand=False
        )
        self.grid.attach(self.buttons["button_grid"], 0, 3, 4, 1)

        self.create_status_grid()
        self.create_extrusion_grid()
        self.create_time_grid()
        self.create_move_grid()
        self.grid.attach(self.labels["info_grid"], 0, 1, 4, 2)
        self.switch_info(info=self.status_grid)
        self.content.add(self.grid)
        self.revo = None
        if self._screen.vertical_mode and self._config.get_main_config().get("theme", "") == "revo":
            self._revo_layout()

    # ---------- Revo OS: układ ekranu drukowania ----------
    @staticmethod
    def _unparent(w):
        par = w.get_parent()
        if par is not None:
            par.remove(w)
        return w

    def _revo_layout(self):
        from ks_includes.widgets.revo_home import HexGauge, window
        from ks_includes import revo_home_logic as lg
        self.content.remove(self.grid)

        def pad(w, m=6):
            for f in (w.set_margin_start, w.set_margin_end, w.set_margin_top, w.set_margin_bottom):
                f(m)
            return w
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.get_style_context().add_class("revo_home")

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        head.add(self._unparent(self.labels["file"]))
        head.add(self._unparent(self.labels["lcdmessage"]))
        self.revo_series = Gtk.Label(xalign=0)
        self.revo_series.get_style_context().add_class("revo_warn")
        head.add(self.revo_series)
        self._revo_n = 0
        live = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        live.pack_start(head, False, False, 0)

        thumb = self._unparent(self.labels["thumbnail"])
        thumb.set_halign(Gtk.Align.CENTER)
        thumb.set_size_request(200, 140)   # min; podgląd rośnie, gdy jest miejsce – z paskiem akcji mieści się w 800 px
        # podgląd: model z pliku albo kamera na żywo (przełącznik pod obrazem)
        self.revo_view = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.revo_view.add_named(thumb, "model")
        live.pack_start(self.revo_view, True, True, 0)
        self.revo_view_btn = Gtk.Button(label="CAMERA")
        self.revo_view_btn.get_style_context().add_class("revo_t_plain")
        self.revo_view_btn.set_halign(Gtk.Align.CENTER)
        self.revo_view_btn.set_no_show_all(True)
        self.revo_view_btn.connect("clicked", lambda w: self._revo_view_toggle())
        live.pack_start(self.revo_view_btn, False, False, 0)
        self.revo_live_win = window("LIVE VIEW", pad(live), "MODEL · CAMERA")
        box.pack_start(self.revo_live_win, True, True, 0)
        threading.Thread(target=self._revo_cam_check, daemon=True).start()

        prow = Gtk.Box(spacing=12)
        pt = self._unparent(self.labels["progress_text"])
        pt.get_style_context().add_class("revo_big")
        prow.pack_start(pt, False, False, 0)
        tl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        lbl = Gtk.Label(label="REMAINING", xalign=0)
        lbl.get_style_context().add_class("revo_tile_title")
        self.revo_left_title = lbl
        tl.add(lbl)
        left = self._unparent(self.labels["time_left"])
        left.get_style_context().add_class("revo_tile_value")
        tl.add(left)
        prow.pack_end(tl, False, False, 0)
        prog = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prog.pack_start(prow, False, False, 0)

        self.revo_bar = Gtk.ProgressBar()
        self.revo_bar.get_style_context().add_class("revo_progress")
        prog.pack_start(self.revo_bar, False, False, 0)
        # start stage from PRINT_START (M117: heating the belt, homing, measuring the bed, heating the nozzle)
        self.revo_stage = Gtk.Label(xalign=0, no_show_all=True)
        self.revo_stage.get_style_context().add_class("revo_stage")
        # A long stage ("MEASURING THE BED") must not widen the page past the portrait screen.
        self.revo_stage.set_ellipsize(Pango.EllipsizeMode.END)
        prog.pack_start(self.revo_stage, False, False, 0)

        info = Gtk.Grid(column_homogeneous=True, column_spacing=8)
        for i, (title, key) in enumerate((("ELAPSED", "duration"), ("LAYER", "layer"), ("HEIGHT", "pos_z"))):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            t = Gtk.Label(label=title, xalign=0)
            t.get_style_context().add_class("revo_tile_title")
            v = self._unparent(self.labels[key])
            v.set_vexpand(False)
            col.add(t)
            col.add(v)
            info.attach(col, i, 0, 1, 1)
        sz = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        t = Gtk.Label(label="SPOOL", xalign=0)
        t.get_style_context().add_class("revo_tile_title")
        self.revo_sz = Gtk.Label(label="–", xalign=0)
        sz.add(t)
        sz.add(self.revo_sz)
        info.attach(sz, 3, 0, 1, 1)
        # live toolhead speed and volumetric flow (also in the Revo Panel telemetry)
        self.revo_live = {}
        for i, (title, key) in enumerate((("SPEED", "vel"), ("FLOW", "flow"))):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            t = Gtk.Label(label=title, xalign=0)
            t.get_style_context().add_class("revo_tile_title")
            v = Gtk.Label(label="–", xalign=0)
            self.revo_live[key] = v
            col.add(t)
            col.add(v)
            info.attach(col, i, 1, 1, 1)
        prog.pack_start(info, False, False, 0)
        self.revo_prog_win = window("PROGRESS", pad(prog), "JOB")
        box.pack_start(self.revo_prog_win, False, False, 0)
        self.revo_belt_win = window("BELT", pad(self._revo_belt_box()), "MODE")
        self.revo_belt_win.set_no_show_all(True)
        box.pack_start(self.revo_belt_win, False, False, 0)

        tiles = Gtk.Box(spacing=4, homogeneous=True)
        # nozzle and belt/bed: tap → the same temperature keypad as on the home screen
        from ks_includes.widgets.revo_home import RevoActions
        act = type("RevoTempActions", (RevoActions,), {})()
        act.p, act.printer, act.screen = self, self._printer, self._screen
        bl = "BELT" if lg.is_belt(self._printer) else "BED"
        self.revo_tiles = {"extruder": HexGauge("NOZZLE", 300, lambda: act.heater_dialog("extruder", "NOZZLE", [0, 190, 200, 210, 220, 240, 250, 260], 300)),
                           "heater_bed": HexGauge(bl, 120, lambda: act.heater_dialog("heater_bed", bl, [0, 55, 60, 70, 80, 90, 100, 110], 130)),
                           "chamber": HexGauge("CHAMBER", 60)}
        for t in self.revo_tiles.values():
            t.set_size_request(130, 78)
            tiles.pack_start(t, True, True, 0)
        box.pack_start(window("THERMAL", pad(tiles, 4), "LIVE"), False, False, 0)

        # po zakończeniu druku: podsumowanie + wysuwanie wydruku pasem (przytrzymaj) + drukuj ponownie
        from ks_includes.widgets.revo_hold import BeltHold
        from ks_includes import revo_home_logic as lg
        self.revo_done = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.revo_done_lbl = Gtk.Label(xalign=0.5)
        self.revo_done_lbl.get_style_context().add_class("revo_state")
        self.revo_done_info = Gtk.Label(xalign=0.5)
        self.revo_done_info.get_style_context().add_class("revo_info")
        # TA-DAAM: migający baner po skończonym druku – tryb Belt i ile sztuk / stołów / metrów
        self.revo_tada = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.revo_tada.get_style_context().add_class("revo_tada")
        self.revo_tada_big = Gtk.Label(label="TA-DAAM!", xalign=0.5)
        self.revo_tada_big.get_style_context().add_class("revo_tada_big")
        self.revo_tada_mode = Gtk.Label(xalign=0.5)
        self.revo_tada_mode.get_style_context().add_class("revo_tada_mode")
        self.revo_tada_count = Gtk.Label(xalign=0.5)
        self.revo_tada_count.get_style_context().add_class("revo_tada_count")
        for w in (self.revo_tada_big, self.revo_tada_mode, self.revo_tada_count):
            self.revo_tada.add(w)
        self.revo_done.add(self.revo_tada)
        self.revo_done.add(self.revo_done_lbl)
        self.revo_done.add(self.revo_done_info)
        eject = Gtk.Button(label="EJECT PART\n(hold)")
        eject.get_child().set_justify(Gtk.Justification.CENTER)
        eject.get_style_context().add_class("revo_print")
        eject.set_size_request(-1, 84)
        self.revo_belt = BeltHold(eject, self._screen._ws.api.gcode_script,
                                  lambda: lg.cfg(self._printer, "belt_stepper", ""))
        row = Gtk.Grid(column_homogeneous=True, column_spacing=8)
        again = Gtk.Button(label="PRINT AGAIN")
        again.get_style_context().add_class("revo_preset")
        again.connect("clicked", self.restart)
        home = Gtk.Button(label="HOME SCREEN")
        home.get_style_context().add_class("revo_preset")
        home.connect("clicked", self.close_panel)
        row.attach(again, 0, 0, 1, 1)
        row.attach(home, 1, 0, 1, 1)
        self._revo_qn = 0
        self.revo_next = Gtk.Button(label="BED CLEAR – PRINT NEXT")
        self.revo_next.get_style_context().add_class("revo_print")
        self.revo_next.set_size_request(-1, 84)
        self.revo_next.set_no_show_all(True)
        self.revo_next.connect("clicked", lambda w: self._revo_next())
        self.revo_done.add(self.revo_next)
        if lg.is_belt(self._printer):
            self.revo_done.add(eject)
        self.revo_done.add(row)
        self.revo_done.set_no_show_all(True)
        box.pack_end(self.revo_done, False, False, 0)

        self.revo_btns = self._unparent(self.buttons["button_grid"])
        # smaller icons in the Pause / Cancel / Fine Tuning / Settings row: in a belt mode with the quantity stepper
        # the 117 px row pushed the bottom bar with E-STOP half below the screen edge
        # Icon above a short label: beside it, the four labels made the row wider than the portrait
        # screen and pushed Settings and the E-STOP bar off its right edge.
        names = {"pause": "PAUSE", "resume": "RESUME", "cancel": "CANCEL", "fine_tune": "TUNE", "control": "SETTINGS"}
        for name, btn in self.buttons.items():
            if isinstance(btn, Gtk.Button) and btn.get_image() is not None and btn.get_name():
                sz = self._gtk.img_scale * 0.8
                btn.set_image(self._gtk.Image(btn.get_name(), sz, sz))
                btn.set_image_position(Gtk.PositionType.TOP)
                btn.set_always_show_image(True)
                if name in names:
                    btn.set_label(names[name])
                btn.get_style_context().add_class("revo_job_btn")
        box.pack_end(self.revo_btns, False, False, 0)
        self.revo = box
        self.content.add(box)
        GLib.timeout_add_seconds(1, self._revo_tick)

    # ---------- Revo OS: druk na pasie – tryb, licznik, czasy i zmiana ilości w trakcie druku ----------
    def _revo_belt_box(self):
        def lbl(text, cls, x=0.0):
            w = Gtk.Label(label=text, xalign=x)
            w.get_style_context().add_class(cls)
            w.set_ellipsize(Pango.EllipsizeMode.END)
            return w
        b = {}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        # [MODE] 12 / 59 PIECES
        top = Gtk.Box(spacing=10)
        b["mode"] = lbl("", "revo_belt_mode")
        b["mode"].set_ellipsize(Pango.EllipsizeMode.NONE)
        b["mode"].set_valign(Gtk.Align.CENTER)
        b["counter"] = lbl("", "revo_big")
        b["counter"].set_ellipsize(Pango.EllipsizeMode.NONE)
        b["counter_unit"] = lbl("", "revo_tile_title")
        b["counter_unit"].set_valign(Gtk.Align.END)
        b["counter_unit"].set_margin_bottom(8)
        top.pack_start(b["mode"], False, False, 0)
        top.pack_start(b["counter"], False, False, 0)
        top.pack_start(b["counter_unit"], True, True, 0)
        box.add(top)
        # the series is the PROGRESS bar; this one is the piece, plate or segment being printed
        b["bar_unit"] = Gtk.ProgressBar()
        b["bar_unit"].get_style_context().add_class("revo_progress")
        box.add(b["bar_unit"])
        b["stats"] = Gtk.Grid(column_homogeneous=True, column_spacing=8)
        b["stat"] = []
        for i in range(3):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            t, v = lbl("", "revo_tile_title"), lbl("–", "revo_tile_value")
            col.add(t)
            col.add(v)
            b["stats"].attach(col, i, 0, 1, 1)
            b["stat"].append((t, v))
        box.add(b["stats"])
        # filament on the spool against the series: % left, enough to the end / for how many
        b["spool"] = lbl("", "revo_tile_title")
        b["spool"].set_no_show_all(True)
        b["spool"].set_ellipsize(Pango.EllipsizeMode.NONE)
        b["spool"].set_line_wrap(True)
        box.add(b["spool"])
        # QUANTITY / PLATES / LENGTH: − wartość + ∞, wysyłane po chwili bez dotykania; FINISH AFTER …
        # one compact row (the screen is 800 px high: the bar with E-STOP must stay visible): − value + ∞ | FINISH AFTER …
        b["stepper"] = Gtk.Grid(column_homogeneous=True, column_spacing=6)
        b["target_title"] = lbl("", "revo_tile_title")   # kept for _revo_belt_update; the counter already names the unit
        b["value"] = lbl("", "revo_tile_value", 0.5)
        for col, (key, text) in enumerate((("minus", "−"), ("plus", "+"), ("inf", "∞"))):
            btn = Gtk.Button(label=text)
            btn.get_style_context().add_class("revo_preset")
            btn.get_style_context().add_class("revo_compact")
            btn.set_size_request(-1, 44)
            btn.connect("clicked", self._revo_belt_step, key)
            b[key] = btn
        b["stepper"].attach(b["minus"], 0, 0, 1, 1)
        b["stepper"].attach(b["value"], 1, 0, 2, 1)
        b["stepper"].attach(b["plus"], 3, 0, 1, 1)
        b["stepper"].attach(b["inf"], 4, 0, 1, 1)
        b["finish"] = Gtk.Button(label="")
        b["finish"].get_style_context().add_class("revo_preset")
        b["finish"].get_style_context().add_class("revo_compact")
        b["stepper"].attach(b["finish"], 5, 0, 3, 1)
        b["stepper"].set_no_show_all(True)
        box.add(b["stepper"])
        self.revo_bw = b
        self._belt_pending = None
        self._belt_send = None
        return box

    def _revo_belt_fb(self):
        return self._printer.get_stat("gcode_macro FLAT_BELT") or {}

    def _revo_belt_step(self, widget, key):
        from ks_includes import revo_belt_logic as bl
        fb = self._revo_belt_fb()
        cur = self._belt_pending if self._belt_pending is not None else int(fb.get("target", 0))
        if key == "inf":
            new = 0
        else:
            new = bl.step_target(fb, cur, -1 if key == "minus" else 1)
        self._belt_pending = new
        self.revo_bw["value"].set_label(bl.target_text(fb, new))
        if self._belt_send:
            GLib.source_remove(self._belt_send)
        self._belt_send = GLib.timeout_add(1500, self._revo_belt_send)

    def _revo_belt_send(self):
        self._belt_send = None
        if self._belt_pending is not None:
            self._screen._ws.api.gcode_script(f"FLAT_BELT_SET_TARGET TARGET={self._belt_pending}")
        GLib.timeout_add(2000, self._revo_belt_clear_pending)
        return False

    def _revo_belt_clear_pending(self):
        if self._belt_send is None:
            self._belt_pending = None
        return False

    def _revo_belt_view(self):
        from ks_includes import revo_belt_logic as bl
        if self.state not in ("printing", "paused"):
            return None
        duration = float(self._printer.get_stat("print_stats", "print_duration") or 0)
        fb = self._revo_belt_fb()
        units = int(fb.get("file_units", 0) or 0)
        g = float(self.file_metadata.get("filament_weight_total") or 0)
        return bl.view(fb, duration, self.file_metadata.get("estimated_time", 0),
                       spool=getattr(self, "_revo_spool", None), unit_g=g / units if g and units else None)

    def _revo_belt_update(self):
        from ks_includes import revo_belt_logic as bl
        v = self._revo_belt_view()
        if v is None:
            if self.revo_belt_win.get_visible():
                self.revo_belt_win.set_no_show_all(True)
                self.revo_belt_win.hide()
                if self.state not in ("complete", "cancelled", "error"):
                    self.revo_live_win.set_no_show_all(False)
                    self.revo_live_win.show_all()
            return
        b = self.revo_bw
        b["mode"].set_label(v["mode"])
        b["counter"].set_label(v["counter"])
        b["counter_unit"].set_label(v["counter_unit"] + (" · LAST" if v["finishing"] else ""))
        b["bar_unit"].set_fraction(v["bar_unit"])
        for (t, val), (title, value) in zip(b["stat"], v["stats"]):
            t.set_label(title)
            val.set_label(value)
        b["target_title"].set_label(v["target_title"])
        b["spool"].set_label(("⚠ " if v.get("spool_warn") else "") + v.get("spool_line", ""))
        ctx = b["spool"].get_style_context()
        (ctx.add_class if v.get("spool_warn") else ctx.remove_class)("revo_warn")
        b["spool"].set_visible(bool(v.get("spool_line")))
        if self._belt_pending is None:
            b["value"].set_label(v["target"])
        texts = self._flat_belt_texts()
        b["finish"].set_label(texts["finish"].upper().replace(" AFTER ", " AFTER\n", 1))
        b["finish"].get_child().set_justify(Gtk.Justification.CENTER)
        b["finish"].set_sensitive(not v["finishing"])
        if not self.revo_belt_win.get_visible():
            self.revo_belt_win.set_no_show_all(False)   # show_all() skips a widget that has no_show_all set
            self.revo_belt_win.show_all()
            # the 480×800 screen has no room for both: the belt window takes the place of the live view
            self.revo_live_win.set_no_show_all(True)
            self.revo_live_win.hide()
        for w in (b["bar_unit"], b["stats"], b["counter"], b["counter_unit"]):
            w.set_visible(bool(v["counter"]))
        if v["loop"] and self.state == "printing":
            b["stepper"].set_no_show_all(False)
            b["stepper"].show_all()
        else:
            b["stepper"].set_no_show_all(True)
            b["stepper"].hide()

    def _revo_sz_load(self):
        from ks_includes import revo_agent_client as agent
        from ks_includes import revo_filament_logic as fl
        code, st = agent.call("/status", timeout=2)
        if code == 200 and st.get("szpula"):
            left = st["szpula"].get("zostalo_g")
            self._revo_spool = (left, st["szpula"].get("pelna_g"))
            GLib.idle_add(self.revo_sz.set_label, "?" if left is None else f"{left:.0f} g")

    def _revo_cam_check(self):
        from ks_includes.widgets import revo_cam
        if revo_cam.available():
            GLib.idle_add(self._revo_cam_add)

    def _revo_cam_add(self):
        from ks_includes.widgets.revo_cam import Cam
        w = int(self._screen.width * 0.9)
        self.revo_cam = Cam(w, int(w * 9 / 16), on_click=self._revo_cam_full)
        self.revo_view.add_named(self.revo_cam, "kamera")
        self.revo_cam.show_all()
        self.revo_view_btn.show()
        self._revo_view_toggle("kamera")   # z kamerą widać od razu, co się dzieje
        return False

    def _revo_view_toggle(self, name=None):
        cur = self.revo_view.get_visible_child_name()
        name = name or ("model" if cur == "kamera" else "kamera")
        self.revo_view.set_visible_child_name(name)
        self.revo_view_btn.set_label("MODEL" if name == "kamera" else "CAMERA")

    def _revo_cam_full(self):
        from ks_includes.widgets.revo_cam import Cam
        w, h = int(self._screen.width * 0.95), int(self._screen.height * 0.7)
        cam = Cam(w, h, every_ms=1000)
        buttons = [{"name": "Zamknij", "response": Gtk.ResponseType.CANCEL}]

        def close(dialog, r):
            cam.stop()
            self._gtk.remove_dialog(dialog)
        self._gtk.Dialog("Camera", buttons, cam, close)

    def _revo_tick(self):
        if self.revo is None:
            return False
        if not self.content.get_parent():
            return True
        from ks_includes import revo_home_logic as lg
        self._revo_n += 1
        if self._revo_n % 15 == 1:   # szpula: ile filamentu zostało
            threading.Thread(target=self._revo_sz_load, daemon=True).start()
        if self._revo_n % 5 == 1:   # seria wydruków: ile sztuk zostało w kolejce
            self._screen._ws.send_method("server.job_queue.status", {}, self._revo_queue)
        self._revo_belt_update()
        for dev, tile in self.revo_tiles.items():
            if dev == "chamber":
                dev = lg.cfg(self._printer, "chamber", "temperature_sensor chamber")
            st = self._printer.get_stat(dev) or {}
            t, tg = st.get("temperature"), st.get("target")
            tile.set(float(t) if isinstance(t, (int, float)) else None, float(tg) if isinstance(tg, (int, float)) else None)
        return True

    def create_status_grid(self, widget=None):
        buttons = {
            "speed": self._gtk.Button("speed+", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
            "z": self._gtk.Button("home-z", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
            "extrusion": self._gtk.Button("extrude", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
            "fan": self._gtk.Button("fan", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
            "elapsed": self._gtk.Button("clock", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
            "left": self._gtk.Button("hourglass", "-", None, self.bts, Gtk.PositionType.LEFT, 1),
        }
        for button in buttons:
            buttons[button].set_halign(Gtk.Align.START)
        buttons["fan"].connect("clicked", self.menu_item_clicked, {"panel": "fan"})
        self.buttons.update(buttons)

        self.buttons["extruder"] = {}
        for i, extruder in enumerate(self._printer.get_tools()):
            self.labels[extruder] = Gtk.Label(label="-")
            self.buttons["extruder"][extruder] = self._gtk.Button(
                f"extruder-{i}", "", None, self.bts, Gtk.PositionType.LEFT, 1
            )
            self.buttons["extruder"][extruder].set_label(self.labels[extruder].get_text())
            self.buttons["extruder"][extruder].connect(
                "clicked", self.menu_item_clicked, {"panel": "temperature", "extra": extruder}
            )
            self.buttons["extruder"][extruder].set_halign(Gtk.Align.START)

        self.labels["temp_grid"] = Gtk.Grid(column_homogeneous=True)
        nlimit = 2 if self._screen.width <= 500 else 3
        n = 0
        if nlimit > 2 and len(self._printer.get_tools()) == 2:
            self.idex = True
            for extruder in self.buttons["extruder"]:
                self.labels["temp_grid"].attach(self.buttons["extruder"][extruder], n, 0, 1, 1)
                n += 1
        else:
            self.current_extruder = self._printer.get_stat("toolhead", "extruder")
            if self.current_extruder:
                self.labels["temp_grid"].attach(
                    self.buttons["extruder"][self.current_extruder], n, 0, 1, 1
                )
                n += 1
        self.buttons["heater"] = {}
        for dev in self._printer.get_heaters():
            if n >= nlimit:
                break
            if dev == "heater_bed":
                self.buttons["heater"][dev] = self._gtk.Button(
                    "bed", "", None, self.bts, Gtk.PositionType.LEFT, 1
                )
            else:
                self.buttons["heater"][dev] = self._gtk.Button(
                    "heater", "", None, self.bts, Gtk.PositionType.LEFT, 1
                )
            self.labels[dev] = Gtk.Label(label="-")

            self.buttons["heater"][dev].set_label(self.labels[dev].get_text())
            self.buttons["heater"][dev].connect(
                "clicked", self.menu_item_clicked, {"panel": "temperature", "extra": dev}
            )
            self.buttons["heater"][dev].set_halign(Gtk.Align.START)
            self.labels["temp_grid"].attach(self.buttons["heater"][dev], n, 0, 1, 1)
            n += 1
        extra_item = not self._show_heater_power
        if self.ks_printer_cfg is not None:
            titlebar_items = self.ks_printer_cfg.get("titlebar_items", "")
            if titlebar_items is not None:
                titlebar_items = [str(i.strip()) for i in titlebar_items.split(",")]
                logging.info(f"Titlebar items: {titlebar_items}")
                for device in self._printer.get_temp_sensors():
                    name = " ".join(device.split(" ")[1:])
                    for item in titlebar_items:
                        if name == item:
                            if extra_item:
                                extra_item = False
                                nlimit += 1
                            if n >= nlimit:
                                break
                            self.buttons["heater"][device] = self._gtk.Button(
                                "heat-up", "", None, self.bts, Gtk.PositionType.LEFT, 1
                            )
                            self.labels[device] = Gtk.Label(label="-")
                            self.buttons["heater"][device].set_label(self.labels[device].get_text())
                            self.buttons["heater"][device].connect(
                                "clicked", self.menu_item_clicked, {"panel": "temperature"}
                            )
                            self.buttons["heater"][device].set_halign(Gtk.Align.START)
                            self.labels["temp_grid"].attach(
                                self.buttons["heater"][device], n, 0, 1, 1
                            )
                            n += 1
                            break

        szfe = Gtk.Grid(column_homogeneous=True)
        szfe.attach(self.buttons["speed"], 0, 0, 3, 1)
        szfe.attach(self.buttons["z"], 2, 0, 2, 1)
        if self._printer.get_tools():
            szfe.attach(self.buttons["extrusion"], 0, 1, 3, 1)
        if self._printer.get_fans():
            szfe.attach(self.buttons["fan"], 2, 1, 2, 1)

        info = Gtk.Grid(row_homogeneous=True)
        info.get_style_context().add_class("printing-info")
        info.attach(self.labels["temp_grid"], 0, 0, 1, 1)
        info.attach(szfe, 0, 1, 1, 2)
        info.attach(self.buttons["elapsed"], 0, 3, 1, 1)
        info.attach(self.buttons["left"], 0, 4, 1, 1)
        self.status_grid = info

    def create_extrusion_grid(self, widget=None):
        goback = self._gtk.Button("back", None, "color1", self.bts, Gtk.PositionType.TOP, False)
        goback.connect("clicked", self.switch_info, self.status_grid)
        goback.set_hexpand(False)
        goback.get_style_context().add_class("printing-info")

        info = Gtk.Grid(hexpand=True, vexpand=True, halign=Gtk.Align.START)
        info.get_style_context().add_class("printing-info-secondary")
        info.attach(goback, 0, 0, 1, 6)
        info.attach(self.labels["flow"], 1, 0, 1, 1)
        info.attach(self.labels["extrude_factor"], 2, 0, 1, 1)
        info.attach(self.labels["flowrate_lbl"], 1, 1, 1, 1)
        info.attach(self.labels["flowrate"], 2, 1, 1, 1)
        info.attach(self.labels["pa_lbl"], 1, 2, 1, 1)
        info.attach(self.labels["advance"], 2, 2, 1, 1)
        info.attach(self.labels["fila_used_lbl"], 1, 3, 1, 1)
        info.attach(self.labels["filament_used"], 2, 3, 1, 1)
        info.attach(self.labels["fila_total_lbl"], 1, 4, 1, 1)
        info.attach(self.labels["filament_total"], 2, 4, 1, 1)
        self.extrusion_grid = info
        self.buttons["extrusion"].connect("clicked", self.switch_info, self.extrusion_grid)

    def create_move_grid(self, widget=None):
        goback = self._gtk.Button("back", None, "color2", self.bts, Gtk.PositionType.TOP, False)
        goback.connect("clicked", self.switch_info, self.status_grid)
        goback.set_hexpand(False)
        goback.get_style_context().add_class("printing-info")

        pos_box = Gtk.Box(spacing=5)
        pos_box.add(self.labels["pos_x"])
        pos_box.add(self.labels["pos_y"])
        pos_box.add(self.labels["pos_z"])

        info = Gtk.Grid(hexpand=True, vexpand=True, halign=Gtk.Align.START)
        info.get_style_context().add_class("printing-info-secondary")
        info.attach(goback, 0, 0, 1, 6)
        info.attach(self.labels["speed_lbl"], 1, 0, 1, 1)
        info.attach(self.labels["req_speed"], 2, 0, 1, 1)
        info.attach(self.labels["accel_lbl"], 1, 1, 1, 1)
        info.attach(self.labels["max_accel"], 2, 1, 1, 1)
        info.attach(pos_box, 1, 2, 2, 1)
        info.attach(self.labels["zoffset_lbl"], 1, 3, 1, 1)
        info.attach(self.labels["zoffset"], 2, 3, 1, 1)
        info.attach(self.labels["height_lbl"], 1, 4, 1, 1)
        info.attach(self.labels["height"], 2, 4, 1, 1)
        info.attach(self.labels["layer_lbl"], 1, 5, 1, 1)
        info.attach(self.labels["layer"], 2, 5, 1, 1)
        self.move_grid = info
        self.buttons["z"].connect("clicked", self.switch_info, self.move_grid)
        self.buttons["speed"].connect("clicked", self.switch_info, self.move_grid)

    def create_time_grid(self, widget=None):
        goback = self._gtk.Button("back", None, "color3", self.bts, Gtk.PositionType.TOP, False)
        goback.connect("clicked", self.switch_info, self.status_grid)
        goback.set_hexpand(False)

        info = Gtk.Grid()
        info.get_style_context().add_class("printing-info-secondary")
        info.attach(goback, 0, 0, 1, 6)
        info.attach(self.labels["elapsed"], 1, 0, 1, 1)
        info.attach(self.labels["duration"], 2, 0, 1, 1)
        info.attach(self.labels["left"], 1, 1, 1, 1)
        info.attach(self.labels["time_left"], 2, 1, 1, 1)
        info.attach(self.labels["total"], 1, 2, 1, 1)
        info.attach(self.labels["est_time"], 2, 2, 1, 1)
        info.attach(self.labels["slicer"], 1, 3, 1, 1)
        info.attach(self.labels["slicer_time"], 2, 3, 1, 1)
        info.attach(self.labels["file_tlbl"], 1, 4, 1, 1)
        info.attach(self.labels["file_time"], 2, 4, 1, 1)
        info.attach(self.labels["fila_tlbl"], 1, 5, 1, 1)
        info.attach(self.labels["filament_time"], 2, 5, 1, 1)
        self.time_grid = info
        self.buttons["elapsed"].connect("clicked", self.switch_info, self.time_grid)
        self.buttons["left"].connect("clicked", self.switch_info, self.time_grid)

    def switch_info(self, widget=None, info=None):
        if not info:
            logging.debug("No info to attach")
            return
        if self._screen.vertical_mode:
            self.labels["info_grid"].remove_row(1)
            self.labels["info_grid"].attach(info, 0, 1, 1, 1)
        else:
            self.labels["info_grid"].remove_column(1)
            self.labels["info_grid"].attach(info, 1, 0, 1, 1)
        self.labels["info_grid"].show_all()

    def on_draw(self, da, ctx):
        w = da.get_allocated_width()
        h = da.get_allocated_height()
        r = min(w, h) * 0.42

        ctx.set_source_rgb(0.137, 0.149, 0.169)  # Revo: #23262B
        ctx.set_line_width(self._gtk.font_size * 0.75)
        ctx.translate(w / 2, h / 2)
        ctx.arc(0, 0, r, 0, 2 * pi)
        ctx.stroke()
        ctx.set_source_rgb(0.949, 0.953, 0.961)  # Revo: #F2F3F5 (biały w druku)
        ctx.arc(0, 0, r, 3 / 2 * pi, 3 / 2 * pi + (self.progress * 2 * pi))
        ctx.stroke()

    def activate(self):
        if self.flow_timeout is None:
            self.flow_timeout = GLib.timeout_add_seconds(2, self.update_flow)
        if self.animation_timeout is None:
            self.animation_timeout = GLib.timeout_add(500, self.animate_label)
        self.show_buttons_for_state()

    def deactivate(self):
        if self.flow_timeout is not None:
            GLib.source_remove(self.flow_timeout)
            self.flow_timeout = None
        if self.animation_timeout is not None:
            GLib.source_remove(self.animation_timeout)
            self.animation_timeout = None
        if self.state_timeout is not None:
            GLib.source_remove(self.state_timeout)
            self.state_timeout = None

    def create_buttons(self):
        self.buttons = {
            "cancel": self._gtk.Button("stop", _("Cancel"), "color2"),
            "control": self._gtk.Button("settings", _("Settings"), "color3"),
            "fine_tune": self._gtk.Button("fine-tune", _("Fine Tuning"), "color4"),
            "menu": self._gtk.Button("complete", _("Main Menu"), "color4"),
            "pause": self._gtk.Button("pause", _("Pause"), "color1"),
            "restart": self._gtk.Button("refresh", _("Restart"), "color3"),
            "resume": self._gtk.Button("resume", _("Resume"), "color1"),
            # Revo: endless flat belt print – stop after the segment being printed
            "finish": self._gtk.Button("complete", _("Finish after segment"), "color3"),
            "save_offset_probe": self._gtk.Button("home-z", _("Save Z") + "\n" + "Probe", "color1"),
            "save_offset_endstop": self._gtk.Button(
                "home-z", _("Save Z") + "\n" + "Endstop", "color2"
            ),
        }
        self.buttons["cancel"].connect("clicked", self.cancel)
        self.buttons["finish"].connect("clicked", self.finish_after_segment)
        self.buttons["control"].connect("clicked", self._screen._go_to_submenu, "")
        self.buttons["fine_tune"].connect("clicked", self.menu_item_clicked, {"panel": "fine_tune"})
        self.buttons["menu"].connect("clicked", self.close_panel)
        self.buttons["pause"].connect("clicked", self.pause)
        self.buttons["restart"].connect("clicked", self.restart)
        self.buttons["resume"].connect("clicked", self.resume)
        self.buttons["save_offset_probe"].connect("clicked", self.save_offset, "probe")
        self.buttons["save_offset_endstop"].connect("clicked", self.save_offset, "endstop")

    def save_offset(self, widget, device):
        sign = "+" if self.zoffset > 0 else "-"
        label = Gtk.Label(hexpand=True, vexpand=True, wrap=True)
        label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        saved_z_offset = None
        msg = f"Apply {sign}{abs(self.zoffset)} offset to {device}?"
        if device == "probe":
            msg = _("Apply {sign}{offset:.3f} offset to Probe?").format(
                sign=sign, offset=abs(self.zoffset)
            )
            if probe := self._printer.get_probe():
                saved_z_offset = probe["z_offset"]
        elif device == "endstop":
            msg = _("Apply {sign}{offset:.3f} offset to Endstop?").format(
                sign=sign, offset=abs(self.zoffset)
            )
            if "stepper_z" in self._printer.get_config_section_list():
                saved_z_offset = self._printer.get_config_section("stepper_z")["position_endstop"]
            elif "stepper_a" in self._printer.get_config_section_list():
                saved_z_offset = self._printer.get_config_section("stepper_a")["position_endstop"]
        if saved_z_offset:
            msg += "\n\n" + _("Saved offset: %s") % saved_z_offset
        label.set_label(msg)
        buttons = [
            {"name": _("Apply"), "response": Gtk.ResponseType.APPLY, "style": "dialog-default"},
            {"name": _("Cancel"), "response": Gtk.ResponseType.CANCEL, "style": "dialog-error"},
        ]
        self._gtk.Dialog(_("Save Z"), buttons, label, self.save_confirm, device)

    def save_confirm(self, dialog, response_id, device):
        self._gtk.remove_dialog(dialog)
        if response_id == Gtk.ResponseType.APPLY:
            if device == "probe":
                self._screen._ws.api.gcode_script("Z_OFFSET_APPLY_PROBE")
            if device == "endstop":
                self._screen._ws.api.gcode_script("Z_OFFSET_APPLY_ENDSTOP")
            self._screen._ws.api.gcode_script("SAVE_CONFIG")

    def restart(self, widget):
        buttons = [
            {
                "name": _("Restart Print"),
                "response": Gtk.ResponseType.OK,
                "style": "dialog-default",
            },
            {"name": _("Go Back"), "response": Gtk.ResponseType.CANCEL, "style": "dialog-info"},
        ]
        label = Gtk.Label(hexpand=True, vexpand=True, wrap=True)
        label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_markup(_("Are you sure you wish to restart this print?"))
        self._gtk.Dialog(_("Restart"), buttons, label, self.restart_confirm)

    def restart_print(self):
        if self.filename:
            self.disable_button("restart")
            if self.state == "error":
                self._screen._ws.api.gcode_script("SDCARD_RESET_FILE")
            self._screen._ws.api.print_start(self.filename)
            logging.info(f"Starting print: {self.filename}")
            self.new_print()
        else:
            logging.info(f"Could not restart {self.filename}")

    def restart_confirm(self, dialog, response_id):
        self._gtk.remove_dialog(dialog)
        if response_id == Gtk.ResponseType.OK:
            self.restart_print()

    def resume(self, widget):
        self._screen._send_action(widget, "printer.print.resume", {})
        self._screen.show_all()

    def pause(self, widget):
        self.disable_button("pause", "resume")
        self._screen._send_action(widget, "printer.print.pause", {})
        self._screen.show_all()

    def _flat_belt_endless(self):
        sections = self._printer.get_config_section_list()
        return "sdcard_loop" in sections and "gcode_macro FLAT_BELT_FINISH" in sections

    def _flat_belt_finishable(self):
        # Finish after the current unit: a print that repeats it in a loop (FLAT_BELT_INFO LOOP=1), or an older
        # Endless file
        fb = self._printer.get_stat("gcode_macro FLAT_BELT") or {}
        return self._flat_belt_endless() and (bool(fb.get("loop")) or (not fb.get("mode") and bool(fb.get("endless"))))

    def _flat_belt_unit(self):
        # What the belt counter counts (FLAT_BELT_INFO UNIT from [r]evo Slicer): segment, plate or piece
        return self._printer.get_stat("gcode_macro FLAT_BELT", "unit") or "segment"

    def _flat_belt_texts(self):
        if self._flat_belt_unit() == "plate":
            return {"name": _("Plate"), "finish": _("Finish after plate"), "last": _("last plate"),
                    "explain": _("The print stops after the plate being printed now.")}
        if self._flat_belt_unit() == "piece":
            return {"name": _("Piece"), "finish": _("Finish after piece"), "last": _("last piece"),
                    "explain": _("The print stops after the piece being printed now.")}
        return {"name": _("Segment"), "finish": _("Finish after segment"), "last": _("last segment"),
                "explain": _("The print stops after the segment being printed now, with a complete segment on the belt.")}

    def finish_after_segment(self, widget):
        texts = self._flat_belt_texts()
        buttons = [
            {"name": texts["finish"], "response": Gtk.ResponseType.OK, "style": "dialog-primary"},
            {"name": _("Keep printing"), "response": Gtk.ResponseType.CANCEL, "style": "dialog-error"},
        ]
        label = Gtk.Label(hexpand=True, vexpand=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        label.set_markup(texts["explain"])
        self._gtk.Dialog(texts["finish"], buttons, label, self.finish_confirm)

    def finish_confirm(self, dialog, response_id):
        self._gtk.remove_dialog(dialog)
        if response_id == Gtk.ResponseType.OK:
            self._screen._ws.api.gcode_script("FLAT_BELT_FINISH")
            self.disable_button("finish")

    def cancel(self, widget):
        buttons = [
            {"name": _("Cancel Print"), "response": Gtk.ResponseType.OK, "style": "dialog-error"},
            {"name": _("Go Back"), "response": Gtk.ResponseType.CANCEL, "style": "dialog-info"},
        ]
        if len(self._printer.get_stat("exclude_object", "objects")) > 1:
            buttons.insert(0, {"name": _("Exclude Object"), "response": Gtk.ResponseType.APPLY})
        label = Gtk.Label(hexpand=True, vexpand=True, wrap=True)
        label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_markup(_("Are you sure you wish to cancel this print?"))
        self._gtk.Dialog(_("Cancel"), buttons, label, self.cancel_confirm)

    def cancel_confirm(self, dialog, response_id):
        self._gtk.remove_dialog(dialog)
        if response_id == Gtk.ResponseType.APPLY:
            self.menu_item_clicked(None, {"panel": "exclude"})
            return
        if response_id == Gtk.ResponseType.CANCEL:
            self.enable_button("pause", "cancel")
            return
        logging.debug("Canceling print")
        self.set_state("cancelling")
        self.disable_button("pause", "resume", "cancel")
        self._screen._ws.api.print_cancel()

    def close_panel(self, widget=None):
        if self.can_close:
            logging.debug("Closing job_status panel")
            self._screen.state_ready(wait=False)

    def enable_button(self, *args):
        for arg in args:
            self.buttons[arg].set_sensitive(True)

    def disable_button(self, *args):
        for arg in args:
            self.buttons[arg].set_sensitive(False)

    def new_print(self):
        self._screen.screensaver.close()
        if "virtual_sdcard" in self._printer.data:
            logging.info("resetting progress")
            self._printer.data["virtual_sdcard"]["progress"] = 0
        self.update_progress(0.0)
        self.set_state("printing")

    def process_update(self, action, data):
        if action == "notify_gcode_response":
            if "action:cancel" in data:
                self.set_state("cancelled")
            elif "action:paused" in data:
                self.set_state("paused")
            elif "action:resumed" in data:
                self.set_state("printing")
            return
        elif action == "notify_metadata_update" and data["filename"] == self.filename:
            self._gtk.clear_file_image_cache()
            self.get_file_metadata(response=True)
        elif action != "notify_status_update":
            return

        for x in self._printer.get_temp_devices():
            if x in data:
                self.update_temp(
                    x,
                    self._printer.get_stat(x, "temperature"),
                    self._printer.get_stat(x, "target"),
                    self._printer.get_stat(x, "power"),
                    digits=0,
                )
                if x in self.buttons["extruder"]:
                    self.buttons["extruder"][x].set_label(self.labels[x].get_text())
                elif x in self.buttons["heater"]:
                    self.buttons["heater"][x].set_label(self.labels[x].get_text())

        if "gcode_macro FLAT_BELT" in data:
            belt = self._printer.get_stat("gcode_macro FLAT_BELT") or {}
            texts = self._flat_belt_texts()
            if belt.get("mode"):
                target = int(belt.get("target", 0))
                done = int(belt.get("done", 0))
                cur = done if 0 < target <= done else done + 1   # after the last one: "Plate 2 / 2", not 3 / 2
                text = texts["name"] + f" {cur}" + (f" / {target}" if target > 0 else "")
            else:
                text = texts["name"] + f" {int(belt.get('segments', 0)) + 1}"
                if int(belt.get("total", 0)) > 0 and not belt.get("endless"):
                    text += f" / {int(belt['total'])}"
            if belt.get("finishing"):
                text += " · " + texts["last"]
            self.labels["lcdmessage"].set_label(text)
            self.labels["lcdmessage"].show()

        if "display_status" in data and "message" in data["display_status"]:
            msg = data["display_status"]["message"]
            if msg:
                self.labels["lcdmessage"].set_label(f"{msg}")
                self.labels["lcdmessage"].show()
            else:
                self.labels["lcdmessage"].hide()
            if getattr(self, "revo_stage", None) is not None:
                stage = bool(msg) and str(msg).lower().startswith(("clearing", "heating", "homing", "measuring"))
                self.revo_stage.set_label(f"▸ {str(msg).upper()}" if stage else "")
                self.revo_stage.set_visible(stage)

        if "toolhead" in data:
            if (
                "extruder" in data["toolhead"]
                and data["toolhead"]["extruder"] != self.current_extruder
            ):
                self.current_extruder = data["toolhead"]["extruder"]
                if not self.idex:
                    self.labels["temp_grid"].remove_column(0)
                    self.labels["temp_grid"].insert_column(0)
                    self.labels["temp_grid"].attach(
                        self.buttons["extruder"][self.current_extruder], 0, 0, 1, 1
                    )
                self._screen.show_all()
            if "max_accel" in data["toolhead"]:
                self.labels["max_accel"].set_label(
                    f"{data['toolhead']['max_accel']:.0f} {self.mms2}"
                )
        if "extruder" in data and "pressure_advance" in data["extruder"]:
            self.labels["advance"].set_label(f"{data['extruder']['pressure_advance']:.3f}")

        if "gcode_move" in data:
            if "gcode_position" in data["gcode_move"]:
                self.pos_z = round(float(data["gcode_move"]["gcode_position"][2]), 2)
                self.buttons["z"].set_label(
                    f"Z: {self.pos_z:6.2f}{f'/{self.oheight}' if self.oheight > 0 else ''} "
                    f"{f'{self.mm}' if self._screen.width > 500 else ''}"
                )
            if "extrude_factor" in data["gcode_move"]:
                self.extrusion = round(float(data["gcode_move"]["extrude_factor"]) * 100)
                self.labels["extrude_factor"].set_label(f"{self.extrusion:3}%")
            if "speed_factor" in data["gcode_move"]:
                self.speed = round(float(data["gcode_move"]["speed_factor"]) * 100)
                self.speed_factor = float(data["gcode_move"]["speed_factor"])
                self.labels["speed_factor"].set_label(f"{self.speed:3}%")
            if "speed" in data["gcode_move"]:
                self.req_speed = round(float(data["gcode_move"]["speed"]) / 60 * self.speed_factor)
                mms_unit = (
                    f"{self.mms}"
                    if self.vel < 1000 and self.req_speed < 1000 and self._screen.width > 500
                    else ""
                )
                self.labels["req_speed"].set_label(
                    f"{self.speed}% {self.vel:3.0f}/{self.req_speed:3.0f} {mms_unit}"
                )
                self.buttons["speed"].set_label(self.labels["req_speed"].get_label())
            if "homing_origin" in data["gcode_move"]:
                self.zoffset = float(data["gcode_move"]["homing_origin"][2])
                self.labels["zoffset"].set_label(f"{self.zoffset:.3f} {self.mm}")
        if "motion_report" in data:
            if "live_position" in data["motion_report"]:
                self.labels["pos_x"].set_label(
                    f"X: {data['motion_report']['live_position'][0]:6.2f}"
                )
                self.labels["pos_y"].set_label(
                    f"Y: {data['motion_report']['live_position'][1]:6.2f}"
                )
                self.labels["pos_z"].set_label(
                    f"Z: {data['motion_report']['live_position'][2]:6.2f}"
                )
                pos = data["motion_report"]["live_position"]
                now = time()
                if self.prev_pos is not None:
                    interval = now - self.prev_pos[1]
                    # Calculate Flowrate
                    evelocity = (pos[3] - self.prev_pos[0][3]) / interval
                    self.flowstore.append(self.fila_section * evelocity)
                self.prev_pos = [pos, now]
            if "live_velocity" in data["motion_report"]:
                self.vel = float(data["motion_report"]["live_velocity"])
                if getattr(self, "revo_live", None):
                    self.revo_live["vel"].set_label(f"{self.vel:.0f} {self.mms}")
                mms_unit = (
                    f"{self.mms}"
                    if self.vel < 1000 and self.req_speed < 1000 and self._screen.width > 500
                    else ""
                )
                self.labels["req_speed"].set_label(
                    f"{self.speed}% {self.vel:3.0f}/{self.req_speed:3.0f} {mms_unit}"
                )
                self.buttons["speed"].set_label(self.labels["req_speed"].get_label())
            if "live_extruder_velocity" in data["motion_report"]:
                self.flowstore.append(
                    self.fila_section * float(data["motion_report"]["live_extruder_velocity"])
                )
        fan_label = ""
        for fan in self.fans:
            self.fans[fan]["speed"] = f"{self._printer.get_fan_speed(fan) * 100:3.0f}%"
            fan_label += f" {self.fans[fan]['name']}{self.fans[fan]['speed']}"
        if fan_label:
            self.buttons["fan"].set_label(fan_label[:12])
        if "print_stats" in data:
            if "state" in data["print_stats"]:
                self.set_state(
                    data["print_stats"]["state"],
                    msg=data["print_stats"].get("message", ""),
                )
            if "filename" in data["print_stats"]:
                self.update_filename(data["print_stats"]["filename"])
            if "filament_used" in data["print_stats"]:
                self.labels["filament_used"].set_label(
                    f"{float(data['print_stats']['filament_used']) / 1000:.1f} m"
                )
            if "info" in data["print_stats"]:
                if (
                    "total_layer" in data["print_stats"]["info"]
                    and data["print_stats"]["info"]["total_layer"] is not None
                ):
                    self.labels["total_layers"].set_label(
                        f"{data['print_stats']['info']['total_layer']}"
                    )
                if (
                    "current_layer" in data["print_stats"]["info"]
                    and data["print_stats"]["info"]["current_layer"] is not None
                ):
                    self.labels["layer"].set_label(
                        f"{data['print_stats']['info']['current_layer']} / "
                        f"{self.labels['total_layers'].get_text()}"
                    )
            if "total_duration" in data["print_stats"]:
                from ks_includes import revo_belt_logic as bl   # krótko („9h 46m”): długie druki Belt nie mieszczą się w kolumnie
                self.labels["duration"].set_label(bl.fmt_time(data["print_stats"]["total_duration"]))
            if self.state in ["printing", "paused"]:
                self.update_time_left()

    def update_flow(self):
        if not self.flowstore:
            self.flowstore.append(0)
        self.flowrate = median(self.flowstore)
        self.flowstore = []
        self.labels["flowrate"].set_label(f"{self.flowrate:.1f} {self.mms3}")
        if getattr(self, "revo_live", None):
            self.revo_live["flow"].set_label(f"{self.flowrate:.1f} {self.mms3}")
        self.buttons["extrusion"].set_label(f"{self.extrusion:3}% {self.flowrate:5.1f} {self.mms3}")
        return True

    def _flat_belt_endless_running(self):
        return bool(self._printer.get_stat("gcode_macro FLAT_BELT", "endless"))

    def update_time_left(self):
        fb = self._printer.get_stat("gcode_macro FLAT_BELT") or {}
        if fb.get("loop"):
            # The file repeats one unit in a loop: the progress and time left come from the units done.
            from ks_includes import revo_belt_logic as bl
            v = self._revo_belt_view() or {}
            elapsed_label = f"{self.labels['elapsed'].get_text()}  {self.labels['duration'].get_text()}"
            self.buttons["elapsed"].set_label(elapsed_label)
            spool = v.get("spool_time") is not None
            if getattr(self, "revo_left_title", None) is not None:
                self.revo_left_title.set_label("SPOOL ENDS IN" if spool else "REMAINING")
            if v.get("left") is not None:
                self.labels["time_left"].set_label(bl.fmt_time(v["left"]))
            elif spool:
                self.labels["time_left"].set_label("~" + bl.fmt_time(v["spool_time"]))
            else:
                self.labels["time_left"].set_label("∞")
            self.buttons["left"].set_label(f"{self.labels['left'].get_text()}  {self.labels['time_left'].get_text()}")
            if v.get("left") is None and v.get("spool_left") is not None:
                # no quantity limit: the bar is how much filament is left on the spool, not the file position
                self.update_progress(v["spool_left"])
                self.labels["progress_text"].set_label(f"SPOOL {v['spool_left'] * 100:.0f}%")
            elif v.get("progress") is not None:
                self.update_progress(v["progress"])
            else:
                self.labels["progress_text"].set_label("∞")
                if getattr(self, "revo_bar", None) is not None:
                    self.revo_bar.set_fraction(0.0)   # file position means nothing in a loop
            return
        if self._flat_belt_endless_running() and not fb.get("mode"):
            # Endless: the file loops, so file position, percent and time left mean nothing.
            # The belt length printed and the elapsed time are what counts.
            belt = self._printer.get_stat("gcode_macro FLAT_BELT") or {}
            length = (int(belt.get("segments", 0)) + 1) * float(belt.get("advance", 0)) / 1000
            elapsed_label = f"{self.labels['elapsed'].get_text()}  {self.labels['duration'].get_text()}"
            self.buttons["elapsed"].set_label(elapsed_label)
            self.buttons["left"].set_label(_("Endless") + f"  ~{length:.1f} m")
            self.labels["progress_text"].set_label("∞")
            return
        progress = (
            (
                max(
                    self._printer.get_stat("virtual_sdcard", "file_position")
                    - self.file_metadata["gcode_start_byte"],
                    0,
                )
                / (self.file_metadata["gcode_end_byte"] - self.file_metadata["gcode_start_byte"])
            )
            if "gcode_start_byte" in self.file_metadata
            else self._printer.get_stat("virtual_sdcard", "progress")
        )

        elapsed_label = f"{self.labels['elapsed'].get_text()}  {self.labels['duration'].get_text()}"
        self.buttons["elapsed"].set_label(elapsed_label)
        find_widget(self.buttons["elapsed"], Gtk.Label).set_ellipsize(Pango.EllipsizeMode.END)

        last_time = self.file_metadata["last_time"] if "last_time" in self.file_metadata else 0
        slicer_time = (
            self.file_metadata["estimated_time"] if "estimated_time" in self.file_metadata else 0
        )
        print_duration = float(self._printer.get_stat("print_stats", "print_duration"))
        excluded_ratio = self._excluded_object_ratio()
        if print_duration < 1:  # No-extrusion
            if last_time:
                print_duration = last_time * progress
            elif slicer_time:
                print_duration = slicer_time * progress
            else:
                print_duration = float(self._printer.get_stat("print_stats", "total_duration"))

        fila_used = float(self._printer.get_stat("print_stats", "filament_used"))
        if (
            "filament_total" in self.file_metadata
            and self.file_metadata["filament_total"] >= fila_used > 0
        ):
            filament_time = print_duration / (fila_used / self.file_metadata["filament_total"])
            self.labels["filament_time"].set_label(self.format_time(filament_time))
        else:
            filament_time = 0
        if progress > 0:
            file_time = print_duration / progress
            self.labels["file_time"].set_label(self.format_time(file_time))
        else:
            file_time = 0

        estimated = 0
        timeleft_type = self._config.get_config()["main"].get("print_estimate_method", "auto")
        if timeleft_type == "file":
            estimated = file_time
        elif timeleft_type == "filament":
            estimated = filament_time * (1 - excluded_ratio)
        elif timeleft_type == "slicer":
            estimated = slicer_time * (1 - excluded_ratio)
        else:
            estimated = self.estimate_time(
                progress,
                print_duration,
                file_time,
                filament_time,
                slicer_time,
                last_time,
                excluded_ratio,
            )
        if estimated > 1:
            progress = min(max(print_duration / estimated, 0), 1)
            self.labels["est_time"].set_label(self.format_time(estimated))
            self.labels["time_left"].set_label(self.format_eta(estimated, print_duration))
            remaining_label = (
                f"{self.labels['left'].get_text()}  {self.labels['time_left'].get_text()}"
            )
            self.buttons["left"].set_label(remaining_label)
            find_widget(self.buttons["left"], Gtk.Label).set_ellipsize(Pango.EllipsizeMode.END)
        self.update_progress(progress)

    def estimate_time(
        self,
        progress,
        print_duration,
        file_time,
        filament_time,
        slicer_time,
        last_time,
        excluded_ratio=0.0,
    ):
        estimate_above = 0.3
        slicer_time /= sqrt(self.speed_factor)

        # Excluded objects reduce the actual work, but the slicer estimated time
        # and the filament total still count every object. Scale them down by the
        # fraction of objects excluded so the estimate, progress arc and time left
        # stay consistent with the remaining work.
        slicer_time *= 1 - excluded_ratio
        filament_time *= 1 - excluded_ratio
        last_time *= 1 - excluded_ratio

        if progress <= estimate_above:
            return last_time or slicer_time or filament_time or file_time

        weight_last = 4.0 if print_duration < last_time else 0
        weight_slicer = 1.0 + estimate_above - progress if print_duration < slicer_time else 0
        weight_filament = (
            min(progress - estimate_above, 0.33) if print_duration < filament_time else 0
        )
        weight_file = progress - estimate_above
        total_weight = weight_last + weight_slicer + weight_filament + weight_file
        if total_weight == 0:
            return 0
        return (
            last_time * weight_last
            + slicer_time * weight_slicer
            + filament_time * weight_filament
            + file_time * weight_file
        ) / total_weight

    def _excluded_object_ratio(self):
        objects = self._printer.get_stat("exclude_object", "objects")
        if not objects:
            return 0.0
        excluded_objects = self._printer.get_stat("exclude_object", "excluded_objects")
        return len(excluded_objects) / len(objects)

    def update_progress(self, progress: float):
        self.progress = progress
        self.labels["progress_text"].set_label(f"{trunc(progress * 100)}%")
        self.labels["darea"].queue_draw()
        if getattr(self, "revo", None):
            self.revo_bar.set_fraction(max(0.0, min(1.0, progress)))

    def set_state(self, state, msg=""):
        if state == "printing":
            self._screen.set_panel_title(
                _("Printing") if self._printer.extrudercount > 0 else _("Working")
            )
        elif state == "complete":
            self.update_progress(1)
            self._screen.set_panel_title(_("Complete"))
            self.buttons["left"].set_label("-")
            self._add_timeout(self._config.get_main_config().getint("job_complete_timeout", 0))
        elif state == "error":
            self._screen.set_panel_title(_("Error"))
            self._screen.show_popup_message(msg)
            self._add_timeout(self._config.get_main_config().getint("job_error_timeout", 0))
        elif state == "cancelling":
            self._screen.set_panel_title(_("Cancelling"))
        elif state == "cancelled" or (state == "standby" and self.state == "cancelled"):
            self._screen.set_panel_title(_("Cancelled"))
            self._add_timeout(self._config.get_main_config().getint("job_cancelled_timeout", 0))
        elif state == "paused":
            self._screen.set_panel_title(_("Paused"))
        elif state == "standby":
            self._screen.set_panel_title(_("Standby"))
        if self.state != state:
            logging.debug(f"Changing job_status state from '{self.state}' to '{state}'")
            self.state = state
            if self.thumb_dialog:
                self.close_dialog(self.thumb_dialog)
            self.show_buttons_for_state()

    def _add_timeout(self, timeout):
        self._screen.screensaver.close()
        if self.state_timeout is not None:
            GLib.source_remove(self.state_timeout)
            self.state_timeout = None
        if timeout != 0:
            self.state_timeout = GLib.timeout_add_seconds(timeout, self.close_panel)

    def _revo_queue(self, result, method, params):
        try:
            n = len(result["result"]["queued_jobs"])
        except (KeyError, TypeError):
            n = 0
        self.revo_series.set_label(f"KOLEJKA · czeka jeszcze {n} szt." if n else "")
        self._revo_qn = n
        from ks_includes import revo_home_logic as lg
        done = self.state in ("complete", "cancelled", "error")
        self.revo_next.set_visible(bool(n) and done and not lg.is_belt(self._printer))

    def _revo_next(self):
        # sztywny stół: kolejka czeka po każdym wydruku, aż klient zdejmie wydruk
        ws = self._screen._ws
        ws.send_method("server.job_queue.start")
        GLib.timeout_add_seconds(4, lambda: ws.send_method("server.job_queue.pause") and False)
        self.revo_next.hide()

    def _revo_tada_texts(self):
        """(tryb, ile) dla banera po skończonym druku: Belt – tryb i ile sztuk / stołów / metrów; inny druk – PRINT FINISHED."""
        from ks_includes import revo_belt_logic as bl
        fb = self._revo_belt_fb()
        mode = fb.get("mode") or ""
        if mode not in bl.MODES or mode == "fixed":
            return ("PRINT FINISHED", "")
        done = int(fb.get("done", 0))
        one, many = bl.UNITS.get(fb.get("unit"), bl.UNITS["segment"])
        if mode == "endless":
            count = f"{bl.length_m(fb, done):.2f} M PRINTED" if done else ""
        else:
            count = f"{done} {one if done == 1 else many} DONE" if done else ""
        return (f"{bl.MODES[mode][0]} PRINT FINISHED", count)

    def _revo_state(self):
        if getattr(self, "revo", None) is None:
            return
        done = self.state in ("complete", "cancelled", "error")
        if done:
            names = {"complete": "DRUK ZAKOŃCZONY", "cancelled": "DRUK ANULOWANY", "error": "DRUK PRZERWANY – BŁĄD"}
            self.revo_done_lbl.set_label(names[self.state])
            ps = self._printer.get_stat("print_stats") or {}
            secs = int(ps.get("print_duration") or 0)
            fil = float(ps.get("filament_used") or 0) / 1000
            name = os.path.splitext(os.path.basename(ps.get("filename") or self.filename or ""))[0]
            pct = int(round(float((self._printer.get_stat("virtual_sdcard") or {}).get("progress") or 0) * 100))
            # cancelled / error: the progress window (0 %, time remaining) would suggest the print is still going –
            # the summary says where it stopped instead
            stopped = f" · stopped at {pct} %" if self.state != "complete" else ""
            self.revo_done_info.set_label((f"{name}\n" if name else "") + f"Print time {secs // 3600} h {secs % 3600 // 60:02d} min · filament {fil:.1f} m{stopped}")
            for w in self.revo_done.get_children():
                w.show_all()
            tada = self._revo_tada_texts() if self.state == "complete" else None
            if tada:
                self.revo_tada_mode.set_label(tada[0])
                self.revo_tada_count.set_label(tada[1])
                self.revo_tada_count.set_visible(bool(tada[1]))
                self.revo_done_lbl.hide()
            else:
                self.revo_tada.hide()
            self.revo_done.show()
            self.revo_btns.hide()
            # after the print the summary, EJECT, PRINT AGAIN / HOME SCREEN and the bottom bar need the room:
            # the live view (big preview) gives way, the file name is in the summary
            self.revo_live_win.set_no_show_all(True)
            self.revo_live_win.hide()
            done_ok = self.state == "complete"
            self.revo_prog_win.set_no_show_all(not done_ok)
            self.revo_prog_win.set_visible(done_ok)
        else:
            self.revo_prog_win.set_no_show_all(False)
            self.revo_prog_win.show_all()
            self.revo_done.hide()
            self.revo_btns.show_all()
            if not self.revo_belt_win.get_visible():
                self.revo_live_win.set_no_show_all(False)
                self.revo_live_win.show_all()

    def show_buttons_for_state(self):
        self.buttons["button_grid"].remove_row(0)
        self.buttons["button_grid"].insert_row(0)
        if self.state == "printing":
            self.buttons["button_grid"].attach(self.buttons["pause"], 0, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["cancel"], 1, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["fine_tune"], 2, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["control"], 3, 0, 1, 1)
            if self._flat_belt_finishable() and not getattr(self, "revo", None):
                self.buttons["finish"].set_label(self._flat_belt_texts()["finish"])
                self.buttons["button_grid"].attach(self.buttons["finish"], 4, 0, 1, 1)
                finishing = self._printer.get_stat("gcode_macro FLAT_BELT", "finishing")
                self.buttons["finish"].set_sensitive(not finishing)
            self.enable_button("pause", "cancel")
            self._gtk.Button_busy(self.buttons["cancel"], False)
            self.can_close = False
        elif self.state == "paused":
            self.buttons["button_grid"].attach(self.buttons["resume"], 0, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["cancel"], 1, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["fine_tune"], 2, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["control"], 3, 0, 1, 1)
            self.enable_button("resume", "cancel")
            self._gtk.Button_busy(self.buttons["cancel"], False)
            self.can_close = False
        elif self.state == "cancelling":
            self.buttons["button_grid"].attach(self.buttons["resume"], 0, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["cancel"], 1, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["restart"], 2, 0, 1, 1)
            self.buttons["button_grid"].attach(self.buttons["menu"], 3, 0, 1, 1)
            self._gtk.Button_busy(self.buttons["cancel"], True)
            self.disable_button("resume", "restart", "menu")
            self.can_close = False
        else:
            offset = self._printer.get_stat("gcode_move", "homing_origin")
            self.zoffset = float(offset[2]) if offset else 0
            if self.zoffset != 0:
                if "Z_OFFSET_APPLY_ENDSTOP" in self._printer.available_commands:
                    self.buttons["button_grid"].attach(
                        self.buttons["save_offset_endstop"], 0, 0, 1, 1
                    )
                else:
                    self.buttons["button_grid"].attach(Gtk.Label(), 0, 0, 1, 1)
                if "Z_OFFSET_APPLY_PROBE" in self._printer.available_commands:
                    self.buttons["button_grid"].attach(
                        self.buttons["save_offset_probe"], 1, 0, 1, 1
                    )
                else:
                    self.buttons["button_grid"].attach(Gtk.Label(), 1, 0, 1, 1)
            else:
                self.buttons["button_grid"].attach(Gtk.Label(), 0, 0, 1, 1)
                self.buttons["button_grid"].attach(Gtk.Label(), 1, 0, 1, 1)

            if self.filename:
                self.buttons["button_grid"].attach(self.buttons["restart"], 2, 0, 1, 1)
                self.enable_button("restart")
            else:
                self.disable_button("restart")
            self.buttons["button_grid"].attach(self.buttons["menu"], 3, 0, 1, 1)
            self.enable_button("menu")
            self.can_close = True
        self.content.show_all()
        self._revo_state()

    def show_file_thumbnail(self):
        if self._screen.vertical_mode:
            max_width = self._screen.width * 0.9
            max_height = self._screen.height / 4
            if getattr(self, "revo", None) is not None:
                # Revo: progress, thermal, buttons and the bottom bar must fit on 800 px – a 200 px preview pushed
                # the bottom bar below the screen edge
                max_height = 140
        else:
            max_width = self._screen.width * 0.25
            max_height = self._gtk.content_height * 0.47
        width = min(self.labels["thumbnail"].get_allocated_height(), max_width)
        height = min(self.labels["thumbnail"].get_allocated_height(), max_height)
        if width <= 1 or height <= 1:
            width = max_width
            height = max_height
        self.load_image_async(
            self.filename, width, height, callback=lambda p: self._set_thumbnail(p)
        )

    def _set_thumbnail(self, pixbuf):
        if not self.content.get_parent():
            return
        if image := find_widget(self.labels["thumbnail"], Gtk.Image):
            image.set_from_pixbuf(pixbuf)

    def show_fullscreen_thumbnail(self, widget):
        width = self._screen.width * 0.9
        height = self._screen.height * 0.75
        self.load_image_async(
            self.filename,
            width,
            height,
            callback=lambda p: self._show_fullscreen_dialog(p, width, height),
        )

    def _show_fullscreen_dialog(self, pixbuf, width, height):
        if not self.content.get_parent():
            return
        if pixbuf is None:
            return
        image = Gtk.Image.new_from_pixbuf(pixbuf)
        image.set_vexpand(True)
        self.thumb_dialog = self._gtk.Dialog(self.filename, None, image, self.close_dialog)

    def close_dialog(self, dialog=None, response_id=None):
        self._gtk.remove_dialog(dialog)
        self.thumb_dialog = None

    def update_filename(self, filename):
        if not filename or filename == self.filename:
            return

        self.filename = filename
        logging.debug(f"Updating filename to {filename}")
        self.labels["file"].set_label(os.path.splitext(self.filename)[0])
        self.filename_label = {
            "complete": self.labels["file"].get_label(),
            "current": self.labels["file"].get_label(),
        }
        self.get_file_metadata()

    def animate_label(self):
        if self.labels["file"].get_layout().is_ellipsized():
            self.filename_label["current"] = self.filename_label["current"][1:]
            self.labels["file"].set_label(self.filename_label["current"] + " " * 6)
        else:
            self.filename_label["current"] = self.filename_label["complete"]
            self.labels["file"].set_label(self.filename_label["complete"])
        return True

    def get_file_metadata(self, response=False):
        if self._files.file_metadata_exists(self.filename):
            self._update_file_metadata()
        elif not response:
            logging.debug("Cannot find file metadata. Listening for updated metadata")
            self._files.request_metadata(self.filename)
        else:
            logging.debug("Cannot load file metadata")
        self.show_file_thumbnail()

    def _update_file_metadata(self):
        self.file_metadata = self._files.get_file_info(self.filename)
        logging.info(f"Update Metadata. File: {self.filename} Size: {self.file_metadata['size']}")
        if "estimated_time" in self.file_metadata:
            if self.timeleft_type == "slicer":
                self.labels["est_time"].set_label(
                    self.format_time(self.file_metadata["estimated_time"])
                )
            self.labels["slicer_time"].set_label(
                self.format_time(self.file_metadata["estimated_time"])
            )
        if "object_height" in self.file_metadata:
            self.oheight = float(self.file_metadata["object_height"])
            self.labels["height"].set_label(f"{self.oheight:.2f} {self.mm}")
        if "filament_total" in self.file_metadata:
            self.labels["filament_total"].set_label(
                f"{float(self.file_metadata['filament_total']) / 1000:.1f} m"
            )
        if "job_id" in self.file_metadata and self.file_metadata["job_id"]:
            self._screen._ws.api.get_single_job_history(
                self.file_metadata["job_id"], self.set_last_time
            )

    def set_last_time(self, data, method, params):
        if "error" in data or "result" not in data:
            return
        job = data["result"].get("job")
        if job and job.get("status") == "completed" and job.get("print_duration"):
            self.file_metadata["last_time"] = job["print_duration"]
            if self.state in ["printing", "paused"]:
                self.update_time_left()
