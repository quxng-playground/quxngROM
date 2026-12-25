if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    APPLY_PATCH "system" "system/framework/framework.jar" \
        "$MODPATH/framework.jar/s23.patch"
else
    APPLY_PATCH "system" "system/framework/framework.jar" \
        "$MODPATH/framework.jar/0001-Introduce-KeyboxImitationHooks.patch"
fi
