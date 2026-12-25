DELETE_FROM_WORK_DIR "system" "system/etc/ldu_blocklist.xml"

if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/s23.patch"
else
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0001-Allow-custom-PackageBlockListPolicy.patch"
fi
SMALI_PATCH "system" "system/framework/services.jar" \
    "smali_classes2/com/samsung/android/server/pm/install/PackageBlockListPolicy\$1.smali" 'remove'
