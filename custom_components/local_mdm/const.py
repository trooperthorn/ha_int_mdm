"""Constants for the Local MDM integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "local_mdm"
MANUFACTURER: Final = "trooperthorn"
MODEL: Final = "Android Device Policy Controller"

CONF_TOKEN: Final = "token"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_WEBHOOK_ID: Final = "webhook_id"
CONF_DEVICE_ID: Final = "device_id"
# Wi-Fi MAC of the tablet, from the UniFi client it was paired from.
CONF_MAC: Final = "mac"
# Area name matching the Room part of the UniFi alias, applied once.
CONF_SUGGESTED_AREA: Final = "suggested_area"

# A Wi-Fi network is a subentry of the tablet's entry, so its password lives
# in the config entry store and never in an action call, which core fires as
# a call_service event that the recorder keeps (docs/security.md).
SUBENTRY_WIFI_NETWORK: Final = "wifi_network"
CONF_SSID: Final = "ssid"
CONF_HIDDEN: Final = "hidden"
SSID_MAX_LENGTH: Final = 32
WIFI_PASSWORD_MIN_LENGTH: Final = 8
WIFI_PASSWORD_MAX_LENGTH: Final = 63
# The inline password field of configure_wifi is deprecated for six months
# (the user-facing period in the developer docs); the Local MDM release for
# this core removes it.
ISSUE_DEPRECATED_WIFI_PASSWORD: Final = "deprecated_configure_wifi_password"
WIFI_PASSWORD_BREAKS_IN: Final = "2027.6.0"

DEFAULT_PORT: Final = 8484
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 3600
REQUEST_TIMEOUT: Final = 5

# Policy keys exposed as switches; each maps to one DevicePolicyManager call
# in the DPC. docs/protocol.md has the table.
POLICY_KIOSK_MODE: Final = "kiosk_mode"
POLICY_CAMERA_DISABLED: Final = "camera_disabled"
POLICY_SCREEN_CAPTURE_DISABLED: Final = "screen_capture_disabled"
POLICY_STATUS_BAR_DISABLED: Final = "status_bar_disabled"
POLICY_INSTALL_APPS_BLOCKED: Final = "install_apps_blocked"
POLICY_UNINSTALL_APPS_BLOCKED: Final = "uninstall_apps_blocked"
POLICY_USB_FILE_TRANSFER_BLOCKED: Final = "usb_file_transfer_blocked"
POLICY_ADJUST_VOLUME_BLOCKED: Final = "adjust_volume_blocked"
POLICY_SAFE_BOOT_BLOCKED: Final = "safe_boot_blocked"
POLICY_FACTORY_RESET_BLOCKED: Final = "factory_reset_blocked"
POLICY_AUTO_OS_UPDATES: Final = "auto_os_updates"
POLICY_STAY_AWAKE_ON_POWER: Final = "stay_awake_on_power"
POLICY_WIFI_ALWAYS_ON: Final = "wifi_always_on"
# Account and user locks (Pixel plan, docs/pixel-tablet-profiles.md).
POLICY_ACCOUNTS_LOCKED: Final = "accounts_locked"
POLICY_ADD_USER_BLOCKED: Final = "add_user_blocked"

POLICY_FLAGS: Final[tuple[str, ...]] = (
    POLICY_KIOSK_MODE,
    POLICY_CAMERA_DISABLED,
    POLICY_SCREEN_CAPTURE_DISABLED,
    POLICY_STATUS_BAR_DISABLED,
    POLICY_INSTALL_APPS_BLOCKED,
    POLICY_UNINSTALL_APPS_BLOCKED,
    POLICY_USB_FILE_TRANSFER_BLOCKED,
    POLICY_ADJUST_VOLUME_BLOCKED,
    POLICY_SAFE_BOOT_BLOCKED,
    POLICY_FACTORY_RESET_BLOCKED,
    POLICY_AUTO_OS_UPDATES,
    POLICY_STAY_AWAKE_ON_POWER,
    POLICY_WIFI_ALWAYS_ON,
    POLICY_ACCOUNTS_LOCKED,
    POLICY_ADD_USER_BLOCKED,
)

COMPANION_PACKAGE: Final = "io.homeassistant.companion.android"

POLICY_KIOSK_PACKAGES: Final = "kiosk_packages"

# App mode: open leaves the launcher alone; allowlist suspends every other
# launchable package so the stock launcher, notifications and Hub Mode keep
# working while only the listed apps open. kiosk_mode stays the single-app
# lock task and wins over app_mode while it is on.
POLICY_APP_MODE: Final = "app_mode"
POLICY_ALLOWED_PACKAGES: Final = "allowed_packages"
APP_MODE_OPEN: Final = "open"
APP_MODE_ALLOWLIST: Final = "allowlist"
APP_MODES: Final[tuple[str, ...]] = (APP_MODE_OPEN, APP_MODE_ALLOWLIST)

ENFORCEMENT_APPLIED: Final = "applied"
ENFORCEMENT_FAILED: Final = "failed"
ENFORCEMENT_REFUSED: Final = "refused"
ENFORCEMENT_PENDING: Final = "pending"
# Lite tier (device admin, no Device Owner): limited = enforced with a
# weaker mechanism the user can defeat; unsupported = no non-owner API.
# Neither is an enforcement failure; both keep the "enforced" sensor off.
ENFORCEMENT_LIMITED: Final = "limited"
ENFORCEMENT_UNSUPPORTED: Final = "unsupported"
TIER_LIMITS: Final[frozenset[str]] = frozenset({ENFORCEMENT_LIMITED, ENFORCEMENT_UNSUPPORTED})

TIER_OWNER: Final = "owner"
TIER_ADMIN: Final = "admin"
TIER_NONE: Final = "none"
