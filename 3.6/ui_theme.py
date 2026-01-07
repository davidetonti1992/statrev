# ui_theme.py
import tkinter as tk
from tkinter import ttk

COLORS = {
    "bg": "#FFFFFF",
    "panel": "#F7F9FC",
    "line": "#E5EAF2",
    "title": "#0B6FB6",
    "text": "#1F2937",
    "muted": "#6B7280",
    "accent": "#0EA5E9",
    "danger": "#DC2626",
    "ok": "#059669",
}

def apply_theme(root: tk.Tk):
    root.configure(bg=COLORS["bg"])
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure("TFrame", background=COLORS["bg"])
    style.configure("Card.TFrame", background=COLORS["panel"], borderwidth=0)
    style.configure("TLabel", background=COLORS["bg"], foreground=COLORS["text"])
    style.configure("Muted.TLabel", background=COLORS["bg"], foreground=COLORS["muted"])
    style.configure("Title.TLabel", background=COLORS["bg"], foreground=COLORS["title"], font=("Segoe UI", 14, "bold"))

    style.configure("TButton", padding=6)
    style.map("TButton",
              background=[("active", "#E6F6FE")])

    style.configure("Accent.TButton")
    style.map("Accent.TButton",
              background=[("!disabled", COLORS["accent"]),
                         ("active", "#67C4F2")],
              foreground=[("!disabled", "white")])

    style.configure("Danger.TButton", foreground="white", background=COLORS["danger"])
    style.configure("OK.TButton", foreground="white", background=COLORS["ok"])

    style.configure("TLabelframe", background=COLORS["panel"])
    style.configure("TLabelframe.Label", background=COLORS["panel"], foreground=COLORS["muted"], font=("Segoe UI", 10, "bold"))

    style.configure("TCheckbutton", background=COLORS["panel"], foreground=COLORS["text"])
