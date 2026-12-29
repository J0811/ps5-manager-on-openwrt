# Third-party components

- ps5-manage (server/, web/, rulesets/, titledb/): MIT, https://github.com/wujiezero/ps5-manage
- host.py: ps5-webkit-autoloader v0.8.4, GPL-3.0, https://github.com/itsPLK/ps5-webkit-autoloader
- dnspython 2.7.0: ISC, https://github.com/rthalley/dnspython
- python3-cryptography: Apache-2.0/BSD, installed from the OpenWrt feed

The runtime is based on ps5-manage v1.19.1. The patch in
`ps5-manage-full/patches/upstream-ab.patch` includes selected MIT-licensed
proxy, plugin, storage, session, notification and backup changes from
[8311f02](https://github.com/wujiezero/ps5-manage/commit/8311f029a97a979a47f50de2717ffd6d76161427)
with local adaptations. See the [upstream notice and license](ps5-manage-full/patches/LICENSE.ps5-manage) for attribution.

`prepare.sh` retrieves the pinned upstream sources. If you redistribute the ipk, comply with GPL-3.0
(host.py) and include the corresponding source.
