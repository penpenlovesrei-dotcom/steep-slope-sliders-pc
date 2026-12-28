# Moteur graphique natif : conception (section 3.5)

Document de conception. Relevé du 24 décembre 2026.

**Avancement (25 décembre 2026).** J1 et J2 : `present_gl45.cpp`, `vdp2_gl45.cpp`. J0 et J5 à J8 : `scene_capture.cpp`, `scene_gl45.cpp`, `scene.h`, test `tests/renderer/test_scene.py`
(résultats dans `PROJECT_STATUS.md`). J3 et J4 ne sont plus urgents (Q1, §14). J9 est entamé. Écarts avec ce document : les quadrilatères sont amenés dans le repère de la caméra par le
processeur, un seul tampon par image ; le ciel est aplati une fois dans une texture qui se répète.
Un écart avec le §5 : le jeu reste sur le fil de la fenêtre, et c'est l'affichage OpenGL qui a son propre fil. Le contexte y est donné par WGL directement,
puisque SDL réserve ses fonctions OpenGL au fil principal. Le résultat voulu est le même (la machine n'attend jamais l'écran) sans déplacer événements,
menus et piles des tâches. L'interface `gpu` du §2 n'existe pas encore : les fonctions OpenGL sont appelées par `gl45.h`, dans `source/renderer` seulement.

**Conventions.** Les adresses sont celles du SH-2. Un numéro `[E1]` à `[E11]` renvoie à un essai du §15, refait pour ce document.
`GRAPHICS.md` et `verify-graphics.md` sont l'étude graphique et sa contre-vérification. **HYPOTHÈSE** = non prouvé.
« Exact » veut toujours dire *identique au rendu logiciel du runtime* : **aucune comparaison avec une console n'existe**.
Une « image » est une image du jeu (en général 2 VBlanks) ; un « rafraîchissement » est celui de l'écran du PC.

## 1. Décisions

| N° | Décision | Raison mesurée |
|---|---|---|
| R1 | Le rendu quitte le fil du jeu. Fil principal = SDL, OpenGL, affichage ; fil « machine » = jeu et son | En course, la machine seule prend 11,6 à 18,5 ms par VBlank pour 16,7 disponibles `[E8]` |
| R2 | Niveau A : deux passes de fragments, une pour le VDP1, une pour le VDP2, en entiers | Formules fermées déjà vérifiées : 0 pixel d'écart `[E1]` `[E2]` |
| R3 | Le niveau A ne traite que ce que le jeu utilise ; le reste passe par le rendu logiciel, conservé | 30 relevés : une seule configuration VDP2, aucun Gouraud, aucune demi-transparence `[E3]` |
| R4 | Niveau B : capture à l'**entrée** de `0604AB24` et `060494C0`, avant projection | Couvre aussi le cas où l'esclave est en retard (commande 32), qui échappe à la file |
| R5 | Vrai tampon de profondeur, sauf à l'intérieur du rider, dessiné dans l'ordre d'origine | 0,10 à 0,53 % de pixels changent, tous sur le rider ou un objet, sauf 3 `[E4]` |
| R6 | Quadrilatères découpés en grille 4 x 4, pas en deux triangles | 38 % des quadrilatères de Russie ne sont pas des parallélogrammes `[E5]` |
| R7 | Interpolation de la caméra et des objets séparément, simulation intouchée à 30 pas/s | Erreur médiane 0,06 à 0,14 point `[E6]` ; les replays exigent des pas identiques |
| R8 | L'affichage tête haute reste au niveau A, sur un calque à part | Il est seul dans la seconde fenêtre VDP1 : aucune reconnaissance à faire |
| R9 | Repli par scène entière, jamais au milieu d'une scène | Évite un clignotement entre deux rendus |

## 2. Vue d'ensemble

```
fil machine (jeu, SH-2 maître et esclave, son)            fil principal (SDL3, OpenGL 4.5)
  crochets --> FrameBuilder --publie--> [3 paquets] -->  choix du chemin par scène
  VDP1 draw --> liste + pages VRAM changées -------->      A : passe VDP1 -> passe VDP2 -> agrandissement
  VBlank-IN --> registres VDP2, CRAM --------------->      B : ciel -> terrain -> rider -> neige -> calque HUD
  <-- boutons (atomique) ----------------------------     menus du runtime -> échange des tampons
```

