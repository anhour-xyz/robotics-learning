"""The agent package: the loop, CarWorld and the test worlds.

catkin generates agent.msg and agent.srv into its own build space. Extending
__path__ lets those be found even when this source directory comes first on
sys.path, as it does for the scripts in tools/ and scripts/.
"""
import pkgutil

__path__ = pkgutil.extend_path(__path__, __name__)
