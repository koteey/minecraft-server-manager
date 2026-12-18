"""Minecraft Server Manager - Flet Entry Point."""

import os
import sys
import flet as ft
from ui.app import MinecraftManagerFletApp


def main(page: ft.Page):
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    MinecraftManagerFletApp(page, base_dir)


if __name__ == "__main__":
    ft.app(target=main)