Couches prévues dans `source/renderer` (aucun appel OpenGL ailleurs, décision D5 d'`ARCHITECTURE.md`) :

| Partie | Rôle | Dépend d'OpenGL |
|---|---|---|
| `capture` | crochets, construction du paquet d'image | non |
| `frame` | structures du §4, file de paquets | non |
| `scene` | appariement, interpolation, choix du chemin, repli | non |
| `gpu` | interface étroite : tampon, texture, passe, dessin, lecture de pixels | interface seule |
| `gpu_gl45` | seule mise en œuvre au départ ; Vulkan ou Direct3D 11 viendraient à côté | oui |
| `compat` | niveau A | par `gpu` |
| `native` | niveau B | par `gpu` |

`capture`, `frame` et `scene` se testent sans fenêtre ni carte graphique.

## 3. Points d'interception

Le crochet du recompilateur (`[[hook]]` de `game.toml`, `sh2_hook_add`) s'exécute **après** l'instruction visée et refuse un
branchement ou son créneau de délai (`emit.py`, `_insn`). La première instruction de chaque fonction ci-dessous (relue avec `sss_dis.py`)
convient : ni branchement, ni modification de `r4`, `r5` ou `PR`. 64 crochets au plus (`core.cpp`).

| Adresse | 1re instruction | Lu au crochet | Usage |
|---|---|---|---|
| `0604AB24` | `mov #1,r0` | `r4` = PDATA, matrice en `[GBR+28]`, `PR` | rider, ombre, objets, menus |
| `060494C0` | `mov #1,r0` | idem | terrain |
| `0604ABD6` | `mov.w @(170,gbr),r0` | `r4` = position, `r5` = attributs, matrice, `PR` | neige (`06019296`), projections (`06011AD2`) |
| `0603EDAA` | `sts.l pr,@-r15` | caméra, vue `06072588`, scène | ferme l'image |
| `0604A724` | `mov.l @(480,gbr),r0` | `r4`, `r5` = défilement du ciel, avant retrait du centre | ciel |
| `0604A744` | `mov #0,r0` | `r4` = rotation du ciel | ciel |
| `0604A6DC` | `mov.l @(pc),r0` | `r4` = indice, `r5` = taux | brume |
| `06012658` | `mov.l r8,@-r15` | `r4` = coureur | distingue rider et fantôme |
| `0604693C` | `mov.b @(114,gbr),r0` | `r4` = fenêtre | 3D (0) ou affichage tête haute (1) |
| `060143CC` | `mov.l r14,@-r15` | `r4` = texte, `PR` | reconnaît les temps et les points (§7.6) |
| `0604A77C` | `mov.l @(pc),r0` | `r4` = position, `r5` = attributs | place de leurs lettres |

Règles :
- **Ne pas utiliser `[[replace]]`** ici : il supprime le corps d'origine (`recomp/__main__.py`), or le niveau A et la cadence en ont besoin.
- N'accepter que le SH-2 maître (`g_cpu->cpu == 0`).
- `0603EDAA` est émise deux fois dans le C++ (corps de `0603ED90` et le sien) : le crochet y est par adresse, donc dans les deux.
- Le crochet se contente de copier : il tourne parfois sur la pile d'une tâche du jeu (4 Mo, `sss_kernel.cpp`).
- `0604AB24` peut refuser un modèle si les totaux de points ou de polygones débordent (saut vers `0604ABC6`). Capturé à l'entrée, il serait
  dessiné au niveau B et pas au niveau A : le compter dans les statistiques.

**Classement par adresse de retour** (`GRAPHICS.md` §9, revu en `[E6]` : 42 modèles sur chacune de 25 images) :
`060119CE` ombre, `06012624` pièces de rider, `0600FBB6` et `0600FB44` terrain, `060156EC` objets. Les six appelants de `0604AB24`
chargent son adresse en `060119C8`, `06011B3C` (pièce de plus du rider 6), `0601261E`, `060156E6`, `0601916C` (menus) et `0604B3C4` (dans `0604B3BC`,
dont aucun appel direct n'a été trouvé dans `0.BIN`).

**Autre voie, écartée** : relire la file `[0606D180]` à `0603EDAA`. Plus simple, mais elle ne contient pas les modèles passés par la commande 32,
et les tampons du terrain filtré sont réutilisés d'une image à l'autre.

## 4. Données capturées par image

```cpp
struct ModelDraw {            // one call to 0604AB24 or 060494C0
    uint32_t pdata, caller;   // guest addresses: PDATA (the chunk's own one for filtered terrain), PR
    uint8_t  kind, actor;     // shadow, rider part, terrain, object, menu; rider number
    uint16_t occurrence;      // rank among the draws with the same key in this image
    int32_t  object_to_view[12];          // 16.16, rows
    uint32_t mesh;            // content hash: index in the mesh cache
};
struct SpriteDraw { int32_t pos[3]; int32_t object_to_view[12]; uint32_t attr[3]; uint32_t caller; };
struct FrameData {
    uint64_t number, closed_vblank;       // machine time, for interpolation and pairing
    uint32_t scene, phase, course;        // 0608008C, 0607FED8, 06080094
    int32_t  view[12]; int16_t yaw, pitch, roll; int32_t camera_z;
    int32_t  sky_x, sky_y; int16_t sky_angle; uint16_t sky_ratio, fog_forced;     // fog_forced: 06080320
    std::vector<ModelDraw> models; std::vector<SpriteDraw> sprites;
};
struct VideoData {                        // one per VDP1 draw, and the registers at each VBlank-IN
    std::vector<uint8_t> commands; std::vector<PageUpdate> vdp1_pages, vdp2_pages;
    uint8_t cram[4096], vdp2_regs[512]; uint64_t shown_framebuffer;
};
```

Tailles mesurées en course :
- géométrie à relire : **35 à 36 Ko** par image (environ 1 000 points et 740 quadrilatères, tronçons entiers) `[E7]` ;
- pages de 4 Ko changées par image : **5** en VRAM VDP1 (la liste de commandes) et **1** en VRAM VDP2 (table de rotation) `[E7]`.

**Cache de modèles sans invalidation à deviner.** Le jeu corrige les modèles après chargement (`06013080`, brume, animation) et recalcule les 9 points
de l'ombre à chaque image. On calcule donc à chaque image une empreinte du contenu (points, polygones, attributs) : même empreinte = même tampon GPU.
Avec 36 Ko par image, aucune règle d'invalidation n'est nécessaire. L'ombre va dans un petit tampon réécrit à chaque image.

**Terrain filtré.** `0600F8F8` envoie une copie partielle du tronçon, avec le pointeur de **points d'origine**. La table `06080980` donne le nœud,
donc le PDATA complet : c'est lui qu'on dessine. Sans cela, il manque des polygones (§12).

**Appariement des deux sources.** La liste VDP1 d'une image arrive plus tard que sa file. Mesuré sur 10 images `[E9]` : file commencée au VBlank *n*,
fermée au plus tard à *n+2*, liste en VRAM à *n+3*, affichée par le runtime vers *n+5*. Le calque tête haute doit donc être apparié par numéro d'image.
Au démarrage de chaque scène, vérifier l'association en comparant des quadrilatères du terrain : la bonne file en retrouve 342 à 353 sur
environ 427, la suivante au plus 98 `[E9]`.

## 5. Fils d'exécution

| Fil | Contenu | Contraintes |
|---|---|---|
| principal | événements SDL, OpenGL, échange des tampons, menus | SDL 3.4 : création du contexte, `SDL_GL_SwapWindow` et `SDL_PollEvent` réservés au fil principal (`SDL_video.h`, `SDL_events.h`) |
| machine | `sat_run`, SH-2 maître, son, rythme | n'appelle plus SDL vidéo ; ne touche jamais OpenGL |
| esclave | coroutine existante sur son propre fil | jamais en même temps que le maître, inchangé |

- Aujourd'hui, le jeu et SDL partagent le même fil (`host_present` est appelé depuis `vblank_in`). La séparation est le **premier jalon** : elle touche
  `source/runtime`, donc le rôle Runtime.
- Échange par **trois paquets** : un écrit, un prêt, un lu, plus un quatrième pour garder les deux images à interpoler. Publication par index atomique.
  Le fil machine n'attend jamais le rendu ; si l'affichage est en retard, il saute des images, et seuls les ajouts de pages VRAM se cumulent.
- Le second fil du compositeur VDP2 (`SecondThread`) n'est plus utile quand le GPU compose : la machine n'a que 2 cœurs.
- Les boutons passent par une valeur atomique lue une fois par VBlank. L'enregistrement des entrées (`--record-input`) doit rester côté machine.
- Windows bloque la boucle d'événements quand on déplace la fenêtre : le jeu continue alors seul. À tester.
- Menus actuels (`ui.cpp`) : écrits pour `SDL_Renderer`. HYPOTHÈSE de moindre travail : les dessiner sur une surface par `SDL_CreateSoftwareRenderer`,
  puis l'envoyer comme texture seulement quand ils changent.

## 6. Niveau A : VDP1 et VDP2 sur le GPU

### 6.1 Ce qu'il faut couvrir
30 relevés (chargement, démo, titre, choix, présentation, course sur deux parcours, classement) `[E3]` :

| Élément | Valeurs vues | Hors de cette liste |
|---|---|---|
| Commandes VDP1 | sprite agrandi, sprite déformé, polygone, fenêtres, origine | rendu logiciel |
| Mode de couleur | 0 (presque tout), 4 (1 par image de menu), 5 (2 au choix du rider) | rendu logiciel |
| Calcul de couleur VDP1 | **toujours 0 = remplacement** ; ni Gouraud, ni ombre, ni demi-transparence, ni MSB | rendu logiciel |
| Trame (mesh) | ombre du rider (8 polygones) ; jusqu'à 6 sprites agrandis en démo | — |
| Codes de fin | désactivés, sauf sur le sprite d'effacement, dont les points valent 0 | rendu logiciel |
| VDP2 | TVMD `8101`, SPCTL `1522`, LNCLEN `0030`, aucune fenêtre, aucun défilement par ligne, aucun coefficient | rendu logiciel |
| Ce qui varie | BGON `1210` ou `1202`, CCCTL `0000` ou `0050`, taux, décalages de couleur, positions, CRAM | — |

Non vus : options, mini-jeu, résultats, half-pipe, crédits, deux riders. Le contrôle se fait donc **à chaque liste**, pas une fois pour toutes.

### 6.2 VDP1
Cible `R16UI` de 512 x 256 : les **mots** du framebuffer, pas des couleurs. Le CPU découpe chaque quadrilatère en lignes, comme le VDP1 ;
chaque ligne est une instance ; le fragment décide s'il lui appartient. OpenGL garantit l'ordre des primitives, donc l'ordre du peintre.

Pour un quadrilatère A B C D, `n` = plus grand écart de coordonnées des côtés AD et BC. Ligne `i` de 0 à `n` : bouts sur AD et BC, arrondis comme
`step_to`. Pour une ligne de grand axe `L` et de petit axe `S` (le grand axe est x si |dx| >= |dy|) :

```
m(k)  = floor((2*S*k + L - 1) / (2*L))          minor offset of dot k, 0 <= k <= L ; 0 when L = 0
dots  = (k, m(k)), and (k, m(k+1)) when it differs and k < L       the chip's anti-aliasing dot
u     = floor(k * w / (L + 1)) ,  v = floor(i * h / (n + 1)) ,  then the flip bits
```

**Preuve** `[E1]` : cette forme, écrite à part, redonne le framebuffer du runtime **au mot près sur 15 images** (0 écart sur 78 848 points chacune) :
menus, démo, présentation, courses. Coût : 224 à 9 226 lignes et 79 000 à 373 000 points par image.
Le rectangle dessiné par ligne doit déborder d'au moins un point de chaque côté ; même quatre fois plus large, on reste sous 1,5 million de fragments.

Textures : lecture directe des octets de la VRAM dans un tampon (SSBO), sans atlas ni cache, donc sans invalidation.

### 6.3 VDP2
Une passe plein écran en 352 x 224, en entiers : RBG0 (rotation, caractères 16 x 16, 256 couleurs), NBG1, sprites de type 2, couleur de ligne, décalages.
Le mélange est `(dessus*(31-r) + ligne*(r+1)) >> 5`, les couleurs CRAM sont décalées de 3 bits.

**Preuve** `[E2]` : un compositeur réduit à ces éléments donne **0 pixel d'écart sur 17 images** (NBG1 et chargement, démo, titre, deux menus,
présentation). Les 9 autres images de l'essai montrent un framebuffer antérieur au premier relevé de leur groupe : elles ne prouvent rien.

L'image finale est étirée en 4:3, donc un point est plus étroit que haut (rapport 0,848). Filtre au choix : au plus proche, ou net avec bord lissé.

### 6.4 Ce qui reste sur le processeur
- **Le temps du VDP1.** La fin du tracé (`g_draw_cycles`) règle la cadence du jeu. Si l'on ne dessine plus en logiciel, il faut garder ce calcul et la
  coupure à 4 millions de pas (`kDrawSteps`). C'est à écrire sans parcourir chaque point, sinon le gain est perdu.
- **Le framebuffer lu par le SH-2.** Aucun accès à `05C80000` dans les journaux des scénarios. Prévoir tout de même : premier accès = dessin logiciel de l'image.
- **Le rendu logiciel complet**, comme référence des tests et comme repli.

## 7. Niveau B : la 3D native

### 7.1 Projection, écran large, haute définition
- Repère de vue du jeu : x à droite, y vers le bas, z vers l'avant. `sx = 176 + 176 x/z`, `sy = 112 + 176 y/z` (contre-vérifié au point près).
- La demi-largeur est `x/z = 1` en 4:3 et `4/3` en 16:9 ; la hauteur ne change pas. Champ horizontal : 90° puis 106,3° ; vertical : 64,9°.
  Le rapport 0,848 des points est déjà compris si l'image 16:9 remplit un écran 16:9.
- Plan proche à `176/512 = 0,34`, valeur où l'esclave borne les sommets. Pas de plan lointain ; profondeur inversée en 32 bits flottants (`glClipControl`).
- **Essai** `[E10]` : image 16:9 de 1408 x 672 dessinée depuis la file capturée, regardée : relief, rider et textures en place, 1 trou d'un pixel.
- **La file du jeu suffit presque en 16:9** : sur 26 208 pixels de bandes latérales, les tronçons entiers n'en ajoutent que 9, 0 et 15 (trois images) `[E10]`.
  Caméra vers l'avant dans les trois cas ; replays et virages serrés non mesurés.
- Voir plus loin (6 tronçons de plus) ajoute 136 à 678 pixels de relief au centre, **devant le ciel** : cela change l'image. Option, désactivée par défaut.

### 7.2 Quadrilatères et déformation du VDP1
Le VDP1 étale la texture linéairement à l'écran, sans perspective ; les textures glissent quand la caméra bouge.
- Mesure `[E5]` : écart au parallélogramme supérieur à 5 % pour 38 % des quadrilatères (Russie) et 20 % (U.S.A.) ; hors de leur plan de plus de 1 % : 26 % et 15 %.
  Deux triangles montreraient donc une cassure en diagonale.
- Choix : surface bilinéaire en 3D, découpée en grille 4 x 4 dans le shader de sommets (`gl_VertexID`, coins lus dans un SSBO), texture en perspective correcte.
  L'écart de texture au centre vaut `|A-B+C-D|/4` pour deux triangles et diminue comme le carré du découpage : 6 % de la diagonale au 95e centile en Russie, 0,4 % en 4 x 4.
  Environ 740 x 32 = 24 000 triangles par image.
- **Même découpage partout**, pour que deux quadrilatères voisins partagent leurs points de bord.
- Option « déformation d'origine » : mêmes sommets, interpolation sans perspective (`noperspective`). Elle sert surtout à comparer avec le niveau A.
- Face arrière : décider pour le quadrilatère **entier**, dans l'espace de vue, par le signe de `(C-A)x(D-B)` face à l'œil. Le test à l'écran du jeu n'a plus de sens
  quand un sommet passe derrière la caméra. L'ordre des coins de la liste VDP1 peut différer (l'esclave le change) : ne jamais le prendre comme référence.

