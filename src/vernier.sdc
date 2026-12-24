# The usual constraints, minus the paths whose delay is the point: a delay line is longer than a clock.
source $::env(SCRIPTS_DIR)/base.sdc
set_false_path -through [get_cells *u_taps*]
set_false_path -to [get_ports {uio_out[*] uio_oe[*]}]
# The clock tree's own skew is in the analysis by the time hold is repaired, and jitter does not matter to hold, so
# the margin on top of it can be smaller than the one for setup. It saves thousands of delay buffers.
set_clock_uncertainty -hold 0.10 [get_clocks $::env(CLOCK_PORT)]
