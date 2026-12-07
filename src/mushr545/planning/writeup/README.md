# Project 4: Planning [![tests](../../../badges/submit-proj4/pipeline.svg)](../../../pipelines/submit-proj4/latest)

Replace this with your own writeup! Please place all figures in this directory.

### 1.

![Q1.1](images/Q1.1.png)

<br>

### 2. 

```
r = 100 (original)

Lazy = False
Vertices: 602
Edges: 19972
Running A*
Path length: 362.88692665140957
Planning time: 0.9156646728515625
Edges evaluated: 23016

```
When r = 100, the original value, these are the results that we run to search for path.

```
r = 60 

Lazy = False
Vertices: 602
Edges: 8583
Running A*
Node 601 not reachable from 600

```
We gradually decrease from 100 to 90 to 70 then to 60, and at 60, we realized that the path graph can't be build the node is not reachable from 601 to 600.

```
r = 200

Lazy = False
Vertices: 602
Edges: 51183
Running A*
Path length: 362.88669499958723
Planning time: 3.5546646118164062
Edges evaluated: 73204

```

We then increase the r to 200, it takes longer time to run for the path graph, because there are more edges for searching, causing more time to run through. For the path length, it just very slightly change.

<br>

### 3. 

```
n = 600

Lazy = False
Vertices: 602
Edges: 19972
Running A*
Path length: 362.88692665140957
Planning time: 0.8873400688171387
Edges evaluated: 23016

```

This is the original with n = 600.


```
n = 540

Lazy = False
Vertices: 542
Edges: 16074
Running A*
Node 541 not reachable from 540

```

We gradually decrease from 600 to 590 to 570 to 540. At 540, the nodes can't reach, and the graph can't be build. During the decreasing, the graph can be build and take shorter planning time, but for the path length change very little from the original.

```
n = 1200

Lazy = False
Vertices: 1202
Edges: 80280
Running A*
Path length: 356.3329847638013
Planning time: 3.321254014968872
Edges evaluated: 92124

```

We increase n = 1200, the planning time takes longer time to run, and the path length becomes smaller than the original, the vertices become larger, meaning that finding the path are more detailed, the path result becomes shorter.

<br>

### 4. 

```
r = 100
n = 600

Lazy: True
Vertices: 602
Edges: 23016
Running A*
Path length: 362.88692665140957
Planning time: 0.1479780673980713
Edges evaluated: 833

```

For the Lazy Astar, when r and n are the same with the non-Lazy Astar, for contructing the path, the planning time becomes about 6 times faster, and the edges evaluated decreased about 96%.

<br>

### 5.

```
Lazy: True
Vertices: 27
Edges: 60
Running A*
Path length: 12.960450156532826
Planning time: 0.0015950202941894531
Edges evaluated: 14
Shortcutting A* path
Shortcut length: 12.591492106547538
Shortcut time: 0.003439188003540039

```

The shortcut takes longer time process than initial planning, and the result length is shorter than the planning path length. Because shortcut removes unnecessary points and replace with shorter connect that don't exist in original roadmap.

<br>

![planning](images/planning.png)
![shortcut](images/short_cut.png)


### 6. 


```
c = 3

Lazy: True
Vertices: 42
Edges: 347
Running A*
Path length: 16.086911525242698
Planning time: 0.03754878044128418
Edges evaluated: 38

```
![c=3](images/Q3_planning_3.png)

```
c = 4.5

Vertices: 42
Edges: 398
Running A*
Path length: 14.77307984701639
Planning time: 0.04095816612243652
Edges evaluated: 40

```

![c=4.5](images/Q3_planning_4.5.png)

```

c = 9

Lazy: True
Vertices: 42
Edges: 436
Running A*
Path length: 13.606245510056146
Planning time: 0.0399775505065918
Edges evaluated: 35

```

![c=9](images/Q3_planning_9.png)


```

c = 15

Lazy: True
Vertices: 42
Edges: 451
Running A*
Path length: 13.20596227969313
Planning time: 0.04227948188781738
Edges evaluated: 33

```