### 7.3 Profondeur ou ordre du peintre
Même scène dessinée dans les deux ordres, pixel par pixel `[E4]` :

| Image | Pixels couverts | Polygone visible différent | Où |
|---|---|---|---|
| Russie, 2650 | 49 097 | 91 (0,19 %) | rider |
| Russie, 2700 | 53 140 | 100 (0,19 %) | 98 rider ou ombre, 2 terrain |
| Russie, 2500, avec hélicoptère | 23 340 | 124 (0,53 %) | rider ou objet |
| U.S.A., 2600 | 73 728 | 72 (0,10 %) | 71 rider ou ombre, 1 terrain |

Conclusion : un tampon de profondeur convient au terrain. Les pixels touchés sont surtout aux chaussures et à la planche ;
HYPOTHÈSE : ces pièces s'interpénètrent, et l'ordre d'origine cache ce défaut. D'où l'ordre de dessin :
1. terrain et objets, avec test et écriture de profondeur ;
2. ombre, avec test, sans écriture. Le coureur glisse sur une surface lisse (B-spline, `060144E0`) alors que le sol est fait de facettes : sur une bosse, planche et ombre passent dessous.
   `measure_sunk` (`scene_capture.cpp`) cherche les sommets situés sous la surface, puis où leur ligne de vue en ressort : c'est la distance dont coureurs, fantôme et neige sont rapprochés ensemble
   (40 unités au plus, en profondeur seulement). Le stencil garde ce qui est vu à chaque point, sol (0) ou décor (1) : rien n'est rapproché devant le décor. Ce qui est derrière une crête reste caché ;
