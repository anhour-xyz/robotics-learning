# Proposed by the server agent for agent_service. One leg's state, from GetLeg.
string leg_id
string state            # planning, driving, paused, done
string outcome          # empty until done; see STAGE2_INTERFACE.md
string detail
bool retryable          # meaningful only when outcome is a failure
string station          # set when arrived
string approach         # direct / detour at two-pose stations, else empty
string at               # last station reached
string[] stopped_between  # [last station, target] when stopped off a station, else empty
float32 length_m
float32 speed_requested
float32 speed_applied
float32 x
float32 y
float32 theta
float32 position_error_m
float32 heading_error_deg
float32 particle_spread_m
float32 elapsed_s
int32 pause_count
