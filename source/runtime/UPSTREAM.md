# Origine
Copie de `runtime/` de https://github.com/callumjenkins/saturn-recomp, commit
`a7dfd0329533ad20d6918a51d0ea52b1cca812e5` (MIT), lui-meme un fork de https://github.com/vs-sr-dev/saturnkit (MIT).
`source/recomp/saturnrecomp/` est la copie du paquet Python du meme commit.
Non copies : `src/net/mbedtls`, `third_party/cacert` (jeu en ligne, inutile ici).
Toute modification locale est listee ci-dessous.

## Modifications locales
- `sh2.h`, `core.cpp` : `SH2GameKernel g_game_kernel`, points d'entree d'un noyau de taches propre au jeu.
- `machine.cpp` : `sh2_trapa` et la boucle de `saturn_main` consultent `g_game_kernel`.
- `tasks.cpp` : `tasks_on_thread_stack` et `tasks_reset` consultent `g_game_kernel`.
- `cdrom.cpp` : mode (donnees/audio) et taille de secteur **par piste** et non par fichier ; `PREGAP` pris en compte.
  Avant : un .bin unique prenait le mode de sa derniere piste (AUDIO), la piste de donnees n'etait jamais livree.
- `onchip.cpp` : transferts DMAC de 16 octets, le compte de mots longs etait divise deux fois par 4 (un quart copie).
- `onchip.cpp` : registres miroirs 0x118/0x11C du diviseur remplis par une division (repris de saturnkit, absents du fork).
- `vdp2.cpp` : plan rotatif RBG0, defilement par ligne de NBG0/NBG1 et priorite/calcul speciaux par point, portes depuis saturnkit (MIT).
- `machine.cpp`, `video.cpp` : signale une ecriture VDP2 faite pendant HBlank-IN (effets de balayage non geres).
- `saturnrecomp/recomp/discover.py` : tables de `switch` SHC lues par `mov.l #TABLE,r0` (relatives, signees, bornees) ;
  recherche de la borne sur 12 instructions au lieu de 5.
- `saturnrecomp/recomp/emit.py`, `__main__.py` : `set_returns`, boucles SGL qui posent PR elles-memes (`lds r0,pr` en
  `06049644` et `0604DD20`) : la fonction qui pose l'adresse garde la boucle, les autres lui rendent la main.
- `vdp2.cpp`, `vdp1.cpp` (`vdp1_row`) : composition par ligne et par plan, couleurs et registres decodes une fois par trame,
  deux fils ; image comparee a l'ancienne par `tests/unit/vdp2_test.py`.
- `video.cpp`, `perf.h`, `vdp1.cpp`, `sound.cpp` : `SSS_PERF=1` affiche toutes les 100 trames le temps reel et le temps processeur par poste.
- `vdp1_raster.inc` : `fast_line` (cas courants du trace, colonne de texture incrementee au lieu d'une division par point) et
  `dots_until_exit` par dichotomie au lieu d'un parcours point par point ; meme image et memes cycles, `tests/unit/vdp1_test.py`.
- `host_gpu.h`, `host.cpp`, `host.h`, `host_null.cpp`, `machine.cpp`, `video.cpp` : le moteur du jeu (`source/renderer`) peut
  afficher la fenetre et composer l'image VDP2 (`host_compose`, `host_close`) ; sans lui, ou avec `SSS_RENDERER=sdl`, rien ne change.
- `video.h`, `vdp1.cpp` : `g_vdp1_list`, appele quand le VDP1 commence sa liste (lecture de l'affichage par la 3D native).
- `host_gpu.h`, `host.cpp`, `settings.cpp` : section `[scene]` des reglages (`native`, `wide`, `smooth`, `interpolate`, `distance`, `detail`, `relief`), touches F1 a F5, F7 et F8,
  fenetre 16:9 (426 x 240 fois l'echelle) quand `wide` est actif.
- `host.cpp` : `host_notify` remplace la carte qui porte deja le meme titre, au lieu de les montrer l'une apres l'autre.
- `host.cpp` : dans le menu (Echap), la colonne de la manette tactile laisse la place aux reglages `[scene]` quand le moteur du jeu affiche la fenetre.
- `host.cpp`, `host_gpu.h`, `settings.cpp`, `tests/settings_test.cpp` : compteur d'images par seconde (`[display] fps`, F6, menu) ; `HostOverlay` peut ne couvrir
  qu'un rectangle de la fenetre ; `HostGpu::pictures` compte les images dessinees et montrees.
- `host.cpp` : avance du son de 100 ms au lieu de 50 (`kLead`), contre les coupures quand le PC est charge.
- `runtime.cmake`, `main.cpp`, `machine/extras_none.cpp`, `host/extras_none.cpp` : option `SATURN_NO_EXTRAS`, sans modem, salons, succes, agent ni lanceur ; les options
  de ligne de commande qui en dependent sont refusees.
- `host.cpp` : le son et les manettes s'ouvrent a part de la fenetre ; sans l'un ou l'autre, le jeu demarre quand meme.
- `bios.cpp` : `g_pal` toujours faux, la version europeenne tourne a 60 Hz comme les autres (demande de l'utilisateur) ; `g_sat_program_loaded`, appele
  quand le programme vient d'etre lu du disque (constantes europeennes, `source/game/eu_clock.cpp`).
- `main.cpp`, `machine.cpp`, `saturn.h` : lance sans argument et sans console (double clic), le programme prend `disc\disc.cue` et `saves\` a cote de lui ;
  `g_sat_fatal_shown` montre une erreur dans une fenetre.
- `host.cpp` : la fenetre porte le nom du jeu.
- `host.cpp` : `SSS_HIDDEN_WINDOW` (tests) cree la fenetre cachee et continue d'y dessiner ; sans elle, une fenetre reduite, couverte ou cachee n'affiche rien (inchange).
