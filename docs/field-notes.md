# Development notes

These observations cover one USB clone on one x86_64 OpenCore system. All tests took place on December 21, 2026 (Pacific time). The version is the source revision at the time of the entry. A build alone does not establish hardware support.

## 0.2.0

The dongle stalled all three interface requests and answered all three device requests. The first 0.2.0 build covers that change and the two flow-control callers.
