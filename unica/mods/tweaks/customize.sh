# Disable app compaction
# Guard the patch as the source firmware might have this already disabled
if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    # S23 CachedAppOptimizer already sets DEFAULT_USE_COMPACTION = false.
    LOG "- App compaction already disabled on S23 donor"
else
    LOG "- Applying \"Disable app compaction\" to /system/system/framework/services.jar"
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/appcompactor/services.jar/0001-Disable-app-compaction.patch" &> /dev/null || true
fi

# Disable QP text marquee and remove sensors QS toggle confirm dialog
if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    APPLY_PATCH "system_ext" "priv-app/SystemUI/SystemUI.apk" \
        "$MODPATH/SystemUI.apk/s23.patch"
else
    APPLY_PATCH "system_ext" "priv-app/SystemUI/SystemUI.apk" \
        "$MODPATH/SystemUI.apk/0001-Disable-QP-text-marquee.patch"
    APPLY_PATCH "system_ext" "priv-app/SystemUI/SystemUI.apk" \
        "$MODPATH/SystemUI.apk/0003-Remove-confirm-dialog-on-sensors-QS-toggle.patch"
fi

# Disable FM Radio country restrictions
if [[ "$(GET_FLOATING_FEATURE_CONFIG "SEC_FLOATING_FEATURE_FMRADIO_CONFIG_CHIP_VENDOR")" != "0" ]]; then
    SET_FLOATING_FEATURE_CONFIG "SEC_FLOATING_FEATURE_FMRADIO_CONFIG_AVOID_REGION" --delete

    SMALI_PATCH "system" "system/framework/samsungfmradiolib.jar" \
        "smali/com/samsung/frameworks/fmradio/FMRadioImpl.smali" "return" \
        'isRadioNotSupportedInRegion()Z' \
        'false'
fi
