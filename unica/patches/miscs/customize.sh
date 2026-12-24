SET_PROP_IF_DIFF "vendor" "ro.oem_unlock_supported" "0"

# Better device/model detection in CoreRune
SMALI_PATCH "system" "system/framework/framework.jar" \
    "smali_classes6/com/samsung/android/rune/CoreRune.smali" "replace" \
    '<clinit>()V' \
    'ro.product.model' \
    'ro.product.vendor.model'
SMALI_PATCH "system" "system/framework/framework.jar" \
    "smali_classes6/com/samsung/android/rune/CoreRune.smali" "replace" \
    '<clinit>()V' \
    'ro.product.device' \
    'ro.product.vendor.device'

# shellcheck disable=SC2016
# Disable RescueParty
if [ "$SOURCE_PLATFORM_SDK_VERSION" -ge "37" ]; then
    # Android 17 moved AOSP RescueParty into com.google.android.crashrecovery_compressed.apex
    SET_PROP "system" "persist.sys.disable_rescue" "true"
else
    SMALI_PATCH "system" "system/framework/services.jar" \
        "smali/com/android/server/RescueParty.smali" "return" \
        '-$$Nest$smisDisabled()Z' \
        'true'
fi

# Better model detection in FreecessController
SMALI_PATCH "system" "system/framework/services.jar" \
    "smali/com/android/server/am/FreecessController.smali" "replace" \
    '<clinit>()V' \
    'ro.product.model' \
    'ro.product.vendor.model'

# Disable vendor mismatch warning
if [[ "$SOURCE_FIRMWARE" == SM-S911B/* && "$SOURCE_PLATFORM_SDK_VERSION" == 37 ]]; then
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/vendor_mismatch/services.jar/s23.patch"
else
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/vendor_mismatch/services.jar/0001-Disable-vendor-mismatch-warning.patch"
fi
