#!/usr/bin/env python3
"""
BetterE57
Optimisation de nuages de points E57 pour Archicad : suppression du
géoréférencement, suppression des champs scalaires et transformation du
nuage en RVB. Aucune optimisation de la densité n'est gérée par cette application.
"""

import importlib.util
import os
import subprocess
import sys
import threading
import queue
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox

APP_NAME = "BetterE57"
BASELINE = (
    "Optimisation de nuages de points E57 pour Archicad : suppression "
    "géoréférencement, suppression champs scalaires et transformation du "
    "nuage en RVB. Aucune optimisation de la densité n'est gérée par cette "
    "application."
)
REQUIRED = {"numpy": "numpy", "pye57": "pye57"}  # module -> paquet pip

# ----------------------------------------------------------------------
# Palette néomorphisme
# ----------------------------------------------------------------------
BG = "#e0e5ec"
LIGHT = "#ffffff"
SHADOW = "#a3b1c6"
TEXT = "#44546a"
TEXT_SOFT = "#7b8aa0"
ACCENT = "#5b7cfa"
OK_COLOR = "#2e9e6b"
ERR_COLOR = "#d9534f"

FONT_TITLE = ("Helvetica Neue", 60, "bold")
FONT_BASE = ("Helvetica Neue", 12)
FONT_SMALL = ("Helvetica Neue", 10)
FONT_BASELINE = ("Helvetica Neue", 13)
FONT_BTN = ("Helvetica Neue", 13, "bold")


