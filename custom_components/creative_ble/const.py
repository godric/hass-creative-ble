from datetime import timedelta

DOMAIN = "creative_ble"
MANUFACTURER = "Creative"
CONF_LOCAL_NAME = "local_name"

# Changes made with a device's own buttons only show up on the next poll, since the link
# is dropped when idle to keep the Bluetooth proxy's connection slots free.
UPDATE_INTERVAL = timedelta(minutes=5)
