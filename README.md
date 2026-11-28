# chase-hq-zx

Herramientas para ensamblar, verificar y perfilar el desensamblado de
*Chase H.Q.* (ZX Spectrum 128K) de [dpt/ChaseHQ](https://github.com/dpt/ChaseHQ).

- `build.sh`: clona el desensamblado, descarga la cinta original, construye `.z80`/`.tap` con SkoolKit y reensambla todo con **pasmo** comparando byte a byte con el original.
- `tools/harness.py`: ejecuta el juego sin pantalla (simulador Z80 de SkoolKit), pulsa teclas según un guion, guarda capturas y mide los T-states por tick y por rutina (fps).
- `tools/hotspots.py`: perfil por instrucción y bloque etiquetado.
- `tools/video.py`: vídeo comparativo a 50 fps (128K original y Next lado a lado, misma secuencia de teclas). El vídeo contiene el juego: no lo subas al repo.
- `ANALISIS.md`: resultados y propuestas para mejorar los fps y el escalado de sprites.
- `NEXT.md` y `tools/next/`: versión para ZX Spectrum Next (28 MHz, ritmo fijo de frames, 11 tamaños de coche; con `--k 5`, 50 fps a la velocidad original). `validate.py` compara el progreso de dos builds. `build_next.py` genera `work/next/ChaseHQ-Next.nex` y `next_harness.py` lo ejecuta sin pantalla emulando lo propio de la Next.

En este repositorio no hay nada del juego: la cinta y los binarios se descargan o generan en `work/`, que está en `.gitignore`.
