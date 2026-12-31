SXB ?= sxb

%.bin: %.o sxb.cfg
	ld65 -C sxb.cfg $< -o $@

%.o: %.s
	ca65 $< -o $@

run-%: %.bin
	$(SXB) load 0x2000 $< --execute

clean:
	rm -f *.o *.bin

.PHONY: clean
.PRECIOUS: %.bin
