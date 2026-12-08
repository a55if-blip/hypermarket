# Resource budget and thermal discipline

The runtime is an 18 GiB Apple Silicon Mac with Metal. Sustained full load from
many engines at once is what overheats it; the fix is budgeting, not tuning the
fan.

## Rules

1. **One heavy engine at a time.** A local 7-9B model, a cargo build, or a
   headless browser - never several at once. Batch work per engine.
2. **Bound every prompt and read.** Keep prompts inside the active model window
   (32k for local engines), stream large files, and never load a whole
   repository into context.
3. **Cap parallelism.** `CARGO_BUILD_JOBS=4 cargo build`, `cargo test -j 4`,
   and no unbounded worker pools. Prefer 2-4 jobs on a laptop.
4. **Nice heavy work.** `nice -n 10 <command>` keeps the desktop responsive.
5. **Clean up what you start.** Stop previews, dev servers, SSE servers,
   watchers and headless Chrome when a check finishes. Leftover browser
   processes are a common silent heat source.
6. **Work in phases with gaps.** Long loops get a short pause between phases so
   the SoC can shed heat.

## Measure, do not guess

```bash
pmset -g therm            # thermal / performance warning levels
uptime                    # load averages
ps -Ao pid,pcpu,pmem,comm -r | head -8   # top CPU consumers
vm_stat | head -8         # free/active/wired pages (16 KiB pages)
```

A `pmset` "No thermal warning level has been recorded" means no throttling was
logged - it does not prove the machine is cool. Load average above roughly half
the performance-core count for many minutes means back off.

## Overheating response

1. Stop processes **you** started (preview, chrome, servers, builds).
2. Reduce concurrency, then pause heavy jobs.
3. Report what you stopped and what is still hot.
4. Never kill the user's applications (IDE, VM, browser, WindowServer) without
   asking, and never disable macOS thermal management.

## Memory

- Keep free memory for the OS: prefer one model at a time and unload after use.
- A swap-in storm shows as high `Pages wired down` plus falling free pages -
  reduce the model size or context instead of pushing through.
- Persist state to disk (plan, journal, SQLite) instead of holding it in RAM.

## Zero cost

Use what is installed: local models, open data, the repository's tooling. Any
paid API, cloud resource or subscription is a decision the user must make
explicitly; record its estimated cost before using it.
