# w65c02sxb-tools

Herramientas para desarrollar en la placa **W65C02SXB** de Western Design Center desde Linux: leer memoria, cargar programas en RAM, verificarlos y ejecutarlos por USB, sin las WDCTools.

Hablan con el monitor de fábrica **WDCMON 2.0** (la placa se identifica como `SXB2`, monitor `200`). No escriben en la flash.

## Compatibilidad

| Placa / monitor | Estado |
|---|---|
| W65C02SXB, hardware 300, monitor 200 (`SXB2`) | Probado en placa |
| W65C02SXB con WDCMON 2.0.4.3 o anterior | No compatible: usa tamaños de 2 bytes. Ver [kalj/sxb](https://github.com/kalj/sxb) |
| W65C816SXB (`SXB6`) | No soportada. Ver `sxb6` en [gillham/sxb](https://github.com/gillham/sxb) |

## Instalación

Necesitas Python 3.10 o posterior:

```bash
pipx install git+https://github.com/SyNeto/w65c02sxb-tools
```

La regla de udev crea `/dev/sxb` y evita que ModemManager abra el puerto:

```bash
sudo cp 60-sxb.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

Desconecta y reconecta la placa después. Sin la regla también funciona si indicas el puerto: `sxb -d /dev/ttyUSB0 ...`

## Uso rápido

Para ensamblar necesitas [cc65](https://cc65.github.io/):

```bash
sxb run examples/saludo.s
```

Ensambla, carga en `$2000`, verifica, ejecuta y abre una terminal con el programa. `saludo.s` imprime un mensaje y repite lo que teclees; con `q` termina y regresa al monitor. **Ctrl+]** cierra la terminal sin detener el programa.

Si el monitor no contesta, la herramienta te pide pulsar **S2 (RESET)** y sigue sola.

### Shell interactivo

`sxb shell` usa la sintaxis de Wozmon, pero los comandos los interpreta la PC; en la placa solo corre su monitor.

```text
sxb> edit primos.s              abre tu editor (EDITOR); al salir ensambla y carga
sxb> r                          ejecuta desde $2000 y muestra A, X, Y y P al terminar
sxb> 2000.200F                  muestra memoria
sxb> 3000: A9 42 60             escribe bytes
sxb> 3000R                      ejecuta desde $3000
sxb> d 3000                     desensambla
```

`help` muestra todos los comandos. Para que aparezcan los registros, el programa debe terminar con `RTS`. Al ejecutar, el shell usa `$7DE4-$7DFF`.

### Cuándo hace falta RESET

Con el monitor activo, no hace falta. Sí hace falta cuando la placa está corriendo un programa que no termina.

Tras RESET o al conectar la placa, el monitor escucha el USB unos 5 segundos. Si no llega nada y hay un programa con firma `WDC` en `$8000`, lo arranca y deja de responder. El LED D5 indica actividad de la SRAM, no que el monitor esté listo.

S1 (NMI) no regresa al monitor: salta a `$8007`, en la flash.

## Comandos

| Comando | Qué hace |
|---|---|
| `sxb info` | Modelo, revisión de hardware y de monitor |
| `sxb read DIR TAM` | Lee memoria |
| `sxb run PROGRAMA` | Ensambla si es `.s`, carga en `$2000`, verifica, ejecuta sin preguntar y abre la terminal |
| `sxb shell` | Sesión interactiva: ver, escribir, desensamblar, editar y ejecutar |
| `sxb term` | Terminal con el programa que ya está corriendo; no habla con el monitor |
| `sxb write DIR ARCHIVO` | Escribe en RAM y verifica |
| `sxb load DIR ARCHIVO [--execute]` | Escribe, verifica y, si confirmas, ejecuta |
| `sxb dump ARCHIVO` | Guarda los 4 bancos de la flash (128 KB); ejecuta una rutina en RAM que solo lee la flash |
| `sxb exec DIR` | Ejecuta código que ya está en RAM |

Protecciones:

- Solo se escribe en `$0040–$00FF` y `$0200–$7DFF`, y solo se ejecuta dentro de la segunda.
- No se ejecuta nada si la verificación falla.
- Una vez conectado, ante un timeout se aborta sin reintentar.

## Como librería

```python
from w65c02sxb import SXBClient, open_port

with open_port("/dev/sxb") as port:
    sxb = SXBClient(port)
    sxb.connect(on_wait=lambda: print("Presiona RESET (S2)"))
    sxb.load_and_verify(0x2000, programa, execute=True)
```

`connect()` va siempre primero. `load_and_verify` lanza `IOError` si la relectura no coincide, y en ese caso no ejecuta.

## Desarrollo

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests   # no necesita placa
.venv/bin/python hardware/link_test.py           # con placa, solo lectura
.venv/bin/python hardware/ram_write_test.py      # con placa, escribe RAM desde $2000
```

## Escribir un programa

- `sxb run` usa [`sxb.cfg`](src/w65c02sxb/sxb.cfg), que coloca el código en `$2000` y la página cero desde `$40`; el monitor usa las primeras direcciones.
- Para regresar al monitor sin RESET, termina con `RTS` y conserva el puntero de pila.
- Para hablar por USB llama a las rutinas del monitor: `$F803` envía el byte de A y `$F806` espera un byte y lo deja en A. Enter llega como `$0D`; para saltar de línea envía `$0D $0A`.
- Antes del `RTS` final envía `$04` para que la terminal se cierre sola.
- La RAM se pierde al desconectar el USB.

## Protocolo

Cada comando empieza con `55 AA`; el monitor contesta `CC` y espera el código. Direcciones y tamaños llevan 3 bytes, little-endian.

| Código | Función | Envío | Respuesta |
|---|---|---|---|
| `02` | Escribir memoria | dirección, tamaño, datos | 1 byte: cantidad de bytes que no se verificaron (`00` = bien) |
| `03` | Leer memoria | dirección, tamaño | datos |
| `06` | Ejecutar | dirección | ninguna |
| `0C` | Información | nada | 12 bytes: modelo, hardware, monitor |

Dos detalles que causan fallas intermitentes:

- **El byte de estado de `02` hay que leerlo.** Si no, aparece en lugar del siguiente `CC`.
- El [manual de WDCMON 2.0](https://www.westerndesigncenter.com/wdc/documentation/WDCMON_User_Manual_v20.pdf) indica 2 bytes de tamaño para `02`, pero el monitor lee 3.

> **Peligro:** `07`, `09` y `0D` borran o graban la flash. `09` borra `$8000–$EFFF` sin pedir confirmación. Estas herramientas no los implementan.

## Referencias

- [gillham/sxb](https://github.com/gillham/sxb): formato de 3 bytes en la W65C816SXB
- [95westus/STR8-N](https://github.com/95westus/STR8-N): cliente que lee el byte de estado
- [3phemera1/sxb-eater](https://github.com/3phemera1/sxb-eater): notas sobre el arranque de SXB2
- [kalj/sxb](https://github.com/kalj/sxb): cliente para el monitor anterior

## Licencia

[MIT](LICENSE). Proyecto independiente, sin relación con Western Design Center. No incluye firmware de WDC.
