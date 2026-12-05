from datetime import timedelta

DOMAIN = "creative_gs5"
TITLE = "Sound Blaster GS5"
MANUFACTURER = "Creative"
MODEL = "Sound Blaster GS5"
MODEL_ID = "MF8470"

# Changes made with the bar's own buttons only show up on the next poll, since the link
# is dropped when idle to keep the Bluetooth proxy's connection slots free.
UPDATE_INTERVAL = timedelta(minutes=5)
