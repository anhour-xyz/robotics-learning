cmake_minimum_required(VERSION 3.0.2)
project(agent)

find_package(catkin REQUIRED COMPONENTS message_generation sensor_msgs)
catkin_python_setup()

add_message_files(FILES LegState.msg)
add_service_files(FILES
  BeginMission.srv CancelLeg.srv Capture.srv EndMission.srv
  GetInfo.srv GetLeg.srv Plan.srv SetZone.srv StartLeg.srv)
generate_messages(DEPENDENCIES sensor_msgs)

catkin_package(CATKIN_DEPENDS message_runtime sensor_msgs)

catkin_install_python(PROGRAMS scripts/agent_service scripts/plan_server
  DESTINATION ${CATKIN_PACKAGE_BIN_DESTINATION})
