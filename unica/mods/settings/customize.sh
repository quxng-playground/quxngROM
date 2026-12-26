# Show battery regulatory info in Settings
# Requires SEM_BATTERY_PROPERTY_IC_AUTHENTICATION_RESULT support
if [ "$(GET_FLOATING_FEATURE_CONFIG "SEC_FLOATING_FEATURE_BATTERY_SUPPORT_BSOH_SETTINGS")" ]; then
    SET_FLOATING_FEATURE_CONFIG "SEC_FLOATING_FEATURE_BATTERY_SUPPORT_BSOH_SETTINGS" --delete
fi
SET_FLOATING_FEATURE_CONFIG "SEC_FLOATING_FEATURE_SETTINGS_ENABLE_EU_BATTERY_REGULATORY" "TRUE"

SMALI_PATCH "system" "system/framework/framework.jar" \
    "smali/android/app/Instrumentation.smali" "replace" \
    'newApplication(Ljava/lang/Class;Landroid/content/Context;)Landroid/app/Application;' \
    'invoke-virtual {p0, p1}, Landroid/app/Application;->attach(Landroid/content/Context;)V' \
    '    invoke-virtual {p0, p1}, Landroid/app/Application;->attach(Landroid/content/Context;)V\n\n    invoke-static {p1}, Lio/mesalabs/unica/SamsungPropsHooks;->init(Landroid/content/Context;)V' \
    > /dev/null
SMALI_PATCH "system" "system/framework/framework.jar" \
    "smali/android/app/Instrumentation.smali" "replace" \
    'newApplication(Ljava/lang/ClassLoader;Ljava/lang/String;Landroid/content/Context;)Landroid/app/Application;' \
    'invoke-virtual {p0, p3}, Landroid/app/Application;->attach(Landroid/content/Context;)V' \
    '    invoke-virtual {p0, p3}, Landroid/app/Application;->attach(Landroid/content/Context;)V\n\n    invoke-static {p3}, Lio/mesalabs/unica/SamsungPropsHooks;->init(Landroid/content/Context;)V' \
    > /dev/null

# Add an alternative font list which uses One UI Sans in place of Roboto (persist.sys.unica.oneuifont)
if [ -f "$WORK_DIR/system/system/fonts/OneUISans-VF.ttf" ]; then
    LOG "- Adding /system/system/etc/font_fallback_oneui.xml"
    EVAL "cp -a \"$WORK_DIR/system/system/etc/font_fallback.xml\" \"$WORK_DIR/system/system/etc/font_fallback_oneui.xml\""
    EVAL "sed -i -E '/<family name=\"(sans-serif|roboto|roboto-flex)\">/,/<\/family>/{s/wght,ital/wght/;s/Roboto(Flex)?-Regular/OneUISans-VF/}' \"$WORK_DIR/system/system/etc/font_fallback_oneui.xml\""
    SET_METADATA "system" "system/etc/font_fallback_oneui.xml" 0 0 644 "u:object_r:system_font_fallback_file:s0"
    SMALI_PATCH "system" "system/framework/framework.jar" \
        "smali_classes2/android/graphics/fonts/SystemFonts.smali" "replace" \
        '<clinit>()V' \
        '.locals 2' \
        '.locals 3'
    SMALI_PATCH "system" "system/framework/framework.jar" \
        "smali_classes2/android/graphics/fonts/SystemFonts.smali" "replace" \
        '<clinit>()V' \
        'const-string v1, "font_fallback.xml"' \
        'const-string v1, "persist.sys.unica.oneuifont"\n\n    const/4 v2, 0x1\n\n    invoke-static {v1, v2}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n    move-result v2\n\n    const-string v1, "font_fallback.xml"\n\n    if-eqz v2, :cond_0\n\n    const-string v1, "font_fallback_oneui.xml"\n\n    :cond_0'
fi

DECODE_APK "system" "system/priv-app/SecSettings/SecSettings.apk"

# Disable stock OTA references
if [ ! -f "$WORK_DIR/system/system/priv-app/ChoiDujour/ChoiDujour.apk" ]; then
    SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
        "smali_classes3/com/samsung/android/settings/softwareupdate/SoftwareUpdateUtils.smali" "return" \
        'isOTAUpgradeAllowed(Landroid/content/Context;)Z' \
        'false'
fi

