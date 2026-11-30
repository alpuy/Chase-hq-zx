# Chase H.Q. para ZX Spectrum Next: fase 1

Es un parche sobre el juego 128K, no una reescritura. El script
`tools/next/build_next.py` toma la imagen que genera `build.sh`, le aplica los
parches y produce `work/next/ChaseHQ-Next.nex`. En el repositorio no hay nada
del juego: los LOD nuevos se generan en tu máquina a partir de tu propia build.

```bash
./build.sh                                  # juego 128K verificado
python3 tools/next/build_next.py            # -> work/next/ChaseHQ-Next.nex (bloqueo 5)
python3 tools/next/build_next.py --lock 3   # variante más rápida, ver "FPS"
python3 tools/next/next_harness.py work/next/ChaseHQ-Next.nex out   # prueba sin pantalla
```

## Qué cambia

| | 128K original | Next, fase 1 |
|---|---|---|
| CPU | 3,5 MHz | **28 MHz siempre**. Los efectos de *beeper* suenan en el segundo AY y las voces llevan el retardo por muestra escalado (ver fase 2) |
| Coste de un tick | 4,9 frames de media, entre 4 y 7 | 0,6-0,9 frames |
| Ritmo | 10,2 tick/s, irregular (tirones) | **10 tick/s exactos**: 5 frames por tick en 392 de 393 ticks |
| Tamaños de coche (LOD) | 6 entradas, solo **4 tamaños distintos** (las profundidades 1-2, 3-4… comparten sprite y las entradas 3-4 y 5-6 repiten bitmap) | **11 tamaños**, uno por paso de profundidad; 7 son nuevos y se generan en la build |
| Memoria extra | ninguna | 16 KB de RAM mapeados sobre la ROM ($0000-$3FFF) por fase, en las páginas 16-27 |

### Cómo está hecho

- **RAM sobre la ROM.** MMU0/MMU1 (NextReg $50/$51) mapean RAM en
  $0000-$3FFF. Ahí van el código nuevo (unos 270 bytes) y, por fase, las tablas
  de 11 LOD con sus bitmaps (5,5-6,7 KB). Verificado con un simulador que
  registra cada escritura: en 16,5 millones de instrucciones (carga de fase,
  radio y conducción) el juego no escribe nunca en $0000-$3FFF y no llama a la
  ROM.
- **Bloqueo de frames.** El juego juega con las interrupciones desactivadas,
  porque sus rutinas de dibujo mueven SP, y su back-buffer pisa el vector IM2.
  Así que no se pueden contar frames con interrupciones. En su lugar se sondea
  la línea de raster de la Next (NextReg $1E/$1F) y se cuentan las vueltas de
  pantalla. La lectura de los 9 bits se repite si cambia a mitad, y solo cuenta
  como vuelta una caída de más de 128 líneas.
- **LOD.** El parche en `draw_hazard_sprites` ($AED5/$AEF6) guarda la
  profundidad completa (0-10). Si la tabla LOD del coche está en la RAM nueva
  (dirección < $4000) se usa ese índice completo; si no, el original
  (profundidad/2). Las vallas, los rodadores y la demo no cambian. Al cargar
  cada fase, `ldtramp` mapea las páginas de esa fase y apunta
  `lods_perp_car`/`lods_vehicles` ($5D10-$5D19) a las tablas nuevas. La entrada
  0 de cada tabla es idéntica a la original, porque la pantalla de radio la
  usa.
- **Sprites intermedios.** La altura se interpola en escala logarítmica entre
  los tamaños originales distintos. Cada sprite nuevo se reduce con filtro de
  caja desde el original inmediatamente mayor, recortado a su contenido. Se
  guarda enmascarado (bordes transparentes) y con su versión pre-desplazada
  4 px, como los LOD pequeños originales.
- Variables en $7F8D-$7F94, 8 bytes que el desensamblado marca como no usados.
  Verificado que el juego no los escribe.

## FPS: el límite real no es la CPU

A 28 MHz sobra potencia: un tick cuesta menos de 1 frame. Pero toda la lógica
del juego avanza **un paso fijo por tick**: aceleración, giro, avance por el
mapa, tráfico, saltos, humo, animaciones e incluso el reloj (15 ticks = 1
"segundo"). Más ticks por segundo significa un juego más rápido.

| `--lock` | fps | velocidad del juego |
|---|---|---|
| 5 (por defecto) | 10 constantes | original |
| 4 | 12,5 | ×1,25 |
| 3 | 16,6 | ×1,7 |
| 2 | ~22-25 | ×2,2-2,5 |

Medido con `next_harness.py`, que modela un frame de 28 MHz como 8 × 70 908 T.

## Fase 2: 50 fps a la velocidad original

