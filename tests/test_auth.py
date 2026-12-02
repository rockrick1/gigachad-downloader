from gigachad_downloader.services.auth import CookieMode, CookieSettings


def test_cookie_settings_builds_browser_arguments() -> None:
    settings = CookieSettings(CookieMode.BROWSER, "chrome:Default")

    assert settings.yt_dlp_args() == ["--cookies-from-browser", "chrome:Default"]


def test_cookie_settings_builds_file_arguments() -> None:
    settings = CookieSettings(CookieMode.FILE, "/tmp/cookies.txt")

    assert settings.yt_dlp_args() == ["--cookies", "/tmp/cookies.txt"]


def test_empty_cookie_settings_do_not_add_arguments() -> None:
    assert CookieSettings().yt_dlp_args() == []