# Always show One UI minor version
SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
    "smali_classes4/com/samsung/android/settings/deviceinfo/softwareinfo/OneUIVersionPreferenceController.smali" "replace" \
    'isDeviceWithMicroVersion()Z' \
    'move-result p0' \
    'const/4 p0, 0x1'

# Show real device model number
SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
    "smali_classes4/com/samsung/android/settings/deviceinfo/aboutphone/ModelNameGetter.smali" "replace" \
    'getModelName()Ljava/lang/String;' \
    'ro.product.model' \
    'ro.boot.em.model'

LOG_STEP_IN "- Adding quxngROM Settings"

# Dynamically patch SecSettings
# - Add missing/non-xml files in place
# - Patch existing files
#   - Use the first line of the file to tell sed how to apply the rest of the content
#   - Exception made for files under *res/values* where the "resources" tag gets nuked
while IFS= read -r f; do
    f="${f//$MODPATH\/SecSettings.apk\//}"

    if [ ! -f "$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/$f" ] || \
            [[ "$f" != *".xml" ]]; then
        LOG "- Adding \"$f\" to /system/system/priv-app/SecSettings.apk"
        EVAL "mkdir -p \"$(dirname "$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/$f")\""
        EVAL "cp -a \"$MODPATH/SecSettings.apk/${f//\$/\\$}\" \"$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/${f//\$/\\$}\""
    else
        LOG "- Patching \"$f\" in /system/system/priv-app/SecSettings.apk"
        if [[ "$f" == *"res/values"* ]]; then
            PATCH_INST="/<\/resources>/i"
            CONTENT="$(sed -e "/?xml/d" -e "/resources>/d" "$MODPATH/SecSettings.apk/$f")"
        else
            PATCH_INST="$(head -n 1 "$MODPATH/SecSettings.apk/$f")"
            CONTENT="$(tail -n +2 "$MODPATH/SecSettings.apk/$f")"
        fi
        CONTENT="$(sed -e "s/\"/\\\\\"/g" -e "s/\\$/\\\\$/g" -e "s/ /\\\ /g" -e "s/\\\\n/\\\\\\\\\n/g" <<< "$CONTENT")"
        CONTENT="$(sed -E ':a;N;$!ba;s/\r{0,1}\n/\\n/g' <<< "$CONTENT")"
        EVAL "sed -i \"$PATCH_INST $CONTENT\" \"$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/$f\""
    fi
done < <(find "$MODPATH/SecSettings.apk" -type f)

if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    # R8 made the AlertDialog.Builder setters return void and merged StartActivityForResult into a class with an int ID
    LOG "- Adapting quxngROM Settings to the S23 AndroidX classes"
    EVAL "sed -i -E 's/(AlertDialog\\\$Builder;->set[A-Za-z]+\([^)]*\))Landroidx\S+/\1V/' \"$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/smali_classes4/io/mesalabs/unica/utils/Utils.smali\""
    for f in "keybox/KeyboxLoadPreferenceController" "pif/PIFCustomPreferenceController"; do
        EVAL "sed -i -E 's/^    invoke-direct \{p1\}, (\S+StartActivityForResult;-><init>\()\)V/    const\/4 p2, 0x0\n\n    invoke-direct {p1, p2}, \1I)V/' \"$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/smali_classes4/io/mesalabs/unica/settings/$f.smali\""
    done
    unset f
fi

# Add UN1CA Settings SearchIndexableData registrations
if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    # R8 stripped SearchIndexableResourcesMobile/Base.<init>() on S23; register directly in the lambda instead.
    EVAL "rm -f \"$APKTOOL_DIR/system/priv-app/SecSettings/SecSettings.apk/smali_classes4/io/mesalabs/unica/search/UnicaSearchIndexableResources.smali\""
    APPLY_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
        "$MODPATH/SecSettings.apk/s23-search.patch"
