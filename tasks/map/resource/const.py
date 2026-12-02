"""
Geometry of the minimap on the world HUD, 1280x720.
"""

# Centre of the minimap disc, the player arrow is drawn here
MINIMAP_CENTER = (132, 114)
# Radius of the rim, the thin white circle
MINIMAP_RADIUS = 77
# Radius of the disc used for localisation: beyond it the map fades out towards the rim and the
# 3D scene behind the translucent disc takes over
POSITION_RADIUS = 64
# Radius around the centre hidden by the player arrow
ARROW_RADIUS = 11
# Width of the view cone of the camera on the minimap, degrees
CONE_WIDTH = 90
