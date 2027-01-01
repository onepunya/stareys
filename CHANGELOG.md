# Changelog

## 0.1.3 - 2027-01-01

### Fixed

- Auto-reconnect no longer stops for good when the connection drops again while a reconnect is still in progress.
- A full event queue can no longer block `close()` before the reconnect is scheduled (the close event now times out after 10 seconds).
- A failed first connection is now retried when `reconnect=True`, instead of only logging a warning.
