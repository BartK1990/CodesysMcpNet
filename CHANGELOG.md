# Changelog

Changes that can affect existing scripts and clients. The full list of changes is on the
[releases page](https://github.com/BartK1990/CodesysMcpNet/releases).

## 1.13.0

### Changed response: PLC address in `plc_connection` and `plc_online`

`plc_connection` (`POST /plc/connection`) and `plc_online` (`POST /plc/online`, under `device`) now
report only what CODESYS really connects by.

- **`address` is null when the PLC is set by IP address or by device name.** Before, it could show
  the address of an earlier setting that CODESYS no longer uses.
- The new field `connectBy` (`ipAddress`, `address` or `deviceName`) tells which setting is used.
  `ipAddress` and the new field `deviceName` are also null when they do not apply.
- `connectBy` is null when nothing is set, or when the CODESYS version does not tell which setting
  it uses. `address` then shows the stored address, as before.
- The stored values are still available under `details`.

**What to do:** if a script or client reads `address`, check `connectBy` first and read the field it
names. See [Online](https://bartk1990.github.io/CodesysMcpNet/guides/online/).
