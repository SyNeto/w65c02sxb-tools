CA65 ?= ca65
LD65 ?= ld65
PYTHON ?= python3
PORT ?= /dev/sxb
SXB2 = $(PYTHON) sxb2.py -d $(PORT)

hola.bin: hola.o sxb.cfg
	$(LD65) -C sxb.cfg hola.o -o $@

hola.o: hola.s
	$(CA65) hola.s -o $@

navidad.bin: navidad.o sxb.cfg
	$(LD65) -C sxb.cfg navidad.o -o $@

navidad.o: navidad.s
	$(CA65) navidad.s -o $@

ram-write-tests:
	$(PYTHON) ram_write_tests.py $(PORT)

load-hola: hola.bin
	$(SXB2) load 0x2000 hola.bin

run-hola: hola.bin
	$(SXB2) load 0x2000 hola.bin --execute

load-navidad: navidad.bin
	$(SXB2) load 0x2000 navidad.bin

run-navidad: navidad.bin
	$(SXB2) load 0x2000 navidad.bin --execute

test:
	$(PYTHON) -m unittest discover -s . -p 'test_sxb2.py' -v

clean:
	rm -f hola.o hola.bin navidad.o navidad.bin

.PHONY: ram-write-tests load-hola run-hola load-navidad run-navidad test clean
