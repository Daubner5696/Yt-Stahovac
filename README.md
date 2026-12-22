# YT Sťahovač

Appka na sťahovanie videa a zvuku z YouTube. Dá sa používať v počítači alebo online na vlastnom serveri.

## Program do počítača

V časti **Releases** stiahni súbor pre Windows alebo Mac a spusti ho. Python netreba. Appka sa otvorí v prehliadači; vypneš ju tlačidlom **Ukončiť**, na Windowse aj zatvorením stránky. Program sa každý týždeň zostavuje nanovo; keď sťahovanie prestane fungovať, stiahni si najnovšiu verziu.

Na Macu treba súbor pred prvým spustením povoliť v Termináli: `chmod +x YT-Stahovac-Mac` a `xattr -d com.apple.quarantine YT-Stahovac-Mac`.

## Online verzia

1. Na [render.com](https://render.com) sa prihlás cez GitHub.
2. Zvoľ **New → Blueprint** a vyber tento repozitár.
3. Potvrď vytvorenie a otvor pridelenú adresu.

Appka je bez hesla, takže ju môže použiť každý, kto pozná adresu. Ak ju chceš neskôr zamknúť, nastav na serveri premennú `YT_PASSWORD`.

Hotové súbory sa zo servera zmažú do hodiny. YouTube môže servery blokovať hláškou „nie si robot“; vtedy použi program v počítači.

## Spustenie zo zdrojového kódu

1. Nainštaluj [Python 3.10 alebo novší](https://www.python.org/downloads/). Na Windowse pri inštalácii zaškrtni „Add python.exe to PATH“.
2. Rozbaľ priečinok a spusti:
   - **Windows:** dvojklik na `start.bat`
   - **macOS:** dvojklik na `start.command` (pri blokovaní: pravý klik → Otvoriť)
   - **Linux:** `./start.sh`

Prvé spustenie chvíľu trvá, lebo sa sťahujú potrebné súčasti vrátane ffmpeg. Appka sa pri každom štarte aktualizuje, pretože YouTube sa často mení.

## Formáty

- **Video:** MP4, MKV, WEBM v rozlíšeniach, ktoré dané video ponúka
- **Zvuk:** MP3 (128 až 320 kbps), M4A, OPUS, FLAC, WAV

Súbory sa ukladajú do `Downloads/YT Stahovac`. Iný priečinok nastavíš premennou `YT_DIR`, iný port premennou `YT_PORT`.

Sťahuj len obsah, na ktorý máš právo (vlastné videá, voľné licencie, súhlas autora). Podmienky YouTube sťahovanie inak obmedzujú.
