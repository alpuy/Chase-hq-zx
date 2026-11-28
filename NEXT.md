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
| CPU | 3,5 MHz | **28 MHz**; baja a 3,5 MHz solo para el sonido que depende del tiempo de CPU (*beeper* de `drive_sfx` y voces digitalizadas) |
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
| 2 | ~22-25 | ×2,2-2,5. Aquí pesa el sonido a 3,5 MHz (~0,3 frames por tick) |

Medido con `next_harness.py`, que modela un frame de 28 MHz como 8 × 70 908 T.

**Fase 2: más fps a la velocidad original.** Hay que cambiar el paso de tiempo
de la lógica, no la potencia. Ruta propuesta:

1. Introducir un "dt" de 1/k de tick y escalar con acumuladores fraccionarios
   todo lo que se integra por tick:
   - avance por el mapa (`read_map`, a partir de `speed` en $A24A, que se lee
     en ~20 sitios);
   - desplazamiento del horizonte por la curva (`move_hero_car` y
     `scroll_horizon`);
   - movimiento del tráfico (`advance_hazards`) y del helicóptero;
   - aceleración y fuerzas de giro (`move_hero_car`);
   - puntuación por velocidad (`speed_score`).
2. Multiplicar por k todos los contadores medidos en ticks: el reloj
   ($A17D/$A17E), `gear_lockout`, `boost`, `smoke`, la tabla de salto,
   `idle_timer`, los retardos de aparición de tráfico ($5D1A-$5D1C), los
   contadores de `cycle_counters` (`fast_counter` tiene 17 lectores), la
   escritura del chatter, las transiciones y los golpes al perseguido.
3. Validar con el arnés: misma secuencia de teclas en el original y en la
   versión k = 2 debería dar la misma distancia recorrida y el mismo reloj por
   segundo real.

Con k = 2 serían 20 fps reales y con k = 5, 50 fps; ambos caben en la CPU.
Es trabajo de ingeniería inversa de varias sesiones; el port en C del mismo
proyecto ayuda a localizar cada integrador.

## Riesgos pendientes de probar en una Next real o en un emulador

Esto **no se ha probado en un emulador de Next**: compilar ZEsarUX en esta
sesión fue bloqueado por la política de permisos. Todo lo anterior está
validado en el simulador Z80 de SkoolKit, con los puertos NextReg, la MMU y el
raster emulados por mí. Hay que comprobar:

- que el cargador `.nex` arranca en $7636 con la página 0 en $C000 (cabecera
  V1.2, core ≥ 2.0);
- que escribir en $7FFD (lo hacen la carga de fase, las voces y el título) no
  devuelve la ROM a MMU0/1. Según la documentación de la Next solo cambia
  MMU6/7;
- el número de líneas del raster en el modo de vídeo usado. El algoritmo no
  depende de él, salvo en exigir una caída de más de 128 líneas;
- el tono de los efectos de *beeper* y de las voces a 3,5 MHz.

Para probarlo, abre `work/next/ChaseHQ-Next.nex` en CSpect o en ZEsarUX
(máquina "ZX Spectrum Next/TBBlue"), o cópialo a la SD y lánzalo desde el
navegador de NextZXOS.
