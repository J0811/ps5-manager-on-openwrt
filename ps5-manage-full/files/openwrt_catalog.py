"""Present local catalog URLs using the current LAN address and port."""
import ipaddress
import re


def local_urls(document, directory, base_url):
    for item in document.get('payloads', []):
        name = item.get('filename')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', name):
            continue
        # Only rewrite links of the form generated for files stored on this router.
        old = re.fullmatch(r'http://([0-9.]+):[0-9]+/payloads/' + re.escape(name), str(item.get('url')))
        if not old or not item.get('checksum') or not (directory / name).is_file():
            continue
        try:
            if ipaddress.IPv4Address(old[1]).is_private:
                item['url'] = base_url + name
        except ValueError:
            continue
    return document
