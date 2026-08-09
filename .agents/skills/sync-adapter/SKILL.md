# Sync adapter checklist

Before enabling writes, document and test:

- local and remote identity mapping;
- initial import and incremental cursor;
- create/update/delete and tombstones;
- clock and timezone assumptions;
- hash/revision comparison;
- concurrent edits and conflict artifacts;
- retries, jitter, rate limiting, and token refresh;
- crash recovery and idempotency;
- dry-run output;
- audit log without sensitive content.
