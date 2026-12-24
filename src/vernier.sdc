# For placement and routing. The final check uses signoff.sdc.
source [file dirname [file normalize [info script]]]/signoff.sdc
# A latch of vn_store lets data through while it is open, and following every such path makes each step of the timing
# repair 25 times slower. Here a latch is only a place where paths end and start: the word has to be there within 4 ns
# of the clock edge, and what reads the latch gets 3 ns less than a clock to make up for that. Words that settle first
# are read a clock later than that and need no such margin.
foreach lib [get_libs *] {
  catch { set_disable_timing -from D -to Q [get_lib_cells -quiet [get_name $lib]/sg13cmos5l_dlhrq_1] }
}
set latches [get_cells -hierarchical -filter "ref_name==sg13cmos5l_dlhrq_1" *]
set at_once {}
foreach cell $latches { if {![info exists settles([get_full_name $cell])]} { lappend at_once $cell } }
if {[llength $latches] > 0} {
  set_max_delay 4.0 -to $latches
  set_max_delay [expr {$::env(CLOCK_PERIOD) - 3.0}] -from $at_once
}