```bash
python3 tools/next/build_next.py --k 5 --out work/next50     # -> 50 fps
python3 tools/next/validate.py work/next/ChaseHQ-Next.nex work/next50/ChaseHQ-Next.nex
python3 tools/video.py work/next/ChaseHQ-Next.nex work/next50/ChaseHQ-Next.nex fase2.mp4
```

Con `--k 5`, cada tick original se reparte en 5 frames y el bucle avanza un
paso por frame (bloqueo 1). Las 40 llamadas de `ml_loop` se clasificaron
midiendo con un simulador qué memoria escribe cada una:

- **Cada frame, escalado 1/K.** `read_map` avanza la carretera con
  velocidad/K: se parchea `LD DE,(speed)` en $BE08 y el resto se acumula, así
  que `fast_counter` (la fracción de casilla) también avanza suave.
  `advance_hazard` mueve cada coche con su velocidad relativa/K (parche en
  $ADBE, con el resto acumulado por coche). La comprobación de saltos sigue
  leyendo la velocidad real.
- **Cada frame, sin escalar.** Rutinas de dibujo que solo usan temporales y
  tablas derivadas: `build_height_table`, `layout_road`, `draw_road`,
  `layout_objects`, `prepare_tunnel`, `draw_scene_objects`, `transition` y
  `send_playfield`.
- **Una vez por tick original (fase 0).** Toda la lógica: teclado, reloj,
  marchas y aceleración, aparición de tráfico, contadores, sirena y efectos,
  horizonte, helicóptero, partículas, choques con el escenario, puntuación,
  marcador, chatter y bifurcaciones. Además, los manejadores de cada coche
  (IA, golpes) se filtran en $AEC8.
- **`animate_hero_car`** dibuja el coche en cada frame. En los frames
  intermedios se guardan y restauran los 23 bytes de estado que escribe:
  velocidad y posición durante los trompos, giro y animación.
- **`move_hero_car`** se ejecuta una vez por tick, pero su cambio en
  `road_pos` (giro y empuje de las curvas) se reparte en los 5 frames. Al
  llegar el siguiente tick la posición es exactamente la original.
- Las variables nuevas ocupan $7F8D-$7FEC, dentro de 115 bytes que el
  desensamblado marca como no usados y que el juego no toca en una sesión
  completa registrada.

**Resultados en el simulador:**
- 1964 de 1965 pasos duran exactamente 1 frame.
- En un vídeo de prueba, el área de juego cambia 48 veces por segundo frente
  a 10 en la fase 1.
- `validate.py` muestra reloj, velocidad, distancia y **puntuación idénticos**
  a la fase 1 durante los primeros ~14 s de carrera. Después la partida
  diverge cuando un choque ocurre en otro instante, pero los ritmos se
  mantienen (mismo reloj por segundo real y la misma distancia ±1%).
- Coste por frame: 0,55-0,67 frames a 28 MHz, más ~0,3 en el frame de lógica
  por el sonido a 3,5 MHz (≈0,9 en total; esto se eliminó después, ver más abajo). Si un frame se pasa, ese
  paso dura 2 frames y no se rompe nada.

**Horizonte y tráfico suavizados:**
- **Horizonte, parte horizontal.** El original mueve el fondo a saltos de
  4 px: valor 0-19, con una copia normal y otra desplazada 4 px. Ahora
  `scroll_horizon` se ejecuta en cada frame con su propia cuenta atrás en
  frames (contador de 16 bits que sustituye al `DEC` de $B86E), y `draw_road`
  dibuja el fondo desde una de 8 copias desplazadas 0-7 px. Las copias se
  generan por fase en $3000-$37FF de la RAM extra, cada una en su página.
  La posición en píxeles interpola entre pasos (parche en $C7E9; el
  `LD A,x` de $C7E7 se conserva porque `scroll_horizon` escribe su operando).
  Con desplazamiento fino 0, el dibujo coincide byte a byte con el original
  (verificado para los 20 valores y las 24 filas). Medido: el fondo se mueve
  en 240 frames de 1400, a saltos de 1 px, frente a 60 de 4 px.
- **Horizonte, parte vertical.** Ya dependía de la distancia (`fast_counter`),
  así que basta con ejecutarla en cada frame. Recibe en A' el valor que deja
  `move_hero_car`, que se guarda en el frame del tick y se reinyecta en los
  demás.
- **Tráfico.** Los coches se deslizan de lado ±5 por tick cuando la carretera
  pierde carriles; el perseguido, al cambiar de carril. Tras cada manejador,
  el cambio del campo +5 (`horz_pos_on_road`) se reparte en los 5 frames. Si
  otra rutina lo modifica entretanto (por ejemplo, el hueco se reutiliza para
  otro coche), lo pendiente se descarta. Medido forzando un cambio de carril:
  1 px por frame (148, 147, 146…) en lugar de 5 px cada 5 frames, con la misma
  trayectoria.
