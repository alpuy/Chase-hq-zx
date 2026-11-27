# chase-hq-zx

Herramientas para ensamblar, verificar y perfilar el desensamblado de
*Chase H.Q.* (ZX Spectrum 128K) de [dpt/ChaseHQ](https://github.com/dpt/ChaseHQ).

- `build.sh`: clona el desensamblado, descarga la cinta original, construye `.z80`/`.tap` con SkoolKit y reensambla todo con **pasmo** comparando byte a byte con el original.
- `tools/harness.py`: ejecuta el juego sin pantalla (simulador Z80 de SkoolKit), pulsa teclas según un guion, guarda capturas y mide los T-states por tick y por rutina (fps).
- `tools/hotspots.py`: perfil por instrucción y bloque etiquetado.
- `ANALISIS.md`: resultados y propuestas para mejorar los fps y el escalado de sprites.

En este repositorio no hay nada del juego: la cinta y los binarios se descargan o generan en `work/`, que está en `.gitignore`.
