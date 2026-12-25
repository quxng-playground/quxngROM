if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    APPLY_PATCH "system" "system/app/DAAgent/DAAgent.apk" \
        "$MODPATH/DAAgent.apk/s23.patch"
else
    APPLY_PATCH "system" "system/app/DAAgent/DAAgent.apk" \
        "$MODPATH/DAAgent.apk/0001-Allow-all-apps-in-Dual-Messenger.patch"
fi
