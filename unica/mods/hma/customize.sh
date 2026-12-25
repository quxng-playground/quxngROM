if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    LOG "- Skipping Hide My Applist on S23 donor (pending Android 16 port)"
else
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0001-Introduce-HideAppListUtils.patch"
fi
