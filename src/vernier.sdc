# The usual constraints, minus the paths whose delay is the point: a delay line is longer than a clock.
source $::env(SCRIPTS_DIR)/base.sdc
set_false_path -through [get_cells *u_taps*]
set_false_path -to [get_ports {uio_out[*] uio_oe[*]}]
