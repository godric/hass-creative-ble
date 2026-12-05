from datetime import timedelta

DOMAIN = "creative_ble"
MANUFACTURER = "Creative"
CONF_LOCAL_NAME = "local_name"

# The device takes one client at a time, so the link is dropped between polls to leave it
# free for the Creative app; changes made elsewhere show up on the next poll.
UPDATE_INTERVAL = timedelta(seconds=30)
