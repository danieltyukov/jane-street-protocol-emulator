# The usual constraints, minus the paths whose delay is the point: a delay line is longer than a clock.
source $::env(SCRIPTS_DIR)/base.sdc
set_false_path -through [get_cells *u_taps*]
set_false_path -to [get_ports {uio_out[*] uio_oe[*]}]
# The clock tree's own skew is in the analysis by the time hold is repaired, and jitter does not matter to hold, so
# the margin on top of it can be smaller than the one for setup. It saves thousands of delay buffers.
set_clock_uncertainty -hold 0.10 [get_clocks $::env(CLOCK_PORT)]
# Nobody looks at these words in the first clock after they were written (SETTLE in vn_store.v), so a path through them has
# two clocks. The random programs check it: there the words are unknown for that clock.
set settled {}
array unset settles
foreach store {core.u_regs core.u_time core.u_period core.u_data core.u_clock core.u_code core.u_high0 core.u_high1 core.u_stuff
               core.u_poly core.u_feed core.u_follow cal} {
  foreach cell [get_cells u_$store.*] {
    if {[get_property $cell ref_name] == "sg13cmos5l_dlhrq_1"} {
      lappend settled [get_pins [get_full_name $cell]/Q]
      set settles([get_full_name $cell]) 1
    }
  }
}
if {[llength $settled] > 0} {
  set_multicycle_path 2 -setup -through $settled
  set_multicycle_path 1 -hold -through $settled
}
