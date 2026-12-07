# Project 2: Localization [![tests](../../../badges/submit-proj2/pipeline.svg)](../../../pipelines/submit-proj2/latest)

## 1. Motion-model particle concentration

Figure 3 has fewer particles within 10 cm of the noise-free prediction because Figure 3 has larger velocity and steering uncertainty for the longer motion. Because small velocity and steering errors accumulate over the motion duration, it will casue larger positional and orientational deviations from the noise-free prediction. So, the particles spread farther from the noise-free prediction.

## 2. Motion-model tuning

### First intermediate plot
![mm1](../images/mm1.png)

**Parameters:**

```yaml
motion_params:
  vel_std:    0.05
  delta_std:  0.5
  x_std:      0.05
  y_std:      0.05
  theta_std:  0.05

sensor_params:
  hit_std:    1.0
  z_hit:      0.5
  z_short:    0.05
  z_max:      0.05
  z_rand:     0.5
```

Compared with the final plot, this plot has much greater and uncertained steering-induced spread. The `delta_std` is a little large relative to the other parameters, so a small steering uncertainty might produced a curved cloud with great distance from the noise-free prediction.

### Second intermediate plot
![mm2](../images/mm2.png)


```yaml
motion_params:
  vel_std:    0.05
  delta_std:  0.1
  x_std:      0.05
  y_std:      0.05
  theta_std:  0.05

sensor_params:
  hit_std:    1.0
  z_hit:      0.5
  z_short:    0.05
  z_max:      0.05
  z_rand:     0.5
```

Reducing `delta_std` from 0.5 to 0.1 made the particles follow the curved path more closely. Two low-orientation particles remained far from the rest of the distribution, so I also judged the positional noise to be too large for the final model.

### Final tuned plot
![mm3](../images/mm3.png)


```yaml
motion_params:
  vel_std:    0.05
  delta_std:  0.08
  x_std:      0.01
  y_std:      0.01
  theta_std:  0.05

sensor_params:
  hit_std:    1.0
  z_hit:      0.5
  z_short:    0.05
  z_max:      0.05
  z_rand:     0.5
```

The final change reduced `x_std` and `y_std` from 0.05 to 0.01 and slightly reduced `delta_std` to 0.08. This got a tighter, concentrated particle cloud, The extra-low particles visible in the second plot were eliminated, and the remaining spread still accounted for uncertainty in velocity, steering, and heading.

## 3. Conditional independence and correlated lidar measurements

Because thinking every lidar beam as conditionally independent is only an approximation. In a real scan, neighboring beams observe the same wall, corner, or unexpected object and are strongly correlated; a pose error can cause many beams to disagree with the map at once. DAlso, some dynamic obstacles, map errors, reflections, and self-occlusion also produce correlated failures rather than independent random errors. A product of beam likelihoods can therefore overcount repeated evidence and make weight variance unrealistically large.


## 4. Sensor-model tuning

### First intermediate probability plot
![sm1](../images/sm1.png)

```yaml
sensor_params:
  hit_std:    1.0
  z_hit:      0.5
  z_short:    0.05
  z_max:      0.05
  z_rand:     0.5
```

This plot has a tall, narrow Gaussian peak around the expected range `z_t^*`. The narrow hit distribution is too sensitive to modest range errors, while the random and maximum-range components leave relatively little probability away from the expected hit.

### Second intermediate probability plot
![sm2](../images/sm2.png)

```yaml
sensor_params:
  hit_std:    2.0
  z_hit:      0.5
  z_short:    0.05
  z_max:      0.05
  z_rand:     0.5
```

Increasing `hit_std` to 2.0 broadens and lowers the Gaussian peak. This is more tolerant of sensor and map uncertainty, but the broad hit component may be too weakly concentrated near the correct range for reliable localization.

### Third intermediate probability plot
![sm3](../images/sm3.png)

```yaml
sensor_params:
  hit_std:    2.0
  z_hit:      0.8
  z_short:    0.05
  z_max:      0.05
  z_rand:     1.0
```

The final mixture retains the broader Gaussian from the second plot while giving substantial weight to correct hit measurements (`z_hit`) and also modeling unexpected long-range and random readings (`z_rand`). Visually, the expected-range peak remains broad enough to tolerate noise and the maximum-range/random components are visible without overwhelming the main peak.

## 5. Tuned sensor-model likelihood

![Tuned sensor-model likelihood in Maze 0](../images/maze_0.png)

## 6. Particle-filter path in the 60-second simulated drive


![60-second simulated drive](../images/simulation.png)

## 7. Real-robot particle-filter demonstration

<video src="../images/video.mp4" controls width="600"></video>