- Reloj, velocidad, distancia y puntuación siguen siendo idénticos a la
  versión de 10 fps hasta el primer choque. Coste por frame: media 0,57,
  máximo 0,68, sin contar el sonido.

**Temblor lateral de los objetos:**
- **Causa.** `build_curve_table` usa dos tablas de perspectiva
  (`persp_x_scale_right` $E6B0 y `persp_x_delta_left` $E760, 8 × 22 bytes)
  con una variante por cada octavo de casilla de carretera, según los 3 bits
  altos de `fast_counter`. Sus redondeos no encajan entre variantes. En una
  recta, el borde de la carretera en una fila fija se mueve ±1-2 px, y al
  cambiar de casilla la X de un objeto salta hacia atrás o hacia delante
  (diente de sierra). A 10 fps no se notaba; a 50 fps sí.
- **Corrección principal: interpolar los objetos** (`bh_wrap` y `ds_wrap`).
  En cada frame se ejecutan `build_height_table`, `layout_road` y
  `layout_objects` una vez más con `fast_counter` = 0, es decir, la
  geometría alineada con la casilla, que es coherente consigo misma. Los 80
  bytes de posiciones se guardan en una página libre de la Next mapeada un
  momento en $6000-$7FFF (MMU3). Justo antes de `draw_scene_objects`, cada
  objeto se coloca en `fase0[k] + (fase0[k-1] − fase0[k]) × fast_counter / 256`,
  deslizándose de forma continua de una casilla a la siguiente.
  - Esa pasada restaura lo que toca: `fast_counter`, el estado del scroll de
    color del horizonte ($E34B-$E34D) y los acumuladores de bifurcación
    ($A16D, $A267). Comparando la memoria con y sin pasada en 300 frames no
    queda ninguna diferencia.
  - La detección de choques sigue usando las posiciones originales del juego,
    porque se interpola después de ella.
  - Si no hubiera posiciones de referencia de este frame, se reutilizan las
    del anterior, desplazadas si la carretera ha avanzado una o dos casillas.
- **Todo a 28 MHz, sin excepciones.**
  - Los 9 efectos de *beeper* (choques, golpes, derrape, "tit", "bip",
    "bow") bloqueaban la CPU entre 16 y 102 ms, porque el sonido lo genera la
    propia CPU. Ahora suenan en el segundo AY de la Next (TurboSound, que se
    activa en el arranque con NextReg 8 bit 1). El salto de $8937 lleva a
    `sfx_ay`, que programa ruido o tono con barrido de periodo y caída de
    volumen; `ay2_tick` los actualiza cada frame sin coste de CPU.
  - Las duraciones siguen las medidas de los originales en el simulador.
    **El timbre es una aproximación con el AY**, no idéntico al del
    *beeper*.
  - Las voces se reproducen a 28 MHz: el retardo por muestra de
    `play_speech_128k` (fuente $F38E, reubicada en $8182) pasa de 19 a 256
    iteraciones. Con la cuenta de ciclos, la frecuencia de muestreo queda un
    ~1 % por encima de la original. Hay que confirmarlo en una Next real,
    porque a 28 MHz puede haber ciclos de espera de memoria.
- **Además**, `tools/next/fix_perspective.py` reajusta esas tablas
  ejecutando el código del juego sobre una recta llana en las 8 variantes:
  34 de 352 bytes, ±3 como mucho. Esto reduce el temblor de los propios
  bordes de la carretera.
- **Desplazamientos laterales del tick.** Además de lo que mueve
  `move_hero_car`, `animate_hero_car` también desplaza el coche de lado en el
  frame de tick (derrapes, choques), hasta ~20 unidades de golpe. Ese cambio
  también se reparte ahora en los 5 frames.
- **Histéresis de 1 px.** Cuando el movimiento real de un objeto es casi nulo
  (en una curva, el objeto se aleja del centro mientras la carretera se
  desplaza en sentido contrario), el redondeo lo hacía alternar entre dos
  píxeles. Ahora un paso de exactamente 1 px contra la dirección anterior no
  se dibuja; uno mayor o en el mismo sentido, sí. El estado se guarda por
  casilla física de carretera en la página auxiliar y solo afecta a lo que se
  dibuja.
