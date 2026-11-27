# Chase H.Q. (ZX Spectrum 128K): ensamblado y análisis de escalado y FPS

Base: desensamblado SkoolKit de David Thomas, [dpt/ChaseHQ](https://github.com/dpt/ChaseHQ),
commit `dd1e13e`. Se analiza solo la versión 128K, que es la única desensamblada.

## 1. Ensamblado

| Paso | Resultado |
|---|---|
| `make pristine` (cinta TZX original → snapshot) | OK |
| `make skool asm z80 tap` (SkoolKit 10.2) | OK; la imagen 128K coincide con el original salvo los 4 bytes del *stub* `DI; JP entry_128k` en $7636, que el Makefile mete a propósito |
| Reensamblado independiente con **pasmo** de los 6 `.skool` (principal y bancos 1, 3, 4, 6 y 7) | **0 bytes distintos** en los 112 KB, una vez corregidos 5 defectos del desensamblado (ver 1.1) |
| `.z80` en Fuse 1.6 (128K) | Arranca, título y menú |
| `.z80` en el simulador Z80 de SkoolKit con teclado por guion (`tools/harness.py`) | Menú → teclado → título → radio "CHASE H.Q. MONITORING SYSTEM" → fase 1 conduciendo, con puntuación y curvas |
| `.tap` en Fuse | Funciona si se carga **sin** `--traps --fastload`. Con esas opciones la cinta sigue reproduciéndose y la demo sale corrupta; es un problema del emulador, no del ensamblado |

### 1.1 Defectos del desensamblado que salieron al reensamblar con pasmo

Ninguno afecta a `make z80/tap`, porque `skool2bin` ensambla la instrucción base
y no las sustituciones `@ssub`. Sí rompen el `.asm` que genera `make asm`:

1. `$ED8D`: `@ssub=LD HR,temp_keydefs - 1`. `HR` no es un registro; debe ser `LD HL,...`.
2. `$BB84`: usa la etiqueta `forked_road_exit_lanes_left`, que no existe; la buena es `forked_road_exit_left_lanes` ($E2E8).
3. `$BBB1`: lo mismo con `forked_road_exit_lanes_right`, que debe ser `forked_road_exit_right_lanes`.
4. `$E876-$E88B` (`hooks_128k`): la fórmula de reubicación `x - hooks_128k + all_hooks` es incorrecta. El código 128K se copia desde `load_stage_128k` ($F220) a $8014, así que debe ser `x - load_stage_128k + $8014`. Además `all_hooks` desaparece porque hay dos `@label` sobre $83B5.
5. `$892F`, `$9A14` y `$B95E`: `@ssub=LD HL,(etiqueta - n)`. Con paréntesis, cualquier ensamblador Z80 lo trata como carga indirecta (opcode $2A en vez de $21). Hay que quitar los paréntesis.

`tools/pasmo_build.sh` aplica las cinco correcciones sobre una copia temporal.
Se podrían enviar como PR al proyecto original.

## 2. Medición de FPS

Herramienta: `tools/harness.py`. Ejecuta el `.z80` en el `CSimulator` de
SkoolKit, en modo 128K, con interrupciones y contención (`--cmio`). Pulsa
teclas según un guion y cronometra cada vuelta del bucle de juego `ml_loop`
($8444) y cada una de sus 40 llamadas. Duración de un frame de vídeo:
70 908 T (128K, 50 Hz).

**Línea base: 346 000 T por tick ≈ 4,9 frames de vídeo ≈ 10,2 fps.**

Ticks por número de frames: 4 → 62, **5 → 278**, 6 → 10, 7 → 21.

El bucle **no se sincroniza con el vídeo**: no hay `HALT` ni contador de
frames. La duración del tick varía entre 4 y 7 frames, y como el avance por
tick es fijo, el juego da tirones.

### 2.1 Reparto del tiempo por tick (media, fase 1)

| Rutina | T-states | % |
|---|---:|---:|
| `draw_road` ($C452): carretera, franjas del suelo y fondo, línea a línea | 105 300 | 30,2 |
| `draw_scene_objects` ($8F5F): escenario y coches | 61 700 | 17,7 |
| `send_playfield` ($BC3E): copia del back-buffer $F000 a pantalla, 240×128 | 58 700 | 16,9 |
| `layout_road` ($B9F4): tablas de curva y de carriles | 56 300 | 16,2 |
| `animate_hero_car` | 18 100 | 5,2 |
| `drive_sfx` | 11 900 | 3,4 |
| resto (30 rutinas) | ~34 000 | ~10 |

Puntos calientes por instrucción (`tools/hotspots.py --fine`):
`ds_loop_16/14bytes` (copia a pantalla) 15,6%, `lr_init_loop` 6,7%,
`dr_road_lane_marking_loop` 5,9%, `pms_jumptable` (sprite enmascarado) 5,8%,
`dr_fill_left_stripe` 5,6%, `dr_edge_loop` 3,8%, y
**`sfx_cornering_delay1/2` 3,5% en curvas**. Esto último es el sonido de
derrape por *beeper*, hecho con espera activa (`DJNZ` sobre sí mismo), y se
usa incluso en modo 128K.

### 2.2 Experimentos "¿y si…?" (parches en memoria; la imagen no es válida, solo se mide el tiempo)

| Experimento | T/tick | fps |
|---|---:|---:|
| Base | 346 067 | 10,24 |
| Sin `send_playfield` (cota máxima del doble búfer) | 287 030 | **12,35 (+20%)** |
| Sin espera activa del derrape | 346 587 | 10,23 (sin cambio en la media; solo pesa en curvas largas) |

## 3. Escalado de gráficos: cómo funciona

- Cada objeto (coches, señales, árboles, vallas, farolas…) tiene un juego de
  **5 o 6 sprites pre-dibujados (LOD)**. Por ejemplo, el coche genérico mide
  48×30, 40×22, 24×15… hasta 8×1. Cada entrada LOD ocupa 7 bytes: ancho,
  flags, alto, bitmap y bitmap pre-desplazado 4 píxeles.
- Coches (`draw_hazard_sprites`, $AECF):
  `LOD = min(profundidad − 1, 10) >> 1`. Solo hay 6 tamaños, y el `SRL A` de
  $AEDC **tira la mitad de la resolución de profundidad**: las profundidades
  1-2, 3-4, … comparten sprite. Por eso los coches "saltan" de tamaño.
- Objetos "estirables", como postes y farolas (`draw_stretchy_object_common`,
  $9174): se componen de piezas, y la profundidad (0-10) indexa una tabla de
  10 pares (LOD, desplazamiento). Los postes crecen en vertical repitiendo
  segmentos.
- Posición horizontal: hay versiones pre-desplazadas 4 píxeles, así que la
  posición tiene precisión de medio byte.
- Memoria libre, medida como rachas de relleno de 64 bytes o más:
  bancos 1, 6 y 7 ≈ 2,6 KB cada uno; bancos 0, 2 y 5 < 0,5 KB; banco 3, 0 KB.
  El banco 4 está lleno de muestras de voz. Los LOD de cada fase se copian a
  la RAM principal ($5C00-$7FFF), que está llena.

## 4. ¿Se puede mejorar? Propuestas ordenadas por relación beneficio/esfuerzo

### FPS / fluidez

1. **Ritmo de frames fijo (recomendado, esfuerzo bajo).** Incrementar un
   contador en la rutina de interrupción IM2 y, al final de `ml_loop`, esperar
   con `HALT` hasta que hayan pasado 5 frames. Se pasa de 10,2 fps irregulares
   (4-7 frames por tick) a **10 fps constantes**. No es más rápido, pero
   elimina los tirones; en un juego de velocidad la regularidad se nota más
   que un 2% de fps. Alternativa adaptativa: elegir 4 o 5 frames según la
   carga, con histéresis.
2. **Derrape por AY en vez de beeper (esfuerzo bajo).** En 128K, sustituir
   `sfx_cornering` ($8A0F) por ruido en el canal AY. Recupera hasta un 3,5%
   en las curvas, que es justo cuando más se cargan los sprites, y quita el
   tirón asociado.
3. **`layout_road` solo para las filas visibles (esfuerzo medio).** Hoy
   interpola siempre 104 filas de las tablas centro, centro-izquierda y
   centro-derecha (`lr_init_loop`), aunque el horizonte o una colina tapen
   parte. Recortar el bucle con la altura recortada del horizonte, que ya
   calcula `build_height_table`, ahorraría proporcionalmente; el 16% total de
   `layout_road` es la cota. Hay que respetar la cadena de acarreo entre
   iteraciones (`SBC` sin `AND A` previo) para no cambiar ni un píxel.
4. **Pequeñas mejoras de bucles.** La multiplicación por suma repetida en
   `doc_multiplier` ($93A9) se puede sustituir por desplazamientos o una
   tabla. `build_curve_table` ronda el 8,6%. Cada una da entre un 1% y un 3%.
   El código de Ocean ya usa PUSH/POP y auto-modificación, así que no hay
   ganancias grandes "gratis".
5. **Doble búfer con la pantalla sombra del 128K (banco 7).** Es la mayor
   ganancia medida: **+20% (≈12,3 fps)**, y además quita el *tearing*. El
   back-buffer ya tiene el mismo formato que las dos terceras partes
   inferiores de la pantalla, así que se podría dibujar directamente en $C800
   paginando el banco 7 o el 5 de forma alterna. Pero **no es viable sin una
   reestructuración grande**:
   - mientras uno de esos bancos ocupa $C000-$FFFF, ahí no puede haber código
     ni tablas de dibujo, y hoy están `draw_road`, las tablas $E3xx-$EExx, la
     tabla de bits invertidos $EF00 y el back-buffer;
   - el banco 7 contiene datos de fase en $C000-$DAFF;
   - el marcador ($4000-$47FF) habría que mantenerlo en las dos pantallas;
   - la RAM libre total no da para reubicar 12-16 KB.

   Solo sería abordable comprimiendo datos de fase o reescribiendo el motor
   (por ejemplo, a partir del port en C del mismo proyecto).

### Escalado

6. **Usar toda la resolución de profundidad para elegir el LOD (esfuerzo
   bajo).** Cambiar el `>>1` de $AEDC por una tabla de 11 entradas
   profundidad→LOD ajustada a ojo, sin coste de CPU ni de memoria. No añade
   tamaños, pero permite repartir mejor los cambios, por ejemplo dando más
   pasos a los tamaños cercanos, que es donde el salto se nota.
7. **Escalado vertical intermedio por duplicación o salto de filas (esfuerzo
   medio).** El trazador enmascarado ya recorre el sprite fila a fila
   (`pms_jumptable`). Un DDA de filas permitiría dibujar el LOD n con una
   altura intermedia hasta la del LOD n−1. Cuesta unos 10-15 T por fila y
   0 bytes, y la altura crecería de forma continua; el ancho seguiría a
   saltos de 8 píxeles.
8. **LODs intermedios solo para el coche perseguido (esfuerzo medio-alto).**
   Hacen falta unos 300 bytes por tamaño extra. Caben en los ~2,6 KB libres de
   los bancos de fase, pero el trazador escribe en $F000, que está en la zona
   paginada, así que habría que copiar el LOD a un búfer en RAM fija antes de
   pintarlo (unos 6 000 T por coche y tick, alrededor del 2%). Para todos los
   vehículos no hay memoria.
9. **Escalado en tiempo real** (calcular el sprite al vuelo): descartado en un
   Z80 a 3,5 MHz con este presupuesto; costaría varias veces el tick actual.

## 5. Reproducir

```bash
pip install skoolkit && sudo apt-get install pasmo fuse-emulator-sdl spectrum-roms
./build.sh
Z=work/ChaseHQ/Speccy/build/ChaseHQ-128K.z80
python3 tools/harness.py $Z out --cmio              # fps + reparto por rutina + capturas .scr
python3 tools/harness.py $Z out_nsp --cmio --poke 0x84BC,0 --poke 0x84BD,0 --poke 0x84BE,0
python3 tools/hotspots.py $Z work/ChaseHQ/Speccy --fine   # puntos calientes por instrucción
fuse-sdl --machine 128 $Z
```

El guion de teclas por defecto es: ENTER (opciones) → 4 (teclado) → Y → N
(marcha/fuego, empezar y saltar la radio) → A (acelerar) → L (girar). Se
cambia con `--keys frame:duración:TECLA,...`.
