# Robotics Learning Projects

## 1. Mushr Robot Car

### Localization

A particle filter estimates the car's position and heading on a map. The motion model predicts how the pose changes as the car drives, and the sensor model scores the predicted poses against lidar measurements. The image shows the estimated path during a 60-second simulated drive.

![Estimated path from the particle filter during a 60-second simulated drive](src/mushr545/localization/images/simulation.png)

![Animated preview of the real-car particle filter run](src/mushr545/demo-previews/localization.gif)

[Watch the particle filter run on the real car (MP4)](src/mushr545/localization/images/video.mp4)

<br>

### Planning

A* searches a roadmap for a path to the goal. A shortcutting pass tries to shorten the resulting path using collision-free connections. The RViz screenshots and videos show straight and turning runs.

| Turning path | Straight path |
| --- | --- |
| ![Car following a turning path in RViz](src/mushr545/planning/writeup/images/car_run_turning.png) | ![Car following a straight path in RViz](src/mushr545/planning/writeup/images/car_run_straight.png) |
| ![Animated turning run](src/mushr545/demo-previews/planning-turn.gif) | ![Animated straight run](src/mushr545/demo-previews/planning-straight.gif) |
| [Watch the turning run (MP4)](src/mushr545/planning/writeup/images/turn_move.mp4) | [Watch the straight run (MP4)](src/mushr545/planning/writeup/images/staight_move.mp4) |

<br>

### Control

The car follows reference paths using three controllers. PID steers based on tracking error, Pure Pursuit steers toward a lookahead point, and model predictive control (MPC) evaluates predicted trajectories to choose a steering command.

| PID | Pure Pursuit | MPC |
| --- | --- | --- |
| ![PID controller run](src/mushr545/control/writeup/pid.png) | ![Pure Pursuit controller run](src/mushr545/control/writeup/pp.png) | ![MPC controller run](src/mushr545/control/writeup/mcp.png) |
| ![Animated PID run](src/mushr545/demo-previews/control-pid.gif) | ![Animated Pure Pursuit run](src/mushr545/demo-previews/control-pure-pursuit.gif) | ![Animated MPC run](src/mushr545/demo-previews/control-mpc.gif) |
| [Watch PID (MP4)](src/mushr545/control/images/pid_control.mp4) | [Watch Pure Pursuit (MP4)](src/mushr545/control/images/pp_control.mp4) | [Watch MPC (MP4)](src/mushr545/control/images/mcp_control.mp4) |