3. rider : polygones triés comme l'original (clé 1 minimum, 2 maximum, 3 moyenne, 0 clé précédente), test contre la profondeur du **terrain**, sans écriture ;
4. rider de nouveau, en écriture de profondeur seule, pour la neige ;
5. fantôme (tout en trame) : profondeur seule d'abord, puis la face la plus proche à 50 %, sinon ses pièces arrière se verraient au travers ; l'autre rider reste trié avec le premier ;
6. neige et projections, avec test, sans écriture.

Point 0 d'une texture : transparent, donc fragment abandonné. Aucun objet en découpe (arbre, filet) n'a été vu dans ces quatre images : à vérifier.

### 7.4 Transparence
- **Trame** : seule l'ombre l'utilise en course ; son mot `8000` donne un noir opaque un point sur deux (`CMDPMOD` = `01C0`, relevé 2658). À haute définition, la remplacer par un noir à 50 %. Option « trame d'origine ».
- **Demi-transparence** : aucune vue `[E3]`. Si elle apparaît dans une scène non testée, le mode de la commande (`CMDPMOD`, bits 0-2) la signale, et la scène reste au niveau A.
- **Brume** : mélange, pas transparence. Pour les polygones dont `CMDCOLR` a le bit 14 : taux du tronçon `min(31, |z nœud - z caméra + 100| / 40)`,
  ou 16 si `06080320` n'est pas nul. Par défaut, taux par tronçon comme l'original ; option continue, au même calcul avec le z du pixel.
  L'original envoie les taux avec une image de retard ; on ne reproduit pas ce retard.
- **Fondus** : décalages de couleur A (ciel) et B (sprites), appliqués après le mélange, dans les deux niveaux.

### 7.5 Ciel
Plan 2D, et non sphère : garder cette nature. Formule corrigée par la contre-vérification, avec les 65 536 pas d'un tour :

```
Mx = yaw / 64 - 176                                one turn = 1024 dots, modulo 1024
My = 32 * (1 - cos(yaw)) + pitch / 64 + 256 - 112
rotation about the screen centre by -roll (matrix terms B / A of the VRAM table), scale 1
```

**Preuve** `[E11]` : sur les deux images où la mémoire et la VRAM datent du même moment, écart de 0,000 en `Mx`, 0,003 en `My` et 0,004° au plus en rotation,
dont une avec lacet, tangage et roulis tous non nuls. Sur quatre autres, `My` s'écarte de 0,6 à 2,8 points : HYPOTHÈSE, la VRAM y a une image de retard.

- Ne pas relire les valeurs en VRAM : elles peuvent dater d'une autre image. Les prendre aux crochets `0604A724` et `0604A744`, et vérifier la formule contre elles.
- `06018148` et `0601D67E` appellent aussi ces fonctions (menus, autre écran) : la formule ne vaut que pour l'appel venu de `0600FE94`.
- En 16:9, la largeur passe de 352 à 469 points, sans répétition visible (le plan se répète à 1024).
- Un quart de tour fait défiler 256 points alors que l'écran en montre 352 pour 90° : le ciel glisse par rapport au relief, dans l'original aussi. On le garde.
- Taux de mélange : dernier appel de `0604A6DC` avec l'indice 5.
- Le jeu fait défiler le ciel une image avant d'afficher le relief qui va avec (registres du VDP2 tout de suite, VDP1 au changement de tampon). Ici ciel et relief d'une même image sortent ensemble : ce retard d'une image n'existe plus.
  Mesuré au départ du parcours 2 : relief égal à l'image du VBlank 2232 et ciel à celle du 2228, 93,8 % des points à elles deux.