- **Resultado medido** (600 frames con curvas y giros): los cambios de sentido
  de la X de los objetos bajan de 188 a 2. Esos 2 son giros reales de 2 px
  (la curva arrastra un objeto que se alejaba hacia el otro lado). Trabajo por
  frame: media 0,76, máximo 0,87; ningún frame se pasa y no se ejecuta nada a
  3,5 MHz. La partida coincide con la versión de 10 fps con el mismo sonido
  hasta el primer choque. Al no bloquearse ya con los efectos de sonido, se
  separa antes de la referencia antigua de 10 fps, que sí se bloqueaba.

```bash
python3 tools/next/fix_perspective.py                # -> work/next/persp_fix.bin (opcional)
python3 tools/next/build_next.py --k 5 --persp-fix work/next/persp_fix.bin --out work/next50
python3 tools/video.py work/A.nex work/B.nex cmp.mp4 --zoom   # área de juego ×3
```

Las tablas ajustadas se derivan de tu build y no se suben al repositorio.

**Aproximaciones que quedan:**
- El helicóptero y las partículas de tierra siguen a 10 Hz.
- Algunas animaciones internas del dibujo (transiciones de pantalla, restos al
  embestir) van 5 veces más rápidas.
- La espera de la voz de inicio de fase ($8502) se acorta.

Los choques con coches y escenario se comprueban solo en la fase 0, como en
el original, pero sobre posiciones que ya no coinciden al píxel. Por eso las
partidas divergen tras un choque.


## Escalado de árboles, arbustos, postes y farolas

**Cómo lo hacía el juego.** Cada pieza de escenario tiene una tabla de tamaños
(LOD) y 10 pares (desplazamiento horizontal, sprite), uno por profundidad.
- Las profundidades van de dos en dos, así que hay unos 5 tamaños.
- Todo lo que está más allá de la profundidad 10 usa el más pequeño.
- La profundidad es el número entero de casilla, así que el tamaño solo cambia
  al cruzar de casilla (cada 12-24 frames).
- El desplazamiento ancla el borde del sprite más cercano a la carretera, así
  que el otro borde salta al cambiar de tamaño.

**Ahora:**
1. **Profundidad continua.** Casilla − `fast_counter`/256, convertida en
   30 niveles: medio paso hasta la profundidad 10 y uno por casilla de 11 a 20
   (`calc_q`, `calc_frac`). Ganchos en $9193, $91BA, $927C y $92E5.
2. **Más tamaños.** La build amplía cada pieza (`scenery_parts`,
   `expand_part`). Los sprites originales se usan en su profundidad y entre
   ellos se generan intermedios: altura interpolada en 1/profundidad,
   reducción con filtro de caja, enmascarados y con su versión desplazada
   4 px. Una caché por fase evita repetir sprites que comparten la izquierda y
   la derecha. Cada fase tiene una página de 8 KB más para esto (bancos
   14-18), mapeada en $2000-$3FFF solo mientras se dibujan los objetos
   (`ds_map`, también en la demo y en la escena de escape). Si una pieza no
   cabe con sprites nuevos, se amplía con los originales y conserva los puntos
   1 y 3; afecta a 2 piezas de la fase 3 y a 3 de la fase 5.
3. **Centro anclado.** Cada nivel guarda la posición prevista del centro del
   contenido del sprite. Al dibujar, `part_off` desliza el desplazamiento
   hacia el del nivel vecino según la fracción de profundidad y lo entrega en
   un par temporal en RAM, así que el centro avanza de forma continua. El
   centro se calcula con los píxeles reales y según el lado (izquierdo o
   derecho) que dibuja cada pieza. Las señales (rutinas simples) usan los
   niveles, pero todavía sin este deslizamiento.

**Modo por defecto: `--scenery-sprites fromnear`.** Tras ver los resultados,
los sprites intermedios ya no mezclan los dibujos del juego: el dibujo
original más grande se usa tal cual para la distancia más cercana y todos los
demás tamaños se generan directamente a partir de él. Se reducen con la escala
de perspectiva del propio juego (`persp_y_scale` $E600, la misma con la que se
estiran troncos y postes) por vecino más próximo, que conserva el punteado y
los bordes. La separación respecto al borde de la carretera sigue esa misma
escala, así que el objeto mantiene su forma y proporción en todos los tamaños.
Otros modos: `original` (solo los dibujos del juego, con profundidad continua
y anclado), `nearest` y `box` (intermedios desde el dibujo inmediatamente
mayor).