![c=15](images/Q3_planning_15.png)


The larger the curvature the smaller the minimum turning radius. And total edges and the edges evaluated decreasing, this reduce the path length. The planning times don't make much difference.


<br>

### 7. 

Since curvature is equal to tan / L. So tan(0.34) / 0.33 is roughly about 1.07m-1. And this corresponds to a minimum turning radius of about 1/1.07 = 0.93.


<br>

### 8. 

```
num_vertices:=1000 connection_radius:=20 curvature:=1

[INFO] [1795229900.131715]: Planning...
[INFO] [1795229903.816115]: Path length: 14.256970658481993
[INFO] [1795229903.817740]: Planning time: 3.6798362731933594
[INFO] [1795229903.818736]: Edges evaluated: 64
[INFO] [1795229903.820094]: Shortcutting path...
[INFO] [1795229903.898222]: Shortcut length: 14.256970658481993
[INFO] [1795229903.900181]: Shortcut time: 0.07591962814331055
[INFO] [1795229903.930424]: Path set
```

![mushr_maze0](images/mushr_maze0.png)

<br>

### 9.

```
num_vertices:=1000 connection_radius:=10 curvature:=1 initial_x:=4 initial_y:=3

[INFO] [1795231073.047613]: Planning...
[INFO] [1795231084.575446]: Path length: 49.66140821176468
[INFO] [1795231084.577999]: Planning time: 11.524874925613403
[INFO] [1795231084.580051]: Edges evaluated: 570
[INFO] [1795231084.582881]: Shortcutting path...
[INFO] [1795231084.864471]: Shortcut length: 49.63527954815423
[INFO] [1795231084.866966]: Shortcut time: 0.27896738052368164
[INFO] [1795231084.936518]: Path set

```

![mushr_small_basement](images/mushr_small_basement.png)

<br>

### 10.

We didn't retune the MPC parameters and used our existing controller configuration. The paricle-filter parameters we also didn't change, we only use 2D Pose Estimate to initialize the particle filter at car's position initialization.

### 11.


![Car turning in RViz](images/car_run_turning.png)

[Watch turning video](images/turn_move.mp4)

![Car following a straight path in RViz](images/car_run_straight.png)

[Watch straight-path video](images/staight_move.mp4)


### Extra Credit

5.1:

![Q5.1](images/Q5.1.png)


5.2:


```
rrt -x 1000 -e 0.5 -b 0.05 --show-edges se2 -s 1 1 0 -g 7 8 45 -c 3
Running RRT
Bias: 0.05
Eta: 0.5
Max iterations: 1000
Path length: 21.179529747185818
Planning time: 0.07927560806274414
Edges evaluated: 37

```

```
rrt -x 1000 -e 0.8 -b 0.05 --show-edges se2 -s 1 1 0 -g 7 8 45 -c 3
Running RRT
Bias: 0.05
Eta: 0.8
Max iterations: 1000
Path length: 16.506955779737783
Planning time: 6.3190758228302
Edges evaluated: 328

```

```
rrt -x 1000 -e 0.2 -b 0.05 --show-edges se2 -s 1 1 0 -g 7 8 45 -c 3
Running RRT
Bias: 0.05
Eta: 0.2
Max iterations: 1000
Path length: 55.22579544583364
Planning time: 4.510643005371094
Edges evaluated: 494

```

```
rrt -x 1000 -e 0.8 -b 0.03 --show-edges se2 -s 1 1 0 -g 7 8 45 -c 3
Running RRT
Bias: 0.03
Eta: 0.8
Max iterations: 1000
Path length: 16.506955779737783
Planning time: 6.288648366928101
Edges evaluated: 326

```

First we maintain the bias as 0.05, and change the eta from 0.2 to 0.8, we found that the less the eta, the longer the path length and more edges evaluated. Smaller eta creates shorter etensions, can require more steps to reach the goal. Then we change the bias, the higher the bias the simpler the path searches, the path length will become shorter and edges evaluated become less.