### 7.6 Affichage tête haute
- Dans la liste VDP1, tout ce qui suit la **seconde** commande de fenêtre utilisateur est l'affichage tête haute : 50 sprites en Russie, 58 aux U.S.A. (contre-vérification, fait 10).
- Le dessiner avec la passe du §6.2 dans un second `R16UI`, puis l'afficher par-dessus la 3D, en 4:3 centré. Aucun texte à reconnaître, toutes langues et tous écrans compris.
- S'il n'y a pas de seconde fenêtre (démo), le calque est vide.
- Panneaux (crédits de l'ouverture) : un rectangle droit d'au moins 88 x 56 points qui touche un côté de l'écran 4:3 est prolongé jusqu'au bord de la fenêtre par sa dernière colonne de texels ;
  les autres éléments restent coupés aux côtés de l'écran 4:3, comme dans le jeu.
- En écran large, les temps et les points de la descente (`BEST TIME`, `TOTAL TIME`, `TRICK PTS.`) sont décalés jusqu'au bord gauche de l'image, avec la marge du jeu (24 points). Demandé par l'utilisateur.
  Ils sont reconnus par la fonction qui les écrit : `060143CC` appelée depuis `060100E8` (temps) ou `0600E24C` (points) ; le crochet `0604A77C` note le milieu et la texture de chaque lettre, retrouvée ensuite dans la liste VDP1.
  Tout le reste (décompte, noms des figures, résultats, menus) est centré dans le jeu et reste à sa place. En 4:3, rien ne bouge.

### 7.7 Neige
245 flocons par image, envoyés dans un ordre fixe : le rang d'appel sert d'identité. La file n'en garde que 57 à 102, le jeu ayant écarté ceux hors écran `[E6]` : seul le crochet
à l'entrée de `0604ABD6` donne une identité stable. Ne pas interpoler un flocon qui saute (il revient de l'autre côté de la caméra).
La règle de taille du sprite n'est pas lue (question Q4).

## 8. Interpolation à 60 images/s et plus

**Principe.** Le jeu garde ses 30 pas par seconde. Entre deux images fermées `k` et `k+1`, l'affichage calcule une image intermédiaire à la cadence de l'écran :
1. `monde = vue⁻¹ x matrice` pour chaque modèle, dans les deux images ;
2. caméra : position de l'œil linéaire, rotation sphérique ; objets : translation linéaire, rotation sphérique, échelle linéaire ;
3. recomposer, puis dessiner. Le ciel interpole lacet, tangage et roulis par le plus court chemin.

La proportion vient du temps machine (`closed_vblank`), car une image dure 2, 3 ou parfois 4 VBlanks.

**Preuve** `[E6]`. Sur 25 images de course en virage, chaque image est recalculée depuis ses deux voisines, puis comparée aux vraies matrices. Erreur à l'écran, en points de 352 x 224 :

| Partie | Image répétée (médiane / 95 %) | Interpolée (médiane / 95 % / maximum) |
|---|---|---|
| Terrain lointain | 6,30 / 11,3 | **0,06** / 0,13 / 2,0 |
| Terrain proche | 5,96 / 18,4 | **0,14** / 0,38 / 1,6 |
| Rider | 0,63 / 1,65 | **0,07** / 0,36 / 1,0 |

L'essai enjambe deux pas au lieu d'un : l'erreur réelle devrait être plus faible. Mélanger directement les matrices donne 0,15 au lieu de 0,06 pour le terrain.
Conditions : virage régulier de 2,3° et 12,5 unités par image ; ni saut, ni chute, ni caméra de replay.

**Appariement.** Clé = (type, PDATA d'origine, numéro de rider, rang). Les 24 passages d'une image à l'autre ont la même liste de clés dans le même ordre `[E6]`.
Modèle sans correspondant : dessiné tel quel s'il apparaît, plus dessiné s'il disparaît. Un tronçon n'a pas besoin d'historique : sa position est celle de son nœud.

**Coupures.** Pas d'interpolation si la scène ou le parcours change, ou si la caméra fait plus de 80 unités, ou plus de 30 et plus de 2,5 fois son chemin de l'image d'avant, ou si un de ses axes tourne de plus de 26° environ en une image ; le ciel suit la même décision.
La phase (`0607FED8`) ne compte pas : départ, pause et arrivée gardent la même caméra, et les traiter en coupures figeait l'image trois VBlanks.
La durée attendue de l'image est la plus longue des deux dernières, un VBlank de plus que la dernière au maximum : une suite 2, 3, 2, 3 reste régulière.
Mesuré : 21 unités au plus par image en jeu normal, 37 au moins à une coupure ; la seule limite de 80 en laissait passer quatre.
**Mesure.** Le jeu fait un pas par image, quelle que soit sa durée : l'image du milieu se compare à mi-chemin, pas au prorata des VBlanks (`scene_error`).
**Ralenti.** Le jeu fait un pas une image sur deux (`060092E4`, drapeau `06080324`). Le pas est étalé sur les deux images, sinon tout avance et s'arrête tour à tour.
Le roulis de la caméra (EFF1 = ROL) et le ciel, eux, tournent à chaque image et gardent leur propre rythme (`Blend`).
**Clés.** Pièce de rider : son rang (le rider 16 change de modèle tous les quatre pas). Gerbe de neige : son emplacement (`060800A0`, 36 octets), sauf si son âge a diminué.
**Sauts de l'ouverture.** Le jeu dessine 32 à 80 vues sans attendre l'écran (`0600A198`) : seule la dernière serait complète, et l'image d'avant reste affichée.

**Miroir.** Un rider de 0 à 11 dont le champ +8 vaut 0 a un miroir en X (`06012658`), et chaque rider son échelle, 0,30 à 0,45 (table `060591BC`). Sa matrice a alors un déterminant négatif :
le programme mélange les colonnes, puis leur rend leur longueur, sans passer par une rotation, et n'interpole pas quand le signe change.

**Retard.** L'interpolation montre l'image `k` à la fermeture de `k+1`, soit 2 VBlanks après la sienne. Le chemin d'origine la montre environ 3 VBlanks après `[E9]`.
Le retard ne devrait donc pas dépasser celui du niveau A, dans le modèle de temps du runtime. L'extrapolation (0,13 de médiane sur une image entière, mais jusqu'à 4 points) reste une option.