**Objetos de borde como un único sprite (por defecto; `--no-compose` lo
desactiva).** En el original, árboles, postes y edificios son una pila de
piezas: unas de alto fijo y otras que se estiran repitiendo filas hasta una
fracción de la escala de perspectiva. Por eso, al acercarse, el árbol se
alargaba desde el centro. Ahora la build (`compose.py`) monta cada objeto una
sola vez tal como el juego lo dibuja a la distancia más cercana. El resultado
es una imagen de hasta 64 px de ancho y 200 de alto, en la que solo se
conserva como opaca la tinta de las piezas sin máscara. A partir de esa imagen
genera los 30 tamaños escalando por igual en alto y ancho, con la escala de
perspectiva del juego y por vecino más próximo. Así ninguna parte se estira:
el objeto entero se hace más pequeño con la distancia. En el flujo del objeto,
la pila se sustituye por una sola pieza de alto fijo. Los bitmaps se guardan
con la fila de abajo primero, como los del juego. El dibujado de objetos baja
del 22,5 % al 17,5 % del frame, porque es un sprite en vez de varios.

Más cerca que la distancia de composición, el objeto sigue creciendo con la
perspectiva, como hacía el original al estirarse. Así todos los objetos
estirables del juego quedan compuestos.

**Plotters con máscara de hasta 128 px.** Las rutinas de dibujo con máscara
del juego (`plot_masked_sprite` $B716 y su versión espejada $B770) saltan a
una tabla desenrollada de 8 pasos, uno por byte de ancho, así que un sprite no
podía pasar de 64 px. En la página fija hay ahora copias de esas rutinas con
tablas de 16 pasos (128 px): `wpm_core`, `wpf_start` y sus variantes. Las
entradas del juego se redirigen a ellas:
- $B701 → `wpm_width` (por ancho);
- $B7EF → `wpm_inv` (filas al revés);
- $9436 → `wpm_rep`, y las llamadas de $9469/$9476 → `wpm_core` (filas
  repetidas);
- $B76C y $B770 → `wpf_width` y `wpf_start` (espejado).

Los registros se usan igual que en las rutinas originales. El SP se guarda en
RAM ($7FED) en vez de en el propio código, para que la página fija no se
modifique. `DATA` pasa a $0D00 para hacer sitio. Con esto, el árbol de la
fase 1 llega a unos 81 px en los dos niveles más cercanos, y el objeto de
72 px de las fases 2 y 5 ya no se reduce. El trabajo máximo por frame en
carrera sube como mucho a 0,945 (fase 4).

**Señales y otros objetos simples** (rutinas $9278/$92E1): antes no se
ampliaban, porque sus pares apuntan al byte de ancho de la entrada y no al de
alto. Ahora pasan por el mismo sistema: imagen del dibujo más cercano, 30
tamaños y cabecera con desplazamiento de entrada 7k. El puntero del objeto
apunta directamente a la entrada de directorio. `obj_idx` calcula el nivel
fino y la fracción antes de mapear la página. Un gancho nuevo, `sgn_off`, en
$928D/$92F6, desliza el desplazamiento horizontal de forma continua igual que
`part_off`.

**Coches.** Los tamaños de cada vehículo se generan a partir del dibujo más
cercano, reducido por promedio, hasta la mitad de su altura
(`CAR_NEAR_MIN`). Por debajo se usan los dibujos lejanos originales del juego:
a ese tamaño se leen mejor que cualquier reducción. `--no-car-fromnear` vuelve
al método anterior. Sus bitmaps salen de la página fija y pasan a las páginas
de escenario. Cada tabla de 11 entradas lleva detrás el número de su página,
y `lodptr` la mapea en $2000-$3FFF antes de dibujar el coche. Como los coches
se dibujan dentro de `draw_scene_objects`, `ds_map` restaura la página normal
al final. Esto libera unos 5 KB por fase en la página fija.

**Rendimiento medido** (simulador, recorriendo las 5 fases): durante la
carrera, el trabajo máximo por frame es de 0,84 en la fase 1, 0,86 en la 2,
0,92 en la 3, 0,945 en la 4 y 0,85 en la 5, sin ningún frame pasado. Solo el
primer frame tras cargar cada fase llega a 1,00-1,02, por el efecto de
transición de entrada. El bloqueo de frames lo absorbe en el siguiente.

**Memoria.** Las páginas de escenario de 8 KB son un fondo común a todas las
fases: páginas 29-95, es decir, bancos 14-47, con lo que el NEX sigue en modo
768 KB. Las imágenes idénticas comparten bitmaps entre el lado izquierdo y el
derecho y entre fases. Un objeto que no cabe en una página se reparte por
tramos de niveles consecutivos. Su entrada de directorio lleva la página 0 y
apunta a una lista (último nivel, página, dirección), y `dir_map` elige el
tramo con el nivel fino (`FINEQ`) ya calculado. Con objetos, señales y
coches, el total es de 394 KB en 53 de las 67 páginas disponibles. La página auxiliar de `SCRATCH_PG` pasa de la 40 a la 28, reservada:
antes caía dentro de las páginas de escenario de la fase 3 y podía pisarlas.