else
    LOG "- Patching \"smali/com/android/settingslib/search/SearchIndexableResourcesMobile.smali\" in /system/system/priv-app/SecSettings.apk"
    SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
        "smali/com/android/settingslib/search/SearchIndexableResourcesMobile.smali" "replaceall" \
        '.class public final Lcom/android/settingslib/search/SearchIndexableResourcesMobile;' \
        '.class public Lcom/android/settingslib/search/SearchIndexableResourcesMobile;' \
        > /dev/null
    LOG "- Patching \"smali/com/android/settings/search/SearchFeatureProviderImpl\$\$ExternalSyntheticLambda0.smali\" in /system/system/priv-app/SecSettings.apk"
    SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
        "smali/com/android/settings/search/SearchFeatureProviderImpl\$\$ExternalSyntheticLambda0.smali" "replace" \
        'invoke()Ljava/lang/Object;' \
        'new-instance p0, Lcom/android/settingslib/search/SearchIndexableResourcesMobile;' \
        'new-instance p0, Lio/mesalabs/unica/search/UnicaSearchIndexableResources;' \
        > /dev/null
    SMALI_PATCH "system" "system/priv-app/SecSettings/SecSettings.apk" \
        "smali/com/android/settings/search/SearchFeatureProviderImpl\$\$ExternalSyntheticLambda0.smali" "replace" \
        'invoke()Ljava/lang/Object;' \
        'invoke-direct {p0}, Lcom/android/settingslib/search/SearchIndexableResourcesBase;-><init>()V' \
        'invoke-direct {p0}, Lio/mesalabs/unica/search/UnicaSearchIndexableResources;-><init>()V' \
        > /dev/null
fi

if [[ "$SOURCE_FIRMWARE" == SM-S911B/* ]]; then
    APPLY_PATCH "system" "system/priv-app/MultiSoundSetting/MultiSoundSetting.apk" \
        "$MODPATH/MultiSoundSetting.apk/s23.patch"
    APPLY_PATCH "system" "system/framework/framework.jar" \
        "$MODPATH/framework.jar/s23.patch"
    # S23 classes.dex overflows 64K method refs by 3 after hooks; offload leaf android/gesture to classes7.dex.
    if [ -d "$APKTOOL_DIR/system/framework/framework.jar/smali/android/gesture" ]; then
        EVAL "mkdir -p \"$APKTOOL_DIR/system/framework/framework.jar/smali_classes7/android\""
        EVAL "mv \"$APKTOOL_DIR/system/framework/framework.jar/smali/android/gesture\" \"$APKTOOL_DIR/system/framework/framework.jar/smali_classes7/android/gesture\""
    fi
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/s23.patch"
else
    APPLY_PATCH "system" "system/priv-app/MultiSoundSetting/MultiSoundSetting.apk" \
        "$MODPATH/MultiSoundSetting.apk/0001-Allow-more-than-five-apps.patch"
    APPLY_PATCH "system" "system/framework/framework.jar" \
        "$MODPATH/framework.jar/0001-Allow-unlimited-storage-for-Google-Photos.patch"
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0001-Allow-disabling-secure-windows.patch"
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0002-Allow-app-downgrade.patch"
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0003-Allow-app-target-SDK-bypass.patch"
    APPLY_PATCH "system" "system/framework/services.jar" \
        "$MODPATH/services.jar/0004-Allow-disable-screen-capture-detection.patch"
fi

DECODE_APK "system" "system/priv-app/SecSettingsIntelligence/SecSettingsIntelligence.apk"
LOG "- Patching \"smali_classes2/com/samsung/android/settings/intelligence/search/categorizing/TopLevelKeysCollector.smali\" in /system/system/priv-app/SecSettingsIntelligence/SecSettingsIntelligence.apk"
SMALI_PATCH "system" "system/priv-app/SecSettingsIntelligence/SecSettingsIntelligence.apk" \
    "smali_classes2/com/samsung/android/settings/intelligence/search/categorizing/TopLevelKeysCollector.smali" "replace" \
    '<init>(Landroid/content/Context;)V' \
    '.locals 36' \
    '.locals 37' \
    > /dev/null
SMALI_PATCH "system" "system/priv-app/SecSettingsIntelligence/SecSettingsIntelligence.apk" \
    "smali_classes2/com/samsung/android/settings/intelligence/search/categorizing/TopLevelKeysCollector.smali" "replace" \
    '<init>(Landroid/content/Context;)V' \
    'filled-new-array/range {v1 .. v35}, [Ljava/lang/String;' \
    '    const-string v36, "top_level_unica"\n\n    filled-new-array/range {v1 .. v36}, [Ljava/lang/String;' \
    > /dev/null

# Show Vulkan renderer toggle if required
if [[ "$(GET_PROP "ro.hwui.use_vulkan")" != "true" ]]; then
    SET_PROP "system" "persist.sys.unica.vulkan" "false"
fi

unset PATCH_INST CONTENT

LOG_STEP_OUT
