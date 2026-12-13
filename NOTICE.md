# Third-party components

- ps5-manage (server/, web/, rulesets/, titledb/): MIT, https://github.com/wujiezero/ps5-manage
- host.py: ps5-webkit-autoloader v0.8.4, GPL-3.0, https://github.com/itsPLK/ps5-webkit-autoloader
- dnspython 2.7.0: ISC, https://github.com/rthalley/dnspython
- python3-cryptography: Apache-2.0/BSD, installed from the OpenWrt feed

`prepare.sh` downloads these; the package does not redistribute them except
inside the built artifact. If you redistribute the ipk, comply with GPL-3.0
(host.py) and include the corresponding source.