# ----------------------------------------------------------------------
# Lancement sans fenêtre Terminal
# ----------------------------------------------------------------------
def detach_from_terminal():
    """Relance le script en arrière-plan, détaché du Terminal, puis quitte
    le processus d'origine. Le Terminal peut alors être fermé sans fermer
    l'application. Utiliser l'option --console pour désactiver ce mode
    (utile pour lire les erreurs)."""
    if "--console" in sys.argv or os.environ.get("BETTERE57_DETACHED") == "1":
        return
    try:
        env = dict(os.environ, BETTERE57_DETACHED="1")
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__), *sys.argv[1:]],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=env,
        )
    except Exception:  # noqa
        return  # en cas d'échec, on continue normalement dans le Terminal
    # Ferme la fenêtre Terminal active (sans effet si lancé autrement)
    if sys.platform == "darwin" and os.environ.get("TERM_PROGRAM") == "Apple_Terminal":
        try:
            subprocess.Popen(
                ["osascript", "-e",
                 'tell application "Terminal" to close (every window whose '
                 'frontmost is true)'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except Exception:  # noqa
            pass
    os._exit(0)


# ----------------------------------------------------------------------
# Vérification / installation des dépendances
# ----------------------------------------------------------------------
def missing_modules():
    return [
        pkg for mod, pkg in REQUIRED.items()
        if importlib.util.find_spec(mod) is None
    ]


def install_packages(packages):
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", *packages]
    try:
        return subprocess.run(cmd, capture_output=True, text=True)
    except Exception as e:  # noqa
        class R:
            returncode = 1
            stdout = ""
            stderr = str(e)
        return R()


def ensure_dependencies():
    """Retourne True si tout est prêt, False sinon (l'app doit alors quitter)."""
    missing = missing_modules()
    if not missing:
        return True

    root = tk.Tk()
    root.withdraw()
    answer = messagebox.askyesno(
        f"{APP_NAME} – Installation requise",
        "Les composants suivants sont nécessaires et ne sont pas installés :\n\n"
        f"  • {', '.join(missing)}\n\n"
        "Voulez-vous les installer automatiquement maintenant ?\n"
        "(Une connexion Internet est requise.)",
        parent=root,
    )
    if not answer:
        messagebox.showinfo(
            APP_NAME,
            "Installation annulée. L'application ne peut pas démarrer sans ces composants.",
            parent=root,
        )
        root.destroy()
        return False

    # Fenêtre d'attente
    wait = tk.Toplevel(root)
    wait.title(APP_NAME)
    wait.configure(bg=BG)
    wait.geometry("380x120")
    tk.Label(
        wait, text="Installation en cours…\nMerci de patienter.",
        bg=BG, fg=TEXT, font=FONT_BASE,
    ).pack(expand=True)
    wait.update()

    result_holder = {}

    def worker():
        result_holder["res"] = install_packages(missing)

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    while t.is_alive():
        wait.update()
        t.join(timeout=0.1)
    wait.destroy()

    res = result_holder["res"]
    importlib.invalidate_caches()

    if res.returncode != 0 or missing_modules():
        messagebox.showerror(
            f"{APP_NAME} – Échec de l'installation",
            "L'installation automatique a échoué.\n\n"
            "Vous pouvez essayer manuellement dans le Terminal :\n"
            f"  pip3 install {' '.join(missing)}\n\n"
            f"Détail :\n{(res.stderr or res.stdout)[-600:]}",
            parent=root,
        )
        root.destroy()
        return False

    messagebox.showinfo(
        APP_NAME, "Installation terminée avec succès.", parent=root
    )
    root.destroy()
    return True


# ----------------------------------------------------------------------
# Traitement E57
# ----------------------------------------------------------------------
def process_e57(path, log=lambda m: None):
    """Traite un fichier E57. Retourne le chemin du fichier de sortie."""
    import numpy as np
    import pye57

    e57 = pye57.E57(path)
    scan_count = e57.scan_count
    log(f"   {scan_count} scan(s) détecté(s)")

    xyz_list, rgb_list = [], []
    missing_color = False

    for i in range(scan_count):
        data = e57.read_scan(
            i,
            intensity=False,
            colors=True,
            row_column=False,
            transform=True,
            ignore_missing_fields=True,
        )
        x = np.asarray(data["cartesianX"], dtype=np.float64)
        y = np.asarray(data["cartesianY"], dtype=np.float64)
        z = np.asarray(data["cartesianZ"], dtype=np.float64)
        valid = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)

        if all(k in data for k in ("colorRed", "colorGreen", "colorBlue")):
            r = np.asarray(data["colorRed"])
            g = np.asarray(data["colorGreen"])
            b = np.asarray(data["colorBlue"])
        else:
            missing_color = True
            r = g = b = np.full(x.shape, 128, dtype=np.uint8)

        xyz_list.append(np.column_stack((x[valid], y[valid], z[valid])))
        rgb_list.append(np.column_stack((r[valid], g[valid], b[valid])).astype(np.uint8))
        log(f"   Scan {i + 1}/{scan_count} : {int(valid.sum()):,} points")

    xyz = np.vstack(xyz_list)
    rgb = np.vstack(rgb_list)
    del xyz_list, rgb_list

    if missing_color:
        log("   ⚠ Couleurs absentes sur certains scans (gris appliqué)")

    # Recentrage : translation pure (échelle et proportions conservées)
    center = (xyz.min(axis=0) + xyz.max(axis=0)) / 2.0
    xyz -= center
    log(f"   Décalage supprimé : X={center[0]:.3f}  Y={center[1]:.3f}  Z={center[2]:.3f}")

    base, _ = os.path.splitext(path)
    out_path = f"{base}-BetterE57.e57"
    if os.path.exists(out_path):
        os.remove(out_path)

    out = pye57.E57(out_path, mode="w")
    out.write_scan_raw(
        {
            "cartesianX": xyz[:, 0].astype(np.float64),
            "cartesianY": xyz[:, 1].astype(np.float64),
            "cartesianZ": xyz[:, 2].astype(np.float64),
            "colorRed": rgb[:, 0].astype(np.uint8),
            "colorGreen": rgb[:, 1].astype(np.uint8),
            "colorBlue": rgb[:, 2].astype(np.uint8),
        },
        name="BetterE57",
    )
    if hasattr(out, "close"):
        out.close()

    return out_path


# ----------------------------------------------------------------------
# Widgets néomorphiques
# ----------------------------------------------------------------------
def rounded_rect(canvas, x1, y1, x2, y2, r, **kw):
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class NeuButton(tk.Canvas):
    """Bouton néomorphique : relief au repos, enfoncé au clic."""

    def __init__(self, parent, text, command, width=220, height=52, accent=False):
        super().__init__(parent, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0)
        self.text, self.command = text, command
        self.w, self.h = width, height
        self.accent = accent
        self.enabled = True
        self.pressed = False
        self._draw()
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)

    def _draw(self):
        self.delete("all")
        o, r = 5, 16
        x1, y1, x2, y2 = o + 2, o + 2, self.w - o - 2, self.h - o - 2
        if not self.pressed:
            rounded_rect(self, x1 + o, y1 + o, x2 + o, y2 + o, r, fill=SHADOW, outline="")
            rounded_rect(self, x1 - o, y1 - o, x2 - o, y2 - o, r, fill=LIGHT, outline="")
            rounded_rect(self, x1, y1, x2, y2, r, fill=BG, outline="")
        else:
            rounded_rect(self, x1, y1, x2, y2, r, fill=SHADOW, outline="")
            rounded_rect(self, x1 + 2, y1 + 2, x2 + 2, y2 + 2, r, fill=LIGHT, outline="")
            rounded_rect(self, x1 + 3, y1 + 3, x2 - 1, y2 - 1, r, fill=BG, outline="")
        color = TEXT_SOFT if not self.enabled else (ACCENT if self.accent else TEXT)
        off = 1 if self.pressed else 0
        self.create_text(self.w / 2 + off, self.h / 2 + off, text=self.text,
                         fill=color, font=FONT_BTN)

    def _press(self, _):
        if not self.enabled:
            return
        self.pressed = True
        self._draw()

    def _release(self, event):
        if not self.enabled:
            return
        self.pressed = False
        self._draw()
        if 0 <= event.x <= self.w and 0 <= event.y <= self.h:
            self.command()

    def set_enabled(self, value):
        self.enabled = value
        self._draw()


