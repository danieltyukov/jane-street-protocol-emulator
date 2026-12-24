# Makefile
# See https://docs.cocotb.org/en/stable/quickstart.html for more info

# defaults
SIM ?= icarus
FST ?= -fst # Use more efficient FST format
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = project.v vn_core.v vn_host.v vn_line.v vn_mem.v vn_pins.v vn_placer.v vn_rx.v vn_store.v vn_timer.v

ifneq ($(GATES),yes)

# RTL simulation:
SIM_BUILD				= sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES))
# DELAYS=detailed simulates every step of the delay lines instead of one event per edge, and is slower.
ifneq ($(DELAYS),detailed)
COMPILE_ARGS    += -DVN_FAST
endif
# Stored words that nobody may read in their first clock are unknown in it, as src/vn_store.v explains.
COMPILE_ARGS    += -DVN_SETTLE

else

# Gate level simulation:
SIM_BUILD				= sim_build/gl
COMPILE_ARGS    += -DGL_TEST
COMPILE_ARGS    += -DFUNCTIONAL
COMPILE_ARGS    += -DSIM
# Cell models for the PDK in $(PDK) (ihp-sg13cmos5l or ihp-sg13g2), e.g. sg13cmos5l_stdcell.v
PDK ?= ihp-sg13cmos5l
PDK_CELL_PREFIX = $(patsubst ihp-%,%,$(PDK))
PDK_LIBS_REF = $(PDK_ROOT)/$(PDK)/libs.ref
VERILOG_SOURCES += $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_io/verilog/$(PDK_CELL_PREFIX)_io.v
# Newer PDK versions ship the UDP (user-defined primitive) models in a separate file
VERILOG_SOURCES += $(wildcard $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v)
# The delay lines are made of two delay cells that have no delay at all in the PDK's functional models. They are
# taken out of a copy of the library, and delay_cells.v puts them back with their typical delay.
VERILOG_SOURCES += $(SIM_BUILD)/stdcell.v $(PWD)/delay_cells.v
VERILOG_SOURCES += $(foreach m,512x32_c2_bm_bist 256x32_c2_bm_bist core_behavioral_bm_bist,$(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_sram/verilog/RM_IHPSG13_1P_$(m).v)

# this gets copied in by the GDS action workflow
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

# With the delays of a finished layout: ROUTED is the folder that test/routed/prepare.py wrote.
ifdef ROUTED
SIM_BUILD				= sim_build/routed
COMPILE_ARGS    += -DROUTED -gspecify -Ttyp
VERILOG_SOURCES = $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_udp.v
VERILOG_SOURCES += $(foreach m,512x32 256x32,$(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_sram/verilog/RM_IHPSG13_1P_$(m)_c2_bm_bist.v)
VERILOG_SOURCES += $(foreach f,cells memory netlist,$(ROUTED)/$(f).v)
endif

endif

# Allow sharing configuration between design and testbench via `include`:
COMPILE_ARGS 		+= -I$(SRC_DIR)

# Include the testbench sources:
VERILOG_SOURCES += $(PWD)/tb.v
TOPLEVEL = tb

# List test modules to run, separated by commas and without the .py suffix:
COCOTB_TEST_MODULES = test

# include cocotb's make rules to take care of the simulator setup
include $(shell cocotb-config --makefiles)/Makefile.sim

$(SIM_BUILD)/stdcell.v: $(PDK_LIBS_REF)/$(PDK_CELL_PREFIX)_stdcell/verilog/$(PDK_CELL_PREFIX)_stdcell.v
	mkdir -p $(SIM_BUILD)
	sed '/^module sg13cmos5l_dlygate4sd[23]_1 /,/^endmodule/d' $< > $@
