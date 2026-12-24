# Local checks. Run `make setup` once, then `make -j4 check`.
# Kept apart from PDK_ROOT, which is often already set for another PDK.
CMOS5L_PDK_ROOT ?= $(HOME)/.local/share/pdk/tt-cmos5l
override PDK_ROOT := $(CMOS5L_PDK_ROOT)
override PDK := ihp-sg13cmos5l
VERILATOR ?= verilator
# The simulation model of the delay lines has delays, which is all that the two exceptions are about.
LINT      = $(VERILATOR) --lint-only -Wall -Wno-DECLFILENAME -Wno-STMTDLY -Wno-MULTIDRIVEN --timing --top-module tt_um_danieltyukov_protocol_emulator
PY       := $(CURDIR)/.venv/bin/python
SOURCES  := $(shell sed -n 's/^    - "\(.*\)"/src\/\1/p' info.yaml)
# A mapped netlist from another run can be tested with NETLIST=path/to/file.v
SYNTH_NETLIST := build/synth_netlist.v
NETLIST  ?= $(SYNTH_NETLIST)
# Icarus 12 leaves the CMOS5L flip-flops at X, so gate-level runs need version 13.
IVERILOG13 ?= $(HOME)/.local/opt/iverilog-13/bin

export PDK_ROOT PDK CMOS5L_PDK_ROOT

.PHONY: setup check lint unit formal model lockstep test synth test-gl test-routed faults web docs clean

setup:
	./scripts/setup.sh

check: lint unit formal model lockstep test synth test-gl

lint:
	$(LINT) $(SOURCES)
	$(LINT) -DVN_CMOS5L $(SOURCES) test/delay_cells.v test/lint_cells.v
	@# Icarus 13 refuses a signal that is used above its declaration, which the others let pass.
	[ ! -x $(IVERILOG13)/iverilog ] || $(IVERILOG13)/iverilog -g2012 -s tt_um_danieltyukov_protocol_emulator -o /dev/null $(SOURCES)

unit:
	./test/unit/run.sh

# Needs SymbiYosys and z3.
formal:
	./test/formal/run.sh

# Protocol programs on the reference model, judged by device models and by sigrok if it is installed.
model:
	$(PY) -m pytest -q -n 4 test/model

# The project's page: the layout, the measurements, and the programs running in the browser.
web:
	rm -rf build/site && scripts/site.sh build/site
	@echo "open http://localhost:8000/"
	python3 -m http.server 8000 --bind 127.0.0.1 --directory build/site

# Random programs on the chip and on the reference model, compared instruction by instruction and edge by edge.
SEEDS ?= 24
lockstep:
	$(PY) test/lockstep/run.py --seeds $(SEEDS) --cycles 3000 --jobs 4
	$(PY) test/lockstep/run.py --first 1048576 --seeds 20 --cycles 3000 --jobs 4
	./test/lockstep/broken.sh

# Every one-token fault that rules can make, against all tests: a day of processor time. FAULTS="--only 1-50" for some.
faults:
	$(PY) test/faults/faults.py run build/faults --chip $(FAULTS)

# Each simulation gets its own copy of test/, so they can run at the same time.
define simulate
	rm -rf build/$(1) && mkdir -p build && cp -r test build/$(1)
	rm -rf build/$(1)/sim_build build/$(1)/results.xml
	$(if $(2),cp $(2) build/$(1)/gate_level_netlist.v)
	cd build/$(1) && PATH="$(3)$(CURDIR)/.venv/bin:$$PATH" $(MAKE) -f Makefile PWD="$$PWD" SRC_DIR=$(CURDIR)/src $(4) > run.log 2>&1 \
	  || { tail -40 run.log; exit 1; }
	@grep -E '\*\* TESTS=' build/$(1)/run.log
	cd build/$(1) && $(PY) -m cocotb_tools.check_results results.xml
endef

# In four parts, which make -j4 runs at the same time. TESTS=test.i2c picks one.
PARTS := 1 2 3 4
ifdef TESTS
test:
	$(call simulate,rtl,,,COCOTB_TEST_FILTER="'$(TESTS)'")
else
test: $(PARTS:%=test-part%)
endif

test-part%:
	$(call simulate,rtl$*,,,COCOTB_TEST_FILTER="$$($(PY) part.py $* $(words $(PARTS)))")

synth: $(SYNTH_NETLIST)
	@cat build/area_summary.txt

$(SYNTH_NETLIST): $(SOURCES) info.yaml scripts/synth.sh
	./scripts/synth.sh

test-gl: $(NETLIST)
	$(call simulate,gl,$(NETLIST),$(IVERILOG13):,GATES=yes)

# The chip tests with the cell and wire delays of a finished layout: ROUTED is the folder "final" of its LibreLane run.
# Hours on a laptop. TESTS="uart_receive/error=0.03" picks some of them.
CORNER ?= nom_typ_1p20V_25C
test-routed:
	./test/routed/run.sh "$(ROUTED)" $(CORNER) build/routed-$(CORNER) $(or $(JOBS),5) $(TESTS)

# Fails until the pinout in info.yaml is filled in, as the docs workflow does.
docs:
	$(PY) tt/tt_tool.py --pdk $(PDK) --check-docs

clean:
	rm -rf build
