# Project 3: Control [![tests](../../../badges/submit-proj3/pipeline.svg)](../../../pipelines/submit-proj3/latest)


### 1.

A smaller Kp produces gentler steering corrections, but the car responds slowly and may have larger tracking errors. Increasing Kp improves responsiveness and reduces cross-track error. However, if Kp is too large, aggressive corrections can cause overshoot and oscillation. The tradeoff is between tracking accuracy and smooth, stable steering.

<br>

### 2.

```text
Kp = 3.0
Kd = 1.0
distance_lookahead = 0.2 m
finish_threshold = 0.05 m
```

We initially tested Kp = 0.3 and Kd = 0.3, but the simulator performance tests failed on circle and turn paths. Increasing Kp to 1.1 improved tracking, although the left and right turns still exceeded the 0.12 m error limit. We then increased Kp to 3.0 for stronger cross-track correction and Kd to 1.0 for more damping. We also reduced the finish threshold from the default 0.3 m to 0.05 m so the controller reaches the endpoint more closely before declaring success. With a lookahead of 0.2 m, these final settings passed all five supplied PID simulator performance tests and all four PID unit tests.

The plots below were collected during earlier tuning and do not validate these final settings.

![PID tracking the circle path](pid_circle.png)

![PID tracking the left-turn path](pid_left.png)

![PID tracking the wave path](pid_wave.png)

<br>

### 3.

I tuned the Pure Pursuit lookahead distance by running the same wave path on the default sandbox map and changing only the lookahead between runs. I compared the real car path with the reference path, looking for both small tracking error and smooth steering. A very short lookahead caused the controller to react strongly to nearby path points, while a very long lookahead caused it to aim too far ahead and cut across the curves. I selected a lookahead distance of 0.3 as a compromise, the real path follows the wave more closely without the large loops seen with a short lookahead or the flattened wave seen with a long lookahead.

![Pure Pursuit tracking the wave path](pp_wave.png)

<br>

### 4.

With a too small look ahead, Pure Pursuit targets a point very close to the car. This makes steering corrections sharp and sensitive to small deviations. In the plot, the real path forms large loops and overshoots the reference wave's peaks and troughs.

![Pure Pursuit with a short lookahead](pp_small.png)

With a too large look ahead, the target lies farther along the path. The controller responds more smoothly, but turns too gradually to follow the wave's curvature; it cuts across the peaks and troughs, producing a lower amplitude path than the reference.

![Pure Pursuit with a long lookahead](pp_large.png)

So, it has some tradeoffs, a short lookahead can cause aggressive tracking, while a long lookahead smooths the motion at the cost of corner-cutting and tracking error. The selected distance balances these effects for this wave path and test speed.

<br>

### 5.


For radius 5, the car moving perfectly fit the green curve, because under this radius and curve the car can make proper turn. However, for radius 0.5, because it has tight turn and need more turning angle, so the car moving out from the track.

![Pure Pursuit tracking a circle with radius 5 m](5Radius.png)

![Pure Pursuit tracking a circle with radius 0.5 m](0.5Radius.png)

<br>

### 6.

Each time, we only change one MPC parameter. We first increase the K, and it makes the steering choices finer. Later we tested by increasing T, this makes the predict earlier ahead, but it still has some abrupt turning. Then we make small changes to each of the K and T, and when we tested by K=21 and T=20, the car makes great turning in the testing. The saw path is relatively difficult to track because it has more abrupt direciton changes.

For the final simulator performance tests, we increased K to 61 for finer steering resolution and reduced T to 3. With the rollout time step of 0.1 s, the prediction horizon is 0.3 s, corresponding to 0.6 m at the test speed of 2 m/s, which matches the default reference lookahead. We also set the finish threshold to 0.05 m so the controller reaches the endpoint more closely before declaring success. These settings passed all five supplied MPC performance tests: circle, line, left turn, right turn, and wave. The shorter horizon provides less advance warning of obstacles, so obstacle avoidance may need a separately tuned longer horizon. The plots below were collected before this final tuning and do not validate the final settings.

The following plots show MPC tracking the circle, wave, and saw paths in the default sandbox map. The new circle and saw runs used K = 21, T = 20, and a reference speed of 2 m/s. 

![MPC tracking the circle path](mpc_circle.png)

![MPC tracking the wave path](mpc_wave.png)

![MPC struggling to track the saw path](mpc_saw.png)

The saw path has abrupt heading changes that the car cannot follow exactly with its finite turning radius. Our MPC samples constant-steering trajectories, which further limits its ability to predict these sharp transitions. In the saw plot, the green reference path has sharp corners while the red actual path forms large loops. The saw run did not finish within 60 seconds, so this plot demonstrates a limitation of the tuned controller rather than successful tracking.

<br>


### 7.

![MPC slalom run 1](reference_1.png)

![MPC slalom run 2](reference_2.png)

<br>

### 8.

We could add a heading-error term that penalizes the wrapped angular difference between the predicted heading and the reference path's heading. We can also penalize cross-track error at intermediate rollout states, rather than only the final distance to the target, so that the predicted trajectory stays closer to the path throughout the horizon. Another way is to penalize changes in steering between consecutive control updates to reduce abrupt turns and oscillations. In our implementation, each sampled sequence has constant steering, so this term can compare the sampled steering angle with the previously commanded angle.

<br>

### 9.

PID is most suitable for smooth paths at lower speeds, where the tuned gains can correct tracking errors without excessive oscillation. Pure Pursuit works well on smooth curves with an appropriate lookahead distance, although a long lookahead can cause corner-cutting on tight turns. MPC is most useful when obstacles are present because its cost function evaluates predicted collisions against the map.

In our high-speed tests, Pure Pursuit performed best among the three tuned controllers. Its lookahead-based steering provides a geometric way to follow the path, which can work well on smooth curves. MPC's ability to predict future states and avoid obstacles did not make it the best high-speed tracker in our tests. This comparison applies to our tuned parameters and tested paths; changing the speed, path curvature, or tuning could change the results.
 
<br>

### 10.

[Watch the real-car particle filter video (MP4)](../images/particle_filter_run.mp4)

<br>


### 11.

![pid_image](pid.png)

[pid_video](../images/pid_control.mp4)

![pp_image](pp.png)

[pp_video](../images/pp_control.mp4)

![mpc_image](mcp.png)

[mpc_video](../images/mcp_control.mp4)


<br>


Controller rosbags and recording are under the writeup/recordings.
