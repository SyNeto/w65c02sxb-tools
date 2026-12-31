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

Necesitas Python 3 con `pyserial`, y [cc65](https://cc65.github.io/) para ensamblar los ejemplos. En Debian/Ubuntu:

```bash
sudo apt install python3-serial cc65 make
```

La regla de udev crea `/dev/sxb` y evita que ModemManager abra el puerto:

```bash
sudo cp 60-sxb.rules /etc/udev/rules.d/
sudo udevadm control --reload
```

Desconecta y reconecta la placa después. Sin la regla también funciona si indicas el puerto: `python3 sxb2.py -d /dev/ttyUSB0 ...`

## Uso rápido

```bash
make hola.bin
python3 sxb2.py load 0x2000 hola.bin --execute
```

1. Cuando diga "Puerto abierto", pulsa **S2 (RESET)** y da **Enter enseguida**.
2. Tras cargar y verificar, escribe `EXEC` para ejecutar.
3. Debe parpadear el LED de XCS0. Pulsa S2 para volver al monitor.

### El plazo tras RESET

El monitor hace su secuencia de LEDs y espera datos por USB unos 5 segundos. Si no llega nada y hay un programa con firma `WDC` en `$8000`, lo arranca y deja de responder. **No esperes a que se apague D5:** ese LED indica actividad de la SRAM, no que el monitor esté listo.

S1 (NMI) tampoco regresa al monitor: salta a `$8007`, en la flash.

## Comandos

| Comando | Qué hace |
|---|---|
| `sxb2.py info` | Modelo, revisión de hardware y de monitor |
| `sxb2.py read DIR TAM [--reset]` | Lee memoria; `--reset` pide RESET antes |
| `sxb2.py write DIR ARCHIVO` | Escribe en RAM y verifica |
| `sxb2.py load DIR ARCHIVO [--execute]` | Escribe, verifica y, si confirmas, ejecuta |
| `sxb2.py dump ARCHIVO` | Guarda los 4 bancos de la flash (128 KB); ejecuta una rutina en RAM que solo lee la flash |
| `sxb2.py exec DIR --confirm` | Ejecuta código que ya está en RAM |

`info`, y `read` sin `--reset`, requieren que el monitor ya esté activo.

Protecciones:

- Solo se escribe y ejecuta dentro de `$0200–$7DFF`.
- No se ejecuta nada si la verificación falla.
- Ante un timeout se aborta, sin reintentos.

## Archivos

| Archivo | Contenido |
|---|---|
| `sxb2.py` | Cliente del monitor y línea de comandos |
| `sxb_link_test.py` | Prueba de estabilidad del enlace, solo lectura |
| `ram_write_tests.py` | Prueba de escritura en RAM desde `$2000`, sin ejecutar código |
| `test_sxb2.py` | Pruebas unitarias, no necesitan placa |
| `sxb_probe.py` | Sonda que distingue el tamaño de 2 o 3 bytes; no controla el plazo tras RESET |
| `hola.s`, `navidad.s` | Ejemplos: parpadea XCS0 / destellan los cuatro LEDs XCS |
| `sxb.cfg` | Mapa de memoria para `ld65` |

```bash
make test             # pruebas unitarias
make ram-write-tests  # con la placa conectada
```

## Escribir un programa

- `sxb.cfg` coloca el código en `$2000` y la página cero desde `$40`; el monitor usa las primeras direcciones.
- Para regresar al monitor sin RESET, termina con `RTS` y conserva el puntero de pila. Este regreso solo se ha probado en emulador.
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