**Ce qu'on ne fait pas.** L'option `--interp` du runtime interpole les commandes VDP1 après projection, avec appariement au plus proche : 20 à 23 ms de plus par VBlank `[E8]`. Elle ne sert ni de base ni de repli.

### Distance d'affichage

Le jeu envoie 8 tronçons au plus, sa brume est au maximum vers 1 240 unités, et il n'envoie que le décor à moins de 1 800 unités en z (`06015720`). Le parcours entier reste en mémoire : tronçons par la table
`06080980`, décor par la liste `060A4EB0` (compte par parcours en `060596B4`). `add_far` lit le reste et le dessine, sans rien écrire dans la mémoire du jeu. Le réglage `distance` (F5, 1 à 3)
multiplie ces limites et étire la brume d'autant. À 1, l'image est celle du jeu. Nœud de décor : x, y, z en +4, angles X, Y, Z en +16, +18, +20 appliqués dans l'ordre Z, Y, X, frère en +36, enfant en +40 ;
`SSS_GL_CHECK=1` compare les matrices ainsi refaites à celles que le jeu envoie pour le décor proche.

### Coureurs arrondis

Option `detail` (F7), éteinte au départ. Chaque côté d'une face devient une courbe perpendiculaire aux normales de ses deux bouts (triangles PN), et le milieu de la face suit (carreau de Coons), en 4 x 4 morceaux :
200 polygones par coureur deviennent 3 200 au plus. La courbe ne dépend que du côté : deux faces voisines gardent la même et rien ne s'ouvre. Un angle de plus de 100 degrés reste droit, et le renflement est limité à
11 % de la face la plus étroite. Les planches (pièces sans épaisseur) ne changent pas. Là où quatre faces se touchent, la courbe continue dans le côté d'en face : les normales seules soulevaient les anneaux d'un dôme (soucoupe).
Le véhicule (personnage 12) est une machine : ses angles de plus de 45 degrés restent droits. Une face courbe vue presque de profil est triée morceau par morceau (`gl_FrontFacing`), et non d'après sa forme plate : son bord manquait au contour. La physique n'en sait rien : tout est ajouté à la capture (`round_quads`).

Essayé sur le sol et le décor, puis retiré : aucune différence visible sur ITALY et ARTIFICIAL VALLEY (cas `race0` et `race7` de `test_scene.py`). Le sol dessiné par le jeu est déjà à 0,4 ou 0,5 unité en moyenne de la surface de glisse (`060144E0`, fichiers `COURSE0` et `COURSE7`) ; courbé ainsi, il s'en
éloignait pour deux côtés sur trois. Ses facettes se voient par la texture étirée, pas par la forme.

### Relief de la neige

Option `relief` (F8), éteinte au départ. Aucun polygone ajouté : le sol reçoit une lumière de côté et un grain, calculés par point de l'écran (`lit`, `slopes`).
- **Forme** : `ground` calcule une fois par parcours les normales de tous les tronçons (table `06080980`), adoucies d'une face et d'un tronçon à l'autre. Les points de couture diffèrent de quelques centièmes dans les données : ils sont soudés à 0,05 unité près.
- **Ce qui n'est pas du sol** : sapins et clôtures font partie des tronçons. Une face dressée (normale à moins de 0,35 en y) et visible des deux côtés, ou libre sur deux côtés au moins, n'a pas de relief.
- **Grain** : une image de pentes de 256 x 256, faite au démarrage par du bruit (rien ne vient du jeu), posée dans le monde en deux tailles, 32 et 256 unités, selon les trois axes : pas d'étirement sur les murs.
- **Couleur** : seuls les tons clairs changent (canal le plus bas entre 0,40 et 0,70) ; roche, eau, ARTIFICIAL VALLEY, ASTRO PIPE et le parcours d'astéroïdes restent tels quels. La brume efface l'effet, et le fondu au noir est appliqué après lui.
- La direction de la lumière est un choix, la même partout : elle ne vient pas du jeu.

### Ombre du coureur

Le jeu pose un disque de huit triangles (`06058DB4`, rayon 6,3), plus petit qu'une planche (22 unités). À la place, avec les textures lissées (F3), `cast` dessine chaque coureur vu de dessus dans un carré de 128 x 128,
et `light_left` assombrit le sol et le décor dessous. Elle suit donc le terrain sans pouvoir s'y enfoncer, et tombe à la verticale : en l'air, elle montre toujours le point de chute. Seul ce qui dépasse la planche penche un peu à l'opposé de la lumière.
Elle s'adoucit et s'éclaircit avec la hauteur. Les faces dressées n'en reçoivent pas. Avec F3 éteint, et dans la comparaison au jeu (`SSS_SCENE_FLAT`), l'ombre d'origine reste.

## 9. Repli quand quelque chose n'est pas reconnu

| Situation | Détection | Réaction |
|---|---|---|
| Commande ou mode VDP1 hors du §6.1 | examen de la liste | cette liste est dessinée en logiciel, puis envoyée en texture |
| Configuration VDP2 hors du §6.1 | registres comparés au masque connu | composition logicielle de l'image |
| Modèle d'un appelant inconnu, PDATA valide | `PR` absent de la table | dessiné au niveau B avec les règles générales, et noté |
| PDATA invalide (indice ou adresse hors bornes) | contrôle à la mise en cache | modèle ignoré, scène au niveau A |
| Scène sans terrain ni menu 3D, mini-jeu | aucun appel de `060494C0`, et pas exactement un ciel avec des modèles | niveau A |
| Liste et file impossibles à apparier | contrôle du §4 | niveau A |
| Erreur OpenGL ou contexte absent | création et messages de débogage | rendu logiciel et affichage actuel (`SDL_Renderer`) |

- Le retour au niveau A dure **jusqu'au prochain changement de scène**. Passage à B seulement au début d'une scène, après deux images reconnues.
- Chaque repli est compté par cause et écrit dans le journal, avec adresse et valeur. Un repli silencieux serait un défaut caché.
- Une touche bascule A/B à tout moment, pour comparer.

## 10. Budget sur la Radeon R5 (A9-9425)

