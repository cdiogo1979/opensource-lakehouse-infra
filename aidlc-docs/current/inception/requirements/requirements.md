# Requirements — StarRocks FE Memory (`20261203-starrocks-fe-memory`)

**Request:** "yes go ahead with option 1": raise the FE container limit and keep the heap.

**Cause (measured 2026-12-03):**
- On 2026-12-03 at 09:39 UTC, the FE was OOM-killed (exit 137) after about 18 hours. Docker gave up after its three restarts (`on-failure:3`).
- After a restart the FE grew from 1.0 to 1.6 GiB within about an hour, with no user queries running:
  - about 1,660 MiB was anonymous memory of the Java process (file cache was negligible);
  - the Java heap was 720 MiB, against a maximum of 1,280 MiB;
  - about 900 MiB was outside the heap: class metadata 166 MiB, 328 thread stacks, compiled code, GC and network buffers.
- The heap fills with catalog and statistics caches from background work: the audit plugin, MV refreshes, the audit catalogs' pulls, the reconciler and token refresh.
- So 1,280 MiB of heap plus about 1 GiB outside it doesn't fit 2 GiB. The FE is killed whenever its heap fills, whatever the load.

**Requirements:**
- **FR-1:** `STARROCKS_FE_MEMORY_LIMIT` defaults to `3g` in `compose.starrocks.yml` and `.env.example`; the heap stays at `-Xmx1280m`.
- **FR-2:** The FE runs with `-XX:NativeMemoryTracking=summary`, so `jcmd <pid> VM.native_memory summary` shows the split. A later reading tells whether the long-lived data stops growing.
- **FR-3:** A test enforces the rule: the FE limit is at least the heap plus 1 GiB.
- **FR-4:** `docs/reference/starrocks.md` and the `fe.conf` comment explain the rule.
- **Apply:** recreate only `starrocks-fe`, then `./scripts/lakehouse.sh start`. That causes a short StarRocks interruption; password logins recover within a reconciler cycle.

**Extensions:** Security baseline N/A (no data, identity or secret change); Resiliency no (PoC); property-based testing no.