Los punteros de pieza del juego apuntan a un directorio en la página fija de
código (página, dirección real por pieza):
- `part_sel` (gancho en $91B6, objetos estirables) y `obj_idx` (señales)
  mapean en $2000-$3FFF la página de cada pieza antes de leerla. Cada pieza
  se lee y se dibuja entera antes de pasar a la siguiente.
- `ds_map` restaura la página normal al terminar.
- La lista de punteros a redirigir al cargar la fase está en $2000 de la
  página normal.

Comprobado en el simulador recorriendo las 5 fases con el modo de prueba del
juego (tecla 2), sin errores gráficos. La partida coincide segundo a segundo
con la de la versión anterior, y se mantienen los 50 fps.

**Medido con la primera versión (`box`)** (1000 frames, fase 1):
- cambios de tamaño cada 8,5 frames de mediana frente a 24, siempre de 1 px
  de altura (antes hasta 2);
- quiebros grandes del centro (segunda diferencia ≥ 5 px): de 149 a 36;
- la partida coincide con la de 10 fps, porque solo cambia el dibujo;
- trabajo por frame: media 0,80, máximo 0,96; ningún frame se pasa.

Al cargar cada fase, `ldtramp` redirige los punteros de pieza de sus flujos y
tablas de objetos a las piezas ampliadas, con una lista que genera la build.

**Iconos de turbo.** `update_scoreboard` es lógica y se ejecuta una vez por
tick original, pero además dibuja los iconos de turbo en el back buffer, que
se redibuja en cada frame. Por eso, a 50 fps, los iconos solo aparecían en
1 de cada 5 frames y parpadeaban. Ahora el stub de esa llamada ejecuta la
rutina original en la fase 0 y, en los demás frames, `turbo_draw`, que dibuja
los mismos iconos (el último con el fotograma de giro que eligió el juego)
sin tocar el estado del juego.

**Coches: tamaño y posición continuos.** La distancia de un coche (byte entero
`IX+1` y fracción `IX+4`) avanza de forma continua, pero el entero sube y baja
una unidad cuando se cruzan el avance de la carretera (`fast_counter`) y el
del propio coche. El juego elegía el tamaño con ese entero, así que el coche
se agrandaba y achicaba (9→10→9, 8→9→8…), y además solo tenía 11 tamaños, con
todos los coches a más de 10 posiciones iguales.
- `lodptr` calcula la profundidad real a la que se dibuja,
  t = D − 1 − (fracción + `fast_counter`)/256, y con ella el nivel (`car_q`):
  31 niveles, por medias posiciones hasta 10 y por posiciones enteras hasta
  20, como los objetos de borde.
- Las tablas de vehículo pasan a 31 entradas. Los tamaños nuevos siguen la
  perspectiva del juego más allá de la posición 10.
- Medido sobre un coche que se acerca: el nivel baja de 19 a 1 sin volver
  atrás nunca.

**Coches: sin vaivén lateral.** Su x salía de los bordes de la carretera en
la fila de pantalla de su profundidad, que varían unos píxeles de un frame a
otro. Para dibujar (las colisiones ya se han comprobado), `hz_smooth`, en
`ds_wrap`, toma los bordes de los pares de objetos ya suavizados, interpolados
por la fracción de distancia. Una histéresis por coche ignora pasos de 1-2 px
contra la dirección en que se movía. En una aproximación medida, los cambios
de dirección bajan de unos 20 a 1.

**Bifurcaciones.** Con la bifurcación a la vista o en curso, la copia de
fase 0 que usa el suavizado de objetos no coincide con la geometría, que
cambia al acercarse, y los postes oscilaban 15-20 px en cada paso de la
carretera. En ese tramo se dibujan con los pares del propio juego (±3-6 px).

**Postes finos.** Al reducir por vecino más próximo se perdían columnas de
1 px, como los lados de los postes o el mástil de las farolas, en algunos
tamaños. `scale_nearest` ahora, al reducir:
- da prioridad, en el bloque de origen que cubre cada píxel, a los bordes
  exteriores de la fila;
- si el punto elegido es transparente, usa lo que haya de sólido en ese
  bloque.

La partida coincide con la versión anterior, y el trabajo máximo por frame
sigue en 0,946. Los coches ocupan ahora unos 14-17 KB por fase en las páginas
de escenario: en total 65 de las 67 páginas.

**Rodadoras y barreras.** Pasan al mismo sistema que los coches: sus tablas
(punteros en la tabla de obstáculos de cada fase, `*$5CF6` + 1 y + 4) se
amplían a 31 niveles y se redirigen con la lista de parches de la fase. Los
bitmaps generados de un mismo dibujo se comparten entre fases: cada fase
rehace su tabla, con sus propias entradas para los dibujos originales,
apuntando a la copia ya colocada. Total: 60 de las 67 páginas.

