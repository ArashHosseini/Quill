"""One off-screen, ephemeral render for a public HTTPS page."""
import ipaddress
import os
import re
import socket
import sys
from urllib.parse import urlsplit


def public_url(url):
    if not isinstance(url, str) or len(url) > 1024 or re.search(r'[\s\\\x00-\x1f]', url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        return (parts.scheme == "https" and parts.port in (None, 443) and parts.username is None
                and bool(re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host))
                and not host.endswith((".internal", ".local", ".localhost", ".lan", ".home"))
                and not re.search(r"(?:token|passwd|password|signature|secret|auth|api.?key|session|code=|logout|signout)", url, re.I))
    except ValueError:
        return False


def public_host(host):
    try:
        addresses = socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    except (OSError,ValueError):
        return False


def browser_preview(url):
    from playwright.sync_api import sync_playwright
    hosts = {}

    def intercept(route):
        req = route.request
        if (req.method!="GET" or req.resource_type not in {"document","stylesheet","image","font"}
                or not public_url(req.url)):
            return route.abort()
        host = urlsplit(req.url).hostname
        if host not in hosts:
            hosts[host] = len(hosts)<20 and public_host(host)
        if not hosts[host]:
            return route.abort()
        return route.continue_()

    with sync_playwright() as pw:
        channel = os.environ.get("GNM_BROWSER_CHANNEL","msedge" if os.name=="nt" else "")
        browser = pw.chromium.launch(channel=channel or None,headless=True,chromium_sandbox=True,
                                     timeout=5000)
        try:
            context = browser.new_context(java_script_enabled=False,accept_downloads=False,
                                          service_workers="block",viewport={"width":1100,"height":770})
            context.route("**/*",intercept)
            page = context.new_page()
            result = page.goto(url,wait_until="domcontentloaded",timeout=7500)
            if result is None or not result.ok or not public_url(page.url):
                return 1
            page.wait_for_timeout(350)
            data = page.screenshot(type="png",timeout=1800)
            sys.stdout.buffer.write(data)
            return 0
        finally:
            browser.close()


def render(url):
    if not public_url(url) or not public_host(urlsplit(url).hostname):
        return 1
    if os.name=="nt" or "GNM_BROWSER_CHANNEL" in os.environ:
        return browser_preview(url)
    host = urlsplit(url).hostname
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import GLib, Gtk, WebKit2 as Web
    context = Web.WebContext.new_ephemeral()
    context.set_sandbox_enabled(True)
    context.connect("download-started", lambda _, download: download.cancel())
    page = Web.WebView.new_with_context(context)
    page.get_settings().set_enable_javascript(False)
    page.get_settings().set_hardware_acceleration_policy(Web.HardwareAccelerationPolicy.NEVER)
    page.connect("permission-request", lambda _, request: request.deny() or True)
    page.connect("authenticate", lambda _, request: request.cancel() or True)
    window = Gtk.OffscreenWindow()
    window.set_default_size(1100, 770)
    window.add(page)
    window.show_all()
    success = False

    def policy(_, decision, kind):
        if kind in (Web.PolicyDecisionType.NAVIGATION_ACTION, Web.PolicyDecisionType.NEW_WINDOW_ACTION):
            target = decision.get_navigation_action().get_request().get_uri()
            if kind == Web.PolicyDecisionType.NEW_WINDOW_ACTION or not public_url(target) or urlsplit(target).hostname != host:
                decision.ignore()
                return True
        return False

    def capture():
        nonlocal success
        if page.get_uri() and public_url(page.get_uri()):
            pixbuf = window.get_pixbuf()
            if pixbuf:
                success, data = pixbuf.save_to_bufferv("png", [], [])
                sys.stdout.buffer.write(data)
                sys.stdout.buffer.flush()
        Gtk.main_quit()
        return False

    def changed(view, event):
        if event == Web.LoadEvent.FINISHED:
            GLib.timeout_add(350, capture)

    page.connect("decide-policy", policy)
    page.connect("load-failed", lambda *_: Gtk.main_quit() or True)
    page.connect("load-changed", changed)
    GLib.timeout_add_seconds(12, Gtk.main_quit)
    page.load_uri(url)
    Gtk.main()
    window.destroy()
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(render(sys.stdin.readline(1100).strip()))
