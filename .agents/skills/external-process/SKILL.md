# External process integration

For Docling, FFmpeg, llama.cpp helpers, and similar tools:

- detect capability explicitly;
- use argument arrays, not shell interpolation;
- set timeouts and cancellation;
- cap captured output;
- retain structured job state;
- validate output before publishing it atomically;
- expose actionable diagnostics;
- test missing executable, nonzero exit, timeout, cancellation, and malformed output.
