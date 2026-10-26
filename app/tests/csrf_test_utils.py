
import re


def get_csrf_token(client, url):
    """Fetch a rendered form and extract its CSRF token."""
    response = client.get(url)

    if response.status_code != 200:
        raise AssertionError(
            f"Could not load form {url}: HTTP {response.status_code}"
        )

    match = re.search(
        rb'name="csrf_token"\s+value="([^"]+)"',
        response.data,
    )

    if not match:
        raise AssertionError(f"No CSRF token found in form at {url}")

    return match.group(1).decode("utf-8")


def add_csrf_token(client, url, data=None):
    """Return form data with a token obtained from the requested page."""
    payload = dict(data or {})
    payload["csrf_token"] = get_csrf_token(client, url)
    return payload
