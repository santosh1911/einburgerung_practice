#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Einbürgerungstest - Übungsprogramm / Practice App
=================================================

A self-contained study tool for the 300 general questions of the German
"Leben in Deutschland" / Einbürgerungstest.

It reads its questions from a plain-text data file (default:
"Einbuergerungstest_Fragen_Antworten.txt" placed next to this script) and
WRITES the "marked" and "difficult" flags back into that same file, so your
flags are kept between sessions. The text file is therefore both a readable
study sheet AND the app's save file.

Features
  * Questions stay in the original order (1..300).
  * Next / Previous navigation.
  * Jump +10 / -10 questions with one click.
  * "Antwort prüfen" (Confirm) tells you right or wrong and shows the solution.
  * "Übersetzen" (Translate) toggles the whole question + options DE <-> EN.
  * "Merken" (Mark) and "Schwierig" (Difficult) - two independent flags,
    saved automatically to the text file.
  * Jump-to-number box.

Requirements: Python 3 with tkinter (part of the standard library). No install.
Run:  python3 Einbuergerungstest_App.py
"""

import os
import sys
import re
import random
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

DEFAULT_FILENAME = "Einbuergerungstest_Fragen_Antworten.txt"
LETTERS = ["a", "b", "c", "d"]


# --------------------------------------------------------------------------
# Data model + parser/writer (writer is the exact inverse of the parser, so
# the file round-trips safely).
# --------------------------------------------------------------------------
class Question:
    __slots__ = ("num", "de_q", "en_q", "opts_de", "opts_en",
                 "answer", "marked", "difficult")

    def __init__(self, num):
        self.num = num
        self.de_q = ""
        self.en_q = ""
        self.opts_de = ["", "", "", ""]
        self.opts_en = ["", "", "", ""]
        self.answer = "a"          # letter a-d
        self.marked = False
        self.difficult = False


HEADER_LINES_DEFAULT = [
    'EINBUERGERUNGSTEST / "Leben in Deutschland" - Fragen 1-300 (Stand 07.05.2025)',
    "German original + English translation. Correct answer given in the LOESUNG line.",
    "This file is also the data store for the practice app: it edits the STATUS lines.",
    "STATUS: marked=<yes|no>; difficult=<yes|no>  (do not reorder the fields)",
    "=" * 70,
    "",
]


def _yn(flag):
    return "yes" if flag else "no"


def parse_file(path):
    """Return (list_of_Question, header_lines)."""
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    lines = raw.split("\n")

    header = []
    i = 0
    # everything before the first "=== FRAGE" is header
    while i < len(lines) and not lines[i].startswith("=== FRAGE"):
        header.append(lines[i])
        i += 1

    questions = []
    cur = None

    def kv(line, key):
        # returns value part of "KEY: value" or None
        prefix = key + ": "
        if line.startswith(prefix):
            return line[len(prefix):]
        return None

    while i < len(lines):
        line = lines[i]
        m = re.match(r"=== FRAGE (\d+) ===", line)
        if m:
            cur = Question(int(m.group(1)))
            questions.append(cur)
            i += 1
            continue
        if cur is None:
            i += 1
            continue

        if line.startswith("STATUS:"):
            cur.marked = ("marked=yes" in line)
            cur.difficult = ("difficult=yes" in line)
        else:
            v = kv(line, "FRAGE_DE")
            if v is not None:
                # strip the optional image tag for display cleanliness? keep it.
                cur.de_q = v
            v = kv(line, "FRAGE_EN")
            if v is not None:
                cur.en_q = v
            for idx, L in enumerate(LETTERS):
                v = kv(line, "%s_DE" % L.upper())
                if v is not None:
                    cur.opts_de[idx] = v
                v = kv(line, "%s_EN" % L.upper())
                if v is not None:
                    cur.opts_en[idx] = v
            v = kv(line, "LOESUNG")
            if v is not None and len(v) > 0:
                cur.answer = v[0].strip().lower()
        i += 1

    if not header:
        header = list(HEADER_LINES_DEFAULT)
    return questions, header


def write_file(path, questions, header):
    out = []
    out.extend(header)
    # ensure header ends with a blank separating line
    if out and out[-1] != "":
        out.append("")
    for q in questions:
        ai = LETTERS.index(q.answer) if q.answer in LETTERS else 0
        out.append("=== FRAGE %d ===" % q.num)
        out.append("STATUS: marked=%s; difficult=%s" % (_yn(q.marked), _yn(q.difficult)))
        out.append("FRAGE_DE: " + q.de_q)
        out.append("FRAGE_EN: " + q.en_q)
        for idx, L in enumerate(LETTERS):
            out.append("%s_DE: %s" % (L.upper(), q.opts_de[idx]))
            out.append("%s_EN: %s" % (L.upper(), q.opts_en[idx]))
        out.append("LOESUNG: %s - %s / %s" % (q.answer, q.opts_de[ai], q.opts_en[ai]))
        out.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------
class App:
    def __init__(self, root, path):
        self.root = root
        self.path = path
        self.questions, self.header = parse_file(path)
        self.n = len(self.questions)
        self.idx = 0
        # practice mode: "all" | "marked" | "difficult"
        # self.active is the list of real question indices currently in scope.
        # mode can also be "test" (30 random questions with scoring)
        self.mode = "all"
        self.active = list(range(self.n))
        self.test_size = 30        # number of questions drawn for a test
        # order of the practice deck: "seq" = as in the .txt file, or "random"
        self.order = "seq"
        self.lang = "de"           # "de" or "en"
        self.selected = tk.IntVar(value=-1)   # 0-3, -1 = nothing chosen
        # remember per-question: chosen option and whether it was confirmed
        self.state = {}            # idx -> (chosen_int, confirmed_bool)

        root.title("Einbürgerungstest - Übung")
        root.geometry("960x760")
        root.minsize(820, 680)

        self._build_ui()
        self.show_question()

    # ---- UI construction -------------------------------------------------
    def _build_ui(self):
        pad = 12

        # ---- fonts & widget sizing (edit BASE to scale everything) --------
        BASE = 15          # base UI font size
        self.font_base = ("TkDefaultFont", BASE)
        self.font_bold = ("TkDefaultFont", BASE + 1, "bold")
        self.font_q = ("TkDefaultFont", BASE + 3)       # question text
        self.font_opt = ("TkDefaultFont", BASE + 1)     # answer options

        style = ttk.Style()
        try:
            style.theme_use("clam")   # respects custom padding/fonts reliably
        except tk.TclError:
            pass
        # bigger, roomier buttons
        style.configure("Big.TButton", font=self.font_base, padding=(14, 10))
        style.configure("TLabel", font=self.font_base)
        style.configure("TRadiobutton", font=self.font_opt)
        style.configure("TEntry", padding=4)
        style.configure("TLabelframe.Label", font=self.font_bold)

        top = ttk.Frame(self.root, padding=(pad, pad, pad, 0))
        top.pack(fill="x")

        self.counter_lbl = ttk.Label(top, text="", font=self.font_bold)
        self.counter_lbl.pack(side="left")

        self.flags_lbl = ttk.Label(top, text="", foreground="#8a6d00", font=self.font_base)
        self.flags_lbl.pack(side="right")

        # jump-to box
        jump = ttk.Frame(self.root, padding=(pad, 6, pad, 0))
        jump.pack(fill="x")
        ttk.Label(jump, text="Gehe zu Frage:").pack(side="left")
        self.jump_var = tk.StringVar()
        e = ttk.Entry(jump, width=6, textvariable=self.jump_var, font=self.font_base)
        e.pack(side="left", padx=(6, 6))
        e.bind("<Return>", lambda ev: self.jump_to())
        ttk.Button(jump, text="Los", command=self.jump_to, style="Big.TButton").pack(side="left")
        self.lang_lbl = ttk.Label(jump, text="", foreground="#555", font=self.font_base)
        self.lang_lbl.pack(side="right")

        # practice-mode selector: all / only marked / only difficult
        mode = ttk.Frame(self.root, padding=(pad, 6, pad, 0))
        mode.pack(fill="x")
        ttk.Label(mode, text="Üben:").pack(side="left")
        self.mode_var = tk.StringVar(value="all")
        for val, label in (("all", "Alle Fragen"),
                           ("marked", "★ Nur gemerkte"),
                           ("difficult", "⚠ Nur schwierige")):
            ttk.Radiobutton(mode, text=label, value=val, variable=self.mode_var,
                            command=self.change_mode,
                            style="TRadiobutton").pack(side="left", padx=(10, 0))
        ttk.Button(mode, text="📝 Test starten (30)", command=self.start_test,
                   style="Big.TButton").pack(side="left", padx=(20, 0))
        self.mode_count_lbl = ttk.Label(mode, text="", foreground="#555",
                                        font=self.font_base)
        self.mode_count_lbl.pack(side="right")
        self.order_btn = ttk.Button(mode, text="Reihenfolge: der Reihe nach",
                                    command=self.toggle_order, style="Big.TButton")
        self.order_btn.pack(side="right", padx=(0, 12))

        # test control bar (only shown while a test is running); packed above
        # the question via _show_test_bar().
        self.test_bar = ttk.Frame(self.root, padding=(pad, 6, pad, 0))
        self.test_progress_lbl = ttk.Label(self.test_bar, text="",
                                            font=self.font_bold,
                                            foreground="#0b5cad")
        self.test_progress_lbl.pack(side="left")
        ttk.Button(self.test_bar, text="Test auswerten",
                   command=self.evaluate_test,
                   style="Big.TButton").pack(side="left", padx=(16, 0))
        ttk.Button(self.test_bar, text="Test beenden",
                   command=self.end_test,
                   style="Big.TButton").pack(side="left", padx=8)

        # question text
        qframe = ttk.Frame(self.root, padding=(pad, pad, pad, 0))
        self.qframe = qframe
        qframe.pack(fill="x")
        self.q_text = tk.Text(qframe, height=4, wrap="word", relief="flat",
                              font=self.font_q, background=self.root.cget("bg"),
                              borderwidth=0, highlightthickness=0)
        self.q_text.pack(fill="x")
        self.q_text.configure(state="disabled")

        # options
        self.opt_frame = ttk.LabelFrame(self.root, text="Antworten", padding=pad)
        self.opt_frame.pack(fill="both", expand=True, padx=pad, pady=pad)
        self.opt_buttons = []
        for i in range(4):
            rb = ttk.Radiobutton(self.opt_frame, text="", value=i,
                                 variable=self.selected, command=self._on_pick,
                                 style="TRadiobutton")
            rb.pack(anchor="w", pady=10, fill="x")
            self.opt_buttons.append(rb)

        # result line
        self.result_lbl = ttk.Label(self.root, text="", font=self.font_bold)
        self.result_lbl.pack(fill="x", padx=pad)

        # action buttons row 1
        row1 = ttk.Frame(self.root, padding=(pad, 8, pad, 0))
        row1.pack(fill="x")
        ttk.Button(row1, text="◀ Zurück", command=self.prev_q, style="Big.TButton").pack(side="left")
        ttk.Button(row1, text="-10", command=lambda: self.jump_rel(-10), style="Big.TButton").pack(side="left", padx=6)
        ttk.Button(row1, text="+10", command=lambda: self.jump_rel(10), style="Big.TButton").pack(side="left", padx=6)
        ttk.Button(row1, text="Weiter ▶", command=self.next_q, style="Big.TButton").pack(side="left")

        self.confirm_btn = ttk.Button(row1, text="Antwort prüfen", command=self.confirm, style="Big.TButton")
        self.confirm_btn.pack(side="left", padx=(12, 0))

        # action buttons row 2
        row2 = ttk.Frame(self.root, padding=(pad, 8, pad, pad))
        row2.pack(fill="x")
        self.translate_btn = ttk.Button(row2, text="Übersetzen (EN)", command=self.toggle_lang, style="Big.TButton")
        self.translate_btn.pack(side="left")
        self.mark_btn = ttk.Button(row2, text="Merken", command=self.toggle_mark, style="Big.TButton")
        self.mark_btn.pack(side="left", padx=8)
        self.diff_btn = ttk.Button(row2, text="Schwierig", command=self.toggle_difficult, style="Big.TButton")
        self.diff_btn.pack(side="left")

        ttk.Button(row2, text="Beenden", command=self.on_close, style="Big.TButton").pack(side="right")

        # keyboard shortcuts
        self.root.bind("<Left>", lambda e: self.prev_q())
        self.root.bind("<Right>", lambda e: self.next_q())
        self.root.bind("<Return>", lambda e: self.confirm())
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---- helpers ---------------------------------------------------------
    def cur(self):
        return self.questions[self.idx]

    def _set_qtext(self, txt):
        self.q_text.configure(state="normal")
        self.q_text.delete("1.0", "end")
        self.q_text.insert("1.0", txt)
        self.q_text.configure(state="disabled")

    def show_question(self):
        q = self.cur()
        self._update_counter()

        if self.lang == "de":
            self._set_qtext(q.de_q)
            opts = q.opts_de
            self.lang_lbl.config(text="Sprache: Deutsch")
            self.translate_btn.config(text="Übersetzen (EN)")
        else:
            self._set_qtext(q.en_q)
            opts = q.opts_en
            self.lang_lbl.config(text="Language: English")
            self.translate_btn.config(text="Translate (DE)")

        for i, rb in enumerate(self.opt_buttons):
            rb.config(text="%s)  %s" % (LETTERS[i], opts[i]))

        # restore chosen selection / confirmed state
        chosen, confirmed = self.state.get(self.idx, (-1, False))
        self.selected.set(chosen)
        if confirmed:
            self._render_result(revealing=True)
        else:
            self.result_lbl.config(text="")

        self._update_flag_labels()
        if self.mode == "test":
            self._update_test_progress()

    def _update_flag_labels(self):
        q = self.cur()
        tags = []
        if q.marked:
            tags.append("★ gemerkt")
        if q.difficult:
            tags.append("⚠ schwierig")
        self.flags_lbl.config(text="   ".join(tags))
        self.mark_btn.config(text="Merken ✓" if q.marked else "Merken")
        self.diff_btn.config(text="Schwierig ✓" if q.difficult else "Schwierig")

    def _on_pick(self):
        # store selection (not yet confirmed unless already confirmed before)
        chosen = self.selected.get()
        _, confirmed = self.state.get(self.idx, (-1, False))
        self.state[self.idx] = (chosen, confirmed)

    def _update_counter(self):
        q = self.cur()
        if self.mode == "test":
            self.counter_lbl.config(
                text="Test-Frage %d / %d   (Frage %d)"
                % (self._pos() + 1, len(self.active), q.num))
        elif self.mode == "all":
            self.counter_lbl.config(text="Frage %d / %d" % (q.num, self.n))
        else:
            name = "gemerkt" if self.mode == "marked" else "schwierig"
            self.counter_lbl.config(
                text="Frage %d   (%d / %d %s)"
                % (q.num, self._pos() + 1, len(self.active), name))
        m = sum(1 for x in self.questions if x.marked)
        d = sum(1 for x in self.questions if x.difficult)
        self.mode_count_lbl.config(
            text="★ %d gemerkt    ⚠ %d schwierig" % (m, d))

    # ---- practice mode / filtering --------------------------------------
    def _compute_active(self, mode):
        if mode == "marked":
            idxs = [k for k, q in enumerate(self.questions) if q.marked]
        elif mode == "difficult":
            idxs = [k for k, q in enumerate(self.questions) if q.difficult]
        else:
            idxs = list(range(self.n))
        if self.order == "random":
            idxs = idxs[:]          # don't mutate anything shared
            random.shuffle(idxs)
        return idxs

    def toggle_order(self):
        if self.mode == "test":
            messagebox.showinfo(
                "Nicht im Test",
                "Die Reihenfolge betrifft nur den Übungsmodus, "
                "nicht den Test.")
            return
        self.order = "random" if self.order == "seq" else "seq"
        self._update_order_btn()
        cur_idx = self.idx
        self.active = self._compute_active(self.mode)
        # keep the current question if it's still in the deck
        if cur_idx in self.active:
            self.idx = cur_idx
        elif self.active:
            self.idx = self.active[0]
        self.show_question()

    def _update_order_btn(self):
        if self.order == "random":
            self.order_btn.config(text="Reihenfolge: zufällig 🔀")
        else:
            self.order_btn.config(text="Reihenfolge: der Reihe nach")

    def change_mode(self):
        new_mode = self.mode_var.get()
        if new_mode == self.mode or new_mode == "":
            return
        if self.mode == "test":
            if not messagebox.askyesno(
                    "Test beenden",
                    "Es läuft ein Test. Zum Wechseln wird der Test beendet. "
                    "Fortfahren?"):
                self.mode_var.set("")   # keep radios cleared, stay in test
                return
            self._hide_test_bar()
        new_active = self._compute_active(new_mode)
        if not new_active:
            label = "gemerkten" if new_mode == "marked" else "schwierigen"
            messagebox.showinfo(
                "Keine Fragen",
                "Es gibt zurzeit keine %s Fragen zum Üben." % label)
            self.mode_var.set(self.mode)   # revert the selector
            return
        self.mode = new_mode
        self.active = new_active
        # stay on the current question if it belongs to the new set, else start
        # at the beginning of the filtered deck.
        if self.idx not in self.active:
            self.idx = self.active[0]
        self.show_question()

    # ---- test mode -------------------------------------------------------
    def start_test(self):
        if self.mode == "test":
            if not messagebox.askyesno(
                    "Neuer Test",
                    "Es läuft bereits ein Test. Einen neuen Test starten?"):
                return
        if self.n < self.test_size:
            messagebox.showinfo(
                "Zu wenige Fragen",
                "Es sind nur %d Fragen vorhanden." % self.n)
            return
        picks = random.sample(range(self.n), self.test_size)
        # fresh scoring: forget any previously stored answers for these
        for k in picks:
            self.state.pop(k, None)
        self.mode = "test"
        self.active = picks
        self.mode_var.set("")          # clear the practice-mode radios
        self.idx = self.active[0]
        self.selected.set(-1)
        self._show_test_bar()
        self.show_question()

    def _test_score(self):
        """Return (correct, answered, total) for the current test deck."""
        total = len(self.active)
        answered = 0
        correct = 0
        for k in self.active:
            chosen, confirmed = self.state.get(k, (-1, False))
            if confirmed and chosen >= 0:
                answered += 1
                if chosen == LETTERS.index(self.questions[k].answer):
                    correct += 1
        return correct, answered, total

    def evaluate_test(self):
        correct, answered, total = self._test_score()
        pct = (correct / total * 100) if total else 0
        pass_mark = max(1, round(total * 0.5))   # 50 % of the deck (15 of 30)
        passed = correct >= pass_mark
        verdict = "BESTANDEN ✅" if passed else "NICHT bestanden ❌"
        messagebox.showinfo(
            "Testergebnis",
            "Ergebnis: %d von %d richtig  (%.0f %%)\n"
            "Beantwortet: %d von %d\n\n"
            "%s   (bestanden ab %d richtigen)\n\n"
            "Hinweis: Der offizielle Einbürgerungstest hat 33 Fragen; "
            "zum Bestehen sind 17 richtige Antworten nötig."
            % (correct, total, pct, answered, total, verdict, pass_mark))

    def end_test(self):
        if not messagebox.askyesno("Test beenden", "Test wirklich beenden?"):
            return
        self._hide_test_bar()
        self.mode = "all"
        self.mode_var.set("all")
        self.active = self._compute_active("all")
        if self.idx not in self.active:
            self.idx = 0
        self.show_question()

    def _show_test_bar(self):
        if not self.test_bar.winfo_ismapped():
            self.test_bar.pack(fill="x", before=self.qframe)
        self._update_test_progress()

    def _hide_test_bar(self):
        if self.test_bar.winfo_ismapped():
            self.test_bar.pack_forget()

    def _update_test_progress(self):
        if self.mode != "test":
            return
        correct, answered, total = self._test_score()
        self.test_progress_lbl.config(
            text="📝 Test  ·  Frage %d / %d  ·  beantwortet %d / %d  ·  richtig %d"
            % (self._pos() + 1, total, answered, total, correct))

    # ---- navigation ------------------------------------------------------
    def _pos(self):
        # position of the current question within the active (filtered) deck
        try:
            return self.active.index(self.idx)
        except ValueError:
            return 0

    def go_pos(self, pos):
        if not self.active:
            return
        pos = max(0, min(len(self.active) - 1, pos))
        self.idx = self.active[pos]
        self.show_question()

    def next_q(self):
        self.go_pos(self._pos() + 1)

    def prev_q(self):
        self.go_pos(self._pos() - 1)

    def jump_rel(self, delta):
        self.go_pos(self._pos() + delta)

    def jump_to(self):
        if self.mode == "test":
            messagebox.showinfo(
                "Nicht im Test",
                "Während des Tests ist die Sprungfunktion deaktiviert.")
            return
        val = self.jump_var.get().strip()
        if not val.isdigit():
            messagebox.showinfo("Hinweis", "Bitte eine Zahl zwischen 1 und %d eingeben." % self.n)
            return
        num = int(val)
        if not (1 <= num <= self.n):
            messagebox.showinfo("Hinweis", "Bitte eine Zahl zwischen 1 und %d eingeben." % self.n)
            return
        target = next((k for k, q in enumerate(self.questions) if q.num == num), None)
        if target is None:
            return
        if target not in self.active:
            name = "gemerkten" if self.mode == "marked" else "schwierigen"
            messagebox.showinfo(
                "Nicht im Modus",
                "Frage %d gehört nicht zu den %s Fragen.\n"
                "Wechsle zu 'Alle Fragen', um dorthin zu springen." % (num, name))
            return
        self.go_pos(self.active.index(target))

    # ---- actions ---------------------------------------------------------
    def confirm(self):
        chosen = self.selected.get()
        if chosen < 0:
            self.result_lbl.config(text="Bitte zuerst eine Antwort auswählen.",
                                   foreground="#444")
            return
        self.state[self.idx] = (chosen, True)
        self._render_result(revealing=True)
        if self.mode == "test":
            self._update_test_progress()

    def _render_result(self, revealing=False):
        q = self.cur()
        chosen, _ = self.state.get(self.idx, (-1, False))
        correct_idx = LETTERS.index(q.answer)
        correct_letter = q.answer
        if chosen == correct_idx:
            self.result_lbl.config(
                text="✓ Richtig!  (Antwort %s)" % correct_letter,
                foreground="#1a7f37")
        else:
            opts = q.opts_de if self.lang == "de" else q.opts_en
            self.result_lbl.config(
                text="✗ Falsch. Richtig ist %s) %s" % (correct_letter, opts[correct_idx]),
                foreground="#b42318")

    def toggle_lang(self):
        self.lang = "en" if self.lang == "de" else "de"
        self.show_question()

    def toggle_mark(self):
        q = self.cur()
        q.marked = not q.marked
        self.save()
        self._after_flag_change("marked")

    def toggle_difficult(self):
        q = self.cur()
        q.difficult = not q.difficult
        self.save()
        self._after_flag_change("difficult")

    def _after_flag_change(self, which):
        # If we're currently filtering by the flag that just changed, the
        # active deck may need to grow or shrink under us.
        if self.mode == which:
            pos = self._pos()
            self.active = self._compute_active(self.mode)
            if not self.active:
                messagebox.showinfo(
                    "Modus geändert",
                    "Keine Fragen mehr in diesem Modus - "
                    "zurück zu 'Alle Fragen'.")
                self.mode = "all"
                self.mode_var.set("all")
                self.active = self._compute_active("all")
                self.show_question()
                return
            # the current question may have just left the filtered deck;
            # land on the nearest remaining question.
            if self.idx not in self.active:
                pos = max(0, min(len(self.active) - 1, pos))
                self.idx = self.active[pos]
            self.show_question()
        else:
            self._update_flag_labels()
            self._update_counter()

    # ---- persistence -----------------------------------------------------
    def save(self):
        try:
            write_file(self.path, self.questions, self.header)
        except Exception as e:
            messagebox.showerror("Fehler beim Speichern",
                                 "Konnte die Datei nicht speichern:\n%s" % e)

    def on_close(self):
        self.save()
        self.root.destroy()


def find_data_file():
    here = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.join(here, DEFAULT_FILENAME)
    if os.path.exists(candidate):
        return candidate
    # also try current working directory
    if os.path.exists(DEFAULT_FILENAME):
        return os.path.abspath(DEFAULT_FILENAME)
    return None


def main():
    path = None
    if len(sys.argv) > 1:
        path = sys.argv[1]
    if not path or not os.path.exists(path):
        path = find_data_file()

    root = tk.Tk()

    if not path:
        # let the user pick the file
        messagebox.showinfo(
            "Datendatei wählen",
            "Bitte die Datei '%s' auswählen." % DEFAULT_FILENAME)
        path = filedialog.askopenfilename(
            title="Fragen-Datei wählen",
            filetypes=[("Textdateien", "*.txt"), ("Alle Dateien", "*.*")])
        if not path:
            root.destroy()
            return

    try:
        App(root, path)
    except Exception as e:
        messagebox.showerror("Fehler", "Konnte die Datei nicht laden:\n%s" % e)
        root.destroy()
        return

    root.mainloop()


if __name__ == "__main__":
    main()