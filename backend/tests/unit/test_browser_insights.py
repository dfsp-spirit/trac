"""Unit tests for the browser/device aggregate report."""

from trac_timeuse import browser_insights as bi

FIREFOX = (
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:156.0) Gecko/20100101 Firefox/156.0"
)
CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/153.0.8010.12 Safari/537.36"
)
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 "
    "Safari/604.1"
)
IPAD = (
    "Mozilla/5.0 (iPad; CPU OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
ANDROID_TABLET = (
    "Mozilla/5.0 (Linux; Android 13; SM-X700) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/153.0.0.0 Safari/537.36"
)
ANDROID_REDUCED = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/153.0.0.0 Mobile Safari/537.36"
)
MAC_SAFARI = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Safari/605.1.15"
)


def row(user_agent, **extra):
    return {"user_agent": user_agent, "client_info": None, **extra}


def test_parse_snapshot_splits_browser_version_os_and_device():
    parsed = bi.parse_snapshot(FIREFOX)
    assert parsed == {
        "browser": "Firefox",
        "version": "156",
        "os": "Ubuntu",
        "device": "Desktop",
    }


def test_tablet_is_not_called_a_phone():
    assert bi.parse_snapshot(IPAD)["device"] == "Tablet"
    # Android model names say nothing; the ua-parser brand does.
    assert bi.parse_snapshot(ANDROID_TABLET)["device"] == "Tablet"


def test_mobile_browser_variants_fold_into_their_family():
    phone = bi.parse_snapshot(IPHONE)
    assert phone["browser"] == "Safari"
    assert phone["version"] == "18"
    assert phone["device"] == "Phone"


def test_empty_or_garbage_user_agents_are_counted_as_unknown():
    assert bi.parse_snapshot(None)["browser"] == bi.UNKNOWN
    assert bi.parse_snapshot("")["device"] == bi.UNKNOWN
    assert bi.parse_snapshot("not a real user agent")["browser"] == bi.UNKNOWN


def test_build_report_uses_snapshots_as_the_denominator():
    report = bi.build_report(
        [
            row(FIREFOX),
            row(FIREFOX),
            row(CHROME_WINDOWS),
            row(IPHONE),
        ]
    )

    assert report["snapshots"] == 4
    assert report["top_browser"] == "Firefox"
    assert report["top_os"] == "Ubuntu"
    firefox = next(
        entry for entry in report["browsers"] if entry["browser"] == "Firefox"
    )
    assert firefox["version"] == "156"
    assert firefox["count"] == 2
    assert firefox["share"] == 50.0
    assert sum(entry["count"] for entry in report["browsers"]) == 4


def test_build_report_accepts_the_stored_blob_shape():
    report = bi.build_report(
        [{"client_info": {"user_agent": FIREFOX}, "user_agent": None}]
    )
    assert report["snapshots"] == 1
    assert report["browsers"][0]["browser"] == "Firefox"


def test_empty_window_has_no_rate_and_no_top_values():
    report = bi.build_report([])
    assert report["snapshots"] == 0
    assert report["browsers"] == []
    assert report["top_browser"] is None
    assert report["top_os"] is None


def test_device_detail_reports_brand_and_model_for_phones_and_tablets():
    assert bi.parse_device_detail(IPHONE)["model"] == "Apple iPhone"
    assert bi.parse_device_detail(IPAD)["model"] == "Apple iPad"
    assert bi.parse_device_detail(ANDROID_TABLET)["model"] == "SM-X700"
    assert bi.parse_device_detail(ANDROID_TABLET)["device"] == "Tablet"


def test_reduced_android_user_agent_is_not_shown_as_a_model():
    detail = bi.parse_device_detail(ANDROID_REDUCED)
    assert detail["model"] == "Android phone"
    assert detail["device"] == "Phone"


def test_ipad_desktop_mode_is_detected_from_touch_points():
    as_tablet = bi.parse_device_detail(MAC_SAFARI, {"max_touch_points": 5})
    assert as_tablet["device"] == "Tablet"
    assert as_tablet["model"] == "Apple iPad"

    as_desktop = bi.parse_device_detail(MAC_SAFARI, {"max_touch_points": 0})
    assert as_desktop["device"] == "Desktop"
    assert as_desktop["model"] == "Mac"


def test_desktop_models_are_labelled_by_os_family():
    assert bi.parse_device_detail(CHROME_WINDOWS)["model"] == "Windows PC"
    assert bi.parse_device_detail(FIREFOX)["model"] == "Linux PC"


def test_device_detail_without_a_user_agent_is_unknown():
    assert bi.parse_device_detail(None)["model"] == bi.UNKNOWN
    assert bi.parse_device_detail("not a real user agent")["model"] == bi.UNKNOWN


def test_build_report_refines_ipad_desktop_mode_with_touch_points():
    report = bi.build_report(
        [{"user_agent": MAC_SAFARI, "client_info": {"max_touch_points": 5}}]
    )
    assert report["devices"] == [{"device": "Tablet", "count": 1, "share": 100.0}]