class NeuPanel(tk.Canvas):
    """Panneau creusé (inset) contenant un widget."""

    def __init__(self, parent, width, height):
        super().__init__(parent, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        r = 18
        rounded_rect(self, 2, 2, width - 2, height - 2, r, fill=SHADOW, outline="")
        rounded_rect(self, 5, 5, width - 2, height - 2, r, fill=LIGHT, outline="")
        rounded_rect(self, 5, 5, width - 5, height - 5, r, fill="#d5dbe4", outline="")


class NeuProgress(tk.Canvas):
    def __init__(self, parent, width=560, height=22):
        super().__init__(parent, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0)
        self.w, self.h = width, height
        self.value = 0.0
        self._draw()

    def _draw(self):
        self.delete("all")
        rounded_rect(self, 2, 2, self.w - 2, self.h - 2, 10, fill=SHADOW, outline="")
        rounded_rect(self, 4, 4, self.w - 2, self.h - 2, 10, fill=LIGHT, outline="")
        rounded_rect(self, 4, 4, self.w - 4, self.h - 4, 10, fill="#d5dbe4", outline="")
        fill_w = int((self.w - 12) * self.value)
        if fill_w > 14:
            rounded_rect(self, 6, 6, 6 + fill_w, self.h - 6, 8, fill=ACCENT, outline="")

    def set(self, value):
        self.value = max(0.0, min(1.0, value))
        self._draw()


# ----------------------------------------------------------------------
# Application
# ----------------------------------------------------------------------
class BetterE57App:
    # Largeur commune = largeur de la rangée des deux boutons
    BTN_ADD_W = 250
    BTN_CLEAR_W = 180
    BTN_GAP = 16  # espace entre les deux boutons (2 x padx=8)
    ROW_W = BTN_ADD_W + BTN_CLEAR_W + BTN_GAP  # 446

    def __init__(self, root):
        self.root = root
        self.files = []
        self.msg_queue = queue.Queue()
        self.running = False

        W = self.ROW_W
        root.title(APP_NAME)
        root.configure(bg=BG)
        root.geometry("560x900")
        root.minsize(560, 900)

        # Titre (x2)
        tk.Label(root, text=APP_NAME, bg=BG, fg=TEXT, font=FONT_TITLE).pack(pady=(24, 14))

        # Boutons Ajouter / Vider
        btn_row = tk.Frame(root, bg=BG)
        btn_row.pack(pady=4)
        self.btn_add = NeuButton(btn_row, "Ajouter des fichiers E57", self.add_files,
                                 width=self.BTN_ADD_W)
        self.btn_add.grid(row=0, column=0, padx=8)
        self.btn_clear = NeuButton(btn_row, "Vider la liste", self.clear_files,
                                   width=self.BTN_CLEAR_W)
        self.btn_clear.grid(row=0, column=1, padx=8)

        # Champ 1 : liste des fichiers (même largeur que la rangée de boutons)
        panel = NeuPanel(root, W, 190)
        panel.pack(pady=(14, 6))
        self.listbox = tk.Listbox(
            root, bg="#d5dbe4", fg=TEXT, font=FONT_BASE, bd=0, highlightthickness=0,
            selectbackground=ACCENT, selectforeground="white", activestyle="none",
        )
        panel.create_window(W / 2, 95, window=self.listbox, width=W - 40, height=150)

        self.count_label = tk.Label(root, text="Aucun fichier sélectionné",
                                    bg=BG, fg=TEXT_SOFT, font=FONT_SMALL)
        self.count_label.pack(pady=(0, 10))

        # Bouton lancer (même largeur que la rangée de boutons)
        self.btn_run = NeuButton(root, "Lancer le traitement", self.start,
                                 width=W, height=58, accent=True)
        self.btn_run.pack(pady=8)

        self.progress = NeuProgress(root, width=W)
        self.progress.pack(pady=(10, 4))
        self.status = tk.Label(root, text="Prêt", bg=BG, fg=TEXT_SOFT, font=FONT_SMALL)
        self.status.pack()

        # Champ 2 : journal (même largeur que la rangée de boutons)
        log_panel = NeuPanel(root, W, 170)
        log_panel.pack(pady=(10, 0))
        self.log_text = tk.Text(
            root, bg="#d5dbe4", fg=TEXT, font=("Menlo", 10), bd=0,
            highlightthickness=0, wrap="word", state="disabled",
        )
        log_panel.create_window(W / 2, 85, window=self.log_text, width=W - 40, height=135)

        # Baseline collée juste sous le moniteur de traitement (journal)
        self.baseline_label = tk.Label(
            root, text=self.justify_text(BASELINE, W, FONT_BASELINE),
            bg=BG, fg=TEXT_SOFT, font=FONT_BASELINE, justify="left", anchor="w",
        )
        self.baseline_label.pack(pady=(4, 0))

        self.root.after(100, self.poll_queue)

    # --- baseline justifiée (alignée à gauche et à droite) ---
    @staticmethod
    def justify_text(text, width_px, font_spec):
        """Retourne le texte coupé en lignes de largeur égale à width_px,
        en répartissant les espaces (justification complète). La dernière
        ligne est elle aussi étirée pour remplir la largeur."""
        font = tkfont.Font(font=font_spec)
        words = text.split()
        space_w = font.measure(" ")

        # 1) découpage glouton en lignes
        lines, current = [], []
        for w in words:
            trial = current + [w]
            line_w = sum(font.measure(x) for x in trial) + space_w * (len(trial) - 1)
            if line_w <= width_px or not current:
                current = trial
            else:
                lines.append(current)
                current = [w]
        if current:
            lines.append(current)

        # 2) justification : on complète avec des espaces fines
        thin = "\u2009"  # espace fine
        thin_w = max(1, font.measure(thin))
        out = []
        for line in lines:
            if len(line) == 1:
                out.append(line[0])
                continue
            words_w = sum(font.measure(x) for x in line)
            gaps = len(line) - 1
            total_space = width_px - words_w
            per_gap = total_space / gaps
            # nombre d'espaces fines par intervalle (arrondi), reste distribué
            base_n = max(1, int(per_gap // thin_w))
            extra = max(0, int(round((total_space - base_n * gaps * thin_w) / thin_w)))
            s = ""
            for i, w in enumerate(line):
                s += w
                if i < gaps:
                    n = base_n + (1 if i < extra % gaps else 0) + extra // gaps
                    s += thin * n
            out.append(s)
        return "\n".join(out)

    # --- gestion de la liste ---
    def add_files(self):
        if self.running:
            return
        paths = filedialog.askopenfilenames(
            title="Sélectionner des nuages de points E57",
            filetypes=[("Fichiers E57", "*.e57 *.E57"), ("Tous les fichiers", "*.*")],
        )
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                self.listbox.insert("end", os.path.basename(p))
        self.update_count()

    def clear_files(self):
        if self.running:
            return
        self.files.clear()
        self.listbox.delete(0, "end")
        self.update_count()

    def update_count(self):
        n = len(self.files)
        self.count_label.config(
            text="Aucun fichier sélectionné" if n == 0
            else f"{n} fichier{'s' if n > 1 else ''} sélectionné{'s' if n > 1 else ''}"
        )

    # --- journal ---
    def log(self, message):
        self.log_text.config(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    # --- traitement ---
    def start(self):
        if self.running:
            return
        if not self.files:
            messagebox.showwarning(APP_NAME, "Veuillez d'abord ajouter au moins un fichier E57.")
            return
        self.running = True
        for b in (self.btn_add, self.btn_clear, self.btn_run):
            b.set_enabled(False)
        self.progress.set(0)
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")
        threading.Thread(target=self.worker, args=(list(self.files),), daemon=True).start()

    def worker(self, files):
        total = len(files)
        ok, fail = 0, 0
        for idx, path in enumerate(files, start=1):
            name = os.path.basename(path)
            self.msg_queue.put(("status", f"Traitement {idx}/{total} : {name}"))
            self.msg_queue.put(("log", f"▶ {name}"))
            try:
                out = process_e57(path, log=lambda m: self.msg_queue.put(("log", m)))
                self.msg_queue.put(("log", f"   ✔ Créé : {os.path.basename(out)}"))
                ok += 1
            except Exception as e:  # noqa
                self.msg_queue.put(("log", f"   ✘ Erreur : {e}"))
                fail += 1
            self.msg_queue.put(("progress", idx / total))
        self.msg_queue.put(("done", (ok, fail)))

    def poll_queue(self):
        try:
            while True:
                kind, payload = self.msg_queue.get_nowait()
                if kind == "log":
                    self.log(payload)
                elif kind == "status":
                    self.status.config(text=payload, fg=TEXT_SOFT)
                elif kind == "progress":
                    self.progress.set(payload)
                elif kind == "done":
                    ok, fail = payload
                    self.running = False
                    for b in (self.btn_add, self.btn_clear, self.btn_run):
                        b.set_enabled(True)
                    color = OK_COLOR if fail == 0 else ERR_COLOR
                    self.status.config(
                        text=f"Terminé : {ok} réussi(s), {fail} échec(s)", fg=color
                    )
                    messagebox.showinfo(
                        APP_NAME,
                        f"Traitement terminé.\n\n{ok} fichier(s) converti(s)\n{fail} échec(s)\n\n"
                        "Les fichiers « -BetterE57 » ont été créés à côté des originaux.",
                    )
        except queue.Empty:
            pass
        self.root.after(100, self.poll_queue)


# ----------------------------------------------------------------------
def main():
    detach_from_terminal()
    if not ensure_dependencies():
        sys.exit(1)
    root = tk.Tk()
    BetterE57App(root)
    root.mainloop()


if __name__ == "__main__":
    main()