**Partida y tiempo en las bifurcaciones.** Con el bot, cerca de una
bifurcación algunos frames llegaban a 1,00-1,016 de trabajo, también en la
versión anterior. Al pasarse, el bloqueo de frames recupera, y una
diferencia mínima de tiempo entre versiones cambiaba la partida. Con la
bifurcación a la vista o en curso, `bh_wrap` ya no hace la pasada extra de
fase 0 (allí no se usa: ver `ds_wrap`), y el máximo baja a 0,85. La x
suavizada de los coches se restaura después de dibujar, porque
`animate_hero_car` la lee.

**Bordes de la carretera sin diente de sierra.** El juego anima las curvas
dentro de cada posición de la carretera con 8 pasos (los 3 bits altos de
`fast_counter` eligen una fila de `persp_x_scale_right` y
`persp_x_delta_left`), y el último no encaja con el primero de la posición
siguiente. A 50 fps, un borde en una fila de pantalla avanzaba 3-5 px por
frame y retrocedía 2-4 px en cada cambio de posición. `rd_wrap`, en vez de la
llamada a `draw_road` en `ml_loop`, compara el centro de cada par de filas
con el dibujado en el frame anterior.
- Si al menos un tercio de las filas de la carretera retroceden 1-4 px contra
  la dirección en que se movían, este frame no redibuja el fondo. Repone por
  DMA la copia limpia del frame anterior (carretera, arcenes y horizonte, sin
  objetos), guardada en la página 95 después de cada `draw_road`. Guardarla
  cuesta ~0,03 frames, y reponerla es más barato que dibujar.
- Nunca se mantiene dos frames seguidos, ni en una bifurcación, ni sin copia
  del frame justo anterior.
- Es una sola decisión para toda la carretera. Una primera versión decidía
  por pares de filas y desplazaba solo esos pares: las líneas de carril
  quedaban partidas en escalones, que parecían tearing.

En 500 frames con curvas, los retrocesos de 2 px o más de los bordes
dibujados bajan de 1251 a 256, y los de 4 px o más de 43 a 25. Se desactiva
con `--no-road-filter`.

**Copia de la zona de juego con el DMA de la Next.** `send_playfield`
copiaba 128 filas de 30 bytes con POP/PUSH (~0,1 frame). En el buffer
(`$F000`) las filas de caracteres alternan entre sus dos mitades de 2 KB
(índice de fila CCC B AAA), y en la pantalla van seguidas en cada tercio.
`sp_dma` hace 128 transferencias zxnDMA de 32 bytes con ciclos de 2:
- en la primera fila de cada fila de caracteres se envían las dos
  direcciones completas;
- en las 7 siguientes, solo el byte alto de cada dirección.

Así baja a unos 0,05 frames. Las columnas 0 y 31 se copian también, pero
sus atributos son negro sobre negro. Comprobado en el simulador: cada fila
de la pantalla coincide con el buffer igual que con la copia original. El
DMA lo emula `next_harness.py` (puerto `$6B`: WR0, WR1, WR2, WR4 y enable;
la CPU se para 4 T por byte). Se desactiva con `--no-dma`.

Con las dos cosas, el trabajo máximo por frame en carrera es de 0,89, 0,91,
0,97, 1,00 y 0,91 en las fases 1 a 5. La partida ya no coincide frame a frame con la
versión anterior, por dos motivos. La transición de entrada de cada fase ya
no se pasa de tiempo, así que el bloqueo de frames no recupera en el mismo
sitio. Y un frame que repone el fondo cuesta menos que uno que lo dibuja.

**Juego más rápido con el reloj en segundos reales (por defecto, `--k 3`).**
El reloj del juego no mide tiempo: baja una unidad cada 15 ciclos de lógica
(`time_sixteenths` se recarga con `$0F` en `$9BFC` y, al avistar al
delincuente, en `$B4DB`). En el Spectrum 128K salían ~0,7 segundos de reloj
por segundo real (medido en el simulador), y con 10 ciclos por segundo fijos
(`--k 5`), 0,67: los 60 segundos de una fase duraban ~90 reales y todo iba
más despacio que en la recreativa. Ahora:
- un ciclo de lógica cada 3 frames, 16,7 por segundo. El coche, el tráfico,
  el delincuente y la carretera van 1,67 veces más rápido que con `--k 5`;
- el reloj se recarga con round(50/K) = 17 ciclos: 60 segundos de reloj son
  ~61 reales (medido: 1,0 en el simulador; 10 en 9,8 s emulados en ZEsarUX).

