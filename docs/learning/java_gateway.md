# Java proxy: engineering baseline

The JDK 21 virtual-thread HTTP server relays bytes from a fixed loopback endpoint. Two semaphores separately limit outstanding and active work; a timed wait returns 503, a full outstanding budget returns 429. A request permit stays held until the stream ends or fails. Body size is capped at 1 MiB. HTTP/1.1 is explicit: the first Java-to-Uvicorn integration attempt returned 422 with the default negotiation; forcing HTTP/1.1 resolved it. This observation does not identify a general HTTP/2 defect.

Exercise: with 2 active and 2 pending, predict the fifth admitted-attempt status. Trace the finally block. Explain why virtual threads do not remove upstream capacity limits and why an extra proxy hop cannot prove Java versus Python performance.

Run `python -m pytest -q` with JDK 21 installed, then `python -m benchmarks.java_probe`. The paired experiment compares the same synthetic gateway directly versus with the additional proxy, not equivalent independent language implementations. No model tokens or GPU throughput. The Java server does not implement model routing, auth, global quota, or stream-idle deadlines; it may not detect a disconnected client while blocked reading the upstream. Dockerfile is an unbuilt local-Linux template (host networking only); no public deployment. Spring Boot and production hardening are later extensions.