- Sonde existante `gl45_probe`, relancée : 3 000 quadrilatères palettisés en 1080p, **5,9 à 6,3 ms** par image `[E8]`. Ce n'est pas le jeu.
- La scène mesurée a environ 740 quadrilatères et couvre 1,01 fois l'écran en 16:9 (U.S.A.), sans compter ciel et calque. HYPOTHÈSE : 1080p à 60 images/s tient sous 8 ms.
- Le processeur et la carte partagent la mémoire. Le rendu échantillonne donc peu : une lecture de texel et une de palette par fragment.
- Anticrénelage : 2x ou 4x sur les bords, à mesurer ; repli par défaut en 1600 x 900 puis 720p si le temps dépasse 12 ms.
- Compositeur logiciel remplacé : 5,6 à 6,9 ms par VBlank économisés, sur deux cœurs `[E8]`. **Le coût du tracé VDP1 logiciel n'a pas été isolé** (question Q1).
- **Le jeu lui-même peut dépasser son budget** : de 11,6 à 18,5 ms par VBlank en course selon les passages et la charge `[E8]`. Aucun renderer ne corrige cela ; l'interpolation le masque seulement.

## 11. Jalons et tests mesurables

Un jalon n'est « terminé » que si son test passe et que ses captures ont été regardées.

| Jalon | Contenu | Test |
|---|---|---|
| **J0** Capture | crochets, paquets, statistiques, sans rendu | Paquets identiques à la file `060EE008` sur 100 images ; mémoire de travail identique avec et sans crochets au VBlank 2700 ; `test_race.py` et `test_replays.py 7` passent |
| **J1** Deux fils | jeu hors du fil SDL, fenêtre OpenGL 4.5, image logicielle affichée | Captures identiques à l'ancien chemin ; `compose` et `present` à 0 sur le fil machine (`SSS_PERF`) ; 10 minutes sans blocage ni erreur OpenGL |
| **J2** VDP2 GPU | passe du §6.3 | **0 pixel d'écart** sur les 26 images de `[E2]` et les 6 scénarios |
| **J3** VDP1 GPU | passe du §6.2 | **0 mot d'écart** sur les 30 relevés de `[E3]` ; compteur de repli à 0 sur ces scènes ; un relevé fabriqué avec Gouraud déclenche bien le repli |
| **J4** Niveau A complet | sans tracé logiciel, temps du VDP1 conservé | Mêmes images et mêmes dates de changement d'image que le rendu logiciel sur 3 000 VBlanks ; temps GPU au 99e centile sous 5 ms en 1080p |
| **J5** Géométrie native | terrain, rider, objets ; 352 x 224, 4:3, sans brume | Contre le VDP1 exact, sans neige, ombre ni affichage : couverture différente sous 2 %, hors trous du §12 ; au moins 97 % des pixels à moins de 40/255. Prototype : 98,0 à 98,6 % `[E10]` |
| **J6** Scène complète | brume, ciel, ombre, neige, calque | Brume égale au registre à 1 près ; `My` et `Mx` égaux aux valeurs des crochets à 1/16 de point sur 300 images avec virage et saut ; calque identique au niveau A au pixel près |
| **J7** Écran large, HD | 16:9, 1080p, anticrénelage | Centre 4:3 superposable au rendu 4:3 ; moins de 5 trous isolés par image sur 200 images ; 99e centile sous 12 ms |
| **J8** Interpolation | 60 images/s et plus | Essai `[E6]` rejoué dans le programme : médiane sous 0,2 point, 95 % sous 0,5 pour terrain et rider ; replays inchangés ; moins de 1 % d'images présentées en retard sur 5 minutes |
| **J9** Étendue | 12 parcours, 20 replays, deux riders, half-pipe | Aucun arrêt ; taux de repli par scène publié ; planches de captures A et B regardées une à une |

Ordre conseillé : J0 à J4, puis J5 à J8. J1 vient tôt car il conditionne la vitesse. J0 et J1 demandent l'accord des rôles Runtime et Recompilateur
(`game.toml`, `source/runtime`).

Les tests J2, J3, J5 et J8 lisent des relevés `--dump`, qui contiennent des données du jeu : les produire à la demande sous `logs/`, ne jamais les livrer.

## 12. Écarts voulus avec l'original

- **Trous au premier plan.** Au VBlank 2658, il manque environ 8 900 points en bas à gauche : deux polygones du tronçon 9, dont un traverse le plan de la caméra. Le ciel paraît au travers,
  visible dans la capture du jeu (`[E10]`). Le niveau B les remplit, le niveau A les garde. Cause non séparée : filtre `0600F8F8` (18 polygones envoyés sur 60) ou coupe de l'esclave.
  Présence sur console inconnue.
- Textures stables au lieu de glisser ; bords sans les points doublés du VDP1.
- Ombre continue au lieu de la trame, en haute définition.
- Une face étroite (câble, poteau) garde au moins un point d'épaisseur du jeu, comme le VDP1 ; sans cela le câble de l'hélicoptère du Canada disparaissait.
- Ombre posée sur le sol : le jeu aplatit ses hauteurs en 16 h / (|h| + 16) et compte sur l'ordre du peintre ; la forme d'origine est rétablie (`add_model`).
- Lignes fines et claires au loin (Astro Pipe) : fondues au lieu de rester à un point, car le VDP1 garde toujours le premier et le dernier texel.
- À 2x et 3x, le décor (arbres, cabanes) prend la brume du sol ; le jeu l'en exempte, ce qui ne se voit pas à sa distance.
- Terrain et décor plus loin que l'original, brume reculée d'autant (réglage `distance`, 2 par défaut).

**Contrôle.** `SSS_SCENE_FLAT=1` dessine la scène avec les textures étirées à l'écran comme le VDP1, un texel par point et la trame, et met en magenta les faces que le jeu coupe ou écrase
(derrière la caméra, ou coins au-delà de ±512 points). C'est ce que compare `test_scene.py` ; `--perspective` compare l'image du joueur.

Chacun de ces écarts a une option de retour à l'aspect d'origine, sauf les trous.

## 13. Risques