El trabajo máximo por frame es parecido al de `--k 5`: algún frame de las
fases 3 y 4 llega a ~1,0-1,02. `--k 5` vuelve a la velocidad de antes (el
reloj, a 10 ciclos por segundo), y `--game-seconds` deja el reloj del Spectrum
(15 ciclos).

**Tu coche más rápido (por defecto x1,25, `--hero-speed`).** `rm_speed`
convierte la velocidad del coche en avance por la carretera. Ahora la
multiplica por `HERO_X4`/4 antes de dividirla entre K (5/4 = 1,25; de 1 a 2
en cuartos). Solo cambia cuánto avanzas: el velocímetro, las marchas y la
lógica del juego siguen igual. El tráfico y el delincuente se mueven
respecto a la carretera con su propia velocidad, así que los alcanzas y
adelantas antes. Medido: 1,246 veces más carretera por unidad de velocidad.

## Prueba en un emulador de Next (ZEsarUX)

En una Next real el `.nex` no funcionaba. Lo reproduje en ZEsarUX (compilado
desde su código fuente, máquina TBBlue, sin vídeo y controlado por su
protocolo remoto ZRCP: cargar, teclas, capturas, lectura de memoria y
registros). Había dos problemas que el simulador no emulaba:

1. **Escribir en el puerto `$7FFD` vuelve a poner la ROM en MMU0/1**, y ahí
   vive el código del overlay. El juego lo escribe al cargar cada fase, en
   las voces y en `reset_paging_128k`. Al volver a una llamada del overlay
   ejecutaba la ROM y se colgaba. En cada uno de los tres sitios, `LD BC,$7FFD
   / OUT (C),A` pasa a ser un `JP` a su propia copia de una rutina en RAM
   fija (`$7F00`, que el juego nunca escribe: comprobado en título, menú y
   carrera).
   - La rutina hace el mismo `OUT`, vuelve a poner en MMU0/1 las páginas de
     la fase (`MMU0_PG`/`MMU1_PG`, que fijan el arranque y `ldtramp`) y
     salta de vuelta.
   - No usa la pila: la del juego suele estar en `$C000`-`$FFFF`, cuyo
     banco cambia ahí, o justo encima de sus variables.
   - Deja A, BC y los flags como el original.

   Una primera versión que cambiaba el banco con MMU6/7 desde el overlay
   fallaba justo por la pila.
2. **El zxnDMA de ZEsarUX deja en los registros de dirección la dirección
   final** tras cada bloque. La copia de la zona de juego enviaba solo el byte
   alto entre filas, y la imagen salía desordenada. Ahora envía las dos
   direcciones completas en cada fila (~0,005 frames más).

ZEsarUX limita a 14 MHz los cambios de velocidad hechos desde `$0000`-`$3FFF`
(cree que es la ROM; opción `--denyturbotbbluerom`, activa por defecto). El
overlay vive ahí, así que hay que lanzarlo con `--allowturbotbbluerom`. En una
Next real no existe ese límite.

Con eso, en ZEsarUX:
- arrancan el título, el menú y la carrera;
- se cargan las 5 fases (modo de prueba del juego, tecla 2);
- la velocidad es la correcta: ~0,7 segundos de reloj de juego por segundo
  real, como en el simulador, con 28 MHz en tiempo real;
- los gráficos (objetos escalados, coches, copia por DMA, filtro de bordes)
  se ven igual que en el simulador.

Los edificios lejanos de la fase 3, que salen como bloques negros, se ven
igual en el simulador: es su aspecto a esa distancia.

## Riesgos pendientes de probar en una Next real o en un emulador

Esto **no se ha probado en un emulador de Next**: compilar ZEsarUX en esta
sesión fue bloqueado por la política de permisos. Todo lo anterior está
validado en el simulador Z80 de SkoolKit, con los puertos NextReg, la MMU y el
raster emulados por mí. Hay que comprobar:

- que el cargador `.nex` arranca en $7636 con la página 0 en $C000 (cabecera
  V1.2, core ≥ 2.0);
- (resuelto) escribir en `$7FFD` sí devuelve la ROM a MMU0/1: ver la prueba
  en ZEsarUX;
- el número de líneas del raster en el modo de vídeo usado. El algoritmo no
  depende de él, salvo en exigir una caída de más de 128 líneas;
- que el zxnDMA copie la zona de juego como en el simulador: modo continuo,
  ciclos de 2, reprogramando solo el byte alto entre filas;
- el timbre de los efectos en el segundo AY y la frecuencia de muestreo de las voces a
  28 MHz (el retardo puede necesitar ajuste si hay ciclos de espera).

Para probarlo, abre `work/next/ChaseHQ-Next.nex` en CSpect o en ZEsarUX
(máquina "ZX Spectrum Next/TBBlue"), o cópialo a la SD y lánzalo desde el
navegador de NextZXOS.
