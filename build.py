"""Zostaví samostatný program (jeden súbor) do priečinka dist."""
import os
import deno
import PyInstaller.__main__

PyInstaller.__main__.run([
    "app.py", "--onefile", "--noconfirm", "--name", "YT-Stahovac",
    "--add-data", f"index.html{os.pathsep}.",
    "--add-binary", f"{deno.find_deno_bin()}{os.pathsep}.",
    "--collect-all", "imageio_ffmpeg", "--collect-all", "yt_dlp_ejs",
])