| Risque | Gravité | Réponse |
|---|---|---|
| Le fil machine dépasse 16,7 ms : jeu ralenti, quel que soit le renderer | haute | J1 et J4 d'abord ; profil du fil machine (rôle Runtime) |
| Le temps du VDP1 recalculé autrement change la cadence | haute | J4 compare les dates de changement d'image |
| Référence = runtime, pas console : une erreur commune passe inaperçue | haute | le dire partout ; captures de console si l'utilisateur en obtient |
| Deux parcours mesurés sur douze ; half-pipe et grotte peuvent différer | moyenne | J9 ; contrôle à chaque liste ; repli par scène |
| Pilote AMD ancien (20.10.44) | moyenne | sonde existante ; fonctions limitées à celles qu'elle a vérifiées ; Direct3D 11 prévu par `gpu` |
| Coutures entre quadrilatères voisins | moyenne | 24 trous isolés sur une image sur trois à 1x `[E10]` ; même découpage partout ; test J7 |
| Caméras de replay, chutes, sauts : interpolation fausse | moyenne | seuils de coupure, clé d'appariement, J8 rejoué sur les 20 replays |
| Lecture de la mémoire du jeu pendant qu'il l'écrit | moyenne | copie dans le crochet, jamais depuis le fil d'affichage |
| Objets en découpe et ordre du peintre | faible | mesurer `[E4]` sur un parcours avec arbres ; Nouvelle-Zélande regardée, sans défaut visible |

## 14. Questions ouvertes

1. **Q1.** *Répondu.* Le tracé logiciel coûtait 14 à 30 ms par image de course (`vdp1_test.py`), surtout en divisions. Réécrit à résultat identique, il coûte 3 à 5 ms
   par image, soit 1,4 à 1,9 ms par VBlank en course (`SSS_PERF`). J3 n'est plus urgent.
2. **Q2.** *Répondu.* Oui : `dots_until_exit` trouve la sortie par dichotomie, avec les mêmes cycles sur 318 listes.
3. **Q3.** Le tracé doit-il pouvoir être rendu instantané, pour tenir 30 pas/s sans ralentissement ? Les replays n'en souffriraient pas (ils comptent des pas), mais le rythme de jeu changerait. Choix de l'utilisateur.
4. **Q4.** *Répondu.* Taille à l'écran = points de texture x |taille| x `[GBR+104]` / z ; ancrage au centre. r4 = x, y, z, taille ; r5 = texture, mode, couleur, gouraud, direction.
5. **Q5.** Qui cache le polygone manquant du §12 ?
6. **Q6.** Fantôme et second rider : même PDATA que le premier ? La clé d'appariement en dépend.
7. **Q7.** *Répondu (session 8, demande de l'utilisateur).* Menus 3D (`06019124`) au niveau B : image sans sol, avec un ciel et des modèles, centre 176,112 ; les matrices du jeu y sont déjà
   vers la caméra. Les sprites à découpage utilisateur (bit 10 de CMDPMOD : titres, photo, noms, curseur) sont pris comme éléments 2D, par-dessus. Cas `choose` de `test_scene.py`.
8. **Q8.** Éclairage : le jeu n'en a pas en course. En ajouter un change l'aspect ; non prévu sans demande.
9. **Q9.** `prompt.txt` demande `documentation/RENDERER_DESIGN.md`. Ce fichier est à la place demandée par la tâche ; à copier ou à lier par le directeur technique.

## 15. Essais faits pour ce document

Programme : `build/study/saturn.exe`, sauf `[E8]`. Prototypes en Python (numpy, pillow), dans le dossier temporaire de la session, sous `rdesign/` :
ils ne sont pas dans le projet et peuvent disparaître. Relevés réutilisés : `build/vdp2-dumps` et les essais c, d, h de `verify-graphics.md`, plus `v2500`.

Entrée commune `I` : `800:START,806:,1150:START,1156:,1300:A,1306:,1450:A,1456:,1600:A,1606:,1750:A,1756:,1900:A,1906:`.
Entrée `V` (virages) : `I` puis `,2050:A,2056:,2400:LEFT,2440:,2500:RIGHT,2560:,2600:LEFT,2690:`.

| N° | Essai | Résultat |
|---|---|---|
| E1 | Forme fermée du §6.2 appliquée à la liste de 15 relevés, comparée au framebuffer du même relevé | 0 écart sur 15 |
| E2 | `--input I --vblanks 2160`, `--dump` et `--shot` aux VBlanks 450-452, 700-703, 908-911, 1001-1003, 1551-1554, 1701-1704, 2150-2153 ; compositeur du §6.3 comparé aux captures | 0 écart sur 17 ; 9 sans le bon framebuffer |
| E3 | Recensement des commandes et registres de 30 relevés (certains de même scène) | §6.1 |
| E4 | Même scène, ordre du peintre puis profondeur, quatre images | §7.3 |
| E5 | Géométrie de tous les tronçons de Russie (5 270) et des U.S.A. (6 774), en mémoire | §7.2 |
| E6 | `--input V --vblanks 2700 --watch 060EE008:060EF900 --watch-vblanks 2640:2700` ; file reconstruite pour 25 images | §8 ; les 8 tronçons d'une image s'accordent sur la vue à 0,000015 près |
| E7 | Octets de géométrie de trois images ; pages changées entre 19 relevés successifs (2646 à 2664) | §4 |
| E8 | `SSS_PERF=1 build/Release/saturn.exe`, entrée `I` puis `2050:A,2056:`, sans fenêtre, avec et sans `--interp` et `--shot` à chaque VBlank de 2601 à 2700 ; `gl45_probe` | par VBlank : machine 11,6 à 18,5 ms hors captures (un passage à 25,5) ; composition 5,6 et 6,9 ms ; avec `--interp` 27,3 et 28,6 ms. Machine partagée, mesures bruitées |
| E9 | `--input V --vblanks 2665 --dump 2646 à 2664 --watch 060EE008:060F4000` ; quadrilatères de chaque liste cherchés dans chaque file | §4 |
| E10 | Prototype : profondeur, tronçons entiers, 4:3 et 16:9, 1x et 3x ; comparé au VDP1 exact de trois images appariées | couverture différente de 711, 195 et 9 107 points (le trou du §12) ; 79 à 89 % des texels à moins de 16/255 et 98,0 à 98,6 % à moins de 40/255 |
| E11 | Formule du ciel contre la table `3FE00` de six images (parcours, caméra et VBlank différents) | §7.5 |

## 16. Non couvert

- Aucun code OpenGL écrit ni mesuré pour le jeu ; aucun shader compilé. Les preuves portent sur les **formules**, pas sur le pilote.
- Dix parcours, half-pipe, deux riders, fantôme, caméras de replay, chute, saut, résultats, options, mini-jeu, crédits.
- Neige, projections, ombre et ciel ne figurent pas dans le prototype du niveau B.
- Tailles d'écran autres que 4:3 et 16:9, plusieurs écrans, écrans à fréquence variable.
- Comparaison avec une console : aucune.